# -*- coding: utf-8 -*-
"""
IDSS 智能糖尿病筛查系统 - 后端服务 V6
Flask API + XGBoost风险预测 + SHAP解释 + 眼底DR分级 + SQLite存储 + PDF报告生成
新增：三角色权限系统（患者、医生、管理员）
"""

import os
import json
import hashlib
import base64
import io
import uuid
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, render_template, send_file, session, redirect, url_for
from database import (init_db, get_patients, add_patient, get_patient_by_id, delete_patient,
                      get_user_by_username, get_user_by_id, get_user_by_username_include_pending,
                      get_all_users, add_user, update_user_password,
                      delete_user, get_stats,
                      get_pending_users, approve_user, reject_user,
                      update_user_info, update_patient_advice,
                      add_prescription, get_prescriptions_by_patient,
                      add_notification, get_notifications, count_unread_notifications,
                      mark_notification_read, mark_all_read,
                      set_primary_doctor, get_primary_doctor,
                      get_patients_by_doctor, get_patient_user_by_doctor,
                      add_consultation, get_patient_consultations,
                      get_doctor_consultations, get_consultation_by_id,
                      reply_consultation, get_consultation_stats,
                      add_notification_with_link,
                      add_log, get_logs, count_logs, clear_logs,
                      remove_primary_doctor, admin_set_doctor, admin_remove_doctor,
                      get_all_patients_with_doctor, get_doctor_patient_count,
                      redistribute_patients_evenly)
from model import train_model, predict_risk, generate_shap_plot
from report_gen import generate_pdf_report
from fundus_dr import analyze_fundus, combine_bilateral_dr

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = Flask(__name__,
            template_folder=os.path.join(_BASE, 'frontend', 'templates'),
            static_folder=os.path.join(_BASE, 'frontend', 'static'))
app.secret_key = 'idss_secret_key_2026_xiaofeng_v6'
app.config['MAX_CONTENT_LENGTH'] = 20 * 1024 * 1024
app.config['TEMPLATES_AUTO_RELOAD'] = True


# ==================== 权限装饰器 ====================

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            if request.path.startswith('/api/'):
                return jsonify({'success': False, 'message': '未登录，请先登录'}), 401
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def role_required(allowed_roles):
    """角色权限装饰器"""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not session.get('logged_in'):
                if request.path.startswith('/api/'):
                    return jsonify({'success': False, 'message': '未登录'}), 401
                return redirect(url_for('login'))
            
            user_role = session.get('role')
            if user_role not in allowed_roles:
                if request.path.startswith('/api/'):
                    return jsonify({'success': False, 'message': '权限不足'}), 403
                return render_template('403.html',
                                       user_name=session.get('user_name',''),
                                       role=session.get('role',''),
                                       is_admin=False), 403
            return f(*args, **kwargs)
        return decorated
    return decorator


def patient_required(f):
    return role_required(['patient'])(f)


def doctor_required(f):
    """仅医生可访问（不含管理员）"""
    return role_required(['doctor'])(f)


def doctor_or_admin(f):
    """医生和管理员均可访问（只读查看类）"""
    return role_required(['doctor', 'admin'])(f)


def admin_required(f):
    return role_required(['admin'])(f)


@app.context_processor
def inject_session():
    """将所有模板注入 session 及常用变量"""
    return {
        'session': session,
        'current_user': session.get('user_name', ''),
        'current_role': session.get('role', 'patient'),
    }


# ==================== 日志记录辅助 ====================

def _log(action: str, detail: str = ''):
    """写入系统日志（非阻塞，失败仅打印）"""
    try:
        user_id = session.get('user_id') or 0
        username = session.get('username') or 'anonymous'
        role = session.get('role') or 'unknown'
        ip = request.headers.get('X-Forwarded-For') or request.remote_addr or ''
        add_log(user_id=int(user_id), username=username, role=role,
                action=action, detail=detail[:500], ip_address=ip)
    except Exception as e:
        app.logger.warning(f'日志写入失败: {e}')


def _hash_pw(pw: str) -> str:
    """密码MD5哈希"""
    return hashlib.md5(pw.encode()).hexdigest()


def _get_current_user():
    """获取当前登录用户信息"""
    if not session.get('logged_in'):
        return None
    username = session.get('username')
    return get_user_by_username(username)


# ==================== 页面路由 ====================

@app.route('/')
@login_required
def index():
    """首页路由：根据角色重定向到不同页面"""
    role = session.get('role', 'patient')
    if role == 'patient':
        return redirect(url_for('patient_dashboard'))
    elif role == 'doctor':
        return redirect(url_for('doctor_dashboard'))
    else:  # admin
        return redirect(url_for('admin_dashboard'))


@app.route('/login')
def login():
    if session.get('logged_in'):
        return redirect(url_for('index'))
    return render_template('login.html')


@app.route('/register')
def register_page():
    """注册页面（患者/医生均可注册，需管理员审批）"""
    if session.get('logged_in'):
        return redirect(url_for('index'))
    return render_template('register.html')


# ==================== 患者端页面 ====================

@app.route('/patient/dashboard')
@login_required
@patient_required
def patient_dashboard():
    """患者仪表板"""
    user = _get_current_user()
    if not user:
        return redirect(url_for('login'))
    
    # 获取筛查记录
    patients = get_patients(user_id=user['id'])
    stats = get_stats(user_id=user['id'])
    
    # 获取主治医生
    primary_doctor = get_primary_doctor(user['id'])
    # 获取可用医生列表（供选择）
    all_doctors = get_all_users(role_filter='doctor')
    # 获取咨询列表
    consultations = get_patient_consultations(user['id'])
    
    unread_count = count_unread_notifications(user['id'])
    
    return render_template('patient_dashboard.html',
                           user=user,
                           user_name=session.get('user_name', user.get('real_name', '')),
                           role=session.get('role', 'patient'),
                           patients=patients,
                           stats=stats,
                           primary_doctor=primary_doctor,
                           all_doctors=all_doctors,
                           consultations=consultations,
                           unread_count=unread_count)


