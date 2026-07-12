# -*- coding: utf-8 -*-
"""
IDSS项目展示PDF（简历版）
- 修复中文字体渲染问题（方块）
- 大幅简化内容，5-6页简历附件
"""
import os
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor, white, black
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle,
    PageBreak, BaseDocTemplate, Frame, PageTemplate, NextPageTemplate
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from PIL import Image as PILImage

# ===== 字体注册（关键修复：方块问题） =====
FONT_NORMAL = 'Helvetica'
FONT_BOLD = 'Helvetica-Bold'

def try_register(font_name, font_path, subfont_index=0):
    try:
        pdfmetrics.registerFont(TTFont(font_name, font_path, subfontIndex=subfont_index))
        return True
    except Exception as e:
        print(f'Font register failed: {font_name} from {font_path} [{subfont_index}]: {e}')
        return False

# 优先用微软雅黑（索引0为常规，索引1为粗体）
if try_register('msyh', r'C:\Windows\Fonts\msyh.ttc', 0):
    FONT_NORMAL = 'msyh'
    if try_register('msyhbd', r'C:\Windows\Fonts\msyh.ttc', 1):
        FONT_BOLD = 'msyhbd'
    elif try_register('msyhbd', r'C:\Windows\Fonts\msyhbd.ttc', 0):
        FONT_BOLD = 'msyhbd'
    else:
        FONT_BOLD = FONT_NORMAL
else:
    # 回退黑体
    if try_register('simhei', r'C:\Windows\Fonts\simhei.ttf', 0):
        FONT_NORMAL = 'simhei'
        FONT_BOLD = 'simhei'

print(f'Using fonts: normal={FONT_NORMAL}, bold={FONT_BOLD}')

# ===== 颜色 =====
C_PRIMARY = HexColor('#1a5276')
C_ACCENT = HexColor('#2e86c1')
C_TEXT = HexColor('#2c3e50')
C_LIGHT = HexColor('#7f8c8d')
C_BG = HexColor('#f4f6f7')
C_CARD = HexColor('#ffffff')

# ===== 路径 =====
BASE_DIR = r'C:\Users\11274\Desktop\中医工程概论\IDSS糖尿病筛查系统V2\IDSS'
SCREENSHOT_DIR = os.path.join(BASE_DIR, 'backend', 'screenshots')
OUTPUT_PDF = r'C:\Users\11274\Desktop\IDSS项目展示文档_简历版.pdf'

# ===== 图片处理 =====
def get_scaled_image(path, max_width=165*mm, max_height=95*mm):
    if not os.path.exists(path):
        return None
    img = PILImage.open(path)
    w, h = img.size
    ratio = min(max_width / w, max_height / h)
    return Image(path, width=w * ratio, height=h * ratio)

# ===== 样式 =====
styles = getSampleStyleSheet()

style_title = ParagraphStyle('Title_CN', parent=styles['Title'],
    fontName=FONT_BOLD, fontSize=24, textColor=C_PRIMARY,
    alignment=TA_CENTER, spaceAfter=8*mm, leading=30)

style_h1 = ParagraphStyle('H1_CN', parent=styles['Heading1'],
    fontName=FONT_BOLD, fontSize=16, textColor=C_PRIMARY,
    spaceBefore=8*mm, spaceAfter=4*mm, leading=20)

style_h2 = ParagraphStyle('H2_CN', parent=styles['Heading2'],
    fontName=FONT_BOLD, fontSize=12, textColor=C_ACCENT,
    spaceBefore=5*mm, spaceAfter=2*mm, leading=16)

style_body = ParagraphStyle('Body_CN', parent=styles['Normal'],
    fontName=FONT_NORMAL, fontSize=10, textColor=C_TEXT,
    alignment=TA_LEFT, spaceAfter=3*mm, leading=15)

style_bullet = ParagraphStyle('Bullet_CN', parent=style_body,
    leftIndent=12*mm, bulletIndent=5*mm, spaceAfter=2*mm, leading=14)

style_caption = ParagraphStyle('Caption_CN', parent=styles['Normal'],
    fontName=FONT_NORMAL, fontSize=8.5, textColor=C_LIGHT,
    alignment=TA_CENTER, spaceAfter=5*mm, spaceBefore=2*mm)

style_tag = ParagraphStyle('Tag_CN', parent=styles['Normal'],
    fontName=FONT_NORMAL, fontSize=9, textColor=white,
    alignment=TA_CENTER, leading=13)

