# -*- coding: utf-8 -*-
"""
XGBoost模型模块 - 糖尿病风险预测 + SHAP可解释性
"""

import os
import io
import base64
import pickle
import numpy as np
import pandas as pd
import xgboost as xgb
import shap
import matplotlib
matplotlib.use('Agg')  # 无GUI后端
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

# 设置中文字体（Windows SimHei，找不到则用英文标签）
_CN_FONT = None
for _fname in ['SimHei', 'Microsoft YaHei', 'SimSun', 'Arial Unicode MS']:
    try:
        _CN_FONT = fm.FontProperties(family=_fname)
        matplotlib.rcParams['font.family'] = _fname
        matplotlib.rcParams['axes.unicode_minus'] = False
        break
    except Exception:
        pass
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

# 全局变量
_model = None
_scaler = None
_explainer = None
_feature_names = [
    'age', 'gender', 'bmi', 'fpg', 'hba1c', 'sbp', 'dbp',
    'tc', 'tg', 'hdl', 'ldl', 'waist', 'family_history',
    'smoking', 'drinking', 'hypertension'
]
_feature_labels = {
    'age': '年龄',
    'gender': '性别',
    'bmi': 'BMI体重指数',
    'fpg': '空腹血糖(FPG)',
    'hba1c': '糖化血红蛋白(HbA1c)',
    'sbp': '收缩压',
    'dbp': '舒张压',
    'tc': '总胆固醇(TC)',
    'tg': '甘油三酯(TG)',
    'hdl': '高密度脂蛋白(HDL-C)',
    'ldl': '低密度脂蛋白(LDL-C)',
    'waist': '腰围',
    'family_history': '家族病史',
    'smoking': '吸烟史',
    'drinking': '饮酒史',
    'hypertension': '高血压史'
}

# 风险分级标准
RISK_LEVELS = {
    'low':      (0.0, 0.30,  '低风险'),
    'medium':   (0.30, 0.55, '中风险'),
    'high':     (0.55, 0.75, '高风险'),
    'critical': (0.75, 1.01, '极高危')
}

_feature_labels_en = {
    'age': 'Age', 'gender': 'Gender', 'bmi': 'BMI',
    'fpg': 'FPG(fasting glucose)', 'hba1c': 'HbA1c',
    'sbp': 'SBP(systolic BP)', 'dbp': 'DBP(diastolic BP)',
    'tc': 'TC(total chol)', 'tg': 'TG(triglyceride)',
    'hdl': 'HDL-C', 'ldl': 'LDL-C', 'waist': 'Waist(cm)',
    'family_history': 'Family History', 'smoking': 'Smoking',
    'drinking': 'Drinking', 'hypertension': 'Hypertension'
}

RECOMMENDATIONS = {
    'low': '保持健康生活方式，建议每年进行一次糖尿病筛查。',
    'medium': '建议3-6个月后复查，注意饮食控制和适量运动，定期监测血糖。',
    'high': '建议尽快到医院内分泌科就诊，完善OGTT等检查，必要时启动药物干预。',
    'critical': '高危预警！请立即就医进行全面检查，系统已自动标记该患者。'
}


