/* The page of the city. It knows no rules of the game: it shows /api/state, sends what the player
   taps or writes, and plays back what the game answers. Everything that a player or the model
   wrote goes through esc() or textContent. */

import {intro} from './intro.js';
import {die, esc, fa, face, icon, npc, place} from './pixels.js';

const $ = id => document.getElementById(id);
const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
const sleep = ms => new Promise(done => setTimeout(done, ms));
const TELLER = 'مش‌قربون';
const KIND = {theft: 'دزدی', sabotage: 'خراب‌کاری', attack: 'دعوا', heist: 'سرقت گروهی', other: 'یه کار عجیب'};
const THEMES = {kashi: ['کاشی', '#19737a'], anar: ['انار', '#a92c3d'], shab: ['شب', '#434d8c'], zaferan: ['زعفران', '#e0a92c'], banafsh: ['بنفشه', '#6b43a3']};
const NAV = [['city', 'شهر', 'city'], ['hoods', 'محله‌ها', 'hood'], ['play', 'بنویس', 'pen'], ['folk', 'آدم‌ها', 'folk'], ['me', 'من', 'me']];
const OF_CARD = /^(scout|gym|shop|go|drop|card|places|flag:.*|crewlook:.*)$/;  // the page has these buttons itself

/* ---------- Telegram around the page. No script from outside: these few calls are enough ---------- */
function tell(type, data = {}) {
  try {
    if (window.TelegramWebviewProxy) window.TelegramWebviewProxy.postEvent(type, JSON.stringify(data));
    else if (window.external && 'notify' in window.external) window.external.notify(JSON.stringify({eventType: type, eventData: data}));
    else if (parent !== window) parent.postMessage(JSON.stringify({eventType: type, eventData: data}), 'https://web.telegram.org');
  } catch {}
}
/* Telegram may show less of the page than its full height: a sheet that is not open to the top, a keyboard. */
function told(type, data) {
  if (type === 'viewport_changed' && data?.height > 0) document.documentElement.style.setProperty('--seen', `${data.height}px`);
}
window.TelegramGameProxy = {receiveEvent: told};  // the apps call one of these two
window.Telegram = {WebView: {receiveEvent: told}};
addEventListener('message', e => {  // Telegram in a browser
  if (e.source !== parent || e.origin !== 'https://web.telegram.org') return;
  try { const {eventType, eventData} = JSON.parse(e.data); told(eventType, eventData) } catch {}
});
const buzz = style => tell('web_app_trigger_haptic_feedback', {type: 'impact', impact_style: style});

/* What Telegram signed for this player. It stays in this tab, for when the page is loaded again. */
const ticket = (() => {
  const fresh = new URLSearchParams(location.hash.slice(1)).get('tgWebAppData');
  try {
    if (fresh) sessionStorage.setItem('ticket', fresh);
    return fresh || sessionStorage.getItem('ticket') || '';
  } catch { return fresh || '' }
})();

async function call(path, body, keepalive) {
  const reply = await fetch(path, {
    method: body ? 'POST' : 'GET', cache: 'no-store', keepalive,
    headers: {Authorization: `tma ${ticket}`}, body: body && JSON.stringify(body)})
    .catch(error => { throw Object.assign(error, {status: 0}) });  // no connection
  if (!reply.ok) throw Object.assign(new Error(`${path}: ${reply.status}`), {status: reply.status});
  return reply.json();
}

/* What was shown, for the owner's report. Losing one does no harm; `keepalive` lets the last one leave. */
const saw = what => { call('api/seen', {what}, true).catch(() => {}) };

/* ---------- what the page remembers ---------- */
let S = null;  // the last /api/state
let tab = 'city', stamp = 0, over = false, asked = 0;
const mine = new Map();  // the number of each thing that is running -> {key, quiet}
const said = new Map();  // message id -> its element in the talk
const log = Object.assign(document.createElement('div'), {id: 'log'});
log.setAttribute('aria-live', 'polite');
const top = Object.assign(document.createElement('div'), {id: 'top'});  // the job, or the offers
let opening = null;  // the intro of a new player, while it covers the page
let free = false;  // the player scrolls by hand, so do not pull the talk down
let hurry = false;  // a tap on the talk: do not tell it word by word

let hide;
function toast(text) {
  const box = $('toast');
  box.textContent = text;
  box.className = `on${tab === 'play' ? ' high' : ''}`;
  clearTimeout(hide);
  hide = setTimeout(() => box.classList.remove('on'), 2200 + text.length * 45);
}
const offline = text => { $('line').textContent = text || ''; $('line').hidden = !text };

function closed(status) {  // nothing can be played any more on this page
  over = true;
  $('dock').hidden = $('nav').hidden = true;
  $('intro')?.remove();
  const [title, text] = status === 403 ? ['در شهر به روت بسته‌ست', 'توی چت بات بنویس /start تا دلیلش رو ببینی.']
    : ticket ? ['این صفحه خیلی وقته بازه', 'ببندش و دوباره از توی ربات بازش کن. چیزی از بازیت گم نشده.']
      : ['شهر از توی تلگرام باز می‌شه', 'برو تو چت ربات هرگومش و دکمه‌ی «شهر» رو کنار جای نوشتن بزن.'];
  $('view').innerHTML = `<article class="card up"><h2>${title}</h2><p>${text}</p></article>`;
}

