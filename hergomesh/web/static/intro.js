/* The story of a new player, drawn over the page: tomorrow's headline, back to today, the bag on the
   bus and what the player does with it, then the city. It knows no rules: the choice goes to the game
   as the tap or the text that it is, and frame 5 shows what the game answered. */

import {esc, face, icon, npc, place} from './pixels.js';

const STRANGER = 'آقای کت‌وشلواری';
// the choices in the words of the game (texts.OPENING_BUTTONS); a test compares them
const WAYS = {run: '🏃 با کیف در می‌رم', mine: '🎭 می‌گم مال خودمه', write: '✍️ یه فکر دیگه دارم'};
const WAIT_BEFORE_LEAVING = 45000;  // then the player may go on without the answer
const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
const R = (x, y, w, h, c) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}"/>`;
const HOODS = [['hood', 'محله‌ی نارنج'], ['bazaar', 'بازارچه'], ['hood', 'محله‌ی پل'], ['jail', 'ته خط'], ['hood', 'محله‌ی گلاب'], ['cafe', 'سر میدون']];

/** `play(wish)` sends a tap or a text and gives its number, or 0 when it did not arrive. `refresh()`
    gives the state anew. Give every event of the city to `heard`. */
export function intro({name, saw, play, refresh, done}) {
  let run = 0;  // a frame that was left behind must not go on
  let waiting = null;  // {act, replies, end} of the choice that is with the game
  const root = Object.assign(document.createElement('div'), {id: 'intro'});
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-label', 'شروع بازی');
  root.innerHTML = '<div class="i-stage" aria-live="polite"></div><button type="button" class="i-skip">رد کن</button><div class="i-flash"></div>';
  document.getElementById('app').append(root);
  const stage = root.querySelector('.i-stage'), skip = root.querySelector('.i-skip');

  const buzz = style => { try { window.TelegramWebviewProxy?.postEvent('web_app_trigger_haptic_feedback', JSON.stringify({type: 'impact', impact_style: style})) } catch {} };
  const flash = () => { const f = root.querySelector('.i-flash'); f.classList.remove('on'); void f.offsetWidth; f.classList.add('on') };
  const add = html => { stage.insertAdjacentHTML('beforeend', html); return stage.lastElementChild };
  const say = (text, cls = 'i-big') => add(`<p class="i-up ${cls}">${text}</p>`);
  const quote = (text, cls = '') => { const p = say('', `i-text ${cls}`); p.textContent = text; return p };
  const button = (label, go, act = true) => {
    const b = add(`<div class="btns i-up"><button type="button" class="btn ${act ? 'act' : ''}"></button></div>`).firstElementChild;
    b.textContent = label;
    b.onclick = go;
    return b;
  };

  function enter(n) {
    const mine = ++run;
    stage.innerHTML = '';
    stage.scrollTop = 0;
    skip.hidden = n >= 4;
    skip.onclick = () => { saw(`intro:skip:${n}`); choose() };
    saw(`intro:${n}`);
    return {
      wait: ms => new Promise(go => setTimeout(() => { if (mine === run) go() }, ms)),
      alive: () => mine === run,
    };
  }

  function close() {
    run++;
    waiting = null;
    root.remove();
    done();
  }

  /* ---------- pictures ---------- */
  // the player's own face, with what the story puts on it drawn in the same grid
  function me(px, {shades, suit} = {}) {
    let art = face(name, px);
    if (shades) art = art.replace('</svg>', R(3, 7, 4, 2, '#000') + R(9, 7, 4, 2, '#000') + R(7, 7, 2, 1, '#000') + R(4, 7, 1, 1, '#fff') + R(10, 7, 1, 1, '#fff') + '</svg>');
    if (!suit) return art;
    const body = R(3, 0, 10, 8, '#1b1f2a') + R(1, 2, 14, 6, '#1b1f2a') + R(4, 1, 8, 7, '#2f3b63') + R(2, 3, 12, 5, '#2f3b63') + R(6, 0, 4, 5, '#fffdf3') + R(7, 1, 2, 6, '#c23b2a');
    return `<span class="i-who">${art}<svg width="${16 * px}" height="${8 * px}" viewBox="0 0 16 8">${body}</svg></span>`;
  }
  const inside = (drawn, x, y, w, h) => drawn.replace(/^<span class="av">|<\/span>$/g, '').replace(/<svg width="\d+" height="\d+"/, `<svg x="${x}" y="${y}" width="${w}" height="${h}"`);

  function bus({open, man} = {}) {
    let road = '';
    for (let i = 0; i < 9; i++) road += R(i * 24, 30 + (i % 3) * 4, 16, 30, ['#e8a06a', '#9cc5a8', '#c9b3d6'][i % 3]) + R(i * 24 + 4, 36 + (i % 3) * 4, 4, 5, '#ffe08a');
    let o = R(0, 0, 160, 150, '#19737a') + R(0, 0, 160, 8, '#0d4a50');
    o += `<svg x="10" y="16" width="140" height="56" viewBox="0 0 140 56">${R(0, 0, 140, 56, '#9fd9d6')}<g class="i-road">${road}</g>${man ? `<g class="i-man">${inside(npc(STRANGER), 52, 8, 36, 36)}</g>` : ''}</svg>`;
    for (const x of [8, 54, 100, 148]) o += R(x, 14, 4, 60, '#0d4a50');
    o += R(8, 72, 144, 4, '#0d4a50');
    for (const x of [6, 90]) o += R(x, 82, 64, 44, '#1b1f2a') + R(x + 2, 84, 60, 40, '#a92c3d') + R(x + 6, 88, 52, 6, '#c9505f');
    o += R(0, 122, 160, 12, '#7a1426') + R(0, 134, 160, 16, '#3b2f2a') + inside(face(name), 118, 88, 32, 28);
    let bag = R(30, 98, 18, 3, '#1b1f2a') + R(30, 101, 3, 6, '#1b1f2a') + R(45, 101, 3, 6, '#1b1f2a') + R(18, 106, 42, 26, '#1b1f2a') + R(20, 108, 38, 22, '#8a5a32') + R(20, 108, 38, 7, '#a8713f') + R(36, 113, 6, 6, '#f5ad27');
    if (open) bag = `<polygon points="39,108 6,62 74,62" fill="#ffe08a" opacity=".55"/>${bag}${R(22, 106, 34, 4, '#ffe08a')}${R(16, 100, 20, 5, '#a8713f')}`;
    o += `<g class="i-bag ${open ? '' : 'i-tick'}" role="button" aria-label="کیف" tabindex="${open ? -1 : 0}">${bag}</g>`;
    return `<div class="i-scene"><svg viewBox="0 0 160 150">${o}</svg></div>`;
  }

  /* ---------- the frames ---------- */
  const headline = () => `<b>${esc(name)}</b> شهرداری رو به یه توریست فروخت!`;
  const paper = (body, cls = '') => `<article class="i-paper ${cls}"><div class="i-mast">روزنامه‌ی هرگومش</div>${body}</article>`;

  async function title() {
    const f = enter(1);
    add(paper(`<h1>${headline()}</h1><div class="i-photo">${me(8, {shades: true})}<div class="i-stamp">شماره‌ی فردا</div></div><p>شهردار: «قیمتش خوب بود؟»</p><div class="i-lines"><i></i><i></i></div>`));
    await f.wait(900); buzz('heavy'); flash();
    await f.wait(3600);
    back();
  }
  async function back() {
    const f = enter(2);
    add(paper(`<h1>${headline()}</h1><div class="i-photo">${me(8, {shades: true})}</div>`, 'i-crumple'));
    await f.wait(1100);
    stage.innerHTML = '';
    say('ولی امروز هنوز هیچ‌کس تو رو نمی‌شناسه.');
    await f.wait(2600);
    ticking();
  }
  async function ticking() {
    const f = enter(3);
    add(bus());
    const bag = stage.querySelector('.i-bag');
    const open = () => { buzz('heavy'); choose() };
    bag.onclick = open;
    bag.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open() } };
    say('تیک... تاک...');
    await f.wait(1500);
    say('این کیف مال تو نیست.', 'i-text');
    say('بزن روش.', 'i-small i-late');
    for (let n = 0; f.alive(); n++) {
      if (n === 2) bag.setAttribute('class', 'i-bag i-hop');
      buzz('light');
      await f.wait(1000);
    }
  }

  function choose(answer) {
    enter(4);
    add(bus({open: true, man: true}));
    if (answer) quote(answer);
    say('آقاهه داره می‌رسه. چی‌کار می‌کنی؟');
    const choices = Object.entries(WAYS).map(([way, label]) => `<button type="button" class="btn ${way === 'write' ? 'act' : ''}" data-w="${way}">${label}</button>`).join('');
    const box = add(`<div class="btns i-up">${choices}<p class="i-small">هر چی بنویسی، همون می‌شه.</p></div>`);
    box.onclick = e => {
      const way = e.target.closest('button')?.dataset.w;
      if (way === 'write') write();
      else if (way) send({tap: `open:${way}`});
    };
  }
  function write(text = '') {
    enter(4);
    add(bus({open: true, man: true}));
    say('با کیف و آقای کت‌وشلواری چی‌کار می‌کنی؟ هرچی باشه!', 'i-text');
    const area = add('<textarea class="i-up" maxlength="2000" aria-label="چی‌کار می‌کنی" placeholder="مثلاً: کیف رو می‌ذارم رو سرم و خودم رو می‌زنم به خواب."></textarea>');
    area.value = text;
    button('همینو انجام بده', () => area.value.trim() ? send({say: area.value.trim()}) : area.focus());
    button('یا برگرد سر سه تا گزینه', () => choose(), false);
  }

  /** The choice goes to the game, and this frame waits for the answer. */
  async function send(wish) {
    saw(`intro:way:${wish.say ? 'write' : wish.tap.split(':')[1]}`);
    const f = enter(5);
    add(`<div class="i-up">${me(8)}</div>`);
    const note = say('...', 'i-text');
    const answer = new Promise(end => { waiting = {act: 0, early: [], replies: new Map(), note, end} });
    const mine = waiting;
    mine.act = await play(wish);
    if (!f.alive()) return;
    if (!mine.act) { waiting = null; return wish.say ? write(wish.say) : choose() }  // nothing arrived, nothing changed
    mine.early.splice(0).forEach(take);  // what came before the number of the request was known
    f.wait(WAIT_BEFORE_LEAVING).then(() => button('برو تو شهر، جوابش همون‌جا میاد', close, false));
    await answer;
    if (!f.alive()) return;
    waiting = null;
    const replies = [...mine.replies.values()], last = replies.at(-1);
    const buttons = replies.flatMap(r => r.buttons.flat());
    if (buttons.some(b => b.data.startsWith('open:'))) return choose(last.text);  // not allowed; the story waits
    let state;
    try { state = await refresh() } catch { return close() }
    if (!f.alive()) return;
    if (!replies.length) return state.opening ? choose() : close();  // refused; the page has shown why
    if (state.opening) return close();  // another goal: the job that it opened is in the talk
    // the game tells the whole story again, down to the choice; only what follows it is new here
    result(WAYS[wish.tap?.slice(5)] ? last.text.split(`\n\n${WAYS[wish.tap.slice(5)]}\n\n`).pop() : last.text, buttons);
  }

  function take(e) {
    if (e.act !== waiting.act) return;
    if (e.text !== undefined) {
      waiting.replies.set(e.id, e);
      waiting.note.textContent = e.text;
    }
    if (e.done) waiting.end();
  }

  async function result(story, buttons) {
    stage.innerHTML = '';
    stage.scrollTop = 0;
    add(`<div class="i-up">${me(8, {suit: true})}</div>`);
    quote(story);
    const mine = run;
    if (!still) for (let i = 0; i < 16; i++) root.insertAdjacentHTML('beforeend', `<span class="i-coin" style="left:${(i * 61) % 92 + 2}%;animation-delay:${(i % 6) * .11}s">${icon('coin', 3)}</span>`);
    setTimeout(() => root.querySelectorAll('.i-coin').forEach(c => c.remove()), 2400);
    buzz('medium');
    const next = buttons.find(b => /^(scene:|jobs$)/.test(b.data));
    setTimeout(() => { if (mine === run) button('خب، بعدش؟', () => record(next)) }, 900);
  }
  async function record(next) {
    const f = enter(6);
    await f.wait(350); flash(); buzz('medium');
    add(`<article class="i-file"><p class="i-big">پرونده‌ی تازه</p><div class="i-photo">${me(8, {suit: true})}</div><p class="i-big">${esc(name)}</p><p>سابقه: ندارد. (فعلاً)</p></article>`);
    await f.wait(3200);
    city(next);
  }
  async function city(next) {
    const f = enter(7);
    add(`<div class="i-streets">${HOODS.map(([kind, hood]) => place(kind, hood, 'گربه')).join('')}</div>`);
    say('یه شهر پر از آدم مثل تو.');
    await f.wait(2600);
    stage.innerHTML = '';
    const windows = [
      [`${face('کلاغ', 3)}<span class="i-hand">🤏</span>${face('موش', 3)}`, 'اینجا جیب همدیگه رو می‌زنن.'],
      [`${face('گرگ', 2)}${face('جغد', 2)}<span class="i-knife">🗡</span>${face('شغال', 2)}`, 'رفیقت ممکنه وسط کار بفروشدت.'],
      ['<span class="i-news">📰</span>', 'و ساعت ۹ شب، روزنامه همه‌چی رو لو می‌ده.'],
    ].map(([art, text]) => add(`<div class="i-win"><div class="i-faces">${art}</div><b>${text}</b></div>`));
    for (const w of windows) { await f.wait(500); w.classList.add('on'); buzz('light'); await f.wait(1700) }
    await f.wait(900);
    door(next);
  }
  function door(next) {
    enter(8);
    add(paper(`<div class="i-blank">؟</div><div class="i-photo">${me(6, {suit: true})}</div><div class="i-lines"><i></i><i></i></div>`));
    say('تیتر فردا هنوز خالیه.');
    button(next?.data.startsWith('scene:') ? '🍗 فعلاً بریم شام عروسی' : next?.text || 'بریم تو شهر', async () => {
      saw('intro:done');
      if (next) await play({tap: next.data});
      close();
    });
  }

  title();
  return {
    heard(e) {
      if (!waiting) return;
      if (waiting.act) take(e);
      else waiting.early.push(e);
    },
  };
}