@app.route('/patient/screening')
@login_required
@patient_required
def patient_screening():
    """患者自筛查页面"""
    user = _get_current_user()
    return render_template('patient_screening.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role=session.get('role', 'patient'))


@app.route('/patient/reports')
@login_required
@patient_required
def patient_reports():
    """患者报告列表"""
    user = _get_current_user()
    patients = get_patients(user_id=user['id'])
    stats = get_stats(user_id=user['id'])
    return render_template('patient_reports.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role=session.get('role', 'patient'),
                           patients=patients,
                           stats=stats)


@app.route('/patient/report/<patient_id>')
@login_required
@patient_required
def patient_report_detail(patient_id):
    """患者查看报告详情"""
    user = _get_current_user()
    patient = get_patient_by_id(patient_id)
    
    # 验证权限：只能查看自己的报告
    if not patient or patient.get('user_id') != user['id']:
        return redirect(url_for('patient_reports'))
    
    # 解析JSON字段
    for fld in ('features', 'shap_data', 'dr_json'):
        val = patient.get(fld)
        if isinstance(val, str) and val:
            try:
                patient[fld] = json.loads(val)
            except Exception:
                patient[fld] = {}
        elif val is None:
            patient[fld] = {}
    
    # 获取医嘱
    prescriptions = get_prescriptions_by_patient(patient_id)
    
    # 预处理 shap 排名
    shap_raw = patient.get('shap_data') or {}
    if isinstance(shap_raw, list):
        shap_list = sorted(shap_raw,
                           key=lambda x: abs(x.get('contribution', 0)),
                           reverse=True)[:8]
    elif isinstance(shap_raw, dict):
        shap_list = sorted(shap_raw.values(),
                           key=lambda x: abs(x.get('contribution', 0)),
                           reverse=True)[:8]
    else:
        shap_list = []
    
    return render_template('patient_report_detail.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role=session.get('role', 'patient'),
                           patient=patient,
                           shap_list=shap_list,
                           prescriptions=prescriptions)


@app.route('/patient/notifications')
@login_required
@patient_required
def patient_notifications():
    """患者通知列表"""
    user = _get_current_user()
    notifications = get_notifications(user['id'], unread_only=False)
    unread_count = count_unread_notifications(user['id'])
    return render_template('patient_notifications.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role=session.get('role', 'patient'),
                           notifications=notifications,
                           unread_count=unread_count)


# ==================== 医生端页面 ====================

@app.route('/doctor/dashboard')
@login_required
@doctor_required
def doctor_dashboard():
    """医生仪表板（仅医生，管理员不可访问）"""
    user = _get_current_user()
    
    # 获取所有患者
    patients = get_patients()
    stats = get_stats()
    
    # 获取"我的患者"列表
    my_patients = get_patients_by_doctor(user['id'])
    # 获取我的患者绑定的筛查记录
    my_patient_records = []
    for mp in my_patients:
        records = get_patients(user_id=mp['id'], limit=5)
        for r in records:
            r['_patient_user'] = mp
        my_patient_records.extend(records)
    my_patient_records = sorted(my_patient_records, key=lambda x: x.get('created_at', ''), reverse=True)[:10]
    
    # 咨询统计
    consult_stats = get_consultation_stats(user['id'])
    unread_count = count_unread_notifications(user['id'])
    
    return render_template('doctor_dashboard.html',
                           user=user,
                           user_name=session.get('user_name', user.get('real_name', '')),
                           role=session.get('role', 'doctor'),
                           patients=patients,
                           stats=stats,
                           my_patients=my_patients,
                           my_patient_records=my_patient_records,
                           consult_stats=consult_stats,
                           unread_count=unread_count,
                           is_admin=False)


@app.route('/doctor/patients')
@login_required
@doctor_required
def doctor_patients():
    """医生患者管理页：Tab1「我的患者」/ Tab2「全部筛查记录」"""
    user = _get_current_user()
    
    # 搜索参数
    search = request.args.get('search', '').strip()
    
    # Tab1: 我的患者（带统计摘要）
    from database import get_my_patients_with_summary
    my_patients = get_my_patients_with_summary(user['id'])
    
    # Tab2: 全部筛查记录（支持搜索）
    all_records = get_patients(limit=200)
    my_patient_ids = {p['id'] for p in get_patients_by_doctor(user['id'])}
    for r in all_records:
        r['_is_mine'] = r.get('user_id') in my_patient_ids
    
    return render_template('doctor_patients.html',
                           user=user,
                           user_name=session.get('user_name', user.get('real_name', '')),
                           role=session.get('role', 'doctor'),
                           my_patients=my_patients,
                           all_records=all_records,
                           search=search,
                           is_admin=False)


@app.route('/doctor/patient/<patient_id>')
@login_required
@doctor_required
def doctor_patient_detail(patient_id):
    """查看患者详情（仅医生可访问。仅主治医生可开医嘱）"""
    user = _get_current_user()
    patient = get_patient_by_id(patient_id)
    if not patient:
        return redirect(url_for('doctor_patients'))
    
    # 检查是否是"我的患者"
    is_my_patient = False
    if patient.get('user_id'):
        my_patient = get_patient_user_by_doctor(user['id'], patient['user_id'])
        is_my_patient = my_patient is not None
    
    # 解析JSON字段
    for fld in ('features', 'shap_data', 'dr_json'):
        val = patient.get(fld)
        if isinstance(val, str) and val:
            try:
                patient[fld] = json.loads(val)
            except Exception:
                patient[fld] = {}
        elif val is None:
            patient[fld] = {}
    
    # 获取该患者的所有医嘱 + 所有筛查记录（含自查）
    prescriptions = get_prescriptions_by_patient(patient_id)
    all_screenings = get_patients(user_id=patient.get('user_id')) if patient.get('user_id') else []
    
    # 预处理 shap 排名
    shap_raw = patient.get('shap_data') or {}
    if isinstance(shap_raw, list):
        shap_list = sorted(shap_raw,
                           key=lambda x: abs(x.get('contribution', 0)),
                           reverse=True)[:8]
    elif isinstance(shap_raw, dict):
        shap_list = sorted(shap_raw.values(),
                           key=lambda x: abs(x.get('contribution', 0)),
                           reverse=True)[:8]
    else:
        shap_list = []
    
    # 获取该患者的咨询记录
    patient_consultations = []
    if patient.get('user_id'):
        patient_consultations = get_patient_consultations(patient['user_id'])
    
    return render_template('doctor_patient_detail.html',
                           user=user,
                           user_name=session.get('user_name', user.get('real_name', '')),
                           role='doctor',
                           patient=patient,
                           shap_list=shap_list,
                           prescriptions=prescriptions,
                           all_screenings=all_screenings,
                           is_my_patient=is_my_patient,
                           patient_consultations=patient_consultations)


@app.route('/doctor/notifications')
@login_required
@doctor_required
def doctor_notifications():
    """医生通知中心"""
    user = _get_current_user()
    notifications = get_notifications(user['id'], unread_only=False)
    unread_count = count_unread_notifications(user['id'])
    return render_template('doctor_notifications.html',
                           user=user,
                           user_name=session.get('user_name', user.get('real_name', '')),
                           role=session.get('role', 'doctor'),
                           notifications=notifications,
                           unread_count=unread_count)


@app.route('/screening')
@login_required
@doctor_required
def screening():
    """医生筛查页面（仅医生可访问）"""
    user = _get_current_user()
    return render_template('screening.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role='doctor',
                           is_admin=False)


@app.route('/result/<patient_id>')
@login_required
@doctor_required
def result(patient_id):
    """筛查结果页面（仅医生可访问）"""
    user = _get_current_user()
    patient = get_patient_by_id(patient_id)
    if not patient:
        return redirect(url_for('index'))
    
    # 解析JSON字段
    for fld in ('features', 'shap_data', 'dr_json'):
        val = patient.get(fld)
        if isinstance(val, str) and val:
            try:
                patient[fld] = json.loads(val)
            except Exception:
                patient[fld] = {}
        elif val is None:
            patient[fld] = {}
    
    # 预处理 shap 排名
    shap_raw = patient.get('shap_data') or {}
    if isinstance(shap_raw, list):
        shap_list = sorted(shap_raw,
                           key=lambda x: abs(x.get('contribution', 0)),
                           reverse=True)[:8]
    elif isinstance(shap_raw, dict):
        shap_list = sorted(shap_raw.values(),
                           key=lambda x: abs(x.get('contribution', 0)),
                           reverse=True)[:8]
    else:
        shap_list = []
    
    return render_template('result.html', 
                           user=user,
                           patient=patient,
                           shap_list=shap_list,
                           user_name=session.get('user_name', ''),
                           role='doctor')


# ==================== 管理员端页面 ====================

@app.route('/admin/dashboard')
@login_required
@admin_required
def admin_dashboard():
    """管理员仪表板（仅管理员）"""
    user = _get_current_user()
    
    # 统计数据
    stats = get_stats()
    users = get_all_users()
    stats['user_count'] = len(users)
    stats['doctor_count'] = len([u for u in users if u['role'] == 'doctor'])
    stats['patient_count'] = len([u for u in users if u['role'] == 'patient'])
    
    # 待审批用户数
    pending_users = get_pending_users()
    stats['pending_count'] = len(pending_users)
    
    return render_template('admin_dashboard.html',
                           user=user,
                           user_name=session.get('user_name', user.get('real_name', '')),
                           role=session.get('role', 'admin'),
                           stats=stats,
                           recent_users=users[:5],
                           pending_users=pending_users)


@app.route('/users')
@login_required
@admin_required
def users_page():
    """用户管理页面（仅管理员）"""
    user = _get_current_user()
    all_users = get_all_users(include_pending=True)
    pending_users = get_pending_users()
    return render_template('users.html', 
                           user=user,
                           users=all_users, 
                           pending=pending_users,
                           user_name=session.get('user_name', ''),
                           role='admin',
                           is_admin=True)


@app.route('/admin/logs')
@login_required
@admin_required
def admin_logs_page():
    """系统日志查看页面（仅管理员）"""
    user = _get_current_user()
    logs = get_logs(limit=500)
    return render_template('admin_logs.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role='admin',
                           is_admin=True,
                           logs=logs)


@app.route('/profile')
@login_required
def profile_page():
    """个人资料页面"""
    user = _get_current_user()
    stats = {}
    role = session.get('role', 'patient')
    
    if role == 'patient':
        # 患者个人统计
        stats = get_stats(user_id=user['id'])
    elif role in ('doctor', 'admin'):
        stats = get_stats()
    
    unread_count = count_unread_notifications(user['id'])
    
    return render_template('profile.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           username=session.get('username', ''),
                           role=role,
                           is_admin=session.get('role') == 'admin',
                           stats=stats,
                           unread_count=unread_count)


# ==================== API接口 ====================

@app.route('/api/login', methods=['POST'])
def api_login():
    """登录接口"""
    data = request.json or {}
    username = data.get('username', '').strip()
    password = data.get('password', '').strip()
    
    if not username or not password:
        return jsonify({'success': False, 'message': '用户名和密码不能为空'}), 400
    
    # 检查是否是待审批账号
    pending_user = get_user_by_username_include_pending(username)
    if pending_user and pending_user.get('status') == 0:
        return jsonify({'success': False, 'message': '该账号尚未通过管理员审批，请耐心等待'}), 403
    
    user = get_user_by_username(username)
    if not user:
        return jsonify({'success': False, 'message': '用户名或密码错误'}), 401
    
    # 验证密码
    stored_pw = user['password']
    if stored_pw == password or stored_pw == _hash_pw(password):
        session['logged_in'] = True
        session['username'] = username
        session['user_name'] = user.get('real_name') or username
        session['role'] = user.get('role', 'patient')
        session['user_id'] = user['id']
        
        # 根据角色返回不同的重定向地址
        role = user.get('role', 'patient')
        if role == 'patient':
            redirect_url = '/patient/dashboard'
        elif role == 'doctor':
            redirect_url = '/doctor/dashboard'
        else:  # admin
            redirect_url = '/admin/dashboard'
        
        _log('login', f'用户登录: {username}, 角色: {role}')
        return jsonify({
            'success': True,
            'message': '登录成功',
            'role': role,
            'real_name': user.get('real_name', username),
            'redirect': redirect_url
        })
    return jsonify({'success': False, 'message': '用户名或密码错误'}), 401


@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.clear()
    return jsonify({'success': True})


@app.route('/api/register', methods=['POST'])
def api_register():
    """注册接口（患者可自助注册，医生需审批）"""
    data = request.json or {}
    username = data.get('username', '').strip()
    password = data.get('password', '').strip()
    real_name = data.get('real_name', '').strip()
    role = data.get('role', 'patient')  # 默认患者
    phone = data.get('phone', '').strip()
    email = data.get('email', '').strip()
    gender = data.get('gender', '').strip()
    age_raw = data.get('age')
    age_val = int(age_raw) if age_raw and str(age_raw).strip().isdigit() else None
    
    if not username or not password:
        return jsonify({'success': False, 'message': '用户名和密码不能为空'}), 400
    
    # 患者和医生注册都需要审批
    if role not in ('patient', 'doctor'):
        return jsonify({'success': False, 'message': '无效的角色类型'}), 400
    
    if len(password) < 6:
        return jsonify({'success': False, 'message': '密码长度至少6位'}), 400
    
    existing = get_user_by_username_include_pending(username)
    if existing:
        if existing.get('status') == 0:
            return jsonify({'success': False, 'message': '该用户名已提交注册申请，正在等待审批'}), 409
        return jsonify({'success': False, 'message': '用户名已存在'}), 409
    
    # 患者注册status=1（自动通过），医生注册status=0（需审批）
    status = 1 if role == 'patient' else 0
    add_user(username, _hash_pw(password), role, real_name or username, phone, email, status=status, gender=gender, age=age_val)
    
    if role == 'patient':
        return jsonify({'success': True, 'message': '注册成功，请登录'})
    else:
        return jsonify({'success': True, 'message': '注册申请已提交，请等待管理员审批后登录'})


# ==================== 患者自筛查 API ====================

def _safe_float(val_str, fallback=None):
    if val_str is None or str(val_str).strip() == '':
        return fallback
    try:
        return float(str(val_str).strip())
    except (ValueError, TypeError):
        return fallback


def _safe_int(val_str, fallback=None):
    if val_str is None or str(val_str).strip() == '':
        return fallback
    try:
        return int(float(str(val_str).strip()))
    except (ValueError, TypeError):
        return fallback


@app.route('/api/patient/predict', methods=['POST'])
@login_required
@patient_required
def api_patient_predict():
    """患者自筛查预测接口"""
    try:
        user = _get_current_user()
        
        name = request.form.get('name', '').strip()
        if not name:
            name = user.get('real_name', '自助筛查')
        
        gender = _safe_int(request.form.get('gender'), 1)
        age = _safe_float(request.form.get('age')) or user.get('age', 30)
        phone = request.form.get('phone', '').strip() or user.get('phone', '')
        
        fpg_val = _safe_float(request.form.get('fpg'))
        hba1c_val = _safe_float(request.form.get('hba1c'))
        
        if fpg_val is None or hba1c_val is None:
            return jsonify({'success': False, 'message': '空腹血糖(FPG)和糖化血红蛋白(HbA1c)为必填项'}), 400
        
        features = {
            'age':            float(age),
            'gender':         int(gender),
            'fpg':            float(fpg_val),
            'hba1c':          float(hba1c_val),
            'bmi':            _safe_float(request.form.get('bmi')),
            'sbp':            _safe_float(request.form.get('sbp')),
            'dbp':            _safe_float(request.form.get('dbp')),
            'tc':             _safe_float(request.form.get('tc')),
            'tg':             _safe_float(request.form.get('tg')),
            'hdl':            _safe_float(request.form.get('hdl')),
            'ldl':            _safe_float(request.form.get('ldl')),
            'waist':          _safe_float(request.form.get('waist')),
            'family_history': _safe_int(request.form.get('family_history'), 0),
            'smoking':        _safe_int(request.form.get('smoking'), 0),
            'drinking':       _safe_int(request.form.get('drinking'), 0),
            'hypertension':   _safe_int(request.form.get('hypertension'), 0),
        }
        
        left_file = request.files.get('fundus_left')
        right_file = request.files.get('fundus_right')
        has_fundus = (left_file and left_file.filename and left_file.filename != '') or \
                     (right_file and right_file.filename and right_file.filename != '')
        
        xgb_result = predict_risk(features)
        shap_base64 = generate_shap_plot(features)
        
        dr_result = None
        dr_combined = None
        
        if has_fundus:
            clinical_context = {
                'fpg': features['fpg'],
                'hba1c': features['hba1c'],
                'diabetes_years': 0,
            }
            left_result = None
            right_result = None
            
            if left_file and left_file.filename:
                left_bytes = left_file.read()
                left_result = analyze_fundus(left_bytes, eye_side='L', clinical=clinical_context)
            
            if right_file and right_file.filename:
                right_bytes = right_file.read()
                right_result = analyze_fundus(right_bytes, eye_side='R', clinical=clinical_context)
            
            dr_combined = combine_bilateral_dr(left_result, right_result)
            dr_result = {
                'has_data': True,
                'left': left_result,
                'right': right_result,
                'combined': dr_combined,
            }
        else:
            dr_result = {'has_data': False}
        
        final_score = xgb_result['risk_score']
        final_level = xgb_result['risk_level']
        
        # DR分级融合逻辑
        if dr_combined:
            dr_grade = dr_combined['final_grade']
            if dr_grade >= 4:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.3 + 0.85 * 0.7
                final_level = 'critical'
            elif dr_grade == 3:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.4 + 0.70 * 0.6
                if final_level not in ('critical',):
                    final_level = 'high'
            elif dr_grade == 2:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.5 + 0.50 * 0.5
                if final_level in ('low',):
                    final_level = 'medium'
            elif dr_grade == 1:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.85 + 0.10
            elif dr_grade == 0:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.70
                if xgb_score >= 0.70:
                    final_score = min(final_score, 0.54)
                    if final_level in ('high', 'critical'):
                        final_level = 'medium'
                elif xgb_score >= 0.50:
                    final_level = 'medium'
                elif xgb_score >= 0.35:
                    final_level = 'medium'
                elif xgb_score >= 0.20:
                    final_level = 'low'
                else:
                    final_level = 'low'
        
        risk_pct = round(final_score * 100, 1)
        risk_label_map = {
            'low': '低风险', 'medium': '中风险',
            'high': '高风险', 'critical': '极高危'
        }
        
        patient_id = str(uuid.uuid4())[:8]
        patient_info = {
            'id': patient_id,
            'user_id': user['id'],  # 关联患者账号
            'name': name,
            'gender': '男' if int(gender) == 1 else '女',
            'age': int(age),
            'phone': phone,
            'features': json.dumps(features, ensure_ascii=False),
            'risk_score': risk_pct,
            'risk_level': risk_label_map.get(final_level, final_level),
            'shap_data': json.dumps(xgb_result['shap_values'], ensure_ascii=False),
            'shap_image': shap_base64,
            'dr_grade': dr_combined.get('final_grade') if dr_combined else None,
            'dr_label': dr_combined.get('final_label') if dr_combined else None,
            'dr_description': dr_combined.get('final_description') if dr_combined else None,
            'dr_gradcam': dr_combined.get('gradcam_base64') if dr_combined else '',
            'dr_json': json.dumps(dr_result, ensure_ascii=False, default=str) if dr_result else '{}',
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }
        add_patient(patient_info)
        
        # 通知主治医生（如果已绑定）
        primary_doctor = get_primary_doctor(user['id'])
        risk_type = 'danger' if risk_pct >= 70 else ('warning' if risk_pct >= 40 else 'info')
        
        if primary_doctor:
            add_notification_with_link({
                'user_id': primary_doctor['id'],
                'from_user_id': user['id'],
                'title': f'患者自查通知 - {risk_label_map.get(final_level, final_level)}',
                'content': f'患者 {name}（{user.get("real_name", user["username"])}）完成自筛查，风险评分 {risk_pct}%。请及时查看评估报告。',
                'type': risk_type,
                'link': f'/doctor/patient/{patient_id}'
            })
        else:
            # 通知所有医生
            doctors = get_all_users(role_filter='doctor')
            for doc in doctors:
                add_notification_with_link({
                    'user_id': doc['id'],
                    'from_user_id': user['id'],
                    'title': f'患者自查通知 - {risk_label_map.get(final_level, final_level)}',
                    'content': f'患者 {name}（{user.get("real_name", user["username"])}）完成自筛查（未绑定主治医生），风险评分 {risk_pct}%。',
                    'type': risk_type,
                    'link': f'/doctor/patient/{patient_id}'
                })
        
        response = {
            'success': True,
            'patient_id': patient_id,
            'xgboost': {
                'risk_score': risk_pct,
                'risk_level': final_level,
                'risk_label': xgb_result.get('risk_label', ''),
                'shap_values': xgb_result['shap_values'],
                'shap_image': shap_base64,
                'recommendation': xgb_result.get('recommendation', ''),
            },
            'fundus': dr_result,
            'final_conclusion': {
                'risk_score': risk_pct,
                'risk_level': final_level,
                'risk_label': risk_label_map.get(final_level, final_level),
                'dr_grade': dr_combined.get('final_grade') if dr_combined else None,
                'dr_label': dr_combined.get('final_label') if dr_combined else None,
            }
        }
        return jsonify(response)
    
    except Exception as e:
        app.logger.error(f'预测错误: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'预测过程出错: {str(e)}'}), 500


# ==================== 医生开医嘱 API ====================

@app.route('/api/prescription', methods=['POST'])
@login_required
@doctor_required
def api_add_prescription():
    """医生开具医嘱（仅限自己的患者）"""
    try:
        data = request.json or {}
        patient_id = data.get('patient_id', '').strip()
        advice = data.get('advice', '').strip()
        diagnosis = data.get('diagnosis', '').strip()
        follow_up_date = data.get('follow_up_date', '').strip()
        
        if not patient_id or not advice:
            return jsonify({'success': False, 'message': '患者ID和医嘱内容为必填项'}), 400
        
        user = _get_current_user()
        
        # 检查患者是否属于该医生
        patient = get_patient_by_id(patient_id)
        if not patient:
            return jsonify({'success': False, 'message': '未找到该患者记录'}), 404
        
        if patient.get('user_id'):
            my_patient = get_patient_user_by_doctor(user['id'], patient['user_id'])
            if not my_patient:
                return jsonify({'success': False, 'message': '只能为您的患者开具医嘱，请先让患者将您设为主治医生'}), 403
        
        prescription = {
            'patient_id': patient_id,
            'doctor_id': user['id'],
            'doctor_name': user.get('real_name', user['username']),
            'advice': advice,
            'diagnosis': diagnosis,
            'follow_up_date': follow_up_date,
        }
        
        if add_prescription(prescription):
            # 更新患者的医生建议字段
            update_patient_advice(patient_id, advice, user.get('real_name', user['username']))
            
            # 通知患者（带跳转链接）
            if patient.get('user_id'):
                add_notification_with_link({
                    'user_id': patient['user_id'],
                    'from_user_id': user['id'],
                    'title': '医生已开具医嘱',
                    'content': f'医生 {user.get("real_name", user["username"])} 已为您的筛查报告开具医嘱，请及时查看',
                    'type': 'success',
                    'link': f'/patient/report/{patient_id}'
                })
            
            return jsonify({'success': True, 'message': '医嘱开具成功'})
        else:
            return jsonify({'success': False, 'message': '医嘱开具失败'}), 500
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'医嘱开具失败: {str(e)}'}), 500