/* ---------- small pieces ---------- */
function ago(seconds) {
  if (seconds < 90) return 'همین الان';
  for (const [size, name] of [[86400, 'روز'], [3600, 'ساعت'], [60, 'دقیقه']])
    if (seconds >= size) return `${fa(Math.floor(seconds / size))} ${name} پیش`;
}
const left = seconds => seconds < 90 ? 'یه دقیقه' : seconds < 5400 ? `${fa(Math.round(seconds / 60))} دقیقه` : seconds < 172800 ? `${fa(Math.round(seconds / 3600))} ساعت` : `${fa(Math.round(seconds / 86400))} روز`;
const now = seconds => Math.max(0, seconds - (Date.now() - stamp) / 1000);  // of a time left in S
const coins = n => `${fa(n)} سکه`;
const stars = n => `<span class="row mid" style="gap:3px" role="img" aria-label="سختی ${fa(n)} از ۵">${icon('star', 1.5).repeat(n)}</span>`;
const box = on => `<span class="box ${on ? 'on' : ''}">${on ? icon('tick', 1.5) : ''}</span>`;
const kind = name => `<span class="pill mid">${KIND[name] || KIND.other}</span>`;
const buttons = (rows, id) => rows.length ? `<div class="btns">${rows.flat().filter((b, i, all) => all.findIndex(o => o.data === b.data) === i).map(b =>
  `<button class="btn ${/^(went|crack:|scene:|early:|all:|run$)/.test(b.data) ? 'act' : ''}" data-tap="${esc(b.data)}" ${id ? `data-id="${id}"` : ''}>${esc(b.text)}</button>`).join('')}</div>` : '';

const HERE = {jail: ['bad', 'زندان'], hospital: ['bad', 'بیمارستان'], safe: ['good', 'تازه‌وارد']};
const stuck = () => ['jail', 'hospital'].map(k => now(S.me[k]) > 0 ? `<article class="card"><div class="row"><span class="pill bad">${HERE[k][1]}</span><b class="grow">${left(now(S.me[k]))} دیگه آزادی</b></div>${k === 'jail' ? '<div class="btns"><button class="btn act" data-tap="escape">فرار کن</button><button class="btn" data-say="/me">تو سلول چی‌کار کنم؟</button></div>' : ''}</article>` : '').join('');

const alarm = a => a && now(a.left) > 0 ? `<article class="card up"><div class="row"><span class="pill bad">دارن به محل کارت می‌زنن!</span><span class="grow"></span><b>${left(now(a.left))}</b></div>
  <h3 style="margin-top:6px">${esc(a.title)}</h3><p>نگهبان رو کجا بذارم؟ اون‌جا که فوت و فنش رو بلدی، دو برابر اثر داره.</p>
  <div class="btns">${a.obstacles.map((o, i) => `<button class="btn ${o.fits ? 'act' : ''}" data-tap="guard:${a.job}:${i}">${esc(o.name)}</button>`).join('')}<button class="btn" data-tap="guard:${a.job}:-1">بی‌خیال، بذار بزنه</button></div></article>` : '';
const fight = f => f && now(f.left) > 0 ? `<article class="card up"><div class="row">${face(f.name, 2)}<div class="grow"><h3>${esc(f.name)} اومده سراغت!</h3><span class="mute">${esc(f.coming)}</span></div><b>${left(now(f.left))}</b></div>
  <div class="btns">${f.ways.map((w, i) => `<button class="btn ${i ? '' : 'act'}" data-tap="face:${f.id}:${w.way}">${esc(w.text)}، ${fa(w.points)} امتیاز</button>`).join('')}</div>
  <p class="mute">یا تو «بنویس» خودت بگو چطور جلوش وایمیستی؛ یه امتیاز بیشتر داره.</p></article>` : '';
const pursuit = p => p && now(p.left) > 0 ? `<article class="card up"><div class="row">${face(p.name, 2)}<div class="grow"><h3>${esc(p.name)} هنوز دور نشده!</h3><span class="mute">${coins(p.coins)} ازت برده</span></div><b>${left(now(p.left))}</b></div>
  <div class="btns"><button class="btn act" data-tap="pursue:${p.id}">برو دنبالش</button></div></article>` : '';
const strike = s => s ? `<article class="card"><div class="row">${face(s.name, 2)}<div class="grow"><h3>رفتی سراغ ${esc(s.name)}</h3><span class="mute">حداکثر ${left(now(s.left))} وقت داره جواب بده. تاس بعدش می‌افته.</span></div></div></article>` : '';
const clash = () => fight(S.fight) + pursuit(S.pursuit) + strike(S.strike);
const guard = w => `<article class="card"><h3>نگهبانت</h3><p class="mute">نباشی، اون جلوی حمله‌ها وایمیسته. دو تا وسیله هم می‌تونی بهش بدی؛ خرج نمی‌شن.</p>
  <div class="btns">${w.tools.map(t => `<button class="btn ${t.on ? 'act' : ''}" data-tap="post:${t.id}" data-quiet aria-pressed="${t.on}">${esc(t.name)}</button>`).join('')}</div>
  <div class="row"><span class="grow mid">${w.quiet ? 'الان موقع حمله ازت نمی‌پرسیم.' : 'موقع حمله اول از خودت می‌پرسیم.'}</span><button class="link" data-tap="quiet" data-quiet>${w.quiet ? 'دوباره خبرم کن' : 'مزاحمم نشو'}</button></div></article>`;
