'use strict';
const $ = id => document.getElementById(id);
const api = () => window.pywebview?.api;
let accountData = null;
let loading = false;
const titles = {online:'在线设备', history:'上网记录', monthly:'历史账单', payments:'充值明细', operations:'办理记录'};
const columns = {
  online:[['login_time','上线时间'],['ip','IP 地址'],['mac','MAC 信息'],['minutes','使用时长'],['flow','使用流量'],['host','主机名'],['terminal','终端类型']],
  history:[['login_time','上线时间'],['logout_time','注销时间'],['ip','IP 地址'],['mac','MAC 信息'],['minutes','使用时长'],['flow','使用流量'],['billing','计费方式'],['cost','计费金额']],
  monthly:[['start','账单开始'],['end','账单结束'],['plan','套餐'],['rent','基本月租'],['usage_cost','用量费用'],['minutes','使用时长'],['flow','使用流量']],
  payments:[['0','交费时间'],['1','交费类型'],['2','金额'],['3','受理终端'],['4','备注']],
  operations:[['0','办理时间'],['1','业务描述'],['2','受理终端'],['4','备注']]
};
function text(value) { return value === null || value === undefined || value === '' ? '—' : String(value); }
function setFeedback(message, error=false) { $('accountFeedback').textContent = message; $('accountFeedback').dataset.type = error ? 'error' : 'info'; }
function renderSummary(data) {
  const a = data.account || {}, m = data.metrics || {};
  $('usedMinutes').textContent = text(m.used_minutes); $('usedFlow').textContent = text(m.used_flow); $('balance').textContent = text(typeof m.balance === 'number' ? m.balance.toFixed(4) : m.balance);
  $('fetchedAt').textContent = data.fetched_at || '—';
  const rows = [['账号', a.username],['姓名', a.real_name],['状态', a.status],['套餐', a.plan + (a.plan_detail ? ' · ' + a.plan_detail : '')],['计费方式', a.billing],['计费周期', text(a.cycle_start) + ' 至 ' + text(a.cycle_end)]];
  const fragment = document.createDocumentFragment();
  for (const [label,value] of rows) { const item=document.createElement('div'); const key=document.createElement('span'); key.textContent=label; const val=document.createElement('strong'); val.textContent=text(value); item.append(key,val); fragment.append(item); }
  $('accountDetails').replaceChildren(fragment);
}
function renderTable(tab) {
  const rows = accountData?.[tab] || [], defs = columns[tab] || [];
  $('tableTitle').textContent = titles[tab]; $('tableCount').textContent = rows.length + ' 条';
  if (!rows.length) { $('serviceTable').innerHTML = '<div class="empty-log">暂无数据</div>'; return; }
  const table=document.createElement('table'); table.className='service-data-table'; const head=document.createElement('thead'); const tr=document.createElement('tr');
  for (const [,label] of defs) { const th=document.createElement('th'); th.textContent=label; tr.append(th); } head.append(tr); table.append(head);
  const body=document.createElement('tbody'); for (const row of rows) { const line=document.createElement('tr'); for (const [key] of defs) { const cell=document.createElement('td'); cell.textContent=text(row[key]); line.append(cell); } body.append(line); } table.append(body); $('serviceTable').replaceChildren(table);
}
async function load() {
  if (!api()) { setFeedback('界面预览模式，请通过桌面程序读取账户信息。', false); return; }
  if (loading) return;
  loading = true;
  $('refreshAccount').disabled = true;
  $('serviceState').textContent = '只读查询 · 读取中';
  setFeedback('正在读取学校自助服务平台…');
  try {
    const result = await api().get_account_data();
    if (!result?.success) {
      setFeedback(result?.message || '读取失败，请稍后重试。', true);
      $('serviceState').textContent = accountData ? '读取失败 · 显示上次数据' : '只读查询 · 读取失败';
      return;
    }
    renderSummary(result);
    accountData = result;
    renderTable(document.querySelector('.service-tab.active').dataset.tab);
    setFeedback('已读取最新数据。');
    $('serviceState').textContent = '只读查询 · 已更新';
  } catch {
    setFeedback('账户数据读取或显示失败，请重新读取。', true);
    $('serviceState').textContent = accountData ? '读取失败 · 显示上次数据' : '只读查询 · 读取失败';
  } finally {
    loading = false;
    $('refreshAccount').disabled = false;
  }
}
document.querySelectorAll('.service-tab').forEach(button => button.addEventListener('click', () => { document.querySelectorAll('.service-tab').forEach(item=>item.classList.remove('active')); button.classList.add('active'); if(accountData) renderTable(button.dataset.tab); }));
$('refreshAccount').addEventListener('click', load); $('minimizeBtn').addEventListener('click',()=>api()?.minimize()); $('closeBtn').addEventListener('click',()=>api()?.close());
$('misLink').addEventListener('click', async()=>{ if(api()) await api().open_url('https://mis.bjtu.edu.cn/'); });
window.addEventListener('pywebviewready', load); setTimeout(()=>{ if(!accountData && !api()) setFeedback('界面预览模式，请通过桌面程序读取账户信息。'); },1200); load();