def _generate_synthetic_data(n=2000):
    """
    生成模拟训练数据（基于Pima Indians Diabetes数据集分布特征）
    
    特征说明：
    - fpg: 空腹血糖 (正常 <5.6, 糖尿病 >=7.0)
    - hba1c: 糖化血红蛋白 (正常 <6.0%, 糖尿病 >=6.5%)
    - bmi: 体重指数 (正常 18.5~24, 超重 >=28)
    - age: 年龄
    - 家族史/吸烟/饮酒/高血压: 二值特征
    """
    np.random.seed(42)
    
    n_diabetes = n // 2  # 1000例阳性
    n_normal = n // 2     # 1000例阴性
    
    # === 糖尿病患者样本（高风险特征）===
    diabetes_data = {
        'age':           np.random.normal(56, 10, n_diabetes).clip(25, 85),
        'gender':        np.random.randint(0, 2, n_diabetes),
        'bmi':           np.random.normal(28.5, 4.5, n_diabetes).clip(18, 45),
        'fpg':           np.random.normal(8.2, 2.5, n_diabetes).clip(4.5, 18),
        'hba1c':         np.random.normal(7.8, 1.5, n_diabetes).clip(5.5, 14),
        'sbp':           np.random.normal(142, 18, n_diabetes).clip(90, 220),
        'dbp':           np.random.normal(88, 12, n_diabetes).clip(55, 130),
        'tc':            np.random.normal(5.5, 1.3, n_diabetes).clip(2.8, 10),
        'tg':            np.random.normal(2.2, 1.0, n_diabetes).clip(0.5, 7),
        'hdl':           np.random.normal(1.05, 0.3, n_diabetes).clip(0.4, 2.5),
        'ldl':           np.random.normal(3.6, 1.0, n_diabetes).clip(1.5, 7),
        'waist':         np.random.normal(95, 12, n_diabetes).clip(60, 140),
        'family_history': np.random.choice([0,1], n_diabetes, p=[0.35, 0.65]),
        'smoking':       np.random.choice([0,1], n_diabetes, p=[0.5, 0.5]),
        'drinking':      np.random.choice([0,1], n_diabetes, p=[0.55, 0.45]),
        'hypertension':  np.random.choice([0,1], n_diabetes, p=[0.35, 0.65])
    }
    
    # === 健康对照样本 ===
    normal_data = {
        'age':           np.random.normal(38, 11, n_normal).clip(20, 70),
        'gender':        np.random.randint(0, 2, n_normal),
        'bmi':           np.random.normal(22.8, 3.0, n_normal).clip(16, 32),
        'fpg':           np.random.normal(5.1, 0.6, n_normal).clip(3.5, 7),
        'hba1c':         np.random.normal(5.3, 0.4, n_normal).clip(4.0, 6.4),
        'sbp':           np.random.normal(118, 14, n_normal).clip(80, 170),
        'dbp':           np.random.normal(76, 9, n_normal).clip(50, 110),
        'tc':            np.random.normal(4.8, 0.9, n_normal).clip(2.5, 8),
        'tg':            np.random.normal(1.3, 0.5, n_normal).clip(0.3, 4),
        'hdl':           np.random.normal(1.45, 0.35, n_normal).clip(0.7, 3),
        'ldl':           np.random.normal(2.8, 0.8, n_normal).clip(1.0, 5.5),
        'waist':         np.random.normal(78, 10, n_normal).clip(55, 110),
        'family_history': np.random.choice([0,1], n_normal, p=[0.82, 0.18]),
        'smoking':       np.random.choice([0,1], n_normal, p=[0.72, 0.28]),
        'drinking':      np.random.choice([0,1], n_normal, p=[0.68, 0.32]),
        'hypertension':  np.random.choice([0,1], n_normal, p=[0.83, 0.17])
    }
    
    df_d = pd.DataFrame(diabetes_data)
    df_d['label'] = 1
    df_n = pd.DataFrame(normal_data)
    df_n['label'] = 0
    
    # 合并并打乱
    df = pd.concat([df_d, df_n], ignore_index=True)
    df = df.sample(frac=1, random_state=42).reset_index(drop=True)
    
    return df