const duty = () => { const own = S.offices.some(o => o.mine); return `<hr><b>نقش‌ها</b>${S.offices.map(o => `<div class="ob"><div class="grow"><b>${esc(o.role)}</b><div class="${o.mine ? 'good' : 'mute'}">${o.mine ? `خودت، ${left(now(o.left))} دیگه` : o.holder ? esc(o.holder) : 'خالیه'}</div></div>${o.holder || own ? '' : `<button class="btn" data-sure="office:${o.id}">${coins(500)}</button>`}</div>`).join('')}
  <p class="mute">یه هفته مال توئه و روزی ${coins(100)} حقوق داره. اگه یکی بخواد به محل کارت بزنه، خبردار می‌شی.</p>` };

const scene = s => `<button class="card" data-tap="scene:${s.id}"><span class="row">${kind(s.kind)}${stars(s.tier)}<span class="grow"></span><b>${coins(s.reward)}</b></span><h3 style="margin-top:4px">${esc(s.title)}</h3><span class="mute">${esc(s.line)}</span></button>`;

function job(j) {
  const solved = j.obstacles.filter(o => o.way).length;
  return `<article class="card up"><div class="row">${kind(j.kind)}${stars(j.tier)}<span class="grow"></span><b>${j.frees ? 'جایزه: آزادی' : coins(j.reward)}</b></div>
   <h2 style="margin:6px 0 2px">${esc(j.title)}</h2><p>${esc(j.line)}</p><p class="mute">${esc(j.hood)}${j.wins ? `؛ تا حالا ${fa(j.wins)} بار انجام شده${j.closed ? ' و راه‌های قبلی رو بستن' : ''}.` : ''}</p>
   ${j.who ? `<hr><div class="row">${npc(j.who.name, 2)}<div><h3>${esc(j.who.name)}</h3><span class="mute">${esc(j.who.role)}</span></div></div>` : ''}
   ${j.raid ? `<hr><h3 class="bad">صاحب این‌جا بو برده!</h3><p>حداکثر ${left(now(j.raid.left))} وقت داره جلوت رو بگیره. تاس بعدش می‌افته.</p>` : ''}
   ${j.movable && S.hoods.length > 1 ? '<div class="btns"><button class="btn" data-tap="places">برم سراغ یه محله‌ی دیگه</button></div>' : ''}
   ${j.state === 'chase' ? `<hr><h3 class="bad">پلیس دنبالته! ${left(now(j.left))} وقت داری.</h3><p>بنویس چطور در می‌ری، یا فقط بدو.</p>` : `<hr>
   ${j.obstacles.map(o => `<div class="ob">${box(o.way)}<div><b>${esc(o.name)}</b><div class="${o.way ? 'good' : 'mute'}">${o.way ? esc(o.way) : 'هنوز راهی براش نداری'}</div>${o.closed.length ? `<div class="mute">دیگه جواب نمی‌ده: ${o.closed.map(esc).join('، ')}</div>` : ''}</div></div>`).join('')}
   ${j.more ? `<div class="ob"><span class="box">؟</span><span class="mute">یه چیز دیگه هم هست که هنوز ندیدی. شناسایی کن.</span></div>` : ''}
   ${j.crew ? `<div class="btns"><button class="btn" data-tap="${esc(j.crew.tap)}">${esc(j.crew.text)}</button></div>` : ''}
   ${j.secrets.length ? `<hr><b>چیزایی که فهمیدی</b>${j.secrets.map(s => `<p class="mid">${esc(s)}</p>`).join('')}` : ''}
   <hr><div class="row"><b class="grow">${solved === j.obstacles.length && !j.more ? 'برای همه‌ش راه داری. وقت اجراست!' : `از ${fa(j.obstacles.length)} مانعی که دیدی، ${solved ? `${fa(solved)} تا حله` : 'هیچ‌کدوم حل نیست'}`}</b></div>
   <div class="row"><button class="link" data-sure="drop">بی‌خیال این کار</button><span class="grow"></span><button class="link" data-sure="flag:${j.scene}">گزارش</button></div>`}</article>`;
}

const story = f => `<article class="card"><div class="row">${f.who ? face(f.who, 2) : npc(f.hood, 2)}<div class="grow"><h3>${esc(f.who || 'بچه‌های محله')}</h3><span class="mute">${esc(f.hood)}، ${ago(f.ago)}</span></div><span class="pill ${f.ok ? 'good' : 'bad'}">${f.ok ? f.coins > 0 ? coins(f.coins) : 'شد' : 'نشد'}</span></div>
  <p class="story" style="margin-top:8px">${esc(f.story)}</p><div class="row"><span class="mute grow">${KIND[f.kind] || KIND.other}</span><button class="link" data-sure="report:${f.id}" aria-label="گزارش این خبر">${icon('flag', 1.4)}</button></div></article>`;
