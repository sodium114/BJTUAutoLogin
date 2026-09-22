'use strict';
const api = () => window.pywebview?.api;
document.getElementById('minimizeBtn').addEventListener('click', () => api()?.minimize());
document.getElementById('closeBtn').addEventListener('click', () => api()?.close());
async function openMis() {
    const message = document.getElementById('serviceMessage');
    if (!api()) { message.textContent = '当前为界面预览，请从桌面程序打开学校服务。'; return; }
    try {
        const opened = await api().open_url('https://service.bjtu.edu.cn/login/?302=LI');
        message.textContent = opened ? '已在默认浏览器中打开学校自助服务平台。' : '未能打开浏览器，请稍后重试。';
    } catch { message.textContent = '打开失败，请稍后重试。'; }
}
document.getElementById('misLink').addEventListener('click', openMis);
document.getElementById('openMis').addEventListener('click', openMis);
