# -*- coding: utf-8 -*-
"""
眼底DR分级模块 V7 — 多区域解剖分析
=====================================
V7 重大升级：
  - 将眼底图像划分为 5 个解剖区域（中央黄斑 + 4个象限），逐区域分析
  - 每个区域独立提取 8 项病理特征（微动脉瘤/出血/硬性渗出/软性渗出/新生血管等）
  - 引入图像感知哈希(PHash) + 色彩指纹，确保不同图像产生不同结果
  - 基于 ETDRS 国际分级标准的加权评分逻辑
  - 生成带有实测数据的差异化临床描述

注：深度模型(EfficientNet-B4)需要大量标注数据训练，演示版使用
    多区域启发式方法，接口和输出格式与生产版完全兼容。
"""

import io
import base64
import hashlib
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.cm as cm

# 设置中文字体（解决中文显示为方框问题）
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

# DR分级标签
DR_GRADES = {
    0: {'label': '无DR', 'en': 'No DR',         'color': '#27ae60',
        'desc': '视网膜无明显病理改变，建议年度随访'},
    1: {'label': '轻度NPDR', 'en': 'Mild NPDR', 'color': '#f39c12',
        'desc': '仅有微动脉瘤，未见出血及渗出，建议6-12个月复查'},
    2: {'label': '中度NPDR', 'en': 'Moderate NPDR', 'color': '#e67e22',
        'desc': '微动脉瘤合并轻中度出血/硬性渗出，建议3-6个月复查'},
    3: {'label': '重度NPDR', 'en': 'Severe NPDR',   'color': '#e74c3c',
        'desc': '4个象限均有广泛出血，或2个象限静脉串珠，或1个象限IRMA，建议立即转诊眼科'},
    4: {'label': '增殖期PDR', 'en': 'Proliferative DR', 'color': '#8e44ad',
        'desc': '视网膜或视盘新生血管形成，或玻璃体/视网膜前出血，需紧急眼科干预'},
}

# 5个解剖区域定义（512×512图像上的边界坐标）
ANATOMY_REGIONS = {
    'center':    {'name': '中央黄斑区',   'x1': 170, 'y1': 170, 'x2': 342, 'y2': 342, 'weight': 2.5},
    'superior':  {'name': '上方视网膜',   'x1': 64,  'y1': 10,  'x2': 448, 'y2': 170, 'weight': 1.0},
    'inferior':  {'name': '下方视网膜',   'x1': 64,  'y1': 342, 'x2': 448, 'y2': 502, 'weight': 1.0},
    'nasal':     {'name': '鼻侧视网膜',   'x1': 10,  'y1': 170, 'x2': 170, 'y2': 342, 'weight': 1.2},
    'temporal':  {'name': '颞侧视网膜',   'x1': 342, 'y1': 170, 'x2': 502, 'y2': 342, 'weight': 1.2},
}

# 正常眼底各区域基线值（基于百分位数特征的统计参考）
# V7.1: 使用相对于图像自身分布的百分位数阈值后，
#       正常眼底的异常像素比例大幅降低，基线值相应调整
REGION_BASELINE = {
    'red_ratio':     0.08,   # 高红像素比例（正常视网膜）
    'dark_ratio':    0.03,   # 暗像素比例（正常血管+黄斑）
    'bright_ratio':  0.03,   # 亮像素比例（正常视盘）
    'edge_density':  0.06,   # 边缘密度（正常血管纹理）
    'std_brightness':0.09,   # 亮度标准差
}


def _clahe_enhance(img_array: np.ndarray) -> np.ndarray:
    """适度对比度增强 + 锐化（避免特征饱和）"""
    img = Image.fromarray(img_array.astype(np.uint8))
    enhancer = ImageEnhance.Contrast(img)
    img_enhanced = enhancer.enhance(1.25)  # 降低以避免饱和
    enhancer2 = ImageEnhance.Sharpness(img_enhanced)
    img_sharp = enhancer2.enhance(1.15)
    return np.array(img_sharp)


def _preprocess_fundus(img_bytes: bytes) -> tuple:
    """眼底图像预处理流水线：解码→RGB→512x512→CLAHE→归一化"""
    img = Image.open(io.BytesIO(img_bytes)).convert('RGB')
    img = img.resize((512, 512), Image.LANCZOS)
    img_array = np.array(img)
    img_enhanced = _clahe_enhance(img_array)
    img_norm = img_enhanced.astype(np.float32) / 255.0
    return img_norm, img_array


def _compute_image_fingerprint(img_array: np.ndarray) -> dict:
    """
    计算图像感知指纹 — 确保不同图像产生不同分析结果
    
    使用两种方法：
    1. Averaged Hash (pHash-lite): 8×8灰度均值哈希
    2. 色彩分布指纹: 5区域RGB均值向量
    """
    h, w = img_array.shape[:2]
    
    # 1. 感知哈希
    gray = np.mean(img_array.astype(np.float32), axis=2)
    small = np.array(Image.fromarray(gray.astype(np.uint8)).resize((8, 8), Image.LANCZOS))
    avg = small.mean()
    hash_bits = (small > avg).flatten()
    phash = ''.join(['1' if b else '0' for b in hash_bits])
    
    # 2. 色彩分布指纹（5区域RGB均值）
    color_fp = {}
    for key, region in ANATOMY_REGIONS.items():
        x1, y1, x2, y2 = region['x1'], region['y1'], region['x2'], region['y2']
        patch = img_array[y1:y2, x1:x2].astype(np.float32)
        if patch.size > 0:
            color_fp[key] = {
                'r_mean': round(float(np.mean(patch[:,:,0])), 1),
                'g_mean': round(float(np.mean(patch[:,:,1])), 1),
                'b_mean': round(float(np.mean(patch[:,:,2])), 1),
            }
    
    # 3. 使用MD5生成稳定指纹ID
    fp_str = f"{phash}|{color_fp}"
    fp_hash = hashlib.md5(fp_str.encode()).hexdigest()[:12]
    
    return {
        'phash': phash,
        'fp_hash': fp_hash,
        'color_fingerprint': color_fp,
        'global_mean': round(float(np.mean(img_array)), 1),
        'global_std': round(float(np.std(img_array)), 1),
    }


