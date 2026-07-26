// ========== PyWebView API 辅助 ==========

function getApi() {
    return window.pywebview?.api;
}

// DOM 元素
const amountBtns = document.querySelectorAll('.amount-btn');
const amountInput = document.getElementById('rechargeAmount');
const cancelBtn = document.getElementById('cancelRecharge');
const confirmBtn = document.getElementById('confirmRecharge');
const minimizeBtn = document.querySelector('.control.minimize');
const closeBtn = document.querySelector('.control.close');
const msgBox = document.getElementById('rechargeMsg');

// ========== 消息提示 ==========
let msgTimer = null;
function showMsg(text, type) {
    if (!msgBox) return;
    clearTimeout(msgTimer);
    msgBox.textContent = text;
    msgBox.className = 'recharge-msg ' + type;
    msgTimer = setTimeout(() => { msgBox.className = 'recharge-msg'; }, 2000);
}

// ========== 窗口控制 ==========
if (minimizeBtn) minimizeBtn.addEventListener('click', () => getApi()?.minimize());
if (closeBtn) closeBtn.addEventListener('click', () => getApi()?.close());

// ========== 金额选择 ==========
amountBtns.forEach(btn => {
    btn.addEventListener('click', () => {
        amountBtns.forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        amountInput.value = '';
        showMsg('', '');
    });
});

// 自定义金额输入时取消快捷选择
if (amountInput) {
    amountInput.addEventListener('input', () => {
        amountBtns.forEach(b => b.classList.remove('active'));
        showMsg('', '');
    });
}

// ========== 取消 ==========
if (cancelBtn) {
    cancelBtn.addEventListener('click', () => {
        getApi()?.navigate('main');
    });
}

// ========== 确认充值（占位） ==========
if (confirmBtn) {
    confirmBtn.addEventListener('click', () => {
        const name = document.getElementById('rechargeName')?.value.trim() || '';
        const sid = document.getElementById('rechargeStudentId')?.value.trim() || '';
        const activeBtn = document.querySelector('.amount-btn.active');
        const amount = activeBtn ? activeBtn.dataset.amount : (amountInput?.value || '');
        const reconnect = document.getElementById('reconnect')?.checked || false;

        if (!name) { showMsg('请输入姓名', 'error'); return; }
        if (!sid) { showMsg('请输入学号', 'error'); return; }
        if (!amount) { showMsg('请选择或输入充值金额', 'error'); return; }

        // TODO: 实现充值功能
        showMsg(`充值信息已确认：${name}（${sid}）¥${amount} ${reconnect ? '含复通' : ''}`, 'success');
    });
}