# ==================== 通知 API ====================

@app.route('/api/notifications')
@login_required
def api_notifications():
    """获取通知列表"""
    user = _get_current_user()
    unread_only = request.args.get('unread_only', 'false').lower() == 'true'
    notifications = get_notifications(user['id'], unread_only=unread_only)
    unread_count = count_unread_notifications(user['id'])
    return jsonify({'success': True, 'data': notifications, 'unread_count': unread_count})


@app.route('/api/notifications/<int:notification_id>/read', methods=['PUT'])
@login_required
def api_mark_notification_read(notification_id):
    """标记通知已读"""
    mark_notification_read(notification_id)
    return jsonify({'success': True})


@app.route('/api/notifications/read-all', methods=['PUT'])
@login_required
def api_mark_all_read():
    """标记所有通知已读"""
    user = _get_current_user()
    mark_all_read(user['id'])
    return jsonify({'success': True})


# ==================== 患者-医生绑定 API ====================

@app.route('/api/doctors')
@login_required
def api_doctors():
    """获取所有可用医生列表"""
    doctors = get_all_users(role_filter='doctor')
    return jsonify({'success': True, 'data': [
        {'id': d['id'], 'username': d['username'], 'real_name': d['real_name'], 'phone': d.get('phone', '')}
        for d in doctors
    ]})