def train_model():
    """训练XGBoost模型（首次启动时调用）"""
    global _model, _scaler, _explainer

    model_path = os.path.join(os.path.dirname(__file__), 'models', 'xgb_model.json')
    scaler_path = os.path.join(os.path.dirname(__file__), 'models', 'scaler.pkl')

    if os.path.exists(model_path) and os.path.exists(scaler_path):
        print('[模型] 加载已有模型和标准化器...')
        _model = xgb.XGBClassifier()
        _model.load_model(model_path)
        with open(scaler_path, 'rb') as f:
            _scaler = pickle.load(f)
        print(f'[模型] Scaler已加载: mean={_scaler.mean_[0]:.2f}, scale={_scaler.scale_[0]:.3f}')
    else:
        print('[模型] 正在训练XGBoost模型...')
        
        # 生成模拟数据
        df = _generate_synthetic_data(3000)
        X = df[_feature_names].values
        y = df['label'].values
        
        # 标准化
        _scaler = StandardScaler()
        X_scaled = _scaler.fit_transform(X)
        
        # 训练集/测试集划分
        X_train, X_test, y_train, y_test = train_test_split(
            X_scaled, y, test_size=0.2, random_state=42, stratify=y
        )
        
        # XGBoost配置（与设计说明书一致）
        _model = xgb.XGBClassifier(
            n_estimators=200,
            max_depth=6,
            learning_rate=0.08,
            subsample=0.85,
            colsample_bytree=0.75,
            min_child_weight=5,
            reg_alpha=0.1,
            reg_lambda=1.5,
            objective='binary:logistic',
            eval_metric='auc',
            use_label_encoder=False,
            random_state=42
        )
        
        _model.fit(X_train, y_train, 
                   eval_set=[(X_test, y_test)],
                   verbose=False)
        
        # 保存模型
        os.makedirs(os.path.dirname(model_path), exist_ok=True)
        _model.save_model(model_path)
        
        # 保存scaler（与模型配套）
        with open(scaler_path, 'wb') as f:
            pickle.dump(_scaler, f)
        
        acc = _model.score(X_test, y_test)
        print(f'[模型] 训练完成! 测试准确率: {acc:.1%}')
    
    # 初始化SHAP解释器（使用TreeExplainer加速）
    print('[SHAP] 初始化SHAP解释器...')
    _explainer = shap.TreeExplainer(_model)
    print('[就绪] 模型和解释器加载完毕')


def predict_risk(features: dict) -> dict:
    """
    执行糖尿病风险预测
    
    Args:
        features: 临床特征字典
        
    Returns:
        {
            'risk_score': 0~1 风险概率,
            'risk_level': 'low'/'medium'/'high'/'critical',
            'shap_values': [{feature, value, contribution}, ...],
            'recommendation': str
        }
    """
    global _model, _explainer, _scaler
    
    if _model is None:
        raise RuntimeError("模型未初始化")
    
    # 构建输入向量
    x = np.array([[features.get(f, 0) for f in _feature_names]], dtype=np.float64)
    
    # 标准化
    if _scaler is not None:
        x_scaled = _scaler.transform(x)
    else:
        x_scaled = x
    
    # XGBoost预测概率
    proba = _model.predict_proba(x_scaled)[0][1]  # P(糖尿病=1)
    
    # SHAP计算特征贡献
    shap_values = _explainer.shap_values(x_scaled)[0]
    base_value = _explainer.expected_value
    
    # 构建SHAP结果列表
    shap_list = []
    for i, feat in enumerate(_feature_names):
        raw_val = features.get(feat, 0)
        contrib = float(shap_values[i])
        shap_list.append({
            'feature': feat,
            'feature_cn': _feature_labels[feat],
            'value': round(raw_val, 2) if isinstance(raw_val, float) else raw_val,
            'contribution': round(contrib * 100, 1)  # 百分比形式
        })
    
    # 按贡献绝对值排序
    shap_list.sort(key=lambda x: abs(x['contribution']), reverse=True)
    
    # 判定风险等级
    risk_level = 'low'
    for level, (lo, hi, label) in RISK_LEVELS.items():
        if lo <= proba < hi:
            risk_level = level
            break
    
    return {
        'risk_score': float(proba),
        'risk_level': risk_level,
        'risk_label': RISK_LEVELS[risk_level][2],
        'shap_values': shap_list[:8],  # 返回Top8贡献因子
        'recommendation': RECOMMENDATIONS[risk_level]
    }


