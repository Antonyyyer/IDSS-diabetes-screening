# -*- coding: utf-8 -*-
"""
数据库模块 V6 - 三角色权限系统（患者、医生、管理员）
- 患者：自筛查、查看报告、接收通知
- 医生：查看患者、开医嘱、发送通知
- 管理员：管理用户、系统统计（无医疗操作权限）
"""

import os
import json
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'idss.db')


def _get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = _get_conn()
    cursor = conn.cursor()

    # ==================== 用户表（三角色） ====================
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT UNIQUE NOT NULL,
            password   TEXT NOT NULL,
            role       TEXT DEFAULT 'patient',  -- admin/doctor/patient
            real_name  TEXT DEFAULT '',
            phone      TEXT DEFAULT '',
            email      TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            status     INTEGER DEFAULT 1  -- 0=待审批, 1=正常, 2=禁用
        )
    ''')

    # ==================== 患者表（关联用户账号） ====================
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS patients (
            id              TEXT PRIMARY KEY,
            user_id         INTEGER DEFAULT NULL,  -- 关联users.id
            name            TEXT NOT NULL,
            gender          TEXT DEFAULT '未知',
            age             INTEGER DEFAULT 0,
            phone           TEXT DEFAULT '',
            features        TEXT,
            risk_score      REAL DEFAULT 0,
            risk_level      TEXT DEFAULT '低风险',
            shap_data       TEXT,
            shap_image      TEXT,
            dr_grade        INTEGER,
            dr_label        TEXT,
            dr_description  TEXT,
            dr_gradcam      TEXT,
            dr_json         TEXT,
            doctor_advice   TEXT DEFAULT '',  -- 医生建议
            advice_doctor   TEXT DEFAULT '',  -- 开医嘱的医生
            advice_time     TEXT DEFAULT '',  -- 医嘱时间
            created_at      TEXT DEFAULT '',
            status          INTEGER DEFAULT 1
        )
    ''')

    # ==================== 医嘱表 ====================
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS prescriptions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id      TEXT NOT NULL,
            doctor_id       INTEGER NOT NULL,
            doctor_name     TEXT DEFAULT '',
            advice          TEXT NOT NULL,  -- 医嘱内容
            diagnosis       TEXT DEFAULT '',  -- 诊断意见
            follow_up_date  TEXT DEFAULT '',  -- 复诊日期
            created_at      TEXT DEFAULT (datetime('now','localtime')),
            status          INTEGER DEFAULT 1
        )
    ''')

    # ==================== 通知表 ====================
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS notifications (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,  -- 接收用户
            from_user_id    INTEGER DEFAULT NULL,  -- 发送用户（NULL=系统）
            title           TEXT NOT NULL,
            content         TEXT DEFAULT '',
            type            TEXT DEFAULT 'info',  -- info/success/warning/danger
            is_read         INTEGER DEFAULT 0,
            created_at      TEXT DEFAULT (datetime('now','localtime'))
        )
    ''')

    # ==================== 插入默认账号 ====================
    cursor.execute("INSERT OR IGNORE INTO users(username,password,role,real_name,status) VALUES ('admin','admin123','admin','系统管理员',1)")
    cursor.execute("INSERT OR IGNORE INTO users(username,password,role,real_name,status) VALUES ('doctor','doctor123','doctor','李医师',1)")
    cursor.execute("INSERT OR IGNORE INTO users(username,password,role,real_name,status) VALUES ('patient','patient123','patient','测试患者',1)")

    # ==================== 索引 ====================
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_patients_user_id ON patients(user_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_patients_risk ON patients(risk_score)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_patients_created ON patients(created_at)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_prescriptions_patient ON prescriptions(patient_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_prescriptions_doctor ON prescriptions(doctor_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(is_read)')

    # ==================== 数据库迁移 ====================
    # 为已有表添加新列
    migrations = [
        ('users', 'phone', 'TEXT DEFAULT ""'),
        ('users', 'email', 'TEXT DEFAULT ""'),
        ('users', 'status', 'INTEGER DEFAULT 1'),
        ('patients', 'user_id', 'INTEGER DEFAULT NULL'),
        ('patients', 'doctor_advice', 'TEXT DEFAULT ""'),
        ('patients', 'advice_doctor', 'TEXT DEFAULT ""'),
        ('patients', 'advice_time', 'TEXT DEFAULT ""'),
    ]
    for table, col, col_type in migrations:
        try:
            cursor.execute(f'ALTER TABLE {table} ADD COLUMN {col} {col_type}')
        except sqlite3.OperationalError:
            pass

    conn.commit()
    conn.close()
    print(f'[数据库 V6] 初始化完成: {DB_PATH}')


# ==================== 患者 CRUD ====================

def add_patient(patient: dict):
    conn = _get_conn()
    try:
        conn.execute('''
            INSERT INTO patients
                (id, user_id, name, gender, age, phone, features, risk_score, risk_level,
                 shap_data, shap_image, dr_grade, dr_label, dr_description,
                 dr_gradcam, dr_json, created_at, doctor_advice, advice_doctor, advice_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            patient['id'],
            patient.get('user_id'),
            patient['name'],
            patient.get('gender', '未知'),
            patient.get('age', 0),
            patient.get('phone', ''),
            patient.get('features', '{}'),
            patient.get('risk_score', 0),
            patient.get('risk_level', '低风险'),
            patient.get('shap_data', '{}'),
            patient.get('shap_image', ''),
            patient.get('dr_grade'),
            patient.get('dr_label'),
            patient.get('dr_description'),
            patient.get('dr_gradcam', ''),
            patient.get('dr_json', '{}'),
            patient.get('created_at', ''),
            patient.get('doctor_advice', ''),
            patient.get('advice_doctor', ''),
            patient.get('advice_time', ''),
        ))
        conn.commit()
    finally:
        conn.close()


def get_patients(limit=50, user_id=None) -> list:
    """获取患者列表，user_id不为None时仅返回该用户的患者"""
    conn = _get_conn()
    try:
        if user_id:
            rows = conn.execute(
                'SELECT * FROM patients WHERE status=1 AND user_id=? ORDER BY created_at DESC LIMIT ?',
                (user_id, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM patients WHERE status=1 ORDER BY created_at DESC LIMIT ?', (limit,)
            ).fetchall()
        result = []
        for r in rows:
            p = dict(r)
            _parse_json_fields(p)
            result.append(p)
        return result
    finally:
        conn.close()


def get_patient_by_id(patient_id: str) -> dict:
    conn = _get_conn()
    try:
        row = conn.execute(
            'SELECT * FROM patients WHERE id=? AND status=1', (patient_id,)
        ).fetchone()
        if row:
            p = dict(row)
            _parse_json_fields(p)
            return p
        return None
    finally:
        conn.close()


def update_patient_advice(patient_id: str, advice: str, doctor_name: str):
    """更新医生建议"""
    conn = _get_conn()
    try:
        import datetime
        now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn.execute('''
            UPDATE patients 
            SET doctor_advice=?, advice_doctor=?, advice_time=?
            WHERE id=?
        ''', (advice, doctor_name, now, patient_id))
        conn.commit()
    finally:
        conn.close()


def delete_patient(patient_id: str):
    conn = _get_conn()
    try:
        conn.execute('UPDATE patients SET status=0 WHERE id=?', (patient_id,))
        conn.commit()
    finally:
        conn.close()


def get_stats(user_id=None) -> dict:
    """统计信息，user_id不为None时仅统计该用户的患者的统计"""
    conn = _get_conn()
    try:
        if user_id:
            total  = conn.execute('SELECT COUNT(*) FROM patients WHERE status=1 AND user_id=?', (user_id,)).fetchone()[0]
            high   = conn.execute('SELECT COUNT(*) FROM patients WHERE status=1 AND user_id=? AND risk_score>=70', (user_id,)).fetchone()[0]
            medium = conn.execute('SELECT COUNT(*) FROM patients WHERE status=1 AND user_id=? AND risk_score>=40 AND risk_score<70', (user_id,)).fetchone()[0]
            low    = conn.execute('SELECT COUNT(*) FROM patients WHERE status=1 AND user_id=? AND risk_score<40', (user_id,)).fetchone()[0]
        else:
            total  = conn.execute('SELECT COUNT(*) FROM patients WHERE status=1').fetchone()[0]
            high   = conn.execute("SELECT COUNT(*) FROM patients WHERE status=1 AND risk_score>=70").fetchone()[0]
            medium = conn.execute("SELECT COUNT(*) FROM patients WHERE status=1 AND risk_score>=40 AND risk_score<70").fetchone()[0]
            low    = conn.execute("SELECT COUNT(*) FROM patients WHERE status=1 AND risk_score<40").fetchone()[0]
        return {'total': total, 'high_risk': high, 'medium_risk': medium, 'low_risk': low}
    finally:
        conn.close()


# ==================== 用户 CRUD ====================

def get_user_by_username(username: str) -> dict:
    conn = _get_conn()
    try:
        row = conn.execute('SELECT * FROM users WHERE username=? AND status=1', (username,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user_by_id(user_id: int) -> dict:
    conn = _get_conn()
    try:
        row = conn.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user_by_username_include_pending(username: str) -> dict:
    conn = _get_conn()
    try:
        row = conn.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_all_users(include_pending: bool = False, role_filter: str = None) -> list:
    """获取所有用户，可按角色过滤"""
    conn = _get_conn()
    try:
        if role_filter:
            rows = conn.execute(
                'SELECT id, username, role, real_name, phone, email, status, created_at FROM users WHERE role=? ORDER BY id',
                (role_filter,)
            ).fetchall()
        elif include_pending:
            rows = conn.execute(
                'SELECT id, username, role, real_name, phone, email, status, created_at FROM users ORDER BY id'
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT id, username, role, real_name, phone, email, status, created_at FROM users WHERE status=1 ORDER BY id'
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_user(username: str, password: str, role: str, real_name: str, phone: str = '', email: str = '', status: int = 1):
    conn = _get_conn()
    try:
        conn.execute(
            'INSERT INTO users(username, password, role, real_name, phone, email, status) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (username, password, role, real_name, phone, email, status)
        )
        conn.commit()
    finally:
        conn.close()


def get_pending_users() -> list:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT id, username, role, real_name, phone, email, status, created_at FROM users WHERE status=0 ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def approve_user(user_id: int):
    conn = _get_conn()
    try:
        conn.execute("UPDATE users SET status=1 WHERE id=? AND status=0", (user_id,))
        conn.commit()
    finally:
        conn.close()


def reject_user(user_id: int):
    conn = _get_conn()
    try:
        conn.execute("DELETE FROM users WHERE id=? AND status=0", (user_id,))
        conn.commit()
    finally:
        conn.close()


def update_user_password(user_id: int, new_password_hash: str):
    conn = _get_conn()
    try:
        conn.execute('UPDATE users SET password=? WHERE id=?', (new_password_hash, user_id))
        conn.commit()
    finally:
        conn.close()


def update_user_info(user_id: int, real_name: str, phone: str, email: str):
    conn = _get_conn()
    try:
        conn.execute('UPDATE users SET real_name=?, phone=?, email=? WHERE id=?', (real_name, phone, email, user_id))
        conn.commit()
    finally:
        conn.close()


def delete_user(user_id: int):
    conn = _get_conn()
    try:
        conn.execute('DELETE FROM users WHERE id=?', (user_id,))
        conn.commit()
    finally:
        conn.close()


# ==================== 医嘱 CRUD ====================

def add_prescription(prescription: dict):
    """添加医嘱"""
    conn = _get_conn()
    try:
        conn.execute('''
            INSERT INTO prescriptions
                (patient_id, doctor_id, doctor_name, advice, diagnosis, follow_up_date)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            prescription['patient_id'],
            prescription['doctor_id'],
            prescription.get('doctor_name', ''),
            prescription['advice'],
            prescription.get('diagnosis', ''),
            prescription.get('follow_up_date', ''),
        ))
        conn.commit()
        return True
    except Exception as e:
        print(f'[医嘱] 添加失败: {e}')
        return False
    finally:
        conn.close()


def get_prescriptions_by_patient(patient_id: str) -> list:
    """获取某患者的所有医嘱"""
    conn = _get_conn()
    try:
        rows = conn.execute(
            'SELECT * FROM prescriptions WHERE patient_id=? ORDER BY created_at DESC', (patient_id,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_prescriptions_by_doctor(doctor_id: int) -> list:
    """获取某医生的所有医嘱"""
    conn = _get_conn()
    try:
        rows = conn.execute(
            'SELECT * FROM prescriptions WHERE doctor_id=? ORDER BY created_at DESC', (doctor_id,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ==================== 通知 CRUD ====================

def add_notification(notification: dict):
    """添加通知"""
    conn = _get_conn()
    try:
        conn.execute('''
            INSERT INTO notifications
                (user_id, from_user_id, title, content, type)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            notification['user_id'],
            notification.get('from_user_id'),
            notification['title'],
            notification.get('content', ''),
            notification.get('type', 'info'),
        ))
        conn.commit()
        return True
    except Exception as e:
        print(f'[通知] 添加失败: {e}')
        return False
    finally:
        conn.close()


def get_notifications(user_id: int, unread_only: bool = False) -> list:
    """获取用户通知"""
    conn = _get_conn()
    try:
        if unread_only:
            rows = conn.execute(
                'SELECT * FROM notifications WHERE user_id=? AND is_read=0 ORDER BY created_at DESC', (user_id,)
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 50', (user_id,)
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def count_unread_notifications(user_id: int) -> int:
    """统计未读通知数"""
    conn = _get_conn()
    try:
        return conn.execute(
            'SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0', (user_id,)
        ).fetchone()[0]
    finally:
        conn.close()


def mark_notification_read(notification_id: int):
    """标记通知已读"""
    conn = _get_conn()
    try:
        conn.execute('UPDATE notifications SET is_read=1 WHERE id=?', (notification_id,))
        conn.commit()
    finally:
        conn.close()


def mark_all_read(user_id: int):
    """标记所有通知已读"""
    conn = _get_conn()
    try:
        conn.execute('UPDATE notifications SET is_read=1 WHERE user_id=?', (user_id,))
        conn.commit()
    finally:
        conn.close()


# ==================== 工具函数 ====================

def _parse_json_fields(patient_dict):
    for key in ('features', 'shap_data', 'dr_json'):
        val = patient_dict.get(key)
        if val and isinstance(val, str) and val.strip():
            try:
                patient_dict[key] = json.loads(val)
            except Exception:
                patient_dict[key] = {}
        elif not val:
            patient_dict[key] = {}


if __name__ == '__main__':
    init_db()
    print('[数据库] V6 初始化成功')