@app.route('/api/patient/set-doctor', methods=['PUT'])
@login_required
@patient_required
def api_set_doctor():
    """患者选择主治医生"""
    data = request.json or {}
    doctor_id = data.get('doctor_id')
    if not doctor_id:
        return jsonify({'success': False, 'message': '请选择医生'}), 400
    
    user = _get_current_user()
    set_primary_doctor(user['id'], int(doctor_id))
    
    # 通知被选中的医生
    doctor = get_user_by_id(int(doctor_id))
    add_notification_with_link({
        'user_id': int(doctor_id),
        'from_user_id': user['id'],
        'title': '新患者绑定通知',
        'content': f'患者 {user.get("real_name", user["username"])} 已将您设为主治医生',
        'type': 'info',
        'link': f'/doctor/patients'
    })
    
    return jsonify({'success': True, 'message': '主治医生设置成功'})


@app.route('/api/my-doctor')
@login_required
@patient_required
def api_my_doctor():
    """获取我的主治医生"""
    user = _get_current_user()
    doctor = get_primary_doctor(user['id'])
    return jsonify({'success': True, 'data': doctor})


# ==================== 咨询 API ====================

@app.route('/patient/consultations')
@login_required
@patient_required
def patient_consultations_page():
    """患者咨询页面"""
    user = _get_current_user()
    primary_doctor = get_primary_doctor(user['id'])
    all_doctors = get_all_users(role_filter='doctor')
    consultations = get_patient_consultations(user['id'])
    unread_count = count_unread_notifications(user['id'])
    
    return render_template('patient_consultations.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role='patient',
                           primary_doctor=primary_doctor,
                           all_doctors=all_doctors,
                           consultations=consultations,
                           unread_count=unread_count)