def generate_shap_plot(features: dict) -> str:
    """
    生成SHAP瀑布图（base64编码）
    
    Returns:
        base64编码的PNG图片字符串
    """
    global _explainer, _scaler
    
    x = np.array([[features.get(f, 0) for f in _feature_names]], dtype=np.float64)
    if _scaler is not None:
        x_scaled = _scaler.transform(x)
    else:
        x_scaled = x
    
    shap_values = _explainer.shap_values(x_scaled)[0]
    base_value = _explainer.expected_value
    
    # 创建瀑布图
    plt.figure(figsize=(10, 5))
    
    # 准备数据（用英文标签避免字体问题）
    features_display = [_feature_labels_en[f] for f in _feature_names]
    values_raw = [features.get(f, 0) for f in _feature_names]
    
    # 按SHAP值排序
    sorted_idx = np.argsort(np.abs(shap_values))[::-1][:10]
    top_features = [features_display[i] for i in sorted_idx]
    top_contribs = [shap_values[i] for i in sorted_idx]
    top_values = [values_raw[i] for i in sorted_idx]
    
    colors = ['#e74c3c' if c > 0 else '#27ae60' for c in top_contribs]
    
    # 绘制水平条形图
    y_pos = np.arange(len(top_features))
    bars = plt.barh(y_pos, top_contribs, color=colors, alpha=0.85, edgecolor='white')
    
    plt.yticks(y_pos, [f'{f} ({v})' for f, v in zip(top_features, 
              [round(v,1) if isinstance(v,float) else v for v in top_values])])
    plt.xlabel('SHAP Value (Impact on Risk)', fontsize=11)
    plt.title('IDSS - Risk Factor Contribution (SHAP)', fontsize=13, fontweight='bold', color='#1a5276')
    plt.axvline(x=0, color='#34495e', linewidth=0.8, linestyle='-')
    
    # 添加数值标注
    for bar, val in zip(bars, top_contribs):
        width = bar.get_width()
        offset = 0.003 if width >= 0 else -0.003
        ha = 'left' if width >= 0 else 'right'
        plt.text(width + offset, bar.get_y() + bar.get_height()/2,
                f'{val:+.3f}', va='center', ha=ha, fontsize=9)
    
    plt.tight_layout()
    
    # 转为base64
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=120, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    buf.seek(0)
    img_base64 = base64.b64encode(buf.read()).decode('utf-8')
    
    return img_base64


def generate_risk_gauge(score_pct: float) -> str:
    """生成风险仪表盘图"""
    fig, ax = plt.subplots(figsize=(5, 3), subplot_kw={'projection': 'polar'})
    
    # 扇形角度
    theta = np.linspace(0, np.pi * 0.85, 100)
    r = np.ones_like(theta) * 1
    
    # 背景弧（绿→黄→红）
    colors_bg = ['#27ae60', '#f39c12', '#e74c3c']
    segments = len(colors_bg)
    step = theta.max() / segments
    for i in range(segments):
        t_start = i * step
        t_end = (i+1) * step
        t_seg = np.linspace(t_start, t_end, 30)
        ax.fill_between(t_seg, 0, 1.15, color=colors_bg[i], alpha=0.25)
    
    # 当前值指针
    score_ratio = min(score_pct / 100, 1.0)
    pointer_angle = score_ratio * np.pi * 0.85
    ax.plot([0, pointer_angle], [0, 0.9], color='#2c3e50', linewidth=3, solid_capstyle='round')
    ax.scatter([pointer_angle], [0.9], color='#2c3e50', s=60, zorder=5)
    
    # 文字标注
    ax.text(np.pi*0.425, -0.3, f'{score_pct:.1f}%', ha='center', fontsize=22, fontweight='bold')
    
    ax.set_ylim(0, 1.3)
    ax.axis('off')
    plt.tight_layout()
    
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=120, bbox_inches='tight', facecolor='white')
    plt.close(buf)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode('utf-8')