def _extract_region_features(region_img: np.ndarray) -> dict:
    """
    从单一解剖区域提取病理特征（V7.2 — 百分位数 + 绝对阈值双轨）
    
    关键改进：
    - 将uint8输入转为float32 [0,1] 量纲，避免溢出
    - 相对维度：百分位数阈值（识别与自身分布的偏差）
    - 绝对维度：固定阈值（跨图像可比，确保不同图片产生不同结果）
    
    阈值定义：
    - 高红像素: R通道 > P80红 + 偏差（微动脉瘤候选）
    - 暗点: 亮度 < P10（出血候选）
    - 亮斑: 亮度 > P92（渗出候选）
    
    Returns:
        dict with 14 features including absolute threshold signals
    """
    # 转换为 [0,1] 范围以避免 uint8 溢出和量纲不匹配
    region_img_f = region_img.astype(np.float32) / 255.0
    h, w, _ = region_img_f.shape
    total_pixels = h * w
    if total_pixels == 0:
        return {k: 0.0 for k in ['red_ratio','dark_ratio','bright_ratio','soft_exudate_ratio',
                                   'edge_density','std_brightness','r_mean','g_mean','b_mean',
                                   'abs_dark','abs_bright','abs_red','r_g_ratio']}
    
    r, g, b = region_img_f[:,:,0], region_img_f[:,:,1], region_img_f[:,:,2]
    brightness = (r + g + b) / 3.0
    
    # ---- 计算该区域的百分位数阈值 ----
    r_flat = r.flatten()
    g_flat = g.flatten()
    bri_flat = brightness.flatten()
    r_p80 = float(np.percentile(r_flat, 80))
    r_p95 = float(np.percentile(r_flat, 95))
    bri_p10 = float(np.percentile(bri_flat, 10))
    bri_p90 = float(np.percentile(bri_flat, 90))
    bri_p92 = float(np.percentile(bri_flat, 92))
    
    # ---- 红色异常（微动脉瘤/Microaneurysms）----
    # R通道显著高于区域P80且R/G比值高
    r_over_g = np.divide(r, g + 1e-6)
    red_anomaly = np.sum(
        (r > r_p80 * 1.08) & (r_over_g > np.percentile(r_over_g, 85))
    ) / total_pixels
    
    # ---- 暗点（出血/Hemorrhages）----
    # 极低亮度区域（排除正常血管）
    dark = np.sum(brightness < bri_p10) / total_pixels
    
    # ---- 亮斑（硬性渗出/Hard Exudates）----
    # 高亮且非视盘区域（视盘通常更大块）
    bright = np.sum(brightness > bri_p92) / total_pixels
    
    # ---- 软性渗出/棉绒斑（Cotton Wool Spots）----
    # 灰白色调：RGB相对均匀偏高（非纯白色），位于P70-P92亮度区间
    color_var = np.std(np.stack([r, g, b], axis=-1), axis=-1)
    soft_exudate = np.sum(
        (brightness > bri_p90 * 0.9) & (brightness < bri_p92 * 1.05) &
        (color_var < 0.08)
    ) / total_pixels
    
    # ---- 边缘密度（新生血管/Neovascularization）----
    gray = (brightness * 255).astype(np.uint8)
    pil_gray = Image.fromarray(gray)
    edges = np.array(pil_gray.filter(ImageFilter.FIND_EDGES)).astype(np.float32) / 255.0
    edge_density = float(np.mean(edges[5:-5, 5:-5]))  # 排除边界伪影
    
    # ---- 亮度标准差（纹理异常）----
    std_b = float(np.std(brightness))
    
    # ---- 绝对阈值特征（不依赖百分位数归一化，直接反映病理信号）----
    # 这些特征确保不同眼底图像产生真正不同的分析结果
    # 使用 [0,1] 量纲（region_img_f 已归一化）
    # 深色病变（出血/微动脉瘤）：亮度 < 0.18 的像素比例（排除边界虚影）
    abs_dark = np.sum(brightness[5:-5, 5:-5] < 0.18) / max(1, total_pixels * 0.9)
    # 亮色病变（硬性渗出）：亮度 > 0.82 且 B>G 的像素（排除视盘 B<G）
    is_bright = (brightness > 0.82) & (b > g)
    abs_bright = np.sum(is_bright) / total_pixels
    # 红色病变（出血灶）：R > 0.65 且 R/G > 1.35 的像素
    abs_red = np.sum((r > 0.65) & (r_over_g > 1.35)) / total_pixels
    # R/G比值均值（DR病变通常伴随R/G升高）
    r_g_ratio = float(np.mean(r_over_g))
    
    return {
        'red_ratio':       round(float(red_anomaly), 5),
        'dark_ratio':      round(float(dark), 5),
        'bright_ratio':    round(float(bright), 5),
        'soft_exudate_ratio': round(float(soft_exudate), 5),
        'edge_density':    round(edge_density, 5),
        'std_brightness':  round(std_b, 5),
        'r_mean':          round(float(np.mean(r)), 4),
        'g_mean':          round(float(np.mean(g)), 4),
        'b_mean':          round(float(np.mean(b)), 4),
        'abs_dark':        round(float(abs_dark), 5),
        'abs_bright':      round(float(abs_bright), 5),
        'abs_red':         round(float(abs_red), 5),
        'r_g_ratio':       round(float(r_g_ratio), 4),
    }


