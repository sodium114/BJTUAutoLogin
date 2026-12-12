'use strict';

const $ = id => document.getElementById(id);
const api = () => typeof window.pywebview?.api?.load_config === 'function' ? window.pywebview.api : null;
let initialized = false;
let disposed = false;
let pollingTimer;
let logsFingerprint = '';
let latestStatus = null;
let loginPending = false;

function feedback(message, type = 'info') {
    $('feedback').textContent = message;
    $('feedback').dataset.type = type;
}

async function busy(button, action, pendingLabel) {
    const label = button.querySelector('span');
    const oldText = label ? label.textContent : button.textContent;
    button.disabled = true;
    if (pendingLabel) (label || button).textContent = pendingLabel;
    try { return await action(); }
    catch { feedback('操作未完成，请稍后重试。', 'error'); }
    finally {
        button.disabled = false;
        if (pendingLabel) (label || button).textContent = oldText;
    }
}

function requireApi() {
    if (api()) return true;
    feedback('当前为界面预览。请通过桌面程序使用登录和设置功能。');
    return false;
}

$('togglePassword').addEventListener('click', () => {
    const show = $('password').type === 'password';
    $('password').type = show ? 'text' : 'password';
    $('togglePassword').setAttribute('aria-pressed', String(show));
    $('togglePassword').setAttribute('aria-label', show ? '隐藏密码' : '显示密码');
});
$('minimizeBtn').addEventListener('click', () => api()?.minimize());
$('closeBtn').addEventListener('click', () => api()?.close());
$('misLink').addEventListener('click', async () => {
    if (!requireApi()) return;
    try {
        if (!await api().open_url('https://mis.bjtu.edu.cn/')) feedback('浏览器未能打开，请稍后重试。', 'error');
    } catch { feedback('浏览器未能打开。', 'error'); }
});
$('loginForm').addEventListener('submit', async event => {
    event.preventDefault();
    if (!requireApi() || loginPending) return;
    const username = $('studentId').value.trim();
    const password = $('password').value;
    if (!username || !password) { feedback('请填写学号和校园网密码。', 'error'); return; }
    loginPending = true;
    $('saveBtn').disabled = true;
    await busy($('loginBtn'), async () => {
        feedback('正在连接校园网，请稍候…');
        const result = await api().login(username, password);
        feedback(result.message, result.success && result.online ? 'success' : result.success ? 'info' : 'error');
        await pollOnce();
    }, '正在登录…');
    loginPending = false;
    $('saveBtn').disabled = false;
});
$('saveBtn').addEventListener('click', async () => {
    if (!requireApi()) return;
    const username = $('studentId').value.trim();
    const password = $('password').value;
    if (!username || !password) { feedback('请填写学号和密码后再保存。', 'error'); return; }
    await busy($('saveBtn'), async () => {
        const saved = await api().save_config(username, password);
        feedback(saved ? '账号已保存，下次启动将自动填充。' : '保存失败，请检查当前用户的写入权限。', saved ? 'success' : 'error');
    }, '保存中…');
});
$('refreshBtn').addEventListener('click', async () => {
    if (!requireApi()) return;
    await busy($('refreshBtn'), async () => updateStatus(await api().refresh_status()), '检测中…');
});
$('clearLogs').addEventListener('click', async () => {
    if (!requireApi()) return;
    await busy($('clearLogs'), async () => {
        if (await api().clear_logs()) {
            logsFingerprint = '';
            await pollOnce();
        } else feedback('日志清空失败，请稍后重试。', 'error');
    });
});

function wireToggle(id, method, successMessage) {
    $(id).addEventListener('change', async () => {
        const input = $(id);
        const desired = input.checked;
        input.disabled = true;
        try {
            if (!api() || !await api()[method](desired)) {
                input.checked = !desired;
                feedback('设置未能保存，已恢复原状态。', 'error');
            } else {
                feedback(successMessage(desired), 'success');
                if (id === 'autoReconnect' && latestStatus) {
                    updateStatus({ ...latestStatus, auto_reconnect: desired });
                }
            }
        } catch {
            input.checked = !desired;
            feedback('设置失败，已恢复原状态。', 'error');
        } finally { input.disabled = false; }
    });
}
wireToggle('autoStart', 'set_autostart', on => on ? '已开启开机启动。' : '已关闭开机启动。');
wireToggle('autoReconnect', 'set_auto_reconnect', on => on ? '已开启断线自动重连。' : '已暂停自动重连，仍会定时检测网络。');