const change = c => `<article class="card"><div class="row"><span class="pill mid">شهر یادشه</span><span class="grow"></span><span class="mute">${ago(c.ago)}</span></div>
  <h3 style="margin-top:6px">${esc(c.title)}</h3><p class="mute">${esc(c.hood)}، ${fa(c.wins)} بار انجام شده</p>
  ${c.closed.map(w => `<p>${w.secret ? `«${esc(w.way)}» دیگه جواب نمی‌ده.` : `برای «${esc(w.obstacle)}» دیگه «${esc(w.way)}» به کار نمیاد.`}</p>`).join('')}
  ${c.person ? `<p>${esc(c.old_person)} اخراج شد. حالا ${esc(c.role)} شده ${esc(c.person)}.</p>` : ''}${c.added ? `<p>یه مانع تازه هم گذاشتن: ${esc(c.added)}.</p>` : ''}</article>`;
const SQUARE = {g: ['var(--good)', 'درست'], y: ['var(--act)', 'نزدیک'], r: ['var(--bad)', 'غلط']};
const squares = marks => `<div class="row try" role="img" aria-label="${[...marks].map(m => SQUARE[m][1]).join('، ')}">${[...marks].map(m => `<i style="background:${SQUARE[m][0]}"></i>`).join('')}</div>`;
const daily = d => `<article class="card up"><div class="row"><span class="pill mid">نقشه‌ی روز، شماره‌ی ${fa(d.number)}</span><span class="grow"></span><span class="mute">${left(now(d.ends))} مونده</span></div>
  <h2 style="margin-top:6px">${esc(d.title)}</h2><p>${esc(d.line)}</p>${d.grid.map(squares).join('')}
  <p class="mute">${d.over ? d.solved ? `با ${fa(d.grid.length)} تلاش حلش کردی و ${coins(d.coins)} گرفتی.${d.streak > 1 ? ` ${fa(d.streak)} روز پشت سر هم!` : ''}` : 'این بار نشد. فردا یکی تازه میاد.'
    : d.grid.length ? `${fa(d.left)} تلاش دیگه داری.` : 'کل شهر امروز سر همین یه نقشه‌ست. سه بار می‌تونی امتحان کنی.'}${d.tried ? ` ${fa(d.winners)} نفر از ${fa(d.tried)} نفر تونستن.` : ''}</p>
  <div class="btns">${d.over ? `<button class="btn act" data-link="${esc(d.share)}">بفرست برای رفیقات</button><button class="btn" data-tap="daily">ببین چی شد</button>` : `<button class="btn act" data-tap="daily">${d.grid.length ? 'ادامه بده' : 'حلش کن'}، ${coins(d.pay)}</button>`}</div></article>`;
const newspaper = p => p ? `<button class="card" data-tap="paper"><span class="row"><span class="pill mid">روزنامه‌ی شب، شماره‌ی ${fa(p.number)}</span><span class="grow"></span><span class="mute">${ago(p.ago)}</span></span><span class="story head">${esc(p.head)}</span><span class="mute">بزن تا همه‌ش رو بخونی</span></button>` : '';
const EVENT = {trial: 'دادگاه محله', heist: 'سرقت گروهی', city: 'مسابقه‌ی شهر', case: 'کار کی بود؟'};
const event = e => `<article class="card"><div class="row"><span class="pill mid">${EVENT[e.kind] || 'خبر محله'}</span><span class="grow"></span><span class="mute">${left(now(e.left))} مونده</span></div><p class="story" style="margin-top:8px">${esc(e.text)}</p>${e.voted ? `<p class="good"><b>${e.kind === 'case' ? 'حدست ثبت شده.' : 'رأیت رو دادی.'}</b></p>` : ''}${buttons(e.buttons)}</article>`;

function street() {
  const hood = i => S.hoods[i] ? [['hood', S.hoods[i].name]] : [];
  const inmate = S.people.find(p => p.place === 'jail');
  return [['cafe', 'قهوه‌خونه'], ...hood(0), ['bazaar', 'بازار'], ['gym', 'باشگاه'], ...hood(1), ['jail', 'زندان'], ['clinic', 'بیمارستان'], ...hood(2), ...hood(3)]
    .map(([k, name]) => `<button data-place="${k}">${place(k, name, now(S.me.jail) > 0 ? S.me.name : inmate?.name)}<b>${esc(name)}</b></button>`).join('');
}
const names = place => S.people.filter(p => p.place === place).slice(0, 3).map(p => p.name).join('، ');
const PLACE = {
  cafe: () => $('news').scrollIntoView({behavior: still ? 'auto' : 'smooth'}),
  hood: () => show('hoods'),
  gym: () => act({tap: 'gym'}),
  bazaar: () => S.job?.state === 'open' ? act({tap: 'shop'}) : toast('بازار وقتی به درد می‌خوره که یه کار داشته باشی. اول بگو می‌خوای چی‌کار کنی.'),
  jail: () => now(S.me.jail) > 0 ? act({say: '/me'}) : toast(names('jail') ? `این تو: ${names('jail')}. از «آدم‌ها» می‌تونی آزادشون کنی.` : 'سلول‌ها خالیه. فعلاً!'),
  clinic: () => toast(names('hospital') ? `رو تخت‌ها: ${names('hospital')}.` : 'امروز تخت‌ها خالیه. عجیبه!')};