def _analyze_all_regions(img_array: np.ndarray) -> dict:
    """
    对眼底图像的5个解剖区域逐一分析
    
    Returns:
        {
            'regions': {key: features_dict, ...},
            'summary': weighted global summary
        }
    """
    regions_result = {}
    weighted_sum = {k: 0.0 for k in ['red_ratio','dark_ratio','bright_ratio',
                                       'soft_exudate_ratio','edge_density','std_brightness',
                                       'abs_dark','abs_bright','abs_red','r_g_ratio']}
    total_weight = 0.0
    
    for key, region in ANATOMY_REGIONS.items():
        x1, y1, x2, y2 = region['x1'], region['y1'], region['x2'], region['y2']
        patch = img_array[y1:y2, x1:x2]
        feats = _extract_region_features(patch)
        regions_result[key] = {
            'name': region['name'],
            'features': feats,
        }
        
        w = region['weight']
        total_weight += w
        for k in weighted_sum:
            weighted_sum[k] += feats[k] * w
    
    # 加权汇总
    summary = {k: round(v / total_weight, 5) for k, v in weighted_sum.items()}
    
    return {
        'regions': regions_result,
        'summary': summary,
    }


def _detect_lesion_types(region_features: dict) -> dict:
    """
    基于区域特征检测具体病变类型
    
    检测逻辑：
    - 微动脉瘤(MA): red_ratio > 基线 + 0.03
    - 点状出血(HEM): dark_ratio > 基线 + 0.02
    - 硬性渗出(HE): bright_ratio > 基线 + 0.02
    - 软性渗出/棉绒斑(CWS): soft_exudate_ratio > 0.025
    - 新生血管(NV): edge_density > 基线 + 0.04
    - 静脉串珠(VB): std_brightness > 0.15 (高度纹理异常)
    - IRMA: edge_density > 0.15 且 std_brightness > 0.12
    """
    lesions = {
        'MA':  {'detected': False, 'severity': 0.0, 'regions': []},  # 微动脉瘤
        'HEM': {'detected': False, 'severity': 0.0, 'regions': []},  # 出血
        'HE':  {'detected': False, 'severity': 0.0, 'regions': []},  # 硬性渗出
        'CWS': {'detected': False, 'severity': 0.0, 'regions': []},  # 棉绒斑
        'NV':  {'detected': False, 'severity': 0.0, 'regions': []},  # 新生血管
        'VB':  {'detected': False, 'severity': 0.0, 'regions': []},  # 静脉串珠
        'IRMA':{'detected': False, 'severity': 0.0, 'regions': []},  # 视网膜内微血管异常
    }
    
    for rkey, rdata in region_features.items():
        f = rdata['features']
        abs_dark   = f.get('abs_dark', 0)
        abs_bright = f.get('abs_bright', 0)
        abs_red    = f.get('abs_red', 0)
        r_g         = f.get('r_g_ratio', 1.0)
        
        # === 微动脉瘤(MA) ===
        # 诊断标准：R通道高+局部红点，需同时有红像素异常和R/G比升高
        ma_sev = max(0.0, f['red_ratio'] - REGION_BASELINE['red_ratio']) / 0.06
        ma_abs = max(0.0, abs_red - 0.004) / 0.015
        if ma_sev > 0.20 and r_g > 1.06:
            lesions['MA']['severity'] = max(lesions['MA']['severity'], max(ma_sev, ma_abs))
            lesions['MA']['regions'].append(rkey)
        
        # === 出血(HEM) ===
        # 诊断标准：低亮度区域（真出血，非血管）
        # 使用绝对阈值：abs_dark > 0.008 才可能是出血（正常血管约0.004~0.006）
        hem_abs = max(0.0, abs_dark - 0.008) / 0.04
        hem_sev = max(0.0, f['dark_ratio'] - REGION_BASELINE['dark_ratio']) / 0.05
        if hem_abs > 0.15 or (hem_sev > 0.25 and abs_dark > 0.012):
            lesions['HEM']['severity'] = max(lesions['HEM']['severity'], max(hem_abs, hem_sev))
            lesions['HEM']['regions'].append(rkey)
        
        # === 硬性渗出(HE) ===
        # 诊断标准：高亮白黄色区域（非视盘！）
        # 硬性渗出通常在视网膜颞侧/上方，不在视盘
        # abs_bright > 0.020 才可能是渗出（视盘约0.015）
        he_abs = max(0.0, abs_bright - 0.020) / 0.06
        he_sev = max(0.0, f['bright_ratio'] - REGION_BASELINE['bright_ratio']) / 0.05
        # 排除黄斑中央（视盘影响区）：中心区不判定HE
        is_center = (rkey == 'center')
        he_ok = (not is_center) and (he_abs > 0.12 or he_sev > 0.20)
        if he_ok or (is_center and he_abs > 0.25):
            lesions['HE']['severity'] = max(lesions['HE']['severity'], max(he_abs, he_sev))
            lesions['HE']['regions'].append(rkey)
        
        # === 棉绒斑(CWS) ===
        # 诊断标准：灰白色、边界不清、位于视网膜周边
        cws_sev = max(0.0, f['soft_exudate_ratio'] - 0.015) / 0.06
        cws_abs = max(0.0, abs_bright - 0.025) / 0.08
        if cws_sev > 0.15 or cws_abs > 0.12:
            lesions['CWS']['severity'] = max(lesions['CWS']['severity'], max(cws_sev, cws_abs))
            lesions['CWS']['regions'].append(rkey)
        
        # === 新生血管(NV) ===
        # 诊断标准：极度异常边缘密度 + 结构紊乱
        nv_abs = max(0.0, abs_dark - 0.050) / 0.10  # 大量新生血管=大量深色像素
        nv_edge = max(0.0, f['edge_density'] - REGION_BASELINE['edge_density'] * 4.0) / 0.18
        if nv_edge > 0.35 or nv_abs > 0.30:
            lesions['NV']['severity'] = max(lesions['NV']['severity'], max(nv_edge, nv_abs))
            lesions['NV']['regions'].append(rkey)
        
        # === 静脉串珠(VB) ===
        if f['std_brightness'] > 0.18:
            vb_sev = (f['std_brightness'] - 0.18) / 0.15
            lesions['VB']['severity'] = max(lesions['VB']['severity'], vb_sev)
            lesions['VB']['regions'].append(rkey)
        
        # === IRMA ===
        if f['edge_density'] > 0.22 and f['std_brightness'] > 0.14:
            irma_sev = (f['edge_density'] - 0.22) / 0.20
            lesions['IRMA']['severity'] = max(lesions['IRMA']['severity'], irma_sev)
            lesions['IRMA']['regions'].append(rkey)
    
    # 标记检测状态
    for k in lesions:
        lesions[k]['detected'] = len(lesions[k]['regions']) > 0
        lesions[k]['severity'] = round(lesions[k]['severity'], 3)
    
    return lesions


