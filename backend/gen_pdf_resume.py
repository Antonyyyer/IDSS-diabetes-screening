# -*- coding: utf-8 -*-
"""
IDSS项目展示PDF（简历版）- 美化版
- GitHub仓库链接置于封面最显眼位置
- 优化配色、间距、排版，专业感拉满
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

# ===== 字体注册 =====
FONT_NORMAL = 'Helvetica'
FONT_BOLD = 'Helvetica-Bold'

def try_register(font_name, font_path, subfont_index=0):
    try:
        pdfmetrics.registerFont(TTFont(font_name, font_path, subfontIndex=subfont_index))
        return True
    except Exception as e:
        print(f'Font register failed: {font_name} from {font_path} [{subfont_index}]: {e}')
        return False

if try_register('msyh', r'C:\Windows\Fonts\msyh.ttc', 0):
    FONT_NORMAL = 'msyh'
    if try_register('msyhbd', r'C:\Windows\Fonts\msyh.ttc', 1):
        FONT_BOLD = 'msyhbd'
    elif try_register('msyhbd', r'C:\Windows\Fonts\msyhbd.ttc', 0):
        FONT_BOLD = 'msyhbd'
    else:
        FONT_BOLD = FONT_NORMAL
else:
    if try_register('simhei', r'C:\Windows\Fonts\simhei.ttf', 0):
        FONT_NORMAL = 'simhei'
        FONT_BOLD = 'simhei'

print(f'Using fonts: normal={FONT_NORMAL}, bold={FONT_BOLD}')

# ===== 配色方案（深蓝+金强调，专业感） =====
C_PRIMARY = HexColor('#0D2740')      # 深海军蓝
C_ACCENT = HexColor('#1B4F72')       # 中蓝
C_HIGHLIGHT = HexColor('#2E86C1')    # 亮蓝
C_GOLD = HexColor('#C9A227')         # 暗金色（强调GitHub链接）
C_TEXT = HexColor('#2C3E50')         # 正文
C_LIGHT = HexColor('#7F8C8D')        # 辅助
C_BG = HexColor('#F4F6F7')           # 浅灰背景
C_CARD = HexColor('#FFFFFF')
C_DIVIDER = HexColor('#D5D8DC')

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
    fontName=FONT_BOLD, fontSize=28, textColor=C_PRIMARY,
    alignment=TA_CENTER, spaceAfter=6*mm, leading=34)

style_h1 = ParagraphStyle('H1_CN', parent=styles['Heading1'],
    fontName=FONT_BOLD, fontSize=15, textColor=white,
    spaceBefore=6*mm, spaceAfter=4*mm, leading=20,
    leftIndent=4*mm)

style_h2 = ParagraphStyle('H2_CN', parent=styles['Heading2'],
    fontName=FONT_BOLD, fontSize=11.5, textColor=C_HIGHLIGHT,
    spaceBefore=4*mm, spaceAfter=2*mm, leading=15)

style_body = ParagraphStyle('Body_CN', parent=styles['Normal'],
    fontName=FONT_NORMAL, fontSize=10, textColor=C_TEXT,
    alignment=TA_LEFT, spaceAfter=3*mm, leading=15)

style_bullet = ParagraphStyle('Bullet_CN', parent=style_body,
    leftIndent=12*mm, bulletIndent=5*mm, spaceAfter=2*mm, leading=14)

style_caption = ParagraphStyle('Caption_CN', parent=styles['Normal'],
    fontName=FONT_NORMAL, fontSize=8.5, textColor=C_LIGHT,
    alignment=TA_CENTER, spaceAfter=4*mm, spaceBefore=1*mm)

style_tag = ParagraphStyle('Tag_CN', parent=styles['Normal'],
    fontName=FONT_NORMAL, fontSize=9, textColor=white,
    alignment=TA_CENTER, leading=13)

style_white_bold = ParagraphStyle('WhiteBold_CN', parent=styles['Normal'],
    fontName=FONT_BOLD, fontSize=10, textColor=white,
    alignment=TA_CENTER, leading=14)

style_github = ParagraphStyle('GitHubLink', parent=styles['Normal'],
    fontName=FONT_BOLD, fontSize=12, textColor=C_GOLD,
    alignment=TA_CENTER, leading=16, spaceAfter=2*mm)

style_github_sub = ParagraphStyle('GitHubSub', parent=styles['Normal'],
    fontName=FONT_NORMAL, fontSize=9, textColor=C_LIGHT,
    alignment=TA_CENTER, leading=12)

# ===== 页面装饰 =====
def add_page_decoration(canvas, doc):
    canvas.saveState()
    page_num = canvas.getPageNumber()
    if page_num > 1:
        # 顶部横条
        canvas.setFillColor(C_PRIMARY)
        canvas.rect(0, 282*mm, 210*mm, 15*mm, fill=1, stroke=0)
        canvas.setFont(FONT_BOLD, 9)
        canvas.setFillColor(white)
        canvas.drawString(20*mm, 287*mm, 'IDSS 智能糖尿病筛查决策支持系统')
        canvas.drawRightString(190*mm, 287*mm, '项目展示文档')
        canvas.setStrokeColor(C_GOLD)
        canvas.setLineWidth(1)
        canvas.line(0, 282*mm, 210*mm, 282*mm)
    # 底部
    canvas.setFont(FONT_NORMAL, 7.5)
    canvas.setFillColor(C_LIGHT)
    canvas.drawCentredString(105*mm, 10*mm,
        f'github.com/Antonyyyer/IDSS-diabetes-screening  |  - {page_num} -')
    canvas.restoreState()

def cover_page(canvas, doc):
    canvas.saveState()
    # 顶部深色横幅
    canvas.setFillColor(C_PRIMARY)
    canvas.rect(0, 240*mm, 210*mm, 57*mm, fill=1, stroke=0)
    # 亮蓝细线
    canvas.setFillColor(C_HIGHLIGHT)
    canvas.rect(0, 237*mm, 210*mm, 3*mm, fill=1, stroke=0)
    # 底部金色条
    canvas.setFillColor(C_GOLD)
    canvas.rect(0, 0, 210*mm, 4*mm, fill=1, stroke=0)
    # 底部蓝色条
    canvas.setFillColor(C_PRIMARY)
    canvas.rect(0, 4*mm, 210*mm, 12*mm, fill=1, stroke=0)
    canvas.setFont(FONT_NORMAL, 9)
    canvas.setFillColor(white)
    canvas.drawCentredString(105*mm, 8*mm, '肖峰  |  湖南中医药大学  |  医学信息工程  |  2026.07')
    canvas.restoreState()

# ===== 构建内容 =====
story = []

# ========== 封面 ==========
story.append(Spacer(1, 8*mm))

# GitHub 仓库横幅（最显眼位置，紧跟标题）
gh_banner_data = [[Paragraph(
    '<font color="white" size="9">SOURCE CODE</font><br/>'
    '<font color="#C9A227" size="13"><b>github.com/Antonyyyer/IDSS-diabetes-screening</b></font>',
    ParagraphStyle('GHBanner', fontName=FONT_NORMAL, fontSize=10,
                   textColor=white, alignment=TA_CENTER, leading=18))]]
gh_banner = Table(gh_banner_data, colWidths=[160*mm])
gh_banner.setStyle(TableStyle([
    ('BACKGROUND', (0,0), (-1,-1), C_ACCENT),
    ('ALIGN', (0,0), (-1,-1), 'CENTER'),
    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ('TOPPADDING', (0,0), (-1,-1), 8),
    ('BOTTOMPADDING', (0,0), (-1,-1), 8),
    ('LEFTPADDING', (0,0), (-1,-1), 10),
    ('RIGHTPADDING', (0,0), (-1,-1), 10),
    ('ROUNDEDCORNERS', [3,3]),
    ('BOX', (0,0), (-1,-1), 1.5, C_GOLD),
]))
story.append(gh_banner)
story.append(Spacer(1, 15*mm))

# 主标题
story.append(Paragraph('IDSS', ParagraphStyle('CoverTitle',
    fontName=FONT_BOLD, fontSize=48, textColor=C_HIGHLIGHT,
    alignment=TA_CENTER, leading=56)))
story.append(Spacer(1, 5*mm))
story.append(Paragraph('智能糖尿病筛查决策支持系统', ParagraphStyle('CoverSub',
    fontName=FONT_BOLD, fontSize=19, textColor=C_PRIMARY,
    alignment=TA_CENTER, leading=25)))
story.append(Spacer(1, 3*mm))
story.append(Paragraph(
    '基于眼底图像与生化指标融合的糖尿病早期筛查平台',
    ParagraphStyle('CoverDesc', fontName=FONT_NORMAL, fontSize=11,
                   textColor=C_LIGHT, alignment=TA_CENTER, leading=15)))
story.append(Spacer(1, 15*mm))

# 技术标签
tags = ['XGBoost', 'SHAP', 'EfficientNet-B4', 'Flask', 'RBAC', '眼底图像']
tag_cells = [Paragraph(f'<font color="white">{t}</font>', style_tag) for t in tags]
tag_tbl = Table([tag_cells], colWidths=[26*mm]*6)
tag_tbl.setStyle(TableStyle([
    ('BACKGROUND', (0,0), (-1,-1), C_HIGHLIGHT),
    ('ALIGN', (0,0), (-1,-1), 'CENTER'),
    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ('TOPPADDING', (0,0), (-1,-1), 4),
    ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ('ROUNDEDCORNERS', [2,2]),
]))
story.append(tag_tbl)
story.append(Spacer(1, 18*mm))

# 信息表
info_data = [
    ['项目', 'IDSS智能糖尿病筛查决策支持系统'],
    ['作者', '肖峰'],
    ['学号', '202301080219'],
    ['学校', '湖南中医药大学  医学信息工程'],
    ['日期', '2026年7月'],
]
info_tbl = Table(info_data, colWidths=[30*mm, 85*mm])
info_tbl.setStyle(TableStyle([
    ('FONTNAME', (0,0), (-1,-1), FONT_NORMAL),
    ('FONTSIZE', (0,0), (-1,-1), 10),
    ('FONTNAME', (0,0), (0,-1), FONT_BOLD),
    ('TEXTCOLOR', (0,0), (0,-1), C_ACCENT),
    ('TEXTCOLOR', (1,0), (1,-1), C_TEXT),
    ('ALIGN', (0,0), (0,-1), 'RIGHT'),
    ('ALIGN', (1,0), (1,-1), 'LEFT'),
    ('TOPPADDING', (0,0), (-1,-1), 5),
    ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ('LINEBELOW', (0,0), (-1,-1), 0.3, C_DIVIDER),
]))
story.append(info_tbl)
story.append(PageBreak())

# ========== 一、项目概述 ==========
# 带背景色的一级标题
def make_h1(text):
    """创建带深色背景的标题条"""
    t = Table([[Paragraph(text, style_h1)]], colWidths=[170*mm])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), C_PRIMARY),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ('LINEBELOW', (0,0), (-1,-1), 2, C_GOLD),
    ]))
    return t

story.append(make_h1('一、项目概述'))
story.append(Spacer(1, 3*mm))
story.append(Paragraph(
    'IDSS 是一个面向糖尿病早期筛查的智能决策支持系统，整合眼底图像分析与 16 项生化指标，'
    '通过 XGBoost 风险预测 + SHAP 可解释性 + EfficientNet-B4 眼底 DR 分级，'
    '为患者、医生、管理员提供自助筛查、辅助诊断与系统管理的一体化平台。'
    '项目已完整开源至 <b><font color="#2E86C1">github.com/Antonyyyer/IDSS-diabetes-screening</font></b>，'
    '克隆后 pip install 即可运行。',
    style_body))

# 关键指标
metrics_data = [
    [Paragraph('<b>指标</b>', style_white_bold), Paragraph('<b>数值</b>', style_white_bold)],
    ['代码量', '后端 ~2500 行 + 前端 ~2000 行'],
    ['功能模块', '筛查、报告、咨询、通知、用户管理、日志'],
    ['角色体系', '患者 / 医生 / 管理员 三角色 RBAC'],
    ['AI 模型', 'XGBoost + SHAP + EfficientNet-B4'],
    ['数据库', '8 张核心表（SQLite）'],
    ['开源地址', 'github.com/Antonyyyer/IDSS-diabetes-screening'],
]
metrics_tbl = Table(metrics_data, colWidths=[40*mm, 130*mm])
metrics_tbl.setStyle(TableStyle([
    ('FONTNAME', (0,0), (-1,-1), FONT_NORMAL),
    ('FONTSIZE', (0,0), (-1,-1), 9.5),
    ('BACKGROUND', (0,0), (-1,0), C_ACCENT),
    ('TEXTCOLOR', (0,0), (-1,0), white),
    ('FONTNAME', (0,0), (-1,0), FONT_BOLD),
    ('ROWBACKGROUNDS', (0,1), (-1,-1), [white, C_BG]),
    ('TEXTCOLOR', (0,1), (0,-1), C_ACCENT),
    ('FONTNAME', (0,1), (0,-1), FONT_BOLD),
    ('TEXTCOLOR', (1,-1), (1,-1), C_GOLD),
    ('FONTNAME', (1,-1), (1,-1), FONT_BOLD),
    ('TOPPADDING', (0,0), (-1,-1), 5),
    ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ('LEFTPADDING', (0,0), (-1,-1), 8),
    ('GRID', (0,0), (-1,-1), 0.5, C_DIVIDER),
    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
]))
story.append(metrics_tbl)
story.append(Spacer(1, 4*mm))

img = get_scaled_image(os.path.join(SCREENSHOT_DIR, '01_login.png'), max_width=135*mm, max_height=80*mm)
if img:
    img.hAlign = 'CENTER'
    story.append(img)
    story.append(Paragraph('图1 系统登录页（支持三角色登录）', style_caption))

story.append(PageBreak())

# ========== 二、核心技术亮点 ==========
story.append(make_h1('二、核心技术亮点'))
story.append(Spacer(1, 3*mm))

story.append(Paragraph('1. XGBoost + SHAP 可解释风险预测', style_h2))
story.append(Paragraph(
    '基于 16 项生化指标，XGBoost 输出糖尿病风险概率与四级风险等级；'
    'SHAP 对每个预测结果进行特征归因，生成直观的特征贡献图，解释"风险为何高/低"。',
    style_body))

story.append(Paragraph('2. EfficientNet-B4 眼底 DR 分级', style_h2))
story.append(Paragraph(
    '对患者上传的左右眼眼底图像分别进行糖尿病视网膜病变（DR）自动分级（0-4 级），'
    '取较严重侧作为最终等级，并生成 Grad-CAM 热力图标注病灶区域。',
    style_body))

story.append(Paragraph('3. 多模态融合诊断', style_h2))
story.append(Paragraph(
    '动态融合生化指标风险评分与眼底 DR 分级结果，根据 DR 等级自动调整权重，'
    '综合判断患者风险等级，降低单一指标的误判率。',
    style_body))

story.append(Paragraph('4. 三角色 RBAC 权限体系', style_h2))
story.append(Paragraph(
    '患者、医生、管理员三角色通过装饰器实现 API 级权限控制，'
    '覆盖筛查、报告、咨询、医嘱、审批等完整业务闭环。',
    style_body))

story.append(Spacer(1, 3*mm))
img = get_scaled_image(os.path.join(SCREENSHOT_DIR, '04_patient_screening.png'), max_width=135*mm, max_height=80*mm)
if img:
    img.hAlign = 'CENTER'
    story.append(img)
    story.append(Paragraph('图2 患者自助筛查页（16 项指标 + 眼底上传）', style_caption))

story.append(PageBreak())

# ========== 三、功能展示 ==========
story.append(make_h1('三、功能模块展示'))
story.append(Spacer(1, 2*mm))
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
    img = get_scaled_image(os.path.join(SCREENSHOT_DIR, filename), max_width=140*mm, max_height=75*mm)
    if img:
        img.hAlign = 'CENTER'
        story.append(img)
        story.append(Paragraph(caption, style_caption))
        if i < len(screenshots) - 1 and (i + 1) % 2 == 0:
            story.append(PageBreak())

# ========== 四、项目总结 ==========
story.append(make_h1('四、项目总结'))
story.append(Spacer(1, 3*mm))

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
stack_tbl = Table(stack_data, colWidths=[35*mm, 135*mm])
stack_tbl.setStyle(TableStyle([
    ('FONTNAME', (0,0), (-1,-1), FONT_NORMAL),
    ('FONTSIZE', (0,0), (-1,-1), 9.5),
    ('BACKGROUND', (0,0), (-1,0), C_HIGHLIGHT),
    ('TEXTCOLOR', (0,0), (-1,0), white),
    ('FONTNAME', (0,0), (-1,0), FONT_BOLD),
    ('ROWBACKGROUNDS', (0,1), (-1,-1), [white, C_BG]),
    ('TEXTCOLOR', (0,1), (0,-1), C_ACCENT),
    ('FONTNAME', (0,1), (0,-1), FONT_BOLD),
    ('TOPPADDING', (0,0), (-1,-1), 5),
    ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ('LEFTPADDING', (0,0), (-1,-1), 8),
    ('GRID', (0,0), (-1,-1), 0.5, C_DIVIDER),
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
    '完整源代码已开源至 GitHub，可一键部署运行',
]
for a in achievements:
    story.append(Paragraph(f'\u2022 {a}', style_bullet))

story.append(Spacer(1, 6*mm))

# 源代码仓库强调块
gh_final_data = [[Paragraph(
    '<font color="white" size="9">SOURCE CODE REPOSITORY</font><br/>'
    '<font color="#C9A227" size="12"><b>github.com/Antonyyyer/IDSS-diabetes-screening</b></font><br/>'
    '<font color="#BDC3C7" size="8.5">git clone + pip install -r requirements.txt + python app.py</font>',
    ParagraphStyle('GHFinal', fontName=FONT_NORMAL, fontSize=10,
                   textColor=white, alignment=TA_CENTER, leading=16))]]
gh_final = Table(gh_final_data, colWidths=[170*mm])
gh_final.setStyle(TableStyle([
    ('BACKGROUND', (0,0), (-1,-1), C_PRIMARY),
    ('ALIGN', (0,0), (-1,-1), 'CENTER'),
    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ('TOPPADDING', (0,0), (-1,-1), 10),
    ('BOTTOMPADDING', (0,0), (-1,-1), 10),
    ('BOX', (0,0), (-1,-1), 1.5, C_GOLD),
    ('ROUNDEDCORNERS', [3,3]),
]))
story.append(gh_final)

# ===== 构建PDF =====
doc = BaseDocTemplate(
    OUTPUT_PDF,
    pagesize=A4,
    leftMargin=20*mm,
    rightMargin=20*mm,
    topMargin=22*mm,
    bottomMargin=18*mm,
    title='IDSS智能糖尿病筛查决策支持系统 - 项目展示文档',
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