/* ---------- the screens ---------- */
const V = {
  city: () => `<div class="street" role="group" aria-label="خیابون شهر">${street()}</div>${clash()}${alarm(S.alarm)}${stuck()}
    ${S.job ? `<button class="card up" data-go="play"><span class="row">${S.job.state === 'chase' ? '<span class="pill bad">پلیس دنبالته</span>' : '<span class="pill mid">کار نیمه‌تموم تو</span>'}</span><h2 style="margin-top:6px">${esc(S.job.title)}</h2><span class="mute">بزن تا ادامه بدی</span></button>`
      : '<button class="card up" data-go="play"><h2>امروز می‌خوای چی‌کار کنی؟</h2><span class="mute">هرچی به ذهنت می‌رسه بنویس. شهر خودش جواب می‌ده.</span></button>'}
    ${daily(S.daily)}
    ${S.events.map(event).join('')}
    <div class="row" id="news"><h2 class="grow">تو شهر چه خبره؟</h2><span class="mute">از زبون ${TELLER}</span></div>
    ${newspaper(S.paper)}
    ${S.changes.map(change).join('')}
    ${S.news.map(story).join('') || '<p class="empty">هنوز هیچ‌کس کاری نکرده. اولین خبر شهر می‌تونه مال تو باشه.</p>'}`,

  hoods: () => `<h2>یه شهر، ${S.hoods.length > 1 ? `${fa(S.hoods.length)} تا محله` : 'یه محله'}</h2><p class="mute" style="margin-top:0">هر گروه تلگرام یه محله‌ست.</p>
    ${S.hoods.map(h => `<article class="card" style="padding:0"><div class="view"><div>${[0, 1, 2, 3].map(k => place('hood', h.name + (k || ''))).join('')}</div></div>
      <div style="padding:7px 11px 9px"><div class="row"><h2 class="grow">${esc(h.name)}</h2>${h.mine ? '<span class="pill good">محله‌ی تو</span>' : ''}</div>
      <p class="mute">${h.people ? `${fa(h.people)} نفر، رو هم ${coins(h.coins)}` : 'هنوز کسی این‌جا نیست'}${h.today ? `، ${fa(h.today)} ماجرا امروز` : ''}</p>
      ${h.faces.length ? `<hr><div class="row">${h.faces.map(n => face(n, 2)).join('')}</div>` : ''}${h.mine ? duty() : ''}</div></article>`).join('')}
    <button class="card up" data-group><h2>محله‌ی خودت رو بساز</h2><span class="mute">ربات رو بیار تو گروهت تا اسمش بیاد رو نقشه‌ی شهر.</span></button>`,

  folk: () => `<h2>آدم‌های شهر</h2>${S.people.map(p => `<button class="card row" data-tap="who:${p.id}">${face(p.name, 2)}<span class="grow"><h3>${esc(p.name)}</h3><span class="mute">${esc(p.hood)}، ${coins(p.coins)}</span></span>${p.place ? `<span class="pill ${HERE[p.place][0]}">${HERE[p.place][1]}</span>` : ''}</button>`).join('')
    || '<p class="empty">فعلاً فقط خودتی. به دوستات بگو بیان.</p>'}<div class="btns"><button class="btn" data-tap="top">پولدارترین‌ها</button></div>`,

  me: () => `<article class="card up"><div class="row">${face(S.me.name, 3)}<div><h2>${esc(S.me.name)}</h2><span class="mute">${esc(S.me.hood)}</span>
      <div class="row wrap" style="gap:6px">${icon('coin')}<b>${coins(S.me.coins)}</b>${icon('bolt')}<b>${fa(S.me.energy)} از ${fa(S.me.energy_max)}</b></div></div></div></article>${stuck()}
    <article class="card"><h3>کارهای امروز</h3>${S.missions.map(m => `<div class="ob">${box(m.progress)}<span class="grow">${esc(m.title)}</span>${m.progress && !m.claimed ? `<button class="btn act" data-tap="claim:${m.key}" data-quiet>${coins(m.reward)}، بگیر</button>` : `<b class="${m.claimed ? 'good' : ''}">${m.claimed ? 'گرفتی' : coins(m.reward)}</b>`}</div>`).join('')}</article>
    <article class="card"><h3>چی بلدی؟</h3>${S.me.skills.map(s => `<div class="row" style="margin-top:6px"><span style="width:38%">${esc(s.name)}</span><div class="bar grow" role="img" aria-label="${fa(s.level)} از ${fa(S.me.skill_max)}"><i style="width:${s.level / S.me.skill_max * 100}%;background:var(--mid)"></i></div><b style="width:18px;text-align:center">${fa(s.level)}</b></div>`).join('') || '<p class="mute">هنوز هیچی. برو باشگاه، روزی یه تمرین.</p>'}
      <hr><p><b>تو جیبت:</b> ${S.me.tools.map(esc).join('، ') || 'فقط یه مشت پرز'}</p><p><b>ضعفت، که فقط خودت می‌دونی:</b> ${esc(S.me.weakness)}</p>${S.me.officer ? `<p><b>مأمورت، ${esc(S.me.officer.name)}:</b> ${fa(S.me.officer.met)} بار هم رو دیدین. ${esc(S.me.officer.mood)}</p>` : ''}</article>
    ${guard(S.me.watch)}
    <article class="card"><h3>رنگ شهر</h3><p class="mute">شهر رو همون رنگی کن که دوست داری.</p><div class="btns">${Object.entries(THEMES).map(([k, [name, colour]]) => `<button class="btn ${S.me.theme === k ? 'act' : ''}" data-theme="${k}" aria-pressed="${S.me.theme === k}"><span class="sw" style="background:${colour}"></span>${name}</button>`).join('')}</div></article>
    <div class="btns"><button class="btn" data-tap="write:nick">عوض کردن اسم</button><button class="btn" data-say="/help">راهنما</button></div>`};