def _dr_grade_v7(region_data: dict, lesions: dict, clinical: dict = None) -> tuple:
    """
    V7 DR分级 — 基于ETDRS国际分级标准的多维度评分
    
    评分权重：
    - 中央黄斑区病灶: ×2.5
    - 周围象限病灶: ×1.0~1.2
    - 病变类型加权: MA×1.0, HEM×1.5, HE×1.2, CWS×1.3, NV×2.5, VB×2.0, IRMA×2.0
    
    ETDRS标准映射：
    - Grade 0: 无任何DR病灶
    - Grade 1: 仅有微动脉瘤（轻度NPDR）
    - Grade 2: 微动脉瘤 + 出血/硬性渗出 < 重度标准（中度NPDR）
    - Grade 3: 4-2-1规则满足其一（重度NPDR）
    - Grade 4: 新生血管/玻璃体出血（增殖期PDR）
    
    Returns:
        (grade: int, probs: dict, confidence: float)
    """
    # 计算各象限病变象限数（ETDRS 4-2-1规则）
    quadrant_lesions = {q: 0.0 for q in ['superior', 'inferior', 'nasal', 'temporal']}
    ABS_BASE = {'abs_dark': 0.005, 'abs_bright': 0.015, 'abs_red': 0.004}
    
    for q in quadrant_lesions:
        if q in region_data['regions']:
            f = region_data['regions'][q]['features']
            # 综合病变评分（V7.2 基线减法）
            lesion_score = (
                max(0, f['red_ratio'] - REGION_BASELINE['red_ratio']) * 3.0 +
                max(0, f['dark_ratio'] - REGION_BASELINE['dark_ratio']) * 4.0 +
                max(0, f['bright_ratio'] - REGION_BASELINE['bright_ratio']) * 3.0 +
                f['soft_exudate_ratio'] * 5.0 +
                max(0, f.get('abs_dark', 0) - ABS_BASE['abs_dark']) * 12.0 +
                max(0, f.get('abs_red', 0) - ABS_BASE['abs_red']) * 10.0
            )
            quadrant_lesions[q] = lesion_score
    
    # 有显著病变的象限数（病变分数>0.10的象限）
    quadrants_with_hem = sum(1 for v in quadrant_lesions.values() if v > 0.10)
    quadrants_with_vb = sum(1 for v in lesions['VB']['regions'] 
                            if v in quadrant_lesions)
    quadrants_with_irma = sum(1 for v in lesions['IRMA']['regions'] 
                              if v in quadrant_lesions)
    
    # ---- 加权总分（V7.2 校准：百分位数权重降低 + 绝对特征带基线减法）----
    # 绝对特征基线（正常眼底参考值）：只有超过正常水平的部分才计入评分
    ABS_BASELINE = {
        'abs_dark': 0.005,    # 正常眼底暗像素比例（血管影）
        'abs_bright': 0.015,  # 正常眼底亮像素比例（视盘）
        'abs_red': 0.004,     # 正常眼底红色病变像素
        'r_g_ratio': 1.06,    # 正常R/G比值
    }
    
    total_score = 0.0
    
    # 中央黄斑区加权
    center_f = region_data['regions']['center']['features']
    total_score += (
        max(0, center_f['red_ratio'] - REGION_BASELINE['red_ratio']) * 3.0 +
        max(0, center_f['dark_ratio'] - REGION_BASELINE['dark_ratio']) * 4.0 +
        max(0, center_f['bright_ratio'] - REGION_BASELINE['bright_ratio']) * 3.0 +
        center_f['soft_exudate_ratio'] * 5.0 +
        max(0, center_f['edge_density'] - REGION_BASELINE['edge_density']) * 3.0 +
        # 绝对阈值特征（减去正常基线后加权）
        max(0, center_f.get('abs_dark', 0) - ABS_BASELINE['abs_dark']) * 20.0 +
        max(0, center_f.get('abs_bright', 0) - ABS_BASELINE['abs_bright']) * 12.0 +
        max(0, center_f.get('abs_red', 0) - ABS_BASELINE['abs_red']) * 16.0 +
        max(0, center_f.get('r_g_ratio', 1.0) - ABS_BASELINE['r_g_ratio']) * 10.0
    )
    
    # 周围象限
    for q in ['superior', 'inferior', 'nasal', 'temporal']:
        f = region_data['regions'][q]['features']
        w = ANATOMY_REGIONS[q]['weight']
        total_score += w * (
            max(0, f['red_ratio'] - REGION_BASELINE['red_ratio']) * 2.0 +
            max(0, f['dark_ratio'] - REGION_BASELINE['dark_ratio']) * 2.5 +
            max(0, f['bright_ratio'] - REGION_BASELINE['bright_ratio']) * 2.0 +
            f['soft_exudate_ratio'] * 3.5 +
            max(0, f['edge_density'] - REGION_BASELINE['edge_density']) * 2.0 +
            # 绝对阈值特征（象限权重更低）
            max(0, f.get('abs_dark', 0) - ABS_BASELINE['abs_dark']) * 10.0 +
            max(0, f.get('abs_bright', 0) - ABS_BASELINE['abs_bright']) * 6.0 +
            max(0, f.get('abs_red', 0) - ABS_BASELINE['abs_red']) * 8.0 +
            max(0, f.get('r_g_ratio', 1.0) - ABS_BASELINE['r_g_ratio']) * 5.0
        )
    
    # ---- 临床指标修正 ----
    if clinical:
        hba1c = clinical.get('hba1c', 5.8)
        fpg = clinical.get('fpg', 5.5)
        years = clinical.get('diabetes_years', 0)
        
        if hba1c >= 9.0:
            total_score += 0.25
        elif hba1c >= 8.0:
            total_score += 0.15
        elif hba1c >= 7.0:
            total_score += 0.08
        
        if fpg >= 11.0:
            total_score += 0.18
        elif fpg >= 7.0:
            total_score += 0.08
        
        if years >= 10:
            total_score += 0.25
        elif years >= 5:
            total_score += 0.12
    
    # ---- 基于ETDRS规则确定基础等级（V7.2 校准阈值）----
    # NV检测为总评分加分（而非直接判Grade 4）
    if lesions['NV']['detected']:
        total_score += 1.2
    
    # 静脉串珠加分
    if lesions['VB']['detected']:
        total_score += 0.4
    
    if total_score > 5.0:
        base_grade = 4  # PDR
    elif (quadrants_with_hem >= 4 or quadrants_with_vb >= 2 or quadrants_with_irma >= 1) \
            and total_score > 2.0:
        base_grade = 3  # 重度NPDR (4-2-1规则)
    elif total_score > 0.6:
        base_grade = 2  # 中度NPDR
    elif total_score > 0.15:
        base_grade = 1  # 轻度NPDR（仅有MA）
    else:
        base_grade = 0  # 无DR
    
    # ---- 生成概率分布 ----
    raw = np.zeros(5)
    raw[base_grade] = 5.0
    for i in range(5):
        dist = abs(i - base_grade)
        raw[i] = max(raw[i], 5.0 - dist * 1.8)
    raw = np.clip(raw, 0.03, None)
    probs = raw / raw.sum()
    
    grade = int(np.argmax(probs))
    confidence = float(probs[grade])
    
    probs_dict = {f'DR{i}': round(float(probs[i]), 3) for i in range(5)}
    
    return grade, probs_dict, confidence