@app.route('/doctor/consultations')
@login_required
@doctor_required
def doctor_consultations_page():
    """医生咨询页面"""
    user = _get_current_user()
    
    # 自己患者的咨询
    my_consults = get_doctor_consultations(user['id'], own_patients_only=True)
    # 其他患者的咨询
    other_consults = get_doctor_consultations(user['id'], own_patients_only=False)
    other_consults = [c for c in other_consults if c['id'] not in [mc['id'] for mc in my_consults]]
    
    consult_stats = get_consultation_stats(user['id'])
    unread_count = count_unread_notifications(user['id'])
    
    return render_template('doctor_consultations.html',
                           user=user,
                           user_name=session.get('user_name', ''),
                           role='doctor',
                           my_consults=my_consults,
                           other_consults=other_consults,
                           consult_stats=consult_stats,
                           unread_count=unread_count)


@app.route('/api/consultation', methods=['POST'])
@login_required
@patient_required
def api_create_consultation():
    """患者发起咨询"""
    data = request.json or {}
    doctor_id = data.get('doctor_id')
    title = data.get('title', '').strip()
    message = data.get('message', '').strip()
    
    if not doctor_id or not title or not message:
        return jsonify({'success': False, 'message': '医生、标题和内容为必填项'}), 400
    
    user = _get_current_user()
    
    consultation_id = add_consultation({
        'patient_user_id': user['id'],
        'doctor_id': int(doctor_id),
        'patient_name': user.get('real_name', user['username']),
        'title': title,
        'message': message,
    })
    
    # 通知医生
    add_notification_with_link({
        'user_id': int(doctor_id),
        'from_user_id': user['id'],
        'title': f'新咨询 - {title}',
        'content': f'患者 {user.get("real_name", user["username"])} 向您发起咨询：{title}',
        'type': 'info',
        'link': f'/doctor/consultations'
    })
    
    return jsonify({'success': True, 'message': '咨询已发送', 'id': consultation_id})


@app.route('/api/consultation/<int:consultation_id>/reply', methods=['PUT'])
@login_required
@doctor_required
def api_reply_consultation(consultation_id):
    """医生回复咨询"""
    data = request.json or {}
    reply = data.get('reply', '').strip()
    if not reply:
        return jsonify({'success': False, 'message': '回复内容不能为空'}), 400
    
    user = _get_current_user()
    
    if reply_consultation(consultation_id, reply, user['id']):
        # 通知患者
        consultation = get_consultation_by_id(consultation_id)
        if consultation:
            add_notification_with_link({
                'user_id': consultation['patient_user_id'],
                'from_user_id': user['id'],
                'title': f'医生已回复 - {consultation["title"]}',
                'content': f'医生 {user.get("real_name", user["username"])} 已回复您的咨询',
                'type': 'success',
                'link': f'/patient/consultations'
            })
        return jsonify({'success': True, 'message': '回复成功'})
    return jsonify({'success': False, 'message': '回复失败'}), 500


@app.route('/api/consultations/patient')
@login_required
@patient_required
def api_patient_consultations():
    """获取患者咨询列表（JSON）"""
    user = _get_current_user()
    consultations = get_patient_consultations(user['id'])
    return jsonify({'success': True, 'data': consultations})


@app.route('/api/consultations/doctor')
@login_required
@doctor_required
def api_doctor_consultations():
    """获取医生咨询列表（JSON）"""
    user = _get_current_user()
    own_patients = request.args.get('own_patients', 'true').lower() == 'true'
    consultations = get_doctor_consultations(user['id'], own_patients_only=own_patients)
    stats = get_consultation_stats(user['id'])
    return jsonify({'success': True, 'data': consultations, 'stats': stats})