const offers = () => `${stuck()}<h2>امروز می‌خوای چی‌کار کنی؟</h2><p class="mute" style="margin-top:0">هرچی باشه، پایین بنویس: شهردار شدن، کشتی گرفتن، ساختن بهترین کبابی شهر…</p>
  ${log.childElementCount ? '' : `<h3>اگه چیزی به ذهنت نمیاد</h3>${S.offers.map(scene).join('')}`}`;

function moves() {
  const j = S.job, chase = j?.state === 'chase';
  const list = j?.raid ? [] : chase ? [['run', 'فقط بدو', 0, 1]] : j ? [['scout', 'شناسایی', 'scout'], ['gym', 'باشگاه', 'gym'], ['shop', 'بازار', 'shop'], ['go', 'اجرا', 0, 1]]
    : log.childElementCount && !S.me.fresh ? [['jobs', 'چند تا پیشنهاد بده']] : [];
  $('moves').innerHTML = list.map(([data, name, pic, main]) => `<button type="button" class="btn ${main ? 'act' : ''}" data-tap="${data}">${pic ? icon(pic, 1.6) : ''}${name}</button>`).join('');
  const plan = log.querySelector('[data-tap=went]'), open = log.querySelector('[data-tap^="open:"]');
  $('say').placeholder = asked ? 'اسم تازه‌ت' : S.fight && now(S.fight.left) > 0 ? 'چطور جلوش وایمیستی؟' : S.asked === 'daily' ? 'کل نقشه‌ی روز رو این‌جا بنویس' : chase ? 'چطور در می‌ری؟' : plan ? 'چطور از پسشون برمیای؟' : open ? 'یا خودت بنویس چی‌کار می‌کنی' : j ? 'یا قدم بعدیت رو بنویس' : 'مثلاً: می‌خوام شهردار بشم';
}

function render() {
  if (!S || over) return;
  document.documentElement.dataset.c = S.me.theme;
  $('coins').innerHTML = icon('coin') + fa(S.me.coins);
  $('energy').innerHTML = icon('bolt') + fa(S.me.energy);
  $('nav').innerHTML = NAV.map(([k, name, pic]) => {
    const here = tab === k ? 'aria-current="page"' : '';
    const news = k === 'play' && mine.size && tab !== k || k === 'me' && S.missions.some(m => m.progress && !m.claimed);
    return `<button class="${k === 'play' ? 'pen' : ''} ${news ? 'new' : ''}" data-go="${k}" ${here}>${icon(pic)}${name}</button>`;
  }).join('');
  $('dock').hidden = tab !== 'play';
  const view = $('view');
  if (tab !== 'play') {
    const y = view.scrollTop, x = view.querySelector('.street')?.scrollLeft;
    view.innerHTML = V[tab]();
    view.scrollTop = y;
    if (x) view.querySelector('.street')?.scrollTo(x, 0);
    return;
  }
  const before = top.isConnected ? top.offsetHeight : null, y = view.scrollTop;
  top.innerHTML = clash() + (S.job ? stuck() + job(S.job) : offers());
  if (!log.isConnected) view.replaceChildren(top, log);
  if (before !== null && y > before / 2) view.scrollTop = y + top.offsetHeight - before;  // what is read stays in place
  moves();
}

function show(name) {
  const same = tab === name;
  tab = name;
  $('toast').classList.remove('on');
  render();
  if (same) return;
  saw(`tab:${name}`);
  $('view').scrollTop = 0;
  if (name === 'play') { free = false; if (log.childElementCount) follow() }
}

/* ---------- the talk ---------- */
const look = () => { free = true; $('view').scrollTop = 0 };  // at the job card
const follow = () => { if (tab === 'play' && !free) $('view').scrollTop = $('view').scrollHeight };

function line(who, id) {
  const item = document.createElement('div');
  item.className = `say ${who === 'me' ? 'me' : ''}`;
  item.innerHTML = `${who === 'me' ? face(S.me.name, 2) : npc(TELLER, 2)}<div><div class="t"></div></div>`;
  if (id) said.set(id, item);
  log.append(item);
  while (log.childElementCount > 60) log.firstElementChild.remove();
  return item;
}