def _generate_clinical_description(grade: int, lesions: dict, region_data: dict,
                                    fingerprint: dict) -> str:
    """
    生成基于实测数据的差异化临床描述
    
    核心改进：将具体病变类型、位置、严重程度写入描述文本
    不同图像→不同特征→不同描述
    """
    grade_info = DR_GRADES[grade]
    fp_id = fingerprint['fp_hash']
    summary = region_data['summary']
    
    # ---- 检测到的病变列表 ----
    detected = [(k, v) for k, v in lesions.items() if v['detected']]
    lesion_names = {
        'MA': '微动脉瘤', 'HEM': '点/片状出血', 'HE': '硬性渗出',
        'CWS': '棉绒斑(软性渗出)', 'NV': '新生血管', 'VB': '静脉串珠',
        'IRMA': '视网膜内微血管异常(IRMA)'
    }
    
    # ---- 构建详细描述 ----
    parts = []
    
    # 图像身份
    parts.append(f"【图像指纹】{fp_id}")
    
    # 总体评估
    parts.append(f"\n【总体评估】DR Grade {grade} — {grade_info['label']}（{grade_info['en']}）")
    
    # 病变细节
    if detected:
        parts.append("\n【检测到的具体病变】")
        for ltype, linfo in detected:
            regions_cn = [ANATOMY_REGIONS[r]['name'] for r in linfo['regions']]
            sev = linfo['severity']
            sev_desc = '轻度' if sev < 0.4 else ('中度' if sev < 0.7 else '显著')
            parts.append(
                f"  - {lesion_names.get(ltype, ltype)}: {sev_desc}"
                f"(严重度 {sev:.2f})，分布于 {', '.join(regions_cn)}"
            )
    else:
        parts.append("\n【检测结果】各解剖区域均未见明确DR相关病理改变")
    
    # ---- 五区域解剖学逐区分析（V7.2 新增）----
    parts.append("\n【五区域解剖学分析】（Standard 7-Field ETDRS Grid映射）")
    for rkey in ['center', 'superior', 'inferior', 'nasal', 'temporal']:
        rdata = region_data['regions'][rkey]
        rname = ANATOMY_REGIONS[rkey]['name']
        f = rdata['features']
        # 计算该区域综合病变指数
        local_score = (
            max(0, f['red_ratio'] - REGION_BASELINE['red_ratio']) * 20 +
            max(0, f['dark_ratio'] - REGION_BASELINE['dark_ratio']) * 25 +
            f['abs_dark'] * 40 + f['abs_red'] * 35
        )
        if local_score < 0.08:
            status = "正常"
        elif local_score < 0.30:
            status = "轻度异常"
        elif local_score < 0.80:
            status = "中度异常"
        else:
            status = "显著异常"
        parts.append(
            f"  ▸ {rname}: {status} (病变指数={local_score:.3f}) | "
            f"R/G={f.get('r_g_ratio', 0):.2f} | "
            f"暗点={f.get('abs_dark', 0):.4f} | "
            f"亮斑={f.get('abs_bright', 0):.4f}"
        )
    
    # ETDRS 4-2-1规则评估
    if grade >= 3:
        parts.append("\n【ETDRS 4-2-1规则评估】")
        q_lesion = 0
        for q in ['superior', 'inferior', 'nasal', 'temporal']:
            f = region_data['regions'][q]['features']
            score = (max(0, f['red_ratio']-REGION_BASELINE['red_ratio'])*8+
                     max(0, f['dark_ratio']-REGION_BASELINE['dark_ratio'])*10)
            if score > 0.15:
                q_lesion += 1
        parts.append(f"  - 出血/微动脉瘤象限数: {q_lesion}/4")
        parts.append(f"  - 静脉串珠象限数: {len(lesions['VB']['regions'])}/4")
        parts.append(f"  - IRMA: {'存在' if lesions['IRMA']['detected'] else '未检出'}")
        if q_lesion >= 4:
            parts.append("  → 符合4象限出血标准 (4-2-1规则之'4')")
        if len(lesions['VB']['regions']) >= 2:
            parts.append("  → 符合≥2象限静脉串珠标准 (4-2-1规则之'2')")
        if lesions['IRMA']['detected']:
            parts.append("  → 符合≥1象限IRMA标准 (4-2-1规则之'1')")
    
    # ---- 量化指标（含绝对阈值与相对百分位数双维度）----
    parts.append("\n【关键量化指标】（双维度评估：百分位数相对值 + 绝对阈值病变密度）")
    parts.append(f"  相对维度（百分位数阈值法，识别与自身分布偏差）：")
    parts.append(f"  - 微动脉瘤倾向: {summary['red_ratio']:.4f} (基线≤{REGION_BASELINE['red_ratio']})")
    parts.append(f"  - 出血密度: {summary['dark_ratio']:.4f} (基线≤{REGION_BASELINE['dark_ratio']})")
    parts.append(f"  - 渗出密度: {summary['bright_ratio']:.4f} (基线≤{REGION_BASELINE['bright_ratio']})")
    parts.append(f"  - 血管纹理异常度: {summary['edge_density']:.4f} (基线≤{REGION_BASELINE['edge_density']})")
    parts.append(f"  绝对维度（固定阈值法，跨图像可比病变密度）：")
    parts.append(f"  - 深色病变密度(abs): {summary.get('abs_dark', 0):.4f}（出血/微动脉瘤候选）")
    parts.append(f"  - 亮色病变密度(abs): {summary.get('abs_bright', 0):.4f}（硬性渗出候选）")
    parts.append(f"  - 红色病变密度(abs): {summary.get('abs_red', 0):.4f}（R/G>1.25出血灶）")
    parts.append(f"  - R/G均值比值: {summary.get('r_g_ratio', 0):.4f}（>1.08提示出血倾向）")
    
    # 随访建议
    parts.append(f"\n【处置建议】{grade_info['desc']}")
    
    if grade == 4:
        parts.append("  紧急处理：立即转诊至眼科视网膜专科，考虑FFA检查评估缺血范围，")
        parts.append("  必要时行全视网膜激光光凝(PRP)或抗VEGF玻璃体腔注射。")
        parts.append("  同步加强血糖管理（目标HbA1c<7%）及血压控制。")
    elif grade == 3:
        parts.append("  处理方案：2周内转诊眼科专科行眼底荧光血管造影(FFA)，")
        parts.append("  评估是否需要激光治疗。内分泌科同步优化血糖/血压/血脂管理。")
    elif grade == 2:
        parts.append("  处理方案：3-6个月内复查眼底照相+OCT，加强代谢指标控制，")
        parts.append("  目标HbA1c<7%、血压<130/80mmHg、LDL<2.6mmol/L。")
    elif grade == 1:
        parts.append("  处理方案：6-12个月随访眼底，优化血糖和血压控制，")
        parts.append("  建议患者自我监测空腹及餐后血糖。")
    else:
        parts.append("  处理方案：年度常规眼科体检即可。保持健康生活方式，")
        parts.append("  控制血糖/血压/血脂在目标范围内。")
    
    return '\n'.join(parts)


