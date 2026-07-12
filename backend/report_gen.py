# -*- coding: utf-8 -*-
"""
PDF诊断报告生成模块
"""

import os
import io
import json as _json_mod
import base64
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, HRFlowable
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# 注册中文字体（优先使用系统字体）
def _register_fonts():
    font_paths = [
        ('C:/Windows/Fonts/simhei.ttf', 'SimHei'),      # 黑体
        ('C:/Windows/Fonts/msyh.ttc', 'MicrosoftYaHei'), # 微软雅黑
        ('C:/Windows/Fonts/simsun.ttc', 'SimSun'),       # 宋体
    ]
    for path, name in font_paths:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                return name
            except:
                continue
    return 'Helvetica'  # 兜底

_FONT = _register_fonts()

REPORT_DIR = os.path.join(os.path.dirname(__file__), '..', 'reports')
os.makedirs(REPORT_DIR, exist_ok=True)


def generate_pdf_report(patient: dict) -> str:
    """
    生成PDF诊断报告
    
    Args:
        patient: 患者信息字典
        
    Returns:
        PDF文件绝对路径
    """
    
    filename = f"IDSS报告_{patient.get('name','匿名')}_{patient.get('id')}.pdf"
    filepath = os.path.join(REPORT_DIR, filename)
    
    doc = SimpleDocTemplate(
        filepath,
        pagesize=A4,
        rightMargin=2*cm, leftMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm
    )
    
    styles = getSampleStyleSheet()
    
    # 自定义样式
    title_style = ParagraphStyle('TitleCN', parent=styles['Title'],
                                  fontName=_FONT, fontSize=22, textColor=colors.HexColor('#1a5276'),
                                  alignment=1, spaceAfter=12)
    heading_style = ParagraphStyle('HeadingCN', parent=styles['Heading2'],
                                    fontName=_FONT, fontSize=14, textColor=colors.HexColor('#2874a6'),
                                    spaceBefore=16, spaceAfter=8)
    body_style = ParagraphStyle('BodyCN', parent=styles['Normal'],
                                 fontName=_FONT, fontSize=10.5, leading=18,
                                 alignment=0, firstLineIndent=21)
    small_style = ParagraphStyle('SmallCN', parent=body_style,
                                  fontSize=9, textColor=colors.grey)
    center_style = ParagraphStyle('CenterCN', parent=body_style, alignment=1)
    
    story = []  # 文档内容流
    
    # ========== 标题 ==========
    story.append(Paragraph('智能糖尿病筛查系统 (IDSS)', title_style))
    story.append(Paragraph('糖尿病风险评估诊断报告', heading_style))
    story.append(HRFlowable(width='100%', thickness=2, color=colors.HexColor('#3498db')))
    story.append(Spacer(1, 8))
    
    # ========== 基本信息 ==========
    story.append(Paragraph('一、患者基本信息', heading_style))
    
    risk_score = patient.get('risk_score', 0)
    risk_level = patient.get('risk_level', '低风险')
    
    # 风险等级颜色映射
    risk_colors = {
        '低风险': '#27ae60',
        '中风险': '#f39c12',
        '高风险': '#e67e22',
        '极高危': '#e74c3c'
    }
    risk_color = risk_colors.get(risk_level, '#333333')
    
    basic_data = [
        ['姓名:', patient.get('name', '-'), '性别:', patient.get('gender', '-')],
        ['年龄:', f"{patient.get('age', '-')}岁", '联系电话:', patient.get('phone', '-')],
        ['筛查日期:', patient.get('created_at', '-'), '', ''],
        ['风险评分:', f"{risk_score}%", '风险等级:', risk_level],
    ]
    
    basic_table = Table(basic_data, colWidths=[2.5*cm, 4*cm, 2.5*cm, 4*cm])
    basic_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), _FONT),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('TEXTCOLOR', (3, 3), (3, 3), colors.HexColor(risk_color)),
        ('FONTSIZE', (3, 3), (3, 3), 13),
        ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
        ('ALIGN', (2, 0), (2, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#f0f7fa')),
    ]))
    story.append(basic_table)
    story.append(Spacer(1, 12))
    
    # ========== 临床指标 ==========
    story.append(Paragraph('二、临床检测指标', heading_style))
    
    features = patient.get('features', {})
    if isinstance(features, str):
        try:
            features = _json_mod.loads(features)
        except:
            features = {}
    
    feature_labels = {
        'age': '年龄', 'bmi': 'BMI指数', 'fpg': '空腹血糖(mmol/L)',
        'hba1c': '糖化血红蛋白(%)', 'sbp': '收缩压(mmHg)',
        'dbp': '舒张压(mmHg)', 'tc': '总胆固醇(mmol/L)',
        'tg': '甘油三酯(mmol/L)', 'hdl': '高密度脂蛋白(mmol/L)',
        'ldl': '低密度脂蛋白(mmol/L)', 'waist': '腰围(cm)'
    }
    
    feat_rows = [['指标名称', '检测结果', '指标名称', '检测结果']]
    feat_list = list(feature_labels.items())
    for i in range(0, len(feat_list), 2):
        row = []
        for j in range(2):
            if i + j < len(feat_list):
                key, label = feat_list[i + j]
                val = features.get(key, '-')
                row.extend([label, str(val) if val != '-' else '-'])
            else:
                row.extend(['', ''])
        feat_rows.append(row)
    
    feat_table = Table(feat_rows, colWidths=[4*cm, 3.5*cm, 4*cm, 3.5*cm])
    feat_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), _FONT),
        ('FONTSIZE', (0, 0), (-1, -1), 9.5),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2874a6')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#d5dbdb')),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#fafafa')]),
    ]))
    story.append(feat_table)
    story.append(Spacer(1, 12))
    
    # ========== SHAP风险因子分析 ==========
    story.append(Paragraph('三、AI风险因子分析 (SHAP可解释性)', heading_style))
    
    shap_data = patient.get('shap_data', [])
    if isinstance(shap_data, str):
        try:
            shap_data = _json_mod.loads(shap_data)
        except:
            shap_data = []
    
    if shap_data:
        shap_rows = [['排名', '风险因子', '数值', '影响方向', '贡献度']]
        for i, item in enumerate(shap_data[:8]):
            contrib = item.get('contribution', 0)
            direction = '推高风险 (+)' if contrib > 0 else '降低风险 (-)'
            arrow = '↑' if contrib > 0 else '↓'
            shap_rows.append([
                f'{i+1}',
                item.get('feature_cn', item.get('feature', '-')),
                str(item.get('value', '-')),
                direction,
                f'{abs(contrib):.1f}% {arrow}'
            ])
        
        shap_table = Table(shap_rows, colWidths=[1.5*cm, 4*cm, 2.5*cm, 3.5*cm, 3*cm])
        shap_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), _FONT),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2874a6')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#d5dbdb')),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#fdfefe')]),
        ]))
        story.append(shap_table)
        
        # 说明文字
        story.append(Spacer(1, 6))
        note_text = (
            "说明：SHAP值反映各临床指标对糖尿病风险的贡献程度，"
            "红色/正值表示该指标推高了整体风险评估，绿色/负值表示该指标对降低风险有积极作用。"
            "本结果由XGBoost集成模型计算得出。"
        )
        story.append(Paragraph(note_text, small_style))
    
    story.append(Spacer(1, 12))
    
    # ========== 健康建议 ==========
    story.append(Paragraph('四、健康建议与处置意见', heading_style))
    
    recommendations = {
        '低风险': '保持健康生活方式，建议每年进行一次糖尿病筛查。控制体重在正常范围(BMI 18.5~24)，均衡饮食，每周至少150分钟中等强度运动。',
        '中风险': '建议3-6个月后复查。注意饮食控制，减少精制碳水化合物摄入，增加膳食纤维；每周进行至少150分钟有氧运动；定期监测空腹血糖。',
        '高风险': '建议尽快到医院内分泌科就诊，完善OGTT(口服葡萄糖耐量试验)等进一步检查；必要时在医师指导下启动药物干预或生活方式强化管理。',
        '极高危': '【高危预警】请立即就医进行全面检查！建议完善糖代谢全套检查及并发症筛查。本系统已自动标记为高危随访对象。',
    }
    
    rec_text = recommendations.get(risk_level, recommendations['低风险'])
    story.append(Paragraph(rec_text, body_style))
    story.append(Spacer(1, 15))
    
    # ========== 页脚声明 ==========
    story.append(HRFlowable(width='100%', thickness=1, color=colors.lightgrey))
    story.append(Spacer(1, 6))
    disclaimer = (
        f"<font size=8 color='#95a5a6'>"
        f"本报告由IDSS智能糖尿病筛查系统自动生成 | "
        f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')} | "
        f"报告编号: {patient.get('id','-')}<br/>"
        f"声明：本报告仅供临床参考，不作为最终诊断依据。最终诊断请以执业医师判断为准。<br/>"
        f"技术支持：湖南中医药大学 医学信息工程 | 肖峰 (202301080219)"
        f"</font>"
    )
    story.append(Paragraph(disclaimer, center_style))
    
    # 构建PDF
    doc.build(story)
    
    print(f'[报告] PDF已生成: {filepath}')
    return filepath


if __name__ == '__main__':
    # 测试用例
    test_patient = {
        'id': 'TEST001',
        'name': '测试患者',
        'gender': '男',
        'age': 55,
        'phone': '138****8888',
        'features': '{"age":55,"fpg":8.5,"hba1c":7.8,"bmi":27.5,"sbp":145}',
        'risk_score': 78.3,
        'risk_level': '高风险',
        'shap_data': '[{"feature":"hba1c","contribution":23.1},{"feature":"fpg","contribution":18.5}]',
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    path = generate_pdf_report(test_patient)
    print(f'Test OK: {path}')