/** Write a text; a story comes word by word, and only the part that is new. */
async function write(item, text, tale) {
  const t = item.querySelector('.t'), old = t.textContent;
  if (!tale || still || hurry || document.hidden || tab !== 'play') { t.textContent = text; return }
  const start = text.startsWith(old) ? old.length : 0;
  const words = text.slice(start).match(/\s*\S+/g) || [], rest = document.createElement('i');
  let shown = text.slice(0, start);
  for (const word of words) {
    shown += word;
    rest.textContent = text.slice(shown.length);  // it holds its place, so nothing jumps
    t.replaceChildren(shown, rest);
    const next = rest.getClientRects()[0], view = $('view');
    if (!free && next && next.top > view.getBoundingClientRect().bottom - 40) view.scrollTop += 90;
    if (hurry || document.hidden) break;
    await sleep(/[.!؟:…]$/.test(word) ? 260 : 45);
  }
  t.textContent = text;
}

async function heard(e, old) {
  if (e.popup !== undefined) { if (!old) toast(e.popup); return }
  if (e.me !== undefined) { line('me').querySelector('.t').textContent = e.me; return follow() }
  if (e.die !== undefined) return rolled(e.die, old);
  if (e.text === undefined) return;
  if (mine.get(e.act)?.quiet) { toast(e.text.split('\n')[0]); return }
  const card = typeof e.note === 'string', text = card ? e.note.replace(/^👇/, '👆') : e.text;  // here the card is above the talk
  const rows = card ? e.buttons.map(row => row.filter(b => !OF_CARD.test(b.data))).filter(row => row.length) : e.buttons;
  let item = said.get(e.id);
  if (rows.length || card) log.querySelectorAll('.btns').forEach(b => b.remove());  // only the newest buttons count
  if (card && !text && !rows.length) {  // back to the card
    item?.remove();
    said.delete(e.id);
    if (!old) look();
    return;
  }
  if (!old && tab !== 'play') show('play');
  const waited = item && !item.dataset.tapped, dice = log.lastElementChild?.classList.contains('dice');
  item ??= line('city', e.id);
  delete item.dataset.tapped;
  follow();
  await write(item, text || S?.job?.title || '', !old && !card && (waited || dice) && text.length > 60);
  item.querySelector('.btns')?.remove();
  item.lastElementChild.insertAdjacentHTML('beforeend', buttons(rows, e.id));
  follow();
}

async function rolled(value, old) {
  let dice = log.lastElementChild;
  if (!dice?.classList.contains('dice') || dice.childElementCount > 1) {
    dice = Object.assign(document.createElement('div'), {className: 'dice'});
    log.append(dice);
  }
  const one = document.createElement('span');
  dice.append(one);
  for (let i = 0; i < 9 && !old && !still && !hurry && !document.hidden && tab === 'play'; i++) {
    one.innerHTML = die(1 + Math.floor(Math.random() * 6));
    follow();
    await sleep(70);
  }
  one.innerHTML = die(value);
  one.setAttribute('role', 'img');
  one.setAttribute('aria-label', `تاس ${fa(value)}`);
  if (!old) buzz('medium');
  follow();
}

/** Three dots while the city works on something. */
function dots() {
  document.getElementById('dots')?.remove();
  if ([...mine.values()].every(a => a.quiet)) return;
  const item = Object.assign(document.createElement('div'), {id: 'dots', className: 'dots'});
  item.setAttribute('role', 'img');
  item.setAttribute('aria-label', 'شهر داره جواب می‌ده');
  item.innerHTML = '<b></b><b></b><b></b>';
  log.after(item);
  follow();
}

/* ---------- to the game and back ---------- */
async function act(wish, quiet) {
  const key = JSON.stringify(wish);
  if (over || [...mine.values()].some(a => a.key === key)) return false;  // a double tap
  const number = 1 + Math.floor(Math.random() * 2 ** 50);
  mine.set(number, {key, quiet});
  free = hurry = false;
  asked = wish.tap === 'write:nick' ? 1 : 0;
  buzz('light');
  dots();
  try {
    await call('api/do', {...wish, act: number});
    return number;
  } catch (error) {
    mine.delete(number);
    dots();
    if (error.status === 401 || error.status === 403) closed(error.status);
    else toast(error.status === 429 ? 'یکی‌یکی! بذار جواب قبلی بیاد.' : error.status ? 'این رو نفهمیدم. یه جور دیگه بگو.' : 'به شهر وصل نیستی، پس این یکی نرسید. دوباره بزن.');
    return false;
  }
}

async function refresh() {
  const was = S?.job?.scene;
  S = await call('api/state');
  stamp = Date.now();
  render();
  if (tab === 'play' && S.job && S.job.scene !== was) look();
}

function restarted() {  // the bot started again: its numbers begin anew, and nothing is running
  said.clear();
  mine.clear();
  log.querySelectorAll('.btns').forEach(b => b.remove());
  dots();
}