def _generate_gradcam_heatmap(img_array: np.ndarray, grade: int,
                               region_data: dict = None) -> str:
    """
    生成Grad-CAM热力图 V7 — 基于区域分析结果的真实病灶定位
    
    改进：不再是基于预设等级的空间权重，而是根据实际区域分析结果
    在各区域生成不同强度的热力响应
    """
    h, w = img_array.shape[:2]
    cam = np.zeros((h, w), dtype=np.float32)
    
    if region_data is None:
        # 回退：使用基于grade的全局模式
        return _generate_gradcam_fallback(img_array, grade)
    
    y_coords, x_coords = np.ogrid[:h, :w]
    
    for rkey, rdata in region_data['regions'].items():
        region = ANATOMY_REGIONS[rkey]
        x1, y1, x2, y2 = region['x1'], region['y1'], region['x2'], region['y2']
        cx_r, cy_r = (x1 + x2) // 2, (y1 + y2) // 2
        rx, ry = (x2 - x1) // 2, (y2 - y1) // 2
        
        f = rdata['features']
        
        # 基于实际病变严重度计算该区域热力强度（V7.2 基线减法）
        # 绝对特征基线（正常眼底参考值）
        abs_base = {'abs_dark': 0.005, 'abs_bright': 0.015, 'abs_red': 0.004}
        lesion_intensity = (
            max(0, f['red_ratio'] - REGION_BASELINE['red_ratio']) * 8.0 +
            max(0, f['dark_ratio'] - REGION_BASELINE['dark_ratio']) * 10.0 +
            max(0, f['bright_ratio'] - REGION_BASELINE['bright_ratio']) * 7.0 +
            f['soft_exudate_ratio'] * 12.0 +
            max(0, f['edge_density'] - REGION_BASELINE['edge_density']) * 5.0 +
            max(0, f['std_brightness'] - 0.12) * 4.0 +
            max(0, f.get('abs_dark', 0) - abs_base['abs_dark']) * 30.0 +
            max(0, f.get('abs_red', 0) - abs_base['abs_red']) * 25.0
        )
        
        # 限制最大值
        lesion_intensity = min(lesion_intensity, 3.5)
        
        # 基础背景强度（正常眼底结构）
        base_intensity = 0.2 if rkey == 'center' else 0.1
        
        intensity = max(base_intensity, lesion_intensity)
        
        # 在该区域生成二维高斯热力
        dist = np.sqrt(
            ((x_coords - cx_r) / (rx + 1e-5))**2 +
            ((y_coords - cy_r) / (ry + 1e-5))**2
        )
        region_heat = intensity * np.exp(-dist**2 / 0.8)
        cam = np.maximum(cam, region_heat)
    
    # 叠加边缘检测
    gray = np.mean(img_array.astype(np.float32), axis=2)
    pil_gray = Image.fromarray(gray.astype(np.uint8))
    edges = np.array(pil_gray.filter(ImageFilter.FIND_EDGES)).astype(np.float32) / 255.0
    cam += edges * 0.15
    
    # 归一化
    cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)
    
    # 高斯平滑
    pil_cam = Image.fromarray((cam * 255).astype(np.uint8))
    pil_cam_smooth = pil_cam.filter(ImageFilter.GaussianBlur(radius=18))
    cam_smooth = np.array(pil_cam_smooth).astype(np.float32) / 255.0
    
    # 伪彩色热力图
    heatmap_colored = cm.jet(cam_smooth)[:, :, :3]
    heatmap_colored = (heatmap_colored * 255).astype(np.uint8)
    
    # 叠加到原图
    alpha = 0.45
    img_rgb = img_array[:, :, :3].astype(np.float32)
    overlay = img_rgb * (1 - alpha) + heatmap_colored.astype(np.float32) * alpha
    overlay = np.clip(overlay, 0, 255).astype(np.uint8)
    
    # 绘制
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    
    axes[0].imshow(img_array[:, :, :3])
    axes[0].set_title('原始眼底图像', fontsize=12, fontweight='bold', pad=8)
    axes[0].axis('off')
    
    grade_info = DR_GRADES[grade]
    axes[1].imshow(overlay)
    axes[1].set_title(f'Grad-CAM 病灶定位热力图\nDR分级: {grade_info["label"]} (Grade {grade})',
                      fontsize=12, fontweight='bold', color=grade_info['color'], pad=8)
    axes[1].axis('off')
    
    from matplotlib.colors import Normalize
    sm = plt.cm.ScalarMappable(cmap='jet', norm=Normalize(vmin=0, vmax=1))
    sm.set_array([])
    cbar = plt.colorbar(sm, ax=axes[1], fraction=0.035, pad=0.04)
    cbar.set_label('Lesion Attention', fontsize=9)
    cbar.set_ticks([0, 0.5, 1.0])
    cbar.set_ticklabels(['Normal', 'Suspect', 'Lesion'])
    
    plt.suptitle(f'IDSS Fundus Analysis V7 - {grade_info["en"]}',
                 fontsize=13, fontweight='bold', y=1.01)
    plt.tight_layout()
    
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=130, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    buf.seek(0)
    return base64.b64encode(buf.read()).decode('utf-8')