style_white_bold = ParagraphStyle('WhiteBold_CN', parent=styles['Normal'],
    fontName=FONT_BOLD, fontSize=10, textColor=white,
    alignment=TA_CENTER, leading=14)

# ===== 页面装饰 =====
def add_page_decoration(canvas, doc):
    canvas.saveState()
    page_num = canvas.getPageNumber()
    if page_num > 1:
        canvas.setFont(FONT_NORMAL, 8)
        canvas.setFillColor(C_LIGHT)
        canvas.drawString(20*mm, 287*mm, 'IDSS 智能糖尿病筛查决策支持系统')
        canvas.drawRightString(190*mm, 287*mm, '简历附件')
        canvas.setStrokeColor(C_ACCENT)
        canvas.setLineWidth(0.5)
        canvas.line(20*mm, 285*mm, 190*mm, 285*mm)
    canvas.setFont(FONT_NORMAL, 8)
    canvas.setFillColor(C_LIGHT)
    canvas.drawCentredString(105*mm, 10*mm, f'- {page_num} -')
    canvas.restoreState()

def cover_page(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(C_PRIMARY)
    canvas.rect(0, 250*mm, 210*mm, 50*mm, fill=1, stroke=0)
    canvas.setFillColor(C_ACCENT)
    canvas.rect(0, 0, 210*mm, 6*mm, fill=1, stroke=0)
    canvas.setFont(FONT_NORMAL, 9)
    canvas.setFillColor(C_LIGHT)
    canvas.drawCentredString(105*mm, 15*mm, '肖峰  |  湖南中医药大学  |  医学信息工程  |  2026.07')
    canvas.restoreState()

# ===== 构建内容 =====
story = []

# ========== 封面 ==========
story.append(Spacer(1, 55*mm))
story.append(Paragraph('IDSS', ParagraphStyle('CoverTitle',
    fontName=FONT_BOLD, fontSize=46, textColor=C_ACCENT, alignment=TA_CENTER, leading=55)))
story.append(Spacer(1, 6*mm))
story.append(Paragraph('智能糖尿病筛查决策支持系统', ParagraphStyle('CoverSub',
    fontName=FONT_BOLD, fontSize=20, textColor=C_PRIMARY, alignment=TA_CENTER, leading=26)))
story.append(Spacer(1, 3*mm))
story.append(Paragraph('基于眼底图像与生化指标融合的糖尿病筛查平台', ParagraphStyle('CoverDesc',
    fontName=FONT_NORMAL, fontSize=11, textColor=C_LIGHT, alignment=TA_CENTER, leading=15)))
story.append(Spacer(1, 18*mm))

# 技术标签
tags = ['XGBoost', 'SHAP', 'EfficientNet-B4', 'Flask', 'RBAC', '眼底图像']
tag_cells = [Paragraph(f'<font color="white">{t}</font>', style_tag) for t in tags]
tag_tbl = Table([tag_cells], colWidths=[28*mm]*6)
tag_tbl.setStyle(TableStyle([
    ('BACKGROUND', (0,0), (-1,-1), C_ACCENT),
    ('ALIGN', (0,0), (-1,-1), 'CENTER'),
    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ('TOPPADDING', (0,0), (-1,-1), 3),
    ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ('ROUNDEDCORNERS', [2,2]),
]))
story.append(tag_tbl)
story.append(Spacer(1, 25*mm))

info_data = [
    ['项目', 'IDSS智能糖尿病筛查决策支持系统'],
    ['作者', '肖峰'],
    ['学号', '202301080219'],
    ['学校', '湖南中医药大学'],
    ['专业', '医学信息工程'],
    ['日期', '2026年7月'],
]
info_tbl = Table(info_data, colWidths=[30*mm, 85*mm])
info_tbl.setStyle(TableStyle([
    ('FONTNAME', (0,0), (-1,-1), FONT_NORMAL),
    ('FONTSIZE', (0,0), (-1,-1), 10.5),
    ('FONTNAME', (0,0), (0,-1), FONT_BOLD),
    ('TEXTCOLOR', (0,0), (0,-1), C_ACCENT),
    ('TEXTCOLOR', (1,0), (1,-1), C_TEXT),
    ('ALIGN', (0,0), (0,-1), 'RIGHT'),
    ('ALIGN', (1,0), (1,-1), 'LEFT'),
    ('TOPPADDING', (0,0), (-1,-1), 5),
    ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ('LINEBELOW', (0,0), (-1,-1), 0.3, C_BG),
]))
story.append(info_tbl)
story.append(PageBreak())

# ========== 一、项目概述 ==========
story.append(Paragraph('一、项目概述', style_h1))
story.append(Paragraph(
    'IDSS 是一个面向糖尿病早期筛查的智能决策支持系统，整合眼底图像分析与 16 项生化指标，'
    '通过 XGBoost 风险预测 + SHAP 可解释性 + EfficientNet-B4 眼底 DR 分级，'
    '为患者、医生、管理员提供自助筛查、辅助诊断与系统管理的一体化平台。',
    style_body))

# 关键指标
metrics_data = [
    [Paragraph('<b>指标</b>', style_white_bold), Paragraph('<b>数值</b>', style_white_bold)],
    ['代码量', '后端 ~2500 行 + 前端 ~2000 行'],
    ['功能模块', '筛查、报告、咨询、通知、用户管理、日志'],
    ['角色体系', '患者 / 医生 / 管理员 三角色'],
    ['AI 模型', 'XGBoost + SHAP + EfficientNet-B4'],
    ['数据库', '8 张核心表（SQLite）'],
]
metrics_tbl = Table(metrics_data, colWidths=[40*mm, 95*mm])
metrics_tbl.setStyle(TableStyle([
    ('FONTNAME', (0,0), (-1,-1), FONT_NORMAL),
    ('FONTSIZE', (0,0), (-1,-1), 9.5),
    ('BACKGROUND', (0,0), (-1,0), C_PRIMARY),
    ('TEXTCOLOR', (0,0), (-1,0), white),
    ('FONTNAME', (0,0), (-1,0), FONT_BOLD),
    ('ROWBACKGROUNDS', (0,1), (-1,-1), [white, C_BG]),
    ('TEXTCOLOR', (0,1), (0,-1), C_ACCENT),
    ('FONTNAME', (0,1), (0,-1), FONT_BOLD),
    ('TOPPADDING', (0,0), (-1,-1), 5),
    ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ('LEFTPADDING', (0,0), (-1,-1), 6),
    ('GRID', (0,0), (-1,-1), 0.5, C_BG),
    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
]))
story.append(metrics_tbl)
story.append(Spacer(1, 4*mm))

img = get_scaled_image(os.path.join(SCREENSHOT_DIR, '01_login.png'), max_width=135*mm, max_height=82*mm)
if img:
    img.hAlign = 'CENTER'
    story.append(img)
    story.append(Paragraph('图1 系统登录页（支持三角色登录）', style_caption))

story.append(PageBreak())

# ========== 二、核心技术亮点 ==========
story.append(Paragraph('二、核心技术亮点', style_h1))

story.append(Paragraph('1. XGBoost + SHAP 可解释风险预测', style_h2))
story.append(Paragraph(
    '基于 16 项生化指标，XGBoost 输出糖尿病风险概率与四级风险等级；SHAP 对每个预测结果进行特征归因，'
    '生成直观的特征贡献图，解释“风险为何高/低”。', style_body))

story.append(Paragraph('2. EfficientNet-B4 眼底 DR 分级', style_h2))
story.append(Paragraph(
    '对患者上传的左右眼眼底图像分别进行糖尿病视网膜病变（DR）自动分级（0-4 级），'
    '取较严重侧作为最终等级，并生成 Grad-CAM 热力图标注病灶区域。', style_body))

story.append(Paragraph('3. 多模态融合诊断', style_h2))
story.append(Paragraph(
    '动态融合生化指标风险评分与眼底 DR 分级结果，根据 DR 等级自动调整权重，'
    '综合判断患者风险等级，降低单一指标的误判率。', style_body))

story.append(Paragraph('4. 三角色 RBAC 权限体系', style_h2))
story.append(Paragraph(
    '患者、医生、管理员三角色通过装饰器实现 API 级权限控制，覆盖筛查、报告、咨询、医嘱、审批等完整业务闭环。',
    style_body))

story.append(Spacer(1, 3*mm))
img = get_scaled_image(os.path.join(SCREENSHOT_DIR, '04_patient_screening.png'), max_width=135*mm, max_height=82*mm)
if img:
    img.hAlign = 'CENTER'
    story.append(img)
    story.append(Paragraph('图2 患者自助筛查页（16 项指标 + 眼底上传）', style_caption))

story.append(PageBreak())

# ========== 三、功能展示 ==========
story.append(Paragraph('三、功能模块展示', style_h1))
story.append(Paragraph('系统覆盖患者、医生、管理员三类角色的完整工作流。', style_body))

screenshots = [
    ('03_patient_dashboard.png', '图3 患者仪表板'),
    ('05_patient_reports.png', '图4 报告管理与 PDF 下载'),
    ('08_doctor_dashboard.png', '图5 医生仪表板'),
    ('09_doctor_patients.png', '图6 医生患者管理'),
    ('10_doctor_consultations.png', '图7 医生咨询回复'),
    ('12_admin_dashboard.png', '图8 管理员仪表板'),
    ('13_admin_users.png', '图9 用户审批与管理'),
]

for i, (filename, caption) in enumerate(screenshots):
    img = get_scaled_image(os.path.join(SCREENSHOT_DIR, filename), max_width=140*mm, max_height=80*mm)
    if img:
        img.hAlign = 'CENTER'
        story.append(img)
        story.append(Paragraph(caption, style_caption))
        # 每2张截图分页一次
        if i < len(screenshots) - 1 and (i + 1) % 2 == 0:
            story.append(PageBreak())

# ========== 四、项目总结 ==========

story.append(Paragraph('四、项目总结', style_h1))

story.append(Paragraph('技术栈', style_h2))
stack_data = [
    [Paragraph('<b>领域</b>', style_white_bold), Paragraph('<b>技术</b>', style_white_bold)],
    ['后端', 'Flask (Python)'],
    ['AI 模型', 'XGBoost, SHAP, EfficientNet-B4 (PyTorch)'],
    ['图像处理', 'Pillow, OpenCV, Grad-CAM'],
    ['数据库', 'SQLite'],
    ['前端', 'Bootstrap 5, Jinja2, AJAX, Chart.js'],
    ['报告生成', 'ReportLab (PDF)'],
]
stack_tbl = Table(stack_data, colWidths=[35*mm, 100*mm])
stack_tbl.setStyle(TableStyle([
    ('FONTNAME', (0,0), (-1,-1), FONT_NORMAL),
    ('FONTSIZE', (0,0), (-1,-1), 9.5),
    ('BACKGROUND', (0,0), (-1,0), C_ACCENT),
    ('TEXTCOLOR', (0,0), (-1,0), white),
    ('FONTNAME', (0,0), (-1,0), FONT_BOLD),
    ('ROWBACKGROUNDS', (0,1), (-1,-1), [white, C_BG]),
    ('TEXTCOLOR', (0,1), (0,-1), C_ACCENT),
    ('FONTNAME', (0,1), (0,-1), FONT_BOLD),
    ('TOPPADDING', (0,0), (-1,-1), 5),
    ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ('LEFTPADDING', (0,0), (-1,-1), 6),
    ('GRID', (0,0), (-1,-1), 0.5, C_BG),
    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
]))
story.append(stack_tbl)

story.append(Paragraph('项目成果', style_h2))
achievements = [
    '独立完成从数据采集、AI 推理、结果解释到报告生成的完整医疗智能系统',
    '实现 XGBoost + SHAP 可解释 AI 风险预测管线',
    '集成 EfficientNet-B4 眼底 DR 分级与 Grad-CAM 病灶可视化',
    '构建患者/医生/管理员三角色权限控制与完整医患交互闭环',
    '自动生成结构化 PDF 诊断报告，含 SHAP 图、热力图与诊断建议',
]
for a in achievements:
    story.append(Paragraph(f'• {a}', style_bullet))

# ===== 构建PDF =====
doc = BaseDocTemplate(
    OUTPUT_PDF,
    pagesize=A4,
    leftMargin=20*mm,
    rightMargin=20*mm,
    topMargin=20*mm,
    bottomMargin=18*mm,
    title='IDSS智能糖尿病筛查决策支持系统 - 简历版',
    author='肖峰',
)

frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id='normal')
doc.addPageTemplates([
    PageTemplate(id='Cover', frames=frame, onPage=cover_page),
    PageTemplate(id='Normal', frames=frame, onPage=add_page_decoration),
])

story.insert(0, NextPageTemplate('Normal'))
doc.build(story)
print(f'PDF generated: {OUTPUT_PDF}')
print(f'File size: {os.path.getsize(OUTPUT_PDF) / 1024:.1f} KB')