async function listen(after) {
  const seen = after;  // up to here it is what was said before the page opened
  let first = true, tries = 0;
  after = 0;
  while (!over) {
    try {
      if (tries) {  // the line was down: look first, because the next news can take a while
        await refresh();
        if (S.last < after) { restarted(); after = 0 }
        offline();
        tries = 0;
      }
      const news = await call(`api/events?after=${after}`);
      if (!first && news.last < after) restarted();
      for (const e of news.events) {
        const old = first && e.n <= seen;
        after = e.n;
        opening?.heard(e);
        await heard(e, old);
        if (e.done) { mine.delete(e.act); dots() }
      }
      after = news.last;
      hurry = false;
      if (first || news.events.length) { first = false; await refresh(); follow() }
    } catch (error) {
      if (error.status === 401 || error.status === 403) return closed(error.status);
      if (error.status === 0 || error.status >= 500) offline('ارتباط با شهر قطع شد. دارم دوباره وصل می‌شم…');
      else console.error(error);  // a mistake of this page: go on with the next event
      await sleep(Math.min(15000, 1000 * 2 ** tries++));
    }
  }
}

/* ---------- hands ---------- */
document.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b) { if (e.target.closest('#log')) hurry = true; return }
  const D = b.dataset;
  if (!S || over) return;
  if (D.go) { asked = 0; show(D.go) }
  else if (D.place) { saw(`place:${D.place}`); PLACE[D.place]() }
  else if (D.group !== undefined) { saw('group'); tell('web_app_open_tg_link', {path_full: `/${S.bot}?startgroup=city`}) }
  else if (D.link) { saw('link'); tell('web_app_open_tg_link', {path_full: D.link}) }
  else if (D.theme) {
    const was = S.me.theme;
    saw(`theme:${D.theme}`);
    S.me.theme = D.theme;
    render();
    try { await call('api/theme', {theme: D.theme}) } catch { S.me.theme = was; render(); toast('رنگ عوض نشد. یه بار دیگه بزن.') }
  } else if (D.sure) {  // asks once more, because this cannot be undone
    b.textContent = 'مطمئنی؟ دوباره بزن';
    b.dataset.tap = D.sure;
    delete b.dataset.sure;
  } else if (D.say) act({say: D.say});
  else if (D.tap) {
    const id = +D.id || undefined, item = said.get(id);
    if (item) item.dataset.tapped = 1;
    b.classList.add('down');
    if (!await act(id ? {tap: D.tap, id} : {tap: D.tap}, D.quiet !== undefined)) b.classList.remove('down');
  }
});

const input = $('say');
$('send').addEventListener('mousedown', e => e.preventDefault());  // the box keeps the focus, so the button does not move under the finger
new ResizeObserver(() => { if (log.childElementCount) follow() }).observe($('view'));  // the keyboard opens: the last words stay in sight
const grow = () => { input.style.height = 'auto'; input.style.height = `${input.scrollHeight}px` };
input.addEventListener('input', grow);
input.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('dock').requestSubmit() } });
$('dock').addEventListener('submit', async e => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return toast('یه چیزی بنویس.');
  input.value = '';
  grow();
  if (matchMedia('(pointer:coarse)').matches) input.blur();  // the keyboard makes room for the answer
  if (!await act({say: text}) && !input.value) { input.value = text; grow() }  // what was written is not lost
});
for (const type of ['wheel', 'touchmove']) $('view').addEventListener(type, () => {
  const v = $('view');
  free = v.scrollHeight - v.scrollTop - v.clientHeight > 60;
}, {passive: true});
document.addEventListener('visibilitychange', () => {
  if (!S || over) return;
  saw(document.hidden ? 'hide' : 'back');
  if (!document.hidden) refresh().catch(() => {});
});
setInterval(() => { if (!document.hidden && S && !over && !mine.size) refresh().catch(() => {}) }, 30000);

/* ---------- the door ---------- */
(async () => {
  tell('web_app_ready');
  tell('web_app_expand');
  tell('web_app_request_viewport');
  tell('web_app_setup_swipe_behavior', {allow_vertical_swipe: false});  // a scroll must not close the page
  if (!ticket) return closed(401);
  for (let tries = 0; !S && !over; tries++) {
    try { await refresh(); offline() } catch (error) {
      if (error.status === 401 || error.status === 403) return closed(error.status);
      offline('شهر جواب نمی‌ده. دارم دوباره امتحان می‌کنم…');
      await sleep(Math.min(15000, 1000 * 2 ** tries));
    }
  }
  saw('open');
  const style = getComputedStyle(document.documentElement);
  tell('web_app_set_header_color', {color: style.getPropertyValue('--bar').trim()});
  tell('web_app_set_background_color', {color: style.getPropertyValue('--page').trim()});
  S.busy.forEach(number => mine.set(number, {key: ''}));
  if (S.me.fresh || S.busy.length) show('play');
  dots();
  const greet = S.me.fresh && !S.intro && !S.last && !S.busy.length;
  if (S.intro) opening = intro({name: S.me.name, saw, play: act, refresh: async () => { await refresh(); return S },
                              done: () => { opening = null; show('play'); follow() }});
  listen(S.last);
  if (greet) act({say: '/start'});
})();