function updateStatus(status) {
    latestStatus = status;
    const checked = Boolean(status.checked_at);
    const online = status.net_connected && checked;
    $('connectionBanner').dataset.state = !checked ? 'waiting' : online ? 'online' : 'offline';
    $('connectionLabel').textContent = online ? 'INTERNET CONNECTED' : status.logging_in ? 'CONNECTING' : 'CONNECTION STATUS';
    $('connectionTitle').textContent = status.logging_in ? '正在连接校园网' : online ? '网络已连接' : checked ? '等待网络连接' : '正在检测网络';
    $('connectionHint').textContent = status.logging_in ? '正在向校园网认证，请稍候。'
        : online ? (status.auto_reconnect ? '自动重连已就绪，安心开始学习与工作。' : '当前可以访问互联网，自动重连已暂停。')
        : checked ? '请确认已连接校园网，并检查账号和密码。' : '首次检测可能需要几秒钟，请稍候。';
    $('wifiName').textContent = !checked ? '正在检测' : status.wifi_connected ? status.wifi_ssid || '无线网络已连接' : '未检测到 Wi-Fi';
    $('wifiName').title = $('wifiName').textContent;
    $('netName').textContent = !checked ? '正在检测' : online ? '可以访问互联网' : '暂时无法访问外网';
    for (const [id, connected] of [['wifiBadge', status.wifi_connected], ['netBadge', online]]) {
        $(id).className = 'status-pill' + (checked ? connected ? ' online' : ' offline' : '');
        $(id).textContent = !checked ? '待检测' : connected ? '已连接' : id === 'wifiBadge' ? '未检测到' : '待连接';
    }
    $('checkedAt').textContent = status.checking ? '检测中…' : checked ? new Date(status.checked_at * 1000).toLocaleTimeString('zh-CN', { hour12: false }) + ' 更新' : '等待检测';
    $('intervalHint').textContent = '每 ' + (status.check_interval || 60) + ' 秒检测，断网后自动认证';
    $('footerState').textContent = status.auto_reconnect ? '自动重连已开启' : '自动重连已暂停';
    if (!$('autoReconnect').disabled) $('autoReconnect').checked = Boolean(status.auto_reconnect);
}

function renderLogs(lines) {
    const fingerprint = JSON.stringify(lines);
    if (fingerprint === logsFingerprint) return;
    logsFingerprint = fingerprint;
    const container = $('logContent');
    const atBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 28;
    const previousScroll = container.scrollTop;
    const fragment = document.createDocumentFragment();
    for (const line of lines) {
        const match = line.match(/^\[([^\]]+)\]\s*(.*)$/);
        const message = match ? match[2] : line;
        const warning = /失败|错误|异常|无法|超时|未连接/.test(message);
        const success = !warning && /成功|已保存|已连接|已开启/.test(message);
        const row = document.createElement('div');
        row.className = 'log-entry';
        const timestamp = document.createElement('time');
        timestamp.className = 'log-time';
        timestamp.textContent = match ? match[1].split(' ').pop() : '—';
        timestamp.title = match ? match[1] : '';
        const tag = document.createElement('span');
        tag.className = 'log-tag ' + (warning ? 'warning' : success ? 'success' : 'info');
        tag.textContent = warning ? '提醒' : success ? '成功' : '信息';
        const text = document.createElement('span');
        text.className = 'log-message';
        // Server responses and logs are text; never inject them as HTML.
        text.textContent = message;
        row.append(timestamp, tag, text);
        fragment.appendChild(row);
    }
    container.replaceChildren(fragment);
    if (!lines.length) {
        const empty = document.createElement('div');
        empty.className = 'empty-log';
        empty.textContent = '还没有运行记录，连接动态会显示在这里';
        container.appendChild(empty);
    }
    $('logCount').textContent = String(lines.length);
    container.scrollTop = atBottom ? container.scrollHeight : previousScroll;
}

async function pollOnce() {
    const bridge = api();
    if (!bridge || disposed) return;
    const results = await Promise.allSettled([bridge.get_status(), bridge.get_logs()]);
    if (results[0].status === 'fulfilled') updateStatus(results[0].value);
    else $('footerState').textContent = '桌面服务暂时无响应';
    if (results[1].status === 'fulfilled') renderLogs(results[1].value);
}
async function poll() {
    await pollOnce();
    if (!disposed) pollingTimer = setTimeout(poll, 2500);
}

async function init() {
    if (initialized || !api()) return;
    initialized = true;
    const results = await Promise.allSettled([api().load_config(), api().check_autostart()]);
    if (results[0].status === 'fulfilled') {
        const config = results[0].value;
        $('studentId').value = config.username || '';
        $('password').value = config.password || '';
        $('autoReconnect').checked = Boolean(config.auto_reconnect);
        $('autoReconnect').disabled = false;
    } else feedback('账号配置读取失败，请重新打开程序。', 'error');
    if (results[1].status === 'fulfilled') {
        $('autoStart').checked = results[1].value;
        $('autoStart').disabled = false;
    }
    await poll();
}

window.addEventListener('pywebviewready', init);
window.addEventListener('pagehide', () => { disposed = true; clearTimeout(pollingTimer); });
init();
setTimeout(() => {
    if (!initialized) {
        $('connectionTitle').textContent = '校园网，轻松连接';
        $('connectionHint').textContent = '界面预览模式 · 启动桌面程序后即可检测与登录。';
        $('footerState').textContent = '界面预览 · 未连接桌面服务';
    }
}, 1500);
