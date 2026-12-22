const login = document.querySelector('#login');
const app = document.querySelector('#app');
const form = document.querySelector('#login-form');
const tokenField = document.querySelector('#token');
const loginError = document.querySelector('#login-error');
const number = new Intl.NumberFormat('fa-IR');
let token = sessionStorage.getItem('hergomesh-admin-token') || '';
let timer;

function showLogin(message = '') {
  clearInterval(timer);
  app.classList.add('hidden');
  login.classList.remove('hidden');
  loginError.textContent = message;
  tokenField.value = '';
}
function showApp() {
  login.classList.add('hidden');
  app.classList.remove('hidden');
}
function setNumber(id, value, ready) {
  document.getElementById(id).textContent = ready ? number.format(value ?? 0) : '—';
}
function setDatabase(connected, ready) {
  const dot = document.querySelector('#db-dot');
  dot.className = connected && ready ? 'ok' : connected ? '' : 'bad';
  document.querySelector('#db-label').textContent = ready ? 'دیتابیس متصل' : connected ? 'ساختار دیتابیس آماده نیست' : 'دیتابیس پیدا نشد';
}
function drawChart(days) {
  const svg = document.querySelector('#activity-chart');
  const labels = document.querySelector('#chart-x');
  const yLabels = document.querySelector('#chart-y');
  svg.replaceChildren(); labels.replaceChildren(); yLabels.replaceChildren();
  const values = days.map(item => item.active || 0);
  const max = Math.max(4, ...values);
  const gridValues = [max, Math.round(max * 2 / 3), Math.round(max / 3), 0];
  const ns = 'http://www.w3.org/2000/svg';
  const make = (name, attrs) => {
    const node = document.createElementNS(ns, name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };
  const points = values.map((value, i) => {
    const x = values.length < 2 ? 350 : 12 + i * (676 / (values.length - 1));
    const y = 14 + (1 - value / max) * 184;
    return [x, y];
  });
  for (let i = 0; i < gridValues.length; i++) {
    const y = 14 + i * (184 / (gridValues.length - 1));
    svg.append(make('line', {x1: 0, y1: y, x2: 700, y2: y, class: 'chart-grid'}));
    const label = document.createElement('span');
    label.textContent = number.format(gridValues[i]);
    yLabels.append(label);
  }
  if (points.length) {
    const line = points.map(p => `${p[0]},${p[1]}`).join(' ');
    const area = `0,205 ${line} 700,205`;
    const defs = make('defs', {});
    const gradient = make('linearGradient', {id: 'areaFill', x1: '0', x2: '0', y1: '0', y2: '1'});
    gradient.append(make('stop', {offset: '0%', 'stop-color': '#34d873', 'stop-opacity': '.2'}));
    gradient.append(make('stop', {offset: '100%', 'stop-color': '#34d873', 'stop-opacity': '0'}));
    defs.append(gradient); svg.append(defs);
    svg.append(make('polygon', {points: area, class: 'chart-area'}));
    svg.append(make('polyline', {points: line, class: 'chart-line'}));
    points.forEach(p => svg.append(make('circle', {cx: p[0], cy: p[1], r: 3.5, class: 'chart-point'})));
  }
  days.forEach(item => {
    const label = document.createElement('span');
    label.textContent = item.day;
    labels.append(label);
  });
}
function renderActivity(rows) {
  const body = document.querySelector('#activity-rows');
  body.replaceChildren();
  if (!rows.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 5; td.className = 'empty'; td.textContent = 'هنوز کنشی ثبت نشده.';
    tr.append(td); body.append(tr); return;
  }
  const kinds = {theft: 'سرقت', sabotage: 'خرابکاری', attack: 'حمله', other: 'عملیات دیگر', heist: 'سرقت گروهی'};
  rows.forEach(row => {
    const tr = document.createElement('tr');
    const cells = [
      [new Date(row.at * 1000).toLocaleTimeString('fa-IR', {hour: '2-digit', minute: '2-digit'}), 'time'],
      [row.nickname || 'بازیکن ناشناس', 'player'],
      [kinds[row.kind] || row.kind || 'کنش', 'kind'],
      [row.success ? 'موفق' : 'ناموفق', row.success ? 'result-ok' : 'result-no'],
      [number.format(row.delta || 0), 'delta'],
    ];
    cells.forEach(([text, className]) => {
      const td = document.createElement('td');
      td.className = className; td.textContent = text; tr.append(td);
    });
    body.append(tr);
  });
}
function render(data) {
  const ready = data.database.ready;
  setDatabase(data.database.connected, ready);
  const m = data.metrics;
  setNumber('active-today', m.active_today, ready);
  setNumber('players-total', m.players_total, ready);
  setNumber('actions-24h', m.actions_24h, ready);
  document.querySelector('#win-rate').textContent = ready ? number.format(m.win_rate_7d) : '—';
  setNumber('neighborhoods', m.active_neighborhoods, ready);
  setNumber('jobs-24h', m.jobs_24h, ready);
  setNumber('missions-claimed', m.missions_claimed_today, ready);
  const providers = m.model_requests_today || [];
  const total = providers.reduce((sum, item) => sum + item.requests, 0);
  setNumber('llm-total', total, ready);
  const providerList = document.querySelector('#llm-providers');
  providerList.replaceChildren();
  if (!providers.length) {
    const span = document.createElement('span'); span.className = 'muted';
    span.textContent = ready ? 'امروز درخواستی از مدل ثبت نشده' : 'در انتظار دیتابیس';
    providerList.append(span);
  } else {
    providers.forEach(item => {
      const span = document.createElement('span'); span.className = 'provider-chip';
      span.textContent = `${item.provider} · ${number.format(item.requests)}`; providerList.append(span);
    });
  }
  drawChart(ready ? m.daily_active : []);
  renderActivity(ready ? m.activity : []);
  const notice = document.querySelector('#notice');
  if (!ready) {
    notice.textContent = data.database.connected
      ? 'دیتابیس باز شد، اما جدول‌های بات هنوز ساخته نشده‌اند. پس از اجرای بات، این صفحه خودکار داده‌ها را می‌خواند.'
      : 'فایل دیتابیس پیدا نشد. پنل را از پوشه‌ی پروژه اجرا کن یا مسیر درست را با DB_PATH تعیین کن؛ داده‌ی آزمایشی نمایش داده نمی‌شود.';
    notice.classList.remove('hidden');
  } else notice.classList.add('hidden');
  document.querySelector('#last-update').textContent = `به‌روزرسانی ${new Date(data.generated_at * 1000).toLocaleTimeString('fa-IR', {hour: '2-digit', minute: '2-digit', second: '2-digit'})}`;
  document.querySelector('#clock').textContent = new Date().toLocaleTimeString('fa-IR', {hour: '2-digit', minute: '2-digit', second: '2-digit'});
}
async function refresh() {
  if (!token) return showLogin();
  try {
    const response = await fetch('/api/metrics', {headers: {Authorization: `Bearer ${token}`}, cache: 'no-store'});
    if (response.status === 401) {
      token = ''; sessionStorage.removeItem('hergomesh-admin-token');
      return showLogin('توکن پذیرفته نشد؛ دوباره بررسی کن.');
    }
    if (!response.ok) throw new Error('پاسخ سرور ناموفق بود.');
    render(await response.json());
    showApp();
  } catch (error) {
    if (!app.classList.contains('hidden')) {
      const notice = document.querySelector('#notice');
      notice.textContent = `ارتباط با پنل قطع شد: ${error.message}`;
      notice.classList.remove('hidden');
    } else showLogin('ارتباط با سرور برقرار نشد.');
  }
}
form.addEventListener('submit', async event => {
  event.preventDefault();
  token = tokenField.value.trim();
  if (!token) return;
  await refresh();
  if (token && !app.classList.contains('hidden')) sessionStorage.setItem('hergomesh-admin-token', token);
});
document.querySelector('#refresh').addEventListener('click', refresh);
document.querySelector('#logout').addEventListener('click', () => {
  token = ''; sessionStorage.removeItem('hergomesh-admin-token'); showLogin();
});
if (token) refresh(); else showLogin();
timer = setInterval(refresh, 8000);