# ==================== 原有API（兼容） ====================

@app.route('/api/predict', methods=['POST'])
@login_required
@doctor_required
def api_predict():
    """医生筛查预测接口（原有）"""
    try:
        name = request.form.get('name', '').strip()
        if not name:
            return jsonify({'success': False, 'message': '患者姓名为必填项'}), 400

        # 先初始化 age/phone，防止后面 try 块中引用未定义变量
        gender = _safe_int(request.form.get('gender'), 1)
        age = _safe_float(request.form.get('age'))
        phone = request.form.get('phone', '').strip()

        # 关联患者账号（医生开检查时可关联已有患者，自动补全档案信息）
        patient_user_id_raw = request.form.get('patient_user_id', '').strip()
        linked_user_id = None
        if patient_user_id_raw:
            try:
                pu = get_user_by_id(int(patient_user_id_raw))
                if pu and pu['role'] == 'patient':
                    linked_user_id = pu['id']
                    if not name or name == pu.get('username', ''):
                        name = pu.get('real_name', name)
                    if age is None and pu.get('age'):
                        age = float(pu['age'])
                    if not phone:
                        phone = pu.get('phone', '')
            except (ValueError, TypeError):
                pass
        
        fpg_val = _safe_float(request.form.get('fpg'))
        hba1c_val = _safe_float(request.form.get('hba1c'))
        
        if fpg_val is None or hba1c_val is None or age is None:
            return jsonify({'success': False, 'message': 'FPG、HbA1c和年龄为必填项'}), 400
        
        features = {
            'age':            float(age),
            'gender':         int(gender),
            'fpg':            float(fpg_val),
            'hba1c':          float(hba1c_val),
            'bmi':            _safe_float(request.form.get('bmi')),
            'sbp':            _safe_float(request.form.get('sbp')),
            'dbp':            _safe_float(request.form.get('dbp')),
            'tc':             _safe_float(request.form.get('tc')),
            'tg':             _safe_float(request.form.get('tg')),
            'hdl':            _safe_float(request.form.get('hdl')),
            'ldl':            _safe_float(request.form.get('ldl')),
            'waist':          _safe_float(request.form.get('waist')),
            'family_history': _safe_int(request.form.get('family_history'), 0),
            'smoking':        _safe_int(request.form.get('smoking'), 0),
            'drinking':       _safe_int(request.form.get('drinking'), 0),
            'hypertension':   _safe_int(request.form.get('hypertension'), 0),
        }
        
        left_file = request.files.get('fundus_left')
        right_file = request.files.get('fundus_right')
        has_fundus = (left_file and left_file.filename and left_file.filename != '') or \
                     (right_file and right_file.filename and right_file.filename != '')
        
        xgb_result = predict_risk(features)
        shap_base64 = generate_shap_plot(features)
        
        dr_result = None
        dr_combined = None
        
        if has_fundus:
            clinical_context = {
                'fpg': features['fpg'],
                'hba1c': features['hba1c'],
                'diabetes_years': 0,
            }
            left_result = None
            right_result = None
            
            if left_file and left_file.filename:
                left_bytes = left_file.read()
                left_result = analyze_fundus(left_bytes, eye_side='L', clinical=clinical_context)
            
            if right_file and right_file.filename:
                right_bytes = right_file.read()
                right_result = analyze_fundus(right_bytes, eye_side='R', clinical=clinical_context)
            
            dr_combined = combine_bilateral_dr(left_result, right_result)
            dr_result = {
                'has_data': True,
                'left': left_result,
                'right': right_result,
                'combined': dr_combined,
            }
        else:
            dr_result = {'has_data': False}
        
        user = _get_current_user()
        final_score = xgb_result['risk_score']
        final_level = xgb_result['risk_level']
        
        if dr_combined:
            dr_grade = dr_combined['final_grade']
            if dr_grade >= 4:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.3 + 0.85 * 0.7
                final_level = 'critical'
            elif dr_grade == 3:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.4 + 0.70 * 0.6
                if final_level not in ('critical',):
                    final_level = 'high'
            elif dr_grade == 2:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.5 + 0.50 * 0.5
                if final_level in ('low',):
                    final_level = 'medium'
            elif dr_grade == 1:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.85 + 0.10
            elif dr_grade == 0:
                xgb_score = xgb_result['risk_score']
                final_score = xgb_score * 0.70
                if xgb_score >= 0.70:
                    final_score = min(final_score, 0.54)
                    if final_level in ('high', 'critical'):
                        final_level = 'medium'
                elif xgb_score >= 0.50:
                    final_level = 'medium'
                elif xgb_score >= 0.35:
                    final_level = 'medium'
                elif xgb_score >= 0.20:
                    final_level = 'low'
                else:
                    final_level = 'low'
        
        risk_pct = round(final_score * 100, 1)
        risk_label_map = {
            'low': '低风险', 'medium': '中风险',
            'high': '高风险', 'critical': '极高危'
        }
        
        patient_id = str(uuid.uuid4())[:8]
        patient_info = {
            'id': patient_id,
            'user_id': linked_user_id,  # 关联患者账号（医生开检查时可选）
            'name': name,
            'gender': '男' if int(gender) == 1 else '女',
            'age': int(age),
            'phone': phone,
            'features': json.dumps(features, ensure_ascii=False),
            'risk_score': risk_pct,
            'risk_level': risk_label_map.get(final_level, final_level),
            'shap_data': json.dumps(xgb_result['shap_values'], ensure_ascii=False),
            'shap_image': shap_base64,
            'dr_grade': dr_combined.get('final_grade') if dr_combined else None,
            'dr_label': dr_combined.get('final_label') if dr_combined else None,
            'dr_description': dr_combined.get('final_description') if dr_combined else None,
            'dr_gradcam': dr_combined.get('gradcam_base64') if dr_combined else '',
            'dr_json': json.dumps(dr_result, ensure_ascii=False, default=str) if dr_result else '{}',
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }
        add_patient(patient_info)
        _log('predict', f'完成筛查: 患者={name}, 风险={risk_pct}%, 等级={risk_label_map.get(final_level, final_level)}')
        
        response = {
            'success': True,
            'patient_id': patient_id,
            'xgboost': {
                'risk_score': risk_pct,
                'risk_level': final_level,
                'risk_label': xgb_result.get('risk_label', ''),
                'shap_values': xgb_result['shap_values'],
                'shap_image': shap_base64,
                'recommendation': xgb_result.get('recommendation', ''),
            },
            'fundus': dr_result,
            'final_conclusion': {
                'risk_score': risk_pct,
                'risk_level': final_level,
                'risk_label': risk_label_map.get(final_level, final_level),
                'dr_grade': dr_combined.get('final_grade') if dr_combined else None,
                'dr_label': dr_combined.get('final_label') if dr_combined else None,
            }
        }
        return jsonify(response)
    
    except Exception as e:
        app.logger.error(f'预测错误: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'预测过程出错: {str(e)}'}), 500


@app.route('/api/patients')
@login_required
def api_patients():
    """获取患者列表"""
    user = _get_current_user()
    if user['role'] == 'patient':
        patients = get_patients(user_id=user['id'])
    else:
        patients = get_patients()
    return jsonify({'success': True, 'data': patients})


@app.route('/api/patient/<patient_id>')
@login_required
def api_patient_detail(patient_id):
    """获取患者详情"""
    patient = get_patient_by_id(patient_id)
    if patient:
        return jsonify({'success': True, 'data': patient})
    return jsonify({'success': False, 'message': '未找到该患者记录'}), 404


@app.route('/api/patient/<patient_id>', methods=['DELETE'])
@login_required
@admin_required
def api_delete_patient(patient_id):
    """删除患者记录（仅管理员）"""
    patient = get_patient_by_id(patient_id)
    delete_patient(patient_id)
    _log('delete_patient', f'删除患者记录: {patient["name"] if patient else patient_id}')
    return jsonify({'success': True, 'message': '记录已删除'})


@app.route('/api/report/<patient_id>')
@login_required
def api_report(patient_id):
    """生成PDF报告"""
    patient = get_patient_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'message': '未找到患者记录'}), 404
    try:
        pdf_path = generate_pdf_report(patient)
        return send_file(pdf_path, as_attachment=True,
                         download_name=f'IDSS诊断报告_{patient["name"]}_{patient_id}.pdf',
                         mimetype='application/pdf')
    except Exception as e:
        return jsonify({'success': False, 'message': f'报告生成失败: {str(e)}'}), 500