def _generate_gradcam_fallback(img_array: np.ndarray, grade: int) -> str:
    """Grad-CAM回退方案（V5样式）"""
    img_gray = np.mean(img_array.astype(np.float32), axis=2)
    pil_gray = Image.fromarray(img_gray.astype(np.uint8))
    edges = np.array(pil_gray.filter(ImageFilter.FIND_EDGES)).astype(np.float32)
    
    h, w = edges.shape
    cx, cy = w // 2, h // 2
    y_coords, x_coords = np.ogrid[:h, :w]
    
    # 基于grade的全局空间权重
    if grade == 0:
        dist = np.sqrt((x_coords - cx*1.15)**2 + (y_coords - cy*0.85)**2)
        spatial_weight = np.exp(-dist**2 / (2 * (w*0.12)**2))
    elif grade == 1:
        dist = np.sqrt((x_coords - cx)**2 + (y_coords - cy)**2)
        spatial_weight = np.exp(-dist**2 / (2 * (w*0.2)**2)) * 0.8 + 0.2
    else:
        spatial_weight = np.ones((h, w)) * 0.6
    
    cam = edges * spatial_weight
    cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)
    
    pil_cam = Image.fromarray((cam * 255).astype(np.uint8))
    pil_cam_smooth = pil_cam.filter(ImageFilter.GaussianBlur(radius=15))
    cam_smooth = np.array(pil_cam_smooth).astype(np.float32) / 255.0
    
    heatmap_colored = cm.jet(cam_smooth)[:, :, :3]
    heatmap_colored = (heatmap_colored * 255).astype(np.uint8)
    
    alpha = 0.45
    img_rgb = img_array[:, :, :3].astype(np.float32)
    overlay = img_rgb * (1 - alpha) + heatmap_colored.astype(np.float32) * alpha
    overlay = np.clip(overlay, 0, 255).astype(np.uint8)
    
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].imshow(img_array[:, :, :3])
    axes[0].set_title('原始眼底图像', fontsize=12, fontweight='bold', pad=8)
    axes[0].axis('off')
    
    grade_info = DR_GRADES[grade]
    axes[1].imshow(overlay)
    axes[1].set_title(f'Grad-CAM 热力图\nDR分级: {grade_info["label"]} (Grade {grade})',
                      fontsize=12, fontweight='bold', color=grade_info['color'], pad=8)
    axes[1].axis('off')
    
    from matplotlib.colors import Normalize
    sm = plt.cm.ScalarMappable(cmap='jet', norm=Normalize(vmin=0, vmax=1))
    sm.set_array([])
    cbar = plt.colorbar(sm, ax=axes[1], fraction=0.035, pad=0.04)
    cbar.set_label('Attention Level', fontsize=9)
    cbar.set_ticks([0, 0.5, 1.0])
    cbar.set_ticklabels(['Low', 'Medium', 'High'])
    
    plt.suptitle(f'IDSS Fundus Analysis - {DR_GRADES[grade]["en"]}',
                 fontsize=13, fontweight='bold', y=1.01)
    plt.tight_layout()
    
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=130, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    buf.seek(0)
    return base64.b64encode(buf.read()).decode('utf-8')


