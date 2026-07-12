// ========== IDSS 前端交互逻辑 ==========

// Toast提示
function showToast(msg, type='success') {
    const t = document.createElement('div');
    t.className = `toast toast-${type}`;
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(() => { if(t.parentNode) t.parentNode.removeChild(t); }, 3500);
}

// 显示加载遮罩
function showLoading(text='AI模型正在分析，请稍候...') {
    let overlay = document.getElementById('loading-overlay');
    if (!overlay) {
        overlay = document.createElement('div');
        overlay.id = 'loading-overlay';
        overlay.className = 'loading-overlay';
        overlay.innerHTML = `<div style="text-align:center">
            <div class="spinner"></div>
            <p style="margin-top:14px;color:#2874a6;font-size:15px">${text}</p>
        </div>`;
        document.body.appendChild(overlay);
    }
}

function hideLoading() {
    const o = document.getElementById('loading-overlay');
    if (o) o.parentNode.removeChild(o);
}

// 安全读取数字，未填写则返回 null（不使用默认值！）
function getNum(id, fallback=null) {
    const el = document.getElementById(id);
    if (!el) return fallback;
    const v = el.value.trim();
    if (v === '' || v === null) return fallback;
    const n = parseFloat(v);
    return isNaN(n) ? fallback : n;
}

// 登录处理
async function doLogin(e) {
    e.preventDefault();
    const username = document.getElementById('username').value.trim();
    const password = document.getElementById('password').value.trim();
    if (!username || !password) { showToast('请输入用户名和密码', 'error'); return; }
    try {
        const res = await fetch('/api/login', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({username, password})
        });
        const data = await res.json();
        if (data.success) {
            showToast('登录成功！', 'success');
            setTimeout(() => window.location.href = '/', 600);
        } else {
            showToast(data.message, 'error');
        }
    } catch(err) {
        showToast('网络错误: ' + err.message, 'error');
    }
}

// 退出登录
async function doLogout() {
    await fetch('/api/logout', {method:'POST'});
    window.location.href = '/login';
}

// 眼底图预览
function previewFundus(inputId, previewId) {
    const input = document.getElementById(inputId);
    const preview = document.getElementById(previewId);
    if (!input || !preview) return;
    input.addEventListener('change', function() {
        const file = this.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = function(e) {
            preview.src = e.target.result;
            preview.style.display = 'block';
        };
        reader.readAsDataURL(file);
    });
}

// 执行筛查预测（带眼底图）
async function doPredict(e) {
    e.preventDefault();

    const name = document.getElementById('name').value.trim();
    if (!name) { showToast('请输入患者姓名', 'error'); return; }

    const fpgVal = getNum('fpg');
    if (fpgVal === null) { showToast('空腹血糖(FPG)为必填项', 'error'); return; }
    if (fpgVal < 2.0 || fpgVal > 30.0) { showToast('空腹血糖值超出合理范围(2~30 mmol/L)', 'error'); return; }

    const hba1cVal = getNum('hba1c');
    if (hba1cVal === null) { showToast('糖化血红蛋白(HbA1c)为必填项', 'error'); return; }

    const ageVal = getNum('age');
    if (ageVal === null) { showToast('年龄为必填项', 'error'); return; }

    // 眼底图：可选，但强烈建议
    const fundusLInput = document.getElementById('fundus_left');
    const fundusRInput = document.getElementById('fundus_right');
    const hasFundus = (fundusLInput && fundusLInput.files.length > 0) ||
                      (fundusRInput && fundusRInput.files.length > 0);

    // 构建 FormData（支持图片上传）
    const formData = new FormData();
    formData.append('name', name);
    formData.append('gender', document.querySelector('input[name="gender"]:checked')?.value || '1');
    formData.append('age', ageVal);
    formData.append('phone', document.getElementById('phone')?.value.trim() || '');

    // 临床指标：只传非空值
    const numericFields = {
        'bmi': getNum('bmi'), 'fpg': fpgVal, 'hba1c': hba1cVal,
        'sbp': getNum('sbp'), 'dbp': getNum('dbp'),
        'tc': getNum('tc'), 'tg': getNum('tg'),
        'hdl': getNum('hdl'), 'ldl': getNum('ldl'), 'waist': getNum('waist')
    };
    for (const [k, v] of Object.entries(numericFields)) {
        if (v !== null) formData.append(k, v);
    }

    // 复选框
    formData.append('family_history', document.getElementById('family_history')?.checked ? '1' : '0');
    formData.append('smoking',        document.getElementById('smoking')?.checked ? '1' : '0');
    formData.append('drinking',       document.getElementById('drinking')?.checked ? '1' : '0');
    formData.append('hypertension',   document.getElementById('hypertension')?.checked ? '1' : '0');

    // 眼底图片
    if (fundusLInput && fundusLInput.files.length > 0) {
        formData.append('fundus_left', fundusLInput.files[0]);
    }
    if (fundusRInput && fundusRInput.files.length > 0) {
        formData.append('fundus_right', fundusRInput.files[0]);
    }

    const loadingMsg = hasFundus
        ? '🔬 眼底DR分级 + XGBoost风险预测同步分析中...'
        : '📊 XGBoost风险预测分析中（未上传眼底图）...';
    showLoading(loadingMsg);

    try {
        const res = await fetch('/api/predict', {
            method: 'POST',
            body: formData   // 不设Content-Type，让浏览器自动设置multipart boundary
        });
        const result = await res.json();
        hideLoading();

        if (result.success) {
            showToast('筛查完成！正在跳转到结果页...', 'success');
            setTimeout(() => {
                window.location.href = `/result/${result.patient_id}`;
            }, 800);
        } else {
            showToast(result.message || '预测失败', 'error');
        }
    } catch(err) {
        hideLoading();
        showToast('请求失败: ' + err.message, 'error');
    }
}

// 加载仪表盘统计
async function loadStats() {
    try {
        const res = await fetch('/api/stats');
        const data = await res.json();
        if (data.success) {
            const setEl = (id, val) => { const el = document.getElementById(id); if(el) el.textContent = val; };
            setEl('stat-total', data.total);
            setEl('stat-high', data.high_risk);
            setEl('stat-medium', data.medium_risk);
            setEl('stat-low', data.low_risk);
        }
    } catch(e) {}
}