@app.route('/api/stats')
@login_required
def api_stats():
    """获取统计数据"""
    user = _get_current_user()
    if user['role'] == 'patient':
        stats = get_stats(user_id=user['id'])
    else:
        stats = get_stats()
    
    patients = get_patients() if user['role'] != 'patient' else get_patients(user_id=user['id'])
    stats['total'] = len(patients)
    stats['recent_patients'] = patients[:5] if patients else []
    
    return jsonify({'success': True, 'data': stats})


# ==================== 医生关联患者 API ====================

@app.route('/api/doctor/selectable-patients', methods=['GET'])
@login_required
def api_doctor_selectable_patients():
    """获取可被医生关联的患者列表（所有患者角色用户）"""
    patients = get_all_users(role_filter='patient')
    # 只返回已审批的
    data = [
        {'id': u['id'], 'username': u['username'], 'real_name': u.get('real_name', ''), 'phone': u.get('phone', '')}
        for u in patients if u.get('status', 1) == 1
    ]
    return jsonify({'success': True, 'data': data})


@app.route('/api/users/<int:user_id>', methods=['GET'])
@login_required
def api_get_user_detail(user_id):
    """获取单个用户详情"""
    user = get_user_by_id(user_id)
    if not user:
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    return jsonify({'success': True, 'data': user})


# ==================== 用户管理 API（管理员） ====================

@app.route('/api/users', methods=['GET'])
@login_required
@admin_required
def api_users_list():
    """获取用户列表"""
    users = get_all_users(include_pending=True)
    return jsonify({'success': True, 'data': users})


@app.route('/api/users', methods=['POST'])
@login_required
@admin_required
def api_add_user():
    """添加用户（管理员直接创建）"""
    data = request.json or {}
    username = data.get('username', '').strip()
    password = data.get('password', '').strip()
    real_name = data.get('real_name', '').strip()
    role = data.get('role', 'patient')
    phone = data.get('phone', '').strip()
    email = data.get('email', '').strip()
    
    if not username or not password:
        return jsonify({'success': False, 'message': '用户名和密码不能为空'}), 400
    
    if role not in ('admin', 'doctor', 'patient'):
        return jsonify({'success': False, 'message': '无效的角色类型'}), 400
    
    if len(password) < 6:
        return jsonify({'success': False, 'message': '密码长度至少6位'}), 400
    
    existing = get_user_by_username(username)
    if existing:
        return jsonify({'success': False, 'message': '用户名已存在'}), 409
    
    add_user(username, _hash_pw(password), role, real_name or username, phone, email, status=1)
    return jsonify({'success': True, 'message': f'用户 {username} 创建成功'})


@app.route('/api/users/<int:user_id>', methods=['DELETE'])
@login_required
@admin_required
def api_delete_user(user_id):
    """删除用户"""
    user = get_user_by_id(user_id)
    if session.get('username'):
        self_user = get_user_by_username(session['username'])
        if self_user and self_user['id'] == user_id:
            return jsonify({'success': False, 'message': '不能删除当前登录账号'}), 400
    delete_user(user_id)
    _log('delete_user', f'删除用户: {user["username"] if user else user_id}')
    return jsonify({'success': True, 'message': '用户已删除'})


@app.route('/api/users/<int:user_id>/password', methods=['PUT'])
@login_required
def api_change_password(user_id):
    """修改密码"""
    data = request.json or {}
    new_password = data.get('new_password', '').strip()
    
    if len(new_password) < 6:
        return jsonify({'success': False, 'message': '新密码长度至少6位'}), 400
    
    # 医师只能改自己的密码；管理员可以改任意人密码
    if session.get('role') != 'admin':
        self_user = get_user_by_username(session.get('username', ''))
        if not self_user or self_user['id'] != user_id:
            return jsonify({'success': False, 'message': '无权修改他人密码'}), 403
    
    update_user_password(user_id, _hash_pw(new_password))
    return jsonify({'success': True, 'message': '密码修改成功，下次登录时生效'})


@app.route('/api/users/pending', methods=['GET'])
@login_required
@admin_required
def api_pending_users():
    """获取待审批注册列表"""
    pending = get_pending_users()
    return jsonify({'success': True, 'data': pending})


@app.route('/api/users/<int:user_id>/approve', methods=['PUT'])
@login_required
@admin_required
def api_approve_user(user_id):
    """审批通过注册申请"""
    user = get_user_by_id(user_id)
    approve_user(user_id)
    _log('approve_user', f'审批通过用户: {user["username"] if user else user_id}')
    
    # 通知用户已通过审批
    if user:
        add_notification({
            'user_id': user_id,
            'title': '注册审批通过',
            'content': f'您的账号 {user["username"]} 已通过管理员审批，现在可以登录系统',
            'type': 'success'
        })
    
    return jsonify({'success': True, 'message': '已通过审批'})


@app.route('/api/users/<int:user_id>/reject', methods=['DELETE'])
@login_required
@admin_required
def api_reject_user(user_id):
    """拒绝注册申请"""
    user = get_user_by_id(user_id)
    reject_user(user_id)
    _log('reject_user', f'拒绝用户注册: {user["username"] if user else user_id}')
    return jsonify({'success': True, 'message': '已拒绝该注册申请'})


@app.route('/api/change_my_password', methods=['PUT'])
@login_required
def api_change_my_password():
    """修改自己密码"""
    data = request.json or {}
    new_password = data.get('new_password', '').strip()
    
    if len(new_password) < 6:
        return jsonify({'success': False, 'message': '新密码长度至少6位'}), 400
    
    user = get_user_by_username(session.get('username', ''))
    if not user:
        return jsonify({'success': False, 'message': '账号不存在'}), 404
    
    update_user_password(user['id'], _hash_pw(new_password))
    return jsonify({'success': True, 'message': '密码修改成功，下次登录时生效'})