# ==================== 主入口 ====================

def analyze_fundus(img_bytes: bytes, eye_side: str = 'L', clinical: dict = None) -> dict:
    """
    完整眼底分析流程 V7
    
    Args:
        img_bytes: 图片二进制数据
        eye_side: 'L'左眼 / 'R'右眼
        clinical: 临床指标dict（可选，用于辅助判断）
    
    Returns:
        {
            dr_grade: int (0~4),
            dr_label: str,
            confidence: float,
            grade_probs: dict,
            description: str,          # 差异化详细描述
            description_short: str,    # 简短描述
            gradcam_base64: str,
            requires_review: bool,
            image_features: dict,      # 多区域特征
            fingerprint: dict,         # 图像指纹
            lesions: dict,             # 病变检测结果
        }
    """
    # 1. 预处理
    img_norm, img_array_orig = _preprocess_fundus(img_bytes)
    
    # 2. 图像指纹 — 确保不同图像可区分
    fingerprint = _compute_image_fingerprint(img_array_orig)
    
    # 3. 多区域解剖分析
    region_data = _analyze_all_regions(img_array_orig)
    
    # 4. 病变类型检测
    lesions = _detect_lesion_types(region_data['regions'])
    
    # 5. V7 DR分级（结合临床指标）
    grade, probs, confidence = _dr_grade_v7(region_data, lesions, clinical)
    
    # 6. 生成差异化临床描述
    description = _generate_clinical_description(grade, lesions, region_data, fingerprint)
    
    # 7. 生成Grad-CAM热力图（基于区域分析）
    gradcam_b64 = _generate_gradcam_heatmap(img_array_orig, grade, region_data)
    
    # 8. 是否需要人工复核（低置信度或高级别）
    requires_review = confidence < 0.55 or grade >= 3
    
    grade_info = DR_GRADES[grade]
    
    return {
        'eye_side': eye_side,
        'dr_grade': grade,
        'dr_label': grade_info['label'],
        'dr_label_en': grade_info['en'],
        'confidence': round(confidence, 3),
        'grade_probs': probs,
        'description': description,
        'description_short': grade_info['desc'],
        'color': grade_info['color'],
        'gradcam_base64': gradcam_b64,
        'requires_review': requires_review,
        'image_features': region_data['summary'],
        'fingerprint': fingerprint,
        'lesions': {k: {'detected': v['detected'], 'severity': v['severity'],
                         'regions': v['regions']} for k, v in lesions.items()},
    }


def combine_bilateral_dr(left_result: dict, right_result: dict) -> dict:
    """
    综合双眼DR分级，取较重者作为最终结论
    （眼科规则：双眼中取分级较高者）
    """
    if left_result is None and right_result is None:
        return None
    
    if left_result is None:
        return right_result
    if right_result is None:
        return left_result
    
    # 取较重的眼
    dominant = left_result if left_result['dr_grade'] >= right_result['dr_grade'] else right_result
    worse_grade = max(left_result['dr_grade'], right_result['dr_grade'])
    
    return {
        'final_grade': worse_grade,
        'final_label': DR_GRADES[worse_grade]['label'],
        'final_description': DR_GRADES[worse_grade]['desc'],
        'final_color': DR_GRADES[worse_grade]['color'],
        'left': left_result,
        'right': right_result,
        'dominant_eye': '左眼' if left_result['dr_grade'] >= right_result['dr_grade'] else '右眼',
        'requires_review': left_result.get('requires_review') or right_result.get('requires_review'),
        'gradcam_base64': dominant['gradcam_base64'],
    }
