# IDSS 智能糖尿病筛查决策支持系统

> 基于眼底图像分析与生化指标融合的糖尿病早期筛查平台  
> Independent Project by 肖峰 | 湖南中医药大学 · 医学信息工程 | 2026.03 - 2026.07

---

## 项目简介

IDSS（Intelligent Diabetes Screening System）是一个面向糖尿病早期筛查的智能决策支持系统，整合**眼底图像分析**与 **16项生化指标**，通过 XGBoost 风险预测 + SHAP 可解释性分析 + 眼底 DR 分级，为患者、医生、管理员提供自助筛查、辅助诊断与系统管理的一体化平台。

### 核心能力

| 模块 | 技术方案 | 说明 |
|------|----------|------|
| 风险预测 | XGBoost + SHAP | 基于16项生化指标输出糖尿病风险概率与四级风险等级，SHAP生成特征贡献归因图 |
| 眼底DR分级 | 多区域解剖分析 | 将眼底图像划分为5个解剖区域，逐区域提取8项病理特征，基于ETDRS标准加权评分 |
| 多模态融合 | 动态权重融合 | 根据DR等级自动调整生化指标与眼底分析的权重，综合判断风险等级 |
| 权限控制 | RBAC装饰器 | 患者/医生/管理员三角色API级权限控制，覆盖完整业务闭环 |
| 报告生成 | ReportLab | 自动生成结构化PDF诊断报告（含SHAP图、热力图、诊断建议） |

---

## 技术栈

| 领域 | 技术 |
|------|------|
| 后端 | Flask (Python) |
| AI 模型 | XGBoost, SHAP |
| 图像分析 | Pillow, Matplotlib, 多区域启发式算法 |
| 数据库 | SQLite |
| 前端 | Bootstrap 5, Jinja2, AJAX, Chart.js |
| 报告生成 | ReportLab (PDF) |

---

## 项目结构

```
IDSS/
├── backend/
│   ├── app.py              # Flask主应用（路由+API+权限控制）
│   ├── database.py          # SQLite数据库模块（三角色权限系统）
│   ├── model.py             # XGBoost风险预测 + SHAP可解释性
│   ├── fundus_dr.py         # 眼底DR分级（多区域解剖分析）
│   ├── report_gen.py        # PDF诊断报告生成
│   ├── data/
│   │   └── idss.db          # SQLite数据库（含演示数据）
│   └── models/
│       ├── scaler.pkl       # 标准化器
│       └── xgb_model.json   # XGBoost模型
├── frontend/
│   ├── templates/           # 22个HTML模板页面
│   └── static/              # CSS/JS静态资源
├── requirements.txt
└── README.md
```

---

## 快速开始

### 1. 环境要求

- Python 3.10+
- pip

### 2. 安装依赖

```bash
cd IDSS
pip install -r requirements.txt
```

### 3. 启动系统

```bash
cd backend
python app.py
```

### 4. 访问系统

浏览器打开 **http://localhost:5000**

### 5. 测试账号

| 角色 | 用户名 | 密码 |
|------|--------|------|
| 管理员 | admin | admin123 |
| 医生 | doctor | doctor123 |
| 患者 | patient | patient123 |

---

## 功能模块

### 患者端
- 自助筛查（16项生化指标 + 眼底图像上传）
- 查看诊断报告（含SHAP特征归因图、DR分级结果、Grad-CAM热力图）
- 在线咨询医生
- 接收通知与医嘱

### 医生端
- 患者管理（查看患者列表、历史报告）
- 在线咨询回复
- 发布医嘱与通知
- 审批患者注册

### 管理员端
- 用户管理（审批/删除/角色分配）
- 系统统计仪表板
- 操作日志审计

---

## 项目数据

- **代码量**：后端 ~2500 行 + 前端 ~2000 行
- **数据库**：8张核心表（SQLite）
- **API接口**：30+ RESTful接口
- **前端页面**：22个模板页面

---

## 作者

**肖峰**  
湖南中医药大学 · 医学信息工程 · 2023级  
项目时间：2026.03 - 2026.07

---

## License

本项目为个人课程实践作品，仅供学习交流使用。