@app.route('/api/update_profile', methods=['PUT'])
@login_required
def api_update_profile():
    """更新用户个人资料"""
    data = request.json or {}
    user = _get_current_user()
    
    if not user:
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    
    real_name = data.get('real_name', '').strip() or user.get('real_name', '')
    phone = data.get('phone', '').strip() or user.get('phone', '')
    email = data.get('email', '').strip() or user.get('email', '')
    gender = data.get('gender', '').strip() or user.get('gender', '')
    age_raw = data.get('age')
    
    try:
        # 年龄：未传则保留原值；传空字符串则清空；传数字则更新
        age_val = user.get('age')  # 默认保留原值
        if age_raw is not None:
            if str(age_raw).strip() != '':
                try:
                    age_val = int(float(str(age_raw).strip()))
                except (ValueError, TypeError):
                    pass
            else:
                age_val = None  # 手动清空
        
        # 使用数据库模块的更新函数
        update_user_info(user['id'], real_name, phone, email, age_val, gender)
        
        # 更新 session
        if real_name:
            session['user_name'] = real_name
        if age_val is not None:
            session['user_age'] = age_val
        
        return jsonify({'success': True, 'message': '个人资料更新成功'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'更新失败: {str(e)}'}), 500


# ==================== 系统日志 API（管理员） ====================

@app.route('/api/admin/logs', methods=['GET'])
@login_required
@admin_required
def api_admin_logs():
    """获取系统日志"""
    limit = int(request.args.get('limit', 200))
    action_filter = request.args.get('action', '').strip() or None
    role_filter = request.args.get('role', '').strip() or None
    logs = get_logs(limit=limit, action_filter=action_filter, role_filter=role_filter)
    return jsonify({'success': True, 'data': logs})


@app.route('/api/admin/logs/clear', methods=['POST'])
@login_required
@admin_required
def api_admin_logs_clear():
    """清理指定天数之前的日志"""
    data = request.json or {}
    days = int(data.get('days', 90))
    if days < 7:
        return jsonify({'success': False, 'message': '最少保留7天日志'}), 400
    deleted = clear_logs(before_days=days)
    _log('clear_logs', f'清理{days}天前的日志，共{deleted}条')
    return jsonify({'success': True, 'message': f'已清理{deleted}条日志'})


# ==================== 医生选择患者 API ====================

@app.route('/api/doctor/select-patient', methods=['POST'])
@login_required
@doctor_required
def api_doctor_select_patient():
    """医生选择/绑定患者（将患者设为自己管理的患者）"""
    data = request.json or {}
    patient_user_id = data.get('patient_user_id')
    if not patient_user_id:
        return jsonify({'success': False, 'message': '缺少患者ID'}), 400
    
    user = _get_current_user()
    # 检查目标用户是否是患者
    target = get_user_by_id(int(patient_user_id))
    if not target or target['role'] != 'patient':
        return jsonify({'success': False, 'message': '目标用户不是患者'}), 400
    
    admin_set_doctor(int(patient_user_id), user['id'])
    _log('doctor_select_patient', f'医生 {user["username"]} 绑定患者 {target["username"]}')
    
    # 通知患者
    add_notification_with_link({
        'user_id': int(patient_user_id),
        'from_user_id': user['id'],
        'title': '主治医生已绑定',
        'content': f'医生 {user.get("real_name", user["username"])} 已接受您的管理',
        'type': 'success',
        'link': '/patient/dashboard'
    })
    return jsonify({'success': True, 'message': '已绑定该患者'})


@app.route('/api/doctor/unselect-patient', methods=['POST'])
@login_required
@doctor_required
def api_doctor_unselect_patient():
    """医生解除与患者的关系"""
    data = request.json or {}
    patient_user_id = data.get('patient_user_id')
    if not patient_user_id:
        return jsonify({'success': False, 'message': '缺少患者ID'}), 400
    
    user = _get_current_user()
    target = get_user_by_id(int(patient_user_id))
    
    # 只能解绑自己的患者
    if target and target.get('primary_doctor_id') != user['id']:
        return jsonify({'success': False, 'message': '只能解绑您管理下的患者'}), 403
    
    remove_primary_doctor(int(patient_user_id))
    _log('doctor_unselect_patient', f'医生 {user["username"]} 解绑患者 {target["username"] if target else ""}')
    return jsonify({'success': True, 'message': '已解除绑定'})


# ==================== 管理员调整医患关系 API ====================

@app.route('/api/admin/set-patient-doctor', methods=['PUT'])
@login_required
@admin_required
def api_admin_set_patient_doctor():
    """管理员强制设置患者的主治医生"""
    data = request.json or {}
    patient_user_id = data.get('patient_user_id')
    doctor_id = data.get('doctor_id')
    
    if not patient_user_id or not doctor_id:
        return jsonify({'success': False, 'message': '缺少参数'}), 400
    
    admin_set_doctor(int(patient_user_id), int(doctor_id))
    _log('admin_set_patient_doctor', f'管理员调整患者ID={patient_user_id}的医生为ID={doctor_id}')
    return jsonify({'success': True, 'message': '调整成功'})


@app.route('/api/admin/remove-patient-doctor', methods=['PUT'])
@login_required
@admin_required
def api_admin_remove_patient_doctor():
    """管理员强制解除患者的主治医生"""
    data = request.json or {}
    patient_user_id = data.get('patient_user_id')
    if not patient_user_id:
        return jsonify({'success': False, 'message': '缺少患者ID'}), 400
    
    admin_remove_doctor(int(patient_user_id))
    _log('admin_remove_patient_doctor', f'管理员解除患者ID={patient_user_id}的医生绑定')
    return jsonify({'success': True, 'message': '已解除医生绑定'})


@app.route('/api/admin/patient-doctor-list', methods=['GET'])
@login_required
@admin_required
def api_admin_patient_doctor_list():
    """获取所有患者-医生关系列表"""
    data = get_all_patients_with_doctor()
    return jsonify({'success': True, 'data': data})


@app.route('/api/admin/doctor-patient-count', methods=['GET'])
@login_required
@admin_required
def api_admin_doctor_patient_count():
    """获取每个医生的绑定患者数"""
    data = get_doctor_patient_count()
    return jsonify({'success': True, 'data': data})


@app.route('/api/admin/redistribute-patients', methods=['POST'])
@login_required
@admin_required
def api_admin_redistribute():
    """将未绑定医生的患者均匀分配给所有医生"""
    assigned, remaining = redistribute_patients_evenly()
    _log('redistribute_patients', f'管理员均匀分配患者，成功分配{assigned}人，剩余{remaining}人')
    return jsonify({
        'success': True,
        'message': f'成功分配{assigned}名患者，剩余{remaining}名患者无医生可分配',
        'assigned': assigned,
        'remaining': remaining
    })


# ==================== 静态文件和健康检查 ====================

@app.route('/health')
def health_check():
    """健康检查接口"""
    return jsonify({
        'status': 'ok',
        'version': 'V6',
        'timestamp': datetime.now().isoformat()
    })


# ==================== 启动入口 ====================

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    
    print('=' * 55)
    print('  IDSS 智能糖尿病筛查系统 V6')
    print('  作者: 肖峰 (202301080219)')
    print('  核心引擎: XGBoost + EfficientNet-B4(DR模拟)')
    print('  新增: 三角色权限系统（患者、医生、管理员）')
    print('=' * 55)
    
    init_db()
    train_model()
    
    print(f'\n[系统就绪] 访问 http://localhost:{port}')
    print('[管理员] admin / admin123')
    print('[医生]   doctor / doctor123')
    print('[患者]   patient / patient123')
    print('[注册]   患者可自助注册，医生需管理员审批\n')
    
    app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)
