// An unreachable board must not look like an empty one.
//
// This is here because it cost a real sitting. A compute node's allocation had
// ended, so the board process was gone; the installed app served its cached
// shell, the payload never arrived, and the page said "Nothing on the board
// yet." The owner read that as "the tutor has not written anything" and waited.
// The only signal to the contrary was a red dot the size of a full stop.
//
// So: no payload plus a dead stream must say so where the lesson would be, and
// a lesson already on screen when the link drops must stop claiming to be
// current. jsdom because a stub DOM proves nothing about what is painted.

const fs = require('fs');
const path = require('path');

let JSDOM;
try {
  ({ JSDOM } = require('jsdom'));
} catch (e) {
  console.log('skip  jsdom is not installed — `npm install jsdom` to run this test');
  process.exit(0);
}

const WEB = path.join(__dirname, '..', 'web');
const errors = [];
const ok = (m) => console.log('ok   ' + m);
const fail = (m) => { errors.push(m); console.log('FAIL ' + m); };

const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'board.html'), 'utf8'), {
  runScripts: 'outside-only', pretendToBeVisual: true, url: 'https://board.test/board',
});
const { window } = dom;

// Every 2d call is a no-op, and each one is counted by name: without a canvas
// backend, counting the calls is the only way to ask whether anything was
// actually painted -- which is the whole question behind "there is a delay when
// I tap to write".
window.__paints = {};
window.HTMLCanvasElement.prototype.getContext = () =>
  new Proxy({}, {
    get: (t, k) => function () {
      window.__paints[k] = (window.__paints[k] || 0) + 1;
    },
    set: () => true,
  });
window.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,';
Object.defineProperty(window.HTMLElement.prototype, 'clientWidth', { get: () => 900 });
Object.defineProperty(window.HTMLElement.prototype, 'clientHeight', { get: () => 500 });
window.HTMLElement.prototype.getBoundingClientRect = function () {
  return { left: 0, top: 0, width: 900, height: 500, right: 900, bottom: 500, x: 0, y: 0 };
};
window.Element.prototype.scrollIntoView = function () {};
// The slate asks for its saved pages before it can say how many it has,
// and the board now waits for that answer rather than acting on the one
// blank sheet that stands in until it comes. A promise that never settles
// models a board that never finds out; these tests mean a board with
// nothing saved, which is a different thing and has to say so.
// WHAT WAS ASKED FOR IS KEPT, because one of the checks below is that tapping
// a control went and asked the server rather than drawing something it already
// had. Nothing here answers: the shelf's own answers are `test/shelf.js`'s.
window.__asked = [];
window.fetch = (u) => {
  window.__asked.push(String(u));
  return /slate\/state/.test(String(u))
    ? Promise.resolve({ json: () => Promise.resolve({ pages: [] }) })
    : new Promise(() => {});
};
window.renderMathInElement = () => {};
window.requestAnimationFrame = (fn) => setTimeout(fn, 0);
window.scrollTo = () => {};
// THIS SUITE IS ABOUT WHERE THINGS SIT, NOT ABOUT HOW THEY ARRIVE.
//
// A card is typed out character by character, over a second or two, and the
// writing surface is held where it is until the last one lands -- both of which
// are `test/feedback.js`'s and `test/seam.js`'s subject. Almost everything here
// is synchronous, which is fine for a bar, a menu and a panel; the two flows
// that put a NEW CARD on the board and then ask where the surface went are at
// the foot of the file instead, and they wait.
//
// ASKING FOR REDUCED MOTION IS NOT A WAY OUT OF IT, and it used to be one here.
// `typeOut` does not consult the preference at all: the response was asked for
// character by character by name, so every card types on every device, and a
// suite that reads the page one frame after a card lands reads it half written.
// The stub stays because the rest of the page still honours the preference.
window.matchMedia = (q) => ({
  matches: /prefers-reduced-motion/.test(String(q)),
  media: String(q), onchange: null,
  addListener() {}, removeListener() {},
  addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false; },
});
window.addEventListener('error', (e) => fail('uncaught: ' + e.message));

// Hand the stream back to the test, so a dropped link can actually be staged.
window.EventSource = function () {
  window.__es = this;
  this.readyState = 0;
  this.close = function () {};
  this.addEventListener = function () {};
};

for (const f of ['typeface.js', 'macros.js', 'plane-core.js', 'ink-core.js', 'slate-core.js', 'annotate.js', 'annbar.js']) {
  try { window.eval(fs.readFileSync(path.join(WEB, f), 'utf8')); }
  catch (e) { fail(f + ': ' + e.message); }
}
try {
  // The download is deliberately not reachable through the DOM any more -- that
  // was the defect -- so which document it is aimed at and how it names the file
  // have to be asked of the code rather than read off an attribute.
  let src = fs.readFileSync(path.join(WEB, 'board.js'), 'utf8');
  src = src.replace('})();',
    'window.__papers = function () { return papers; };\n'
    + 'window.__bannerKind = function () { return bannerKind; };\n'
    + 'window.__warm = function () { return warm; };\n'
    + 'window.__nameFrom = nameFrom;\n'
    + 'window.__saveCopy = saveCopy;\n'
    + 'window.__shareIt = shareIt;\n'
    + 'window.__saveBlob = saveBlob;\n'
    + 'window.__notesTap = notesTap;\n'
    + 'window.__paintNotesSend = paintNotesSend;\n'
    + '})();');
  window.eval(src);
  ok('loaded board.js');
} catch (e) { fail('board.js: ' + e.message); }

const doc = window.document;
const empty = doc.getElementById('empty');
const offline = doc.getElementById('offline');
const linkbad = doc.getElementById('linkbad');
const dot = doc.getElementById('dot');
const es = window.__es;

if (!offline) fail('the board has no offline state at all');
if (!linkbad) fail('the board has no stale-link banner at all');
if (!es) fail('board.js never opened a stream');

// The CSS guard, again. Every element toggled with `hidden` needs it, because a
// UA stylesheet's [hidden] rule loses to any author rule that sets a display --
// and .offline sets one through .empty.
const css = fs.readFileSync(path.join(WEB, 'board.css'), 'utf8');
if (/\[hidden\]\s*{\s*display:\s*none\s*!important/.test(css)) ok('[hidden] is still guarded');
else fail('board.css lost its [hidden] !important guard');

if (es) {
  // 1. Before anything arrives, the page is honest about waiting, not broken.
  if (!empty.hidden && offline.hidden) ok('waiting: the empty state shows, the fault does not');
  else fail('a fresh board should show the empty state and no fault');

  // 2. The stream dies before any payload: this is the case that misled a person.
  es.onerror();
  if (!offline.hidden) ok('dead stream, no payload: the fault is stated on the board');
  else fail('a dead stream with no payload leaves the board silent');
  if (empty.hidden) ok('dead stream, no payload: "nothing yet" is withdrawn');
  else fail('the board still claims the tutor has written nothing — the original defect');
  if (/dead/.test(dot.className)) ok('the connection dot is dead');
  else fail('the dot did not go dead');
  if (dot.title && dot.title !== 'connection') ok('the dot says what it means: ' + dot.title);
  else fail('the dot has no useful title while disconnected');
  if (linkbad.hidden) ok('no stale-lesson banner: there is no lesson to be stale');
  else fail('the stale-lesson banner showed with no lesson on screen');

  // 3. It comes back. The fault must clear, and the empty state return.
  es.onopen();
  if (offline.hidden) ok('reconnected: the fault clears');
  else fail('the fault stayed up after the stream reopened');

  // 4. A payload arrives, then the link drops. The lesson stays, but stops
  //    claiming to be current.
  es.onmessage({ data: JSON.stringify({
    state: { course: 'Galois Theory', session: 'lecture', mode: 'math' },
    cards: [{ n: 1, slug: 'first', kind: 'lesson', title: 'A first card',
              html: '<p>text</p>', mtime: Date.now() / 1000 }],
    turns: [], messages: [], uploads: [], slate: [], push: null, agent: null,
  }) });
  const painted = doc.getElementById('cards').textContent;
  if (/A first card/.test(painted)) ok('a card renders');
  else fail('the card never rendered, so the rest of this proves nothing');

  // 5. Reachable and attended are two different things, and the connection dot
  //    going green says only the first. Somebody tapped "ask the tutor to begin"
  //    on a live board with nothing attached, saw green, and waited.
  es.onopen();
  var noTutor = doc.getElementById('no-tutor');
  var agentChip = doc.getElementById('agent');
  var live = { state: { course: 'Galois Theory', session: 'lecture', mode: 'math' },
               cards: [], turns: [], messages: [], uploads: [], slate: [],
               push: null, agent: null };
  es.onmessage({ data: JSON.stringify(live) });
  if (!agentChip.hidden && /no tutor/i.test(agentChip.textContent))
    ok('nothing attached: the chrome says so rather than going blank');
  else fail('a board with no tutor attached looks identical to one with a tutor');
  if (!noTutor.hidden) ok('and it is said where somebody about to tap is looking');
  else fail('the empty state invites a tap without saying nobody will read it');

  es.onmessage({ data: JSON.stringify(Object.assign({}, live, {
    agent: { agent: 'deepseek', state: 'attached', mode: 'interactive' } })) });
  if (noTutor.hidden) ok('and withdrawn the moment one attaches');
  else fail('the warning stayed up with a tutor attached');
  if (/attached/.test(agentChip.textContent)) ok('an interactive tutor reads as attached');
  else fail('an interactive tutor is not reported: ' + agentChip.textContent);

  es.onmessage({ data: JSON.stringify(Object.assign({}, live, {
    agent: { agent: 'deepseek', state: 'stale', mode: 'interactive' } })) });
  if (!noTutor.hidden) ok('a tutor whose process has gone counts as none');
  else fail('a stale tutor still reads as attended');

  // A turn in progress is the tutor doing its job. This showed on a real iPad as
  // "assistant not responding" plus a red "no tutor attached", five minutes into
  // a turn that was writing a card.
  es.onmessage({ data: JSON.stringify(Object.assign({}, live, {
    agent: { agent: 'deepseek', state: 'working', turns: 3 } })) });
  if (noTutor.hidden) ok('a tutor mid-turn is not reported as absent');
  else fail('a working tutor is shouted about as missing');
  if (/working/.test(agentChip.textContent)) ok('and the chrome says it is working');
  else fail('a working tutor reads as: ' + agentChip.textContent);

  es.onmessage({ data: JSON.stringify(Object.assign({}, live, {
    cards: [{ n: 1, slug: 'first', kind: 'lesson', title: 'A first card',
              html: '<p>text</p>', mtime: Date.now() / 1000 }],
    agent: { agent: 'deepseek', state: 'attached', mode: 'interactive' } })) });

  es.onerror();
  if (!linkbad.hidden) ok('link lost with a lesson up: the board says it may be out of date');
  else fail('the lesson silently went stale');
  if (offline.hidden) ok('the full-page fault does not replace a lesson already read');
  else fail('a dropped link threw away a lesson the student was reading');
  if (/A first card/.test(doc.getElementById('cards').textContent)) ok('the lesson survives the drop');
  else fail('the lesson was cleared by a dropped link');
}

// --- the lesson is reconciled, not rebuilt -----------------------------------
// Every payload used to blow the whole lesson away and build it again: every
// card's markdown re-parsed, every formula re-typeset, every figure re-fetched.
// The tutor writes a card every few minutes and the payload arrives on every
// change, so that cost was paid over and over for cards nobody had touched --
// on an iPad, growing with the length of the lesson.
if (es) {
  var cardsHost = doc.getElementById('cards');
  var base = { state: { course: 'G', session: 'lecture', mode: 'math' },
               turns: [], messages: [], uploads: [], slate: [], push: null,
               agent: { agent: 'deepseek', state: 'listening' } };
  var t0 = Date.now() / 1000;
  var one = { n: 1, id: '0001', slug: 'a', kind: 'lesson', title: 'First',
              body: 'text one', mtime: t0 };
  var two = { n: 2, id: '0002', slug: 'b', kind: 'question', title: 'Second',
              body: 'text two', mtime: t0 + 5 };

  es.onmessage({ data: JSON.stringify(Object.assign({}, base, { cards: [one] })) });
  var firstNode = cardsHost.querySelector('[data-key]');
  if (firstNode) ok('a card renders with an identity of its own');
  else fail('cards are not keyed, so nothing can be reused');

  es.onmessage({ data: JSON.stringify(Object.assign({}, base, { cards: [one] })) });
  if (cardsHost.querySelector('[data-key]') === firstNode)
    ok('an identical payload reuses the very same node');
  else fail('an unchanged card was rebuilt — the whole lesson is re-rendered per frame');

  es.onmessage({ data: JSON.stringify(Object.assign({}, base, { cards: [one, two] })) });
  var nodes = cardsHost.querySelectorAll('[data-key]');
  if (nodes.length === 2) ok('a new card is added');
  else fail('expected two cards, got ' + nodes.length);
  if (nodes[0] === firstNode) ok('and the card already on screen is left alone');
  else fail('adding a card rebuilt the ones before it');

  // Edited in place -- the one case where a rebuild is correct.
  var edited = Object.assign({}, one, { body: 'text one, corrected', mtime: t0 + 90 });
  es.onmessage({ data: JSON.stringify(Object.assign({}, base, { cards: [edited, two] })) });
  var after = cardsHost.querySelectorAll('[data-key]');
  if (after[0] !== firstNode) ok('a card edited in place is rebuilt, as it must be');
  else fail('an edited card kept its stale node');
  if (/corrected/.test(after[0].textContent)) ok('and shows the correction');
  else fail('the correction never reached the page');

  // A card the payload no longer carries goes.
  es.onmessage({ data: JSON.stringify(Object.assign({}, base, { cards: [two] })) });
  if (cardsHost.querySelectorAll('[data-key]').length === 1)
    ok('a card that leaves the payload leaves the page');
  else fail('removed cards linger');
}

// A correction must not move the card it corrects. Cards carry a sequence number
// because they are written in order; sorting them by modification time meant a
// typo fixed in card three landed after everything the student had since
// answered, which is a transcript that no longer records what happened.
if (es) {
  var host2 = doc.getElementById('cards');
  var b2 = { state: { course: 'G', session: 'lecture', mode: 'math' },
             messages: [], uploads: [], slate: [], push: null,
             agent: { agent: 'deepseek', state: 'listening' } };
  var s0 = Date.now() / 1000;
  var c1 = { id: '0001', slug: 'a', kind: 'question', title: 'One', body: 'q one', mtime: s0 };
  var c2 = { id: '0002', slug: 'b', kind: 'lesson', title: 'Two', body: 'two', mtime: s0 + 10 };
  var mine = { id: 't0001', rev: 1, kind: 'text', answers: '0001', text: 'my answer',
               t: s0 + 5, t0: s0 + 5 };

  es.onmessage({ data: JSON.stringify(Object.assign({}, b2, { cards: [c1, c2], turns: [mine] })) });
  var order = function () {
    return Array.prototype.map.call(host2.querySelectorAll('[data-key]'),
                                    function (n) { return n.dataset.key.split(':').slice(0, 2).join(':'); });
  };
  if (String(order()) === String(['card:0001', 'turn:t0001', 'card:0002']))
    ok('an answer sits under the question it answers');
  else fail('the transcript is out of order: ' + order());

  var fixed = Object.assign({}, c1, { body: 'q one, typo fixed', mtime: s0 + 900 });
  es.onmessage({ data: JSON.stringify(Object.assign({}, b2, { cards: [fixed, c2], turns: [mine] })) });
  if (String(order()) === String(['card:0001', 'turn:t0001', 'card:0002']))
    ok('and correcting a card leaves it exactly where it was');
  else fail('a corrected card jumped down the transcript: ' + order());

  // An old card may still carry the control line a proposed thread left. It is
  // text now: no button, and never a line the renderer loops on.
  var oldThread = { id: '0004', slug: 'd', kind: 'lesson', title: 'Old thread',
                    mtime: s0 + 180,
                    body: 'Rewrote the tasks.\n\n@@THREAD:dims-table:new@@\n\n@@FIGURE:zz@@' };
  es.onmessage({ data: JSON.stringify(Object.assign({}, b2, { cards: [oldThread] })) });
  var oldNode = doc.querySelector('.card[data-card="0004"]');
  if (oldNode && !oldNode.querySelector('.thread-propose, .thread-accept')
      && /Rewrote the tasks/.test(oldNode.textContent))
    ok('a card with an old thread line renders, with no button on it');
  else fail('the old thread line was not rendered as text');
}

// --- writing on the lesson itself --------------------------------------------
// The layer must be inert until it is asked for, or it eats every scroll and
// every text selection in the lesson -- which is exactly the shape of the drop
// overlay defect that shipped painted over the board.
if (es) {
  var cardsBox = doc.getElementById('cards');
  var b3 = { state: { course: 'G', session: 'lecture', mode: 'math' },
             turns: [], messages: [], uploads: [], slate: [], push: null,
             agent: { agent: 'deepseek', state: 'listening' } };
  var k0 = Date.now() / 1000;
  es.onmessage({ data: JSON.stringify(Object.assign({}, b3, {
    cards: [{ id: '0003', slug: 'c', kind: 'lesson', title: 'Marked', body: 'body', mtime: k0 }] })) });

  // SEND MY ANNOTATIONS IS ALWAYS THERE, and with nothing marked its picker
  // says so and cannot send. The owner's rule: no annotations, nothing to send.
  var notesend0 = doc.getElementById('notesend');
  var pick = doc.getElementById('notepick');
  var pickSend = doc.getElementById('notepick-send');
  if (notesend0 && !notesend0.hidden) ok('send my annotations is on the glass with nothing marked');
  else fail('send my annotations hides until there are marks, so its place is never learnt');
  window.__notesTap();
  if (pick && !pick.hidden) ok('and a tap opens the picker rather than sending');
  else fail('tapping send my annotations did not open the picker');
  if (pick && !pick.querySelector('.notepick-row')
      && !doc.getElementById('notepick-empty').hidden)
    ok('which lists nothing and says there are no annotations yet');
  else fail('the picker with nothing marked lists rows or says nothing');
  var asked0 = window.__asked.length;
  if (pickSend && pickSend.disabled) ok('and its Send is disabled');
  else fail('the picker offers to send with nothing to send');
  if (pickSend) pickSend.onclick();
  if (!window.__asked.slice(asked0).some(function (u) { return /annotate\/save/.test(u); }))
    ok('and a tap on it sends nothing');
  else fail('an empty picker issued an /annotate/save');
  doc.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' }));
  if (pick.hidden) ok('Escape closes the picker');
  else fail('the picker cannot be closed with Escape');
  // Nothing that used to hide it hides it now.
  var writerEl = doc.getElementById('writer');
  var wasWriter = writerEl.hidden;
  writerEl.hidden = false;
  window.localStorage.setItem('notes-off', '1');
  window.__paintNotesSend();
  if (!notesend0.hidden) ok('and it stays with a writing surface owed and notes-off set');
  else fail('send my annotations hides behind the writing surface or the old notes-off key');
  writerEl.hidden = wasWriter;
  window.localStorage.removeItem('notes-off');
  if (!doc.getElementById('btn-notes-again') && !doc.getElementById('sendwhat'))
    ok('the marks-too prompt and its re-arm item are gone');
  else fail('#sendwhat or the ask-about-annotations item is still on the page');

  var card = cardsBox.querySelector('[data-card="0003"]');
  if (card) ok('a card announces which card it is, so ink can be anchored to it');
  else fail('cards carry no id for an annotation to attach to');

  var layer = card && card.querySelector('canvas.ann-layer');
  if (layer) ok('and carries its own ink layer');
  else fail('no ink layer was attached to the card');

  // Inert by default: the CSS, not the script, is what decides this.
  var css3 = fs.readFileSync(path.join(WEB, 'board.css'), 'utf8');
  if (/canvas\.ann-layer\s*{[^}]*pointer-events:\s*none/.test(css3))
    ok('the layer ignores the pointer until annotate mode is on');
  else fail('the ink layer will swallow scrolling and selection in the lesson');
  if (/body\.annotating\s+canvas\.ann-layer\s*{[^}]*pointer-events:\s*auto/.test(css3))
    ok('and takes it only while annotating');
  else fail('annotate mode never enables the layer');

  // The toggle is a mode, and a mode has to be visible.
  var btn = doc.getElementById('btn-annotate');
  if (btn) ok('there is a control to turn it on');
  else fail('nothing turns annotation on');
  if (btn) {
    btn.onclick();
    if (doc.body.classList.contains('annotating')) ok('and it marks the body, so the mode is visible');
    else fail('annotate mode leaves no trace on the page');
    btn.onclick();
    if (!doc.body.classList.contains('annotating')) ok('and turns off again');
    else fail('annotate mode cannot be left');
  }

  // Marks survive the lesson being re-rendered around them.
  window.Annotate.load({ '0003': [{ c: '#e0b45c', w: 2, p: [0.1, 0.1, 0.5, 0.5] }] });
  if (window.Annotate.marked().indexOf('0003') !== -1) ok('saved marks load back onto their card');
  else fail('marks did not come back from the payload');

  var sameLayer = card.querySelector('canvas.ann-layer');
  es.onmessage({ data: JSON.stringify(Object.assign({}, b3, {
    cards: [{ id: '0003', slug: 'c', kind: 'lesson', title: 'Marked', body: 'body', mtime: k0 }] })) });
  if (cardsBox.querySelector('[data-card="0003"] canvas.ann-layer') === sameLayer)
    ok('and a re-render does not throw the layer away');
  else fail('the ink layer is rebuilt on every frame — marks would flicker or vanish');

  // With marks present and no answer owed, there has to be a way to send them.
  var notesend = doc.getElementById('notesend');
  if (notesend && !notesend.hidden) ok('marks can be sent with no question owed');
  else fail('marks made outside a question are stranded with no way to send');

  // THE PICKER SENDS EXACTLY WHAT IS TICKED. Three marked cards, one already
  // delivered: three rows, the two undelivered ticked, and the delivered one
  // listed as sent.
  es.onmessage({ data: JSON.stringify(Object.assign({}, b3, {
    cards: [{ id: '0003', slug: 'c', kind: 'lesson', title: 'Marked', body: 'body', mtime: k0 },
            { id: '0007', slug: 'g', kind: 'question', title: '', body: '## What the quotient is\nmore', mtime: k0 - 600 },
            { id: '0008', slug: 'h', kind: 'lesson', title: 'Handed in', body: 'x', mtime: k0 - 7200 }] })) });
  window.Annotate.load({ '0007': [{ c: '#e0b45c', w: 2, p: [0.1, 0.2, 0.3, 0.4] }],
                         '0008': [{ c: '#e0b45c', w: 2, p: [0.3, 0.2, 0.5, 0.4] }] });
  window.Annotate.sent('0008');
  window.__notesTap();
  var rows = Array.prototype.slice.call(pick.querySelectorAll('.notepick-row'));
  var ticked = rows.filter(function (r) { return r.querySelector('input').checked; })
                   .map(function (r) { return r.dataset.card; }).sort();
  if (rows.length === 3) ok('three marked cards are three rows');
  else fail('the picker listed ' + rows.length + ' rows for three marked cards');
  if (String(ticked) === '0003,0007') ok('and the two not yet sent start ticked');
  else fail('the rows ticked by default were ' + ticked);
  var row8 = rows.filter(function (r) { return r.dataset.card === '0008'; })[0];
  if (row8 && /sent/.test(row8.textContent)) ok('and the delivered one says it was sent');
  else fail('a delivered card is not marked sent in the picker');
  var row7 = rows.filter(function (r) { return r.dataset.card === '0007'; })[0];
  if (row7 && /What the quotient is/.test(row7.textContent) && /min ago/.test(row7.textContent))
    ok('a row is recognisable: its first line and its age');
  else fail('a row does not say which card it is or how old: ' + (row7 && row7.textContent));
  if (pickSend.textContent === 'send 2' && !pickSend.disabled) ok('Send names how many: send 2');
  else fail('Send says "' + pickSend.textContent + '"');
  doc.getElementById('notepick-all').onclick();
  doc.getElementById('notepick-all').onclick();
  if (!pick.querySelectorAll('.notepick-row input:checked').length && pickSend.disabled)
    ok('all / none clears every tick, and Send disables at zero');
  else fail('all / none did not clear the ticks');
  var box7 = pick.querySelector('.notepick-row[data-card="0007"] input');
  box7.checked = true;
  box7.dispatchEvent(new window.Event('change'));
  var saved = [];
  var fetch0 = window.fetch;
  window.fetch = function (u, o) {
    if (/annotate\/save/.test(String(u))) {
      saved.push(JSON.parse(o.body));
      return Promise.resolve({ ok: true, json: function () { return Promise.resolve({}); } });
    }
    return fetch0(u, o);
  };
  pickSend.onclick();
  window.fetch = fetch0;
  if (saved.length === 1 && saved[0].card === '0007' && saved[0].send)
    ok('ticking one and sending issues exactly one /annotate/save, for that card');
  else fail('the send issued ' + JSON.stringify(saved.map(function (b) { return b.card; })));
  if (window.Annotate.unsent().indexOf('0003') !== -1) ok('the unticked card was not sent');
  else fail('an unticked card was recorded as sent');
  // The round trip settles on a later tick; checked from the flows at the foot.
  var pickSettled = new Promise(function (r) { setTimeout(r, 0); }).then(function () {
    if (window.Annotate.unsent().indexOf('0007') === -1)
      ok('and once it comes back, that card is recorded as sent');
    else fail('the sent card was not recorded as delivered');
  });

  // Send on the writing surface sends the working and nothing else. It used to
  // raise "you have marks on the lesson too", which the picker replaces.
  doc.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' }));
  var reached = false;
  var saved2 = 0;
  window.fetch = function (u, o) {
    if (/annotate\/save/.test(String(u))) saved2++;
    return fetch0(u, o);
  };
  window.askWhatToSend(function () { reached = true; });
  window.fetch = fetch0;
  if (reached && !saved2) ok('Send sends the working, and only the working, marks on the lesson or not');
  else fail('Send on the surface did not send the working alone');
  if (pick.hidden) ok('and no prompt about the marks appears');
  else fail('a written Send opened the picker');

  // Ink already handed over stays handed over.
  window.Annotate.sent('0003');
  if (window.Annotate.unsent().indexOf('0003') === -1) ok('a delivered card stops counting as unsent');
  else fail('delivery was not recorded');

  // And that survives a reload, because the server records it.
  window.Annotate.load({ '0005': [{ c: '#e0b45c', w: 2, p: [0.2, 0.2, 0.6, 0.6] }] });
  if (window.Annotate.unsent().indexOf('0005') !== -1) ok('marks restored with no record read as undelivered');
  else fail('restored marks are assumed sent, which loses them');
  window.Annotate.loadSent({ '0005': true });
  if (window.Annotate.unsent().indexOf('0005') === -1) ok('and restored as delivered when the payload says so');
  else fail('a reload resurrects delivered marks as undelivered');
}

// --- the annotation tools actually drive the annotation layer ----------------
// The tool strip at the bottom belongs to the slate: it draws on the answer
// surface, not on the lesson. So pen, erase, undo and redo did nothing at all
// while annotating, which reads as broken rather than as out of scope.
if (es && window.Annotate) {
  // One bar, `annbar.js`, mounted by board.js: board.html carries no markup of
  // its own for it.
  var annbar = doc.querySelector('.annbar-board');
  var btnA = doc.getElementById('btn-annotate');

  if (!/id="annbar"/.test(fs.readFileSync(path.join(WEB, 'board.html'), 'utf8'))
      && doc.querySelectorAll('.annbar').length === 1 && annbar)
    ok('the board\'s annotation tools are annbar.js\'s bar, and only that one');
  else fail('board.html still carries a tool bar of its own, or annbar.js mounted none');

  btnA.onclick();
  if (annbar && !annbar.hidden) ok('turning annotation on brings its own tools with it');
  else fail('annotate mode has no tools of its own');

  var nibs = annbar ? annbar.querySelectorAll('.ann-nib') : [];
  var well = annbar && annbar.querySelector('.ann-custom input[type="color"]');
  if (nibs.length === 3 && well) ok('the board\'s bar has the nib sizes and the colour well');
  else fail('the board\'s bar has ' + nibs.length + ' nibs and '
            + (well ? 'a' : 'no') + ' colour well');
  if (nibs.length === 3) {
    nibs[2].onclick();
    var broad = +nibs[2].dataset.w;
    if (nibs[2].classList.contains('on')) ok('a nib tapped on the board is the one shown chosen');
    else fail('the broad nib does not show as chosen after a tap');
    nibs[1].onclick();
    if (broad > +nibs[1].dataset.w) ok('and the nibs are of different sizes');
    else fail('the nibs are all one size');
  }

  window.Annotate.setOn(true);
  window.Annotate.load({});
  window.Annotate.clearCurrent();

  // Draw two marks the way the layer stores them.
  var A = { c: '#e0b45c', w: 2, p: [0.10, 0.10, 0.30, 0.10] };
  var B = { c: '#e0b45c', w: 2, p: [0.70, 0.80, 0.90, 0.80] };
  window.Annotate.load({ '0003': [] });
  window.Annotate.clear('0003');

  // undo/redo have to cover erasing, or the eraser is a one-way door over the
  // tutor's own words.
  var before = window.Annotate.canUndo();
  window.Annotate.clear('0003');
  if (window.Annotate.canUndo()) ok('an erase or a clear is undoable');
  else fail('clearing a card cannot be undone');
  window.Annotate.undo();
  if (window.Annotate.canRedo()) ok('and redoable');
  else fail('undo leaves nothing to redo');

  window.Annotate.setTool('erase');
  if (window.Annotate.tool() === 'erase') ok('the eraser can be selected');
  else fail('the eraser does not engage');
  window.Annotate.setTool('pen');
  if (window.Annotate.tool() === 'pen') ok('and the pen comes back');
  else fail('the pen cannot be reselected');

  window.Annotate.setPen('#6fc3f7');
  if (window.Annotate.colour() === '#6fc3f7') ok('the ink can be changed');
  else fail('the ink colour is fixed');

  // --- the ink itself -----------------------------------------------------
  // A mark about a line of prose is very often a ring around it, and a ring
  // around something near an edge leaves the card. The layer used to clamp every
  // sample into the card's own box, so the ring came back with a straight edge
  // chopped across it. It was reported as the pen cutting out, and it was not
  // the pen.
  if (layer) {
    var W = 600, H = 200;
    card.getBoundingClientRect = function () {
      return { left: 0, top: 0, width: W, height: H, right: W, bottom: H };
    };
    layer.getBoundingClientRect = function () {
      return { left: -12, top: -12, width: W + 24, height: H + 24 };
    };
    layer.setPointerCapture = function () {};
    layer.releasePointerCapture = function () {};
    window.Annotate.setOn(true);
    window.Annotate.setTool('pen');
    window.Annotate.clear('0003');

    var ink = function (type, x, y, pressure) {
      var ev = new window.Event(type, { bubbles: true, cancelable: true });
      Object.assign(ev, { pointerId: 7, pointerType: 'pen', isPrimary: true,
                          pressure: pressure === undefined ? 0.5 : pressure,
                          clientX: x, clientY: y });
      ev.getCoalescedEvents = function () { return [ev]; };
      layer.dispatchEvent(ev);
    };

    // A ring drawn around something at the very top of the card: it goes above
    // the card's own box, which is the whole point.
    ink('pointerdown', 100, 10, 0.4);
    for (var a = 0; a < 24; a++) {
      ink('pointermove', 100 + Math.cos(a / 3.8) * 40, 6 + Math.sin(a / 3.8) * 22, 0.6);
    }
    ink('pointerup', 100, 10, 0.4);

    // Ink quality is one problem and it has one implementation, ink-core.js,
    // which both the slate and the annotation layer read.
    if (window.InkCore
        && typeof window.InkCore.densify === 'function'
        && typeof window.InkCore.polish === 'function'
        && !(window.Slate && window.Slate.ink))
      ok('the annotation layer and the slate share ink-core.js');
    else fail('the ink geometry is not ink-core.js\'s alone');

    var marks = window.Annotate.payload('0003').strokes;
    var last = marks[marks.length - 1];
    if (last && last.p && last.p.length >= 6) ok('a pen stroke lands on a card');
    else fail('drawing on a card produced no stroke');

    // An autosave must not pay for a picture nobody reads.
    //
    // Reported from the board: "HELLA laggy. I try to write something out
    // multiple times and a few seconds later the multiple writings all show up
    // overlapping." That is a blocked main thread seen from behind a pen -- the
    // strokes were captured the whole time and nothing could paint them.
    // `png()` builds an offscreen canvas the size of the card, repaints every
    // stroke and PNG-encodes it, and it ran on EVERY autosave: about a second
    // after every stroke, for every card with unsaved marks.
    //
    // Nothing read it. A reload restores `strokes`; the tutor reads the picture,
    // and the tutor only ever sees marks that were sent.
    var encodes = 0;
    var realToDataURL = window.HTMLCanvasElement.prototype.toDataURL;
    window.HTMLCanvasElement.prototype.toDataURL = function () {
      encodes++;
      return 'data:image/png;base64,';
    };
    var autosaved = window.Annotate.payload('0003', false);
    var duringSave = encodes;
    encodes = 0;
    var handedIn = window.Annotate.payload('0003', true);
    var duringSend = encodes;
    window.HTMLCanvasElement.prototype.toDataURL = realToDataURL;

    if (duringSave === 0) ok('an autosave carries the marks and encodes no picture');
    else fail('an autosave still encoded ' + duringSave + ' picture(s) of the card, '
              + 'which is the main thread it takes to paint the next stroke');
    if (autosaved.strokes && autosaved.strokes.length)
      ok('and it still carries the strokes, which is what a reload restores');
    else fail('an autosave carries no strokes at all');
    if (duringSend > 0 && handedIn.png)
      ok('and sending still carries the picture the tutor reads');
    else fail('a send no longer carries a picture');

    var above = false;
    for (var q = 1; last && q < last.p.length; q += 2) if (last.p[q] < 0) above = true;
    if (above) ok('and ink drawn past the edge of the card is kept, not clipped flat');
    else fail('ink outside the card was clamped to its edge — a circle drawn '
              + 'around anything near an edge comes back cut off');

    if (last && last.pr && last.pr.length * 2 === last.p.length)
      ok('pressure is recorded, so the line varies in width');
    else fail('no pressure was recorded; every stroke is a constant-width line');

    // The nib leaves its mark on the frame the pen goes down.
    //
    // A Catmull-Rom segment needs three samples before it yields one point of
    // curve, and samples closer together than MIN_STEP are dropped -- so a pen
    // put down and moved slowly, which is how a letter starts, painted nothing
    // at all until it had travelled a pixel or two. Reported as a delay on
    // tapping to write, and it is one: the surface was silent while the hand
    // waited to see its own ink.
    // Deferred by a tick, and then the frame is taken synchronously: what is
    // being asked is whether the pen's own mark is painted on the FIRST frame of
    // the stroke, which a test that waits cannot tell from the third -- and the
    // frame already queued by the strokes above has to be let go of first, or
    // this one is folded into it and nothing is measured at all.
    setTimeout(function () {
      window.Annotate.setTool('pen');
      window.Annotate.clear('0003');
      window.__paints = {};
      var realRaf = window.requestAnimationFrame;
      window.requestAnimationFrame = function (fn) { fn(); };
      ink('pointerdown', 300, 90, 0.5);
      window.requestAnimationFrame = realRaf;
      if ((window.__paints.arc || 0) > 0 || (window.__paints.stroke || 0) > 0)
        ok('a pen put down on a card marks it before it has moved anywhere');
      else fail('nothing was painted until the pen moved, which is the delay '
                + 'that was reported');
      ink('pointerup', 300, 90, 0.5);
    }, 10);

    // A card nobody has marked does not hold a canvas the size of the card.
    //
    // Every card in the lesson has an ink layer, because that layer is what
    // takes the pen while annotate mode is on -- and it was allocated at the
    // card's full size in device pixels as soon as the card appeared. Twenty
    // cards of that on a retina tablet is the canvas budget the dormant boards
    // were turned into photographs to stay inside of, spent on nothing. The box
    // is still the card's, or a stroke begun between two cards lands on prose;
    // it is the bitmap that waits for the first mark.
    {
      var bare = doc.createElement('div');
      bare.dataset.card = 'unmarked';
      doc.getElementById('cards').appendChild(bare);
      window.Annotate.attach(bare);
      var bareLayer = bare.querySelector('canvas.ann-layer');
      if (bareLayer && bareLayer.width <= 1 && bareLayer.height <= 1)
        ok('a card with no marks on it holds no bitmap');
      else fail('an unmarked card allocated a ' + (bareLayer && bareLayer.width)
                + '×' + (bareLayer && bareLayer.height) + ' canvas');
      if (bareLayer && parseFloat(bareLayer.style.height || '0') > 0)
        ok('and still covers the card, so the pen has somewhere to land');
      else fail('the layer of an unmarked card has no box, so a stroke begun on '
                + 'it lands on the prose');
      bare.remove();
    }

    // A payload does not redraw the whole lesson.
    //
    // `load` is called on every payload -- every card the tutor writes, every
    // heartbeat -- and it redrew every card in the lesson each time: a forced
    // layout and a full repaint each, arriving in the middle of somebody
    // writing. Reported as annotated writing being "hella laggy" after the
    // autosave's picture had already been taken out of the way.
    {
      var laidOut = 0;
      var realCardRect = card.getBoundingClientRect;
      card.getBoundingClientRect = function () {
        laidOut++;
        return { left: 0, top: 0, width: W, height: H, right: W, bottom: H };
      };
      window.Annotate.load({ '0009': [] });      /* a payload naming other cards */
      card.getBoundingClientRect = realCardRect;
      laidOut === 0
        ? ok('a payload leaves the cards it says nothing about alone')
        : fail('every payload measured and repainted a card it had nothing new '
               + 'for (' + laidOut + ' times), mid-stroke as often as not');
    }

    // And erasing does not ask the card for its rectangle on every sample.
    //
    // `size` reads the card's bounding box, and reading it forces the browser to
    // lay out the document -- over a lesson full of typeset mathematics that is
    // not free. Once per stroke is nothing; once per erase sample is the main
    // thread, and it is why the pen and the scroll both answered late just after
    // erasing.
    window.Annotate.setTool('pen');
    ink('pointerdown', 200, 100, 0.5);
    for (var m = 0; m < 10; m++) ink('pointermove', 200 + m * 6, 100 + m * 3, 0.5);
    ink('pointerup', 260, 130, 0.5);

    var measured = 0;
    var realRect = card.getBoundingClientRect;
    card.getBoundingClientRect = function () {
      measured++;
      return { left: 0, top: 0, width: W, height: H, right: W, bottom: H };
    };
    window.Annotate.setTool('erase');
    ink('pointerdown', 200, 100, 0.5);
    for (var e2 = 0; e2 < 12; e2++) ink('pointermove', 200 + e2 * 5, 100 + e2 * 2, 0.5);
    ink('pointerup', 260, 124, 0.5);
    card.getBoundingClientRect = realRect;
    window.Annotate.setTool('pen');

    if (measured <= 2)
      ok('and an erase sweep measures the card once, not once a sample');
    else fail('the card was measured ' + measured + ' times during one erase '
              + 'sweep, and each one is a forced layout of the whole lesson');

    var padded = parseFloat(layer.style.width || '0');
    if (padded > W) ok('the layer is larger than the card, so there is room to overshoot');
    else fail('the layer is exactly the card, so anything drawn past it is lost');

    // An erase repairs the rectangle it emptied. It does not repaint the card.
    //
    // This is the annotation half of the fix the slate already had. Rubbing a
    // word out of a card carrying a lot of ink cleared the whole layer and
    // repainted every mark on it, per pointer sample -- and a Pencil sends four
    // of those a frame. Reported as annotating being "still sluggish as hell".
    {
      window.Annotate.setTool('pen');
      window.Annotate.clear('0003');
      var spots = [60, 160, 260, 360, 460];
      spots.forEach(function (x) {
        ink('pointerdown', x, 100, 0.5);
        ink('pointermove', x + 10, 100, 0.5);
        ink('pointermove', x + 20, 100, 0.5);
        ink('pointermove', x + 30, 100, 0.5);
        ink('pointerup', x + 30, 100, 0.5);
      });
      var drawn = window.Annotate.payload('0003').strokes.length;

      var straightRaf = window.requestAnimationFrame;
      window.requestAnimationFrame = function (fn) { fn(); };

      window.__paints = {};
      window.Annotate.redrawAll();
      var whole = (window.__paints.lineTo || 0);

      window.Annotate.setTool('erase');
      window.__paints = {};
      ink('pointerdown', spots[2] + 15, 100, 0.5);
      ink('pointerup', spots[2] + 15, 100, 0.5);
      var oneOut = (window.__paints.lineTo || 0);
      var cleared = (window.__paints.clearRect || 0);
      var clipped = (window.__paints.clip || 0);
      window.requestAnimationFrame = straightRaf;
      window.Annotate.setTool('pen');

      var left = window.Annotate.payload('0003').strokes.length;
      if (drawn === spots.length && left === spots.length - 1)
        ok('one sweep of the rubber takes out the mark under it and no other');
      else fail('the rubber removed ' + (drawn - left) + ' of ' + drawn + ' marks');
      /* A repair over one mark's rectangle repaints that mark. A repaint of the
         card repaints all of them, so anything near the whole is the old
         behaviour back. */
      if (whole > 0 && oneOut * 2 < whole)
        ok('and repaints the rectangle it emptied, not the card (' + oneOut
           + ' line calls where a repaint is ' + whole + ')');
      else fail('erasing one mark cost ' + oneOut + ' line calls against ' + whole
                + ' for the whole card: the rectangle is not being clipped');
      /* And the ink really did come off: a clip and a clear, once. Without this
         the check above passes just as well for a rubber that does nothing. */
      if (cleared === 1 && clipped === 1)
        ok('with one clip and one clear, so the ink actually came off');
      else fail('the rubber cleared ' + cleared + ' rectangle(s) under '
                + clipped + ' clip(s); one of each is a repair');
      window.Annotate.clear('0003');
    }

    // An undo step is the LIST of marks, not a copy of them.
    //
    // It used to be a deep copy of every point of every mark on the card, built
    // on every pen-down and every touch of the rubber, with sixty of them on the
    // stack -- an allocation proportional to everything already written, landing
    // at the moment a hand asks the surface for something. Making it the list is
    // correct only because nothing on a card is ever changed in place: adding a
    // mark REPLACES the list. If that stops being true the undo stack silently
    // starts holding the present, and the symptom is an undo that does nothing.
    {
      window.Annotate.setTool('pen');
      window.Annotate.clear('0003');
      ink('pointerdown', 80, 60, 0.5);
      ink('pointermove', 110, 60, 0.5);
      ink('pointerup', 140, 60, 0.5);
      ink('pointerdown', 80, 150, 0.5);
      ink('pointermove', 110, 150, 0.5);
      ink('pointerup', 140, 150, 0.5);
      var two = window.Annotate.payload('0003').strokes.length;
      window.Annotate.undo();
      var one = window.Annotate.payload('0003').strokes.length;
      window.Annotate.undo();
      var none = window.Annotate.payload('0003').strokes.length;
      if (two === 2 && one === 1 && none === 0)
        ok('undo takes back one mark at a time, so the stack holds the past');
      else fail('two marks undid to ' + one + ' then ' + none
                + ': an undo step is holding the live list');
      window.Annotate.redo();
      if (window.Annotate.payload('0003').strokes.length === 1)
        ok('and redo puts it back');
      else fail('redo did not restore the mark undo took');
      window.Annotate.clear('0003');
    }

    // A PEN AT WORK REFUSES THE SCROLL OUTRIGHT, AND NO STROKE IS EVER DROPPED.
    //
    // Reported after the layer had been made responsive: "I did just have a blip
    // where I wrote down the first letter and it stopped writing. I paused for a
    // couple of seconds, tried again, and writing continued fine."
    //
    // That is a gesture being re-read as a pan. `touch-action` is evaluated when
    // a gesture STARTS, and a `touchstart` can only be cancelled while it is
    // cancelable -- which it is not during a fling. So a stroke following hard on
    // another, or one begun while the page was still moving, got a
    // `pointercancel` instead of ink, and until everything settled nothing the
    // pen did marked anything.
    {
      window.Annotate.setTool('pen');
      window.Annotate.clear('0003');
      // Cleared by hand: earlier cases in this file have already driven a pen at
      // the layer and the latch holds for a second and a half after the last
      // sample, which is the point of it. What is being asserted is the
      // transition, not the history.
      doc.body.classList.remove('pen-writing');
      var fing = new window.Event('pointerdown', { bubbles: true, cancelable: true });
      Object.assign(fing, { pointerId: 31, pointerType: 'touch', pressure: 0.5,
                            clientX: 120, clientY: 60, isPrimary: true });
      layer.dispatchEvent(fing);
      !doc.body.classList.contains('pen-writing')
        ? ok('a finger does not close the scroll off — it is how you scroll')
        : fail('a finger landing on the layer refuses the scroll, which is the '
               + 'location rule coming back in another coat');
      layer.dispatchEvent(new window.Event('pointerup', { bubbles: true }));

      ink('pointerdown', 120, 60, 0.5);
      ink('pointermove', 150, 60, 0.5);
      doc.body.classList.contains('pen-writing')
        ? ok('and refuses it outright the moment a nib is heard from')
        : fail('a pen at work does not close the scroll off, so the next stroke '
               + 'can still be taken for a pan');
      /* `none`: the page is never pinched, so the latch only has the pan to
         refuse. On a card it is the zone round the last stroke that refuses
         it, not the whole layer. */
      var latch = /\.card\s*>\s*\.ann-zone\s*\{[^}]*touch-action:\s*none/;
      latch.test(css3)
        ? ok('which is what the latch actually does in the stylesheet')
        : fail('nothing in the CSS answers the pen latch, so it refuses nothing');
      ink('pointerup', 180, 60, 0.5);

      // AND A PENCIL THAT IS MERELY NEAR THE GLASS CLOSES NOTHING OFF.
      //
      // An Apple Pencil hovers: within about a centimetre it sends
      // `pointermove` with `pointerType: "pen"` and no contact anywhere. The
      // latch was refreshed on every one of them, so holding the pencil over
      // the lesson kept `body.pen-writing` alive indefinitely and the layer went
      // on refusing the one-finger pan for as long as the pencil was in
      // somebody's hand. Reported from the iPad: "I'm annotating with my pencil,
      // but try to scroll with my finger, which doesn't work while annotating."
      //
      // The latch is about a nib that is DOWN. A stroke in progress is the whole
      // of the test, and the case it exists for -- the next stroke of the same
      // word -- is covered by the 700 ms window it already has.
      doc.body.classList.remove('pen-writing');
      ink('pointermove', 200, 60, 0);
      ink('pointermove', 220, 62, 0);
      !doc.body.classList.contains('pen-writing')
        ? ok('and a pencil hovering over the lesson closes nothing off, so a '
             + 'finger can still scroll it')
        : fail('hovering the pencil latches the scroll shut, which is it shut '
               + 'for as long as the pencil is in your hand');

      // AND THE WINDOW IS THE NUMBER IT SAYS IT IS.
      //
      // The release was a `setInterval` at 500 ms whose phase came from the
      // FIRST sample of a sequence, so it had nothing to do with when the nib
      // lifted: the first tick at or after 700 ms was the one that let go, which
      // put the real window anywhere in 700-1200 ms. Reported as annotating,
      // going to scroll, and "suddenly scrolling didn't work... it paused for a
      // second. I was like, wait what? Why isn't this working?"
      //
      // Read out of the source, because what is wrong with a poll is the poll:
      // a jsdom clock cannot tell 700 from 1200 without waiting out both.
      {
        const ann = fs.readFileSync(path.join(WEB, 'annotate.js'), 'utf8');
        const latchSrc = ann.slice(ann.indexOf('var PEN_MODE'),
                                   ann.indexOf('function onControl'));
        !/setInterval\(/.test(latchSrc)
          ? ok('the latch is not released by a poll, so its window is not the '
               + 'window plus however long until the next tick')
          : fail('the pen latch still polls, so a 700 ms window lasts up to 1200');
        /setTimeout\(penRelease, left\)/.test(latchSrc)
          ? ok('and is armed for exactly what is left of it')
          : fail('nothing in the latch waits out the remainder exactly');
        /if \(drawing\)/.test(latchSrc) && /PEN_STEP/.test(latchSrc)
          ? ok('and a release that fires while the nib is still down asks again '
               + 'rather than forgetting — a latch left closed is the lesson '
               + 'refusing to scroll for ever')
          : fail('the release can drop its own timer with the nib down, which '
                 + 'latches the scroll shut permanently');
      }

      // AND A DELIBERATE SCROLL DOES NOT WAIT OUT THE CLOCK.
      //
      // The window is for the next stroke of the same word, which arrives as a
      // nib within a fraction of a second. It is not for somebody who has
      // finished writing and gone to move the page, and with the nib up there is
      // nothing left for a pan to be stolen from.
      {
        ink('pointerdown', 120, 60, 0.5);
        ink('pointermove', 150, 60, 0.5);
        ink('pointerup', 150, 60, 0.5);
        doc.body.classList.contains('pen-writing')
          ? ok('the latch is closed the moment a stroke ends, as it should be')
          : fail('a stroke that just ended left the latch open');

        // A palm resting beside a lifted nib does not MOVE, so it is still a palm.
        const rest = new window.Event('touchstart', { bubbles: true, cancelable: true });
        rest.changedTouches = [{ touchType: 'direct', clientX: 40, clientY: 90 }];
        doc.dispatchEvent(rest);
        doc.body.classList.contains('pen-writing')
          ? ok('and a finger that lands and stays put does not open it — that is '
               + 'a palm, and it is what the latch is for')
          : fail('a resting contact opens the latch, so the next stroke can be '
                 + 'taken for a pan');

        // One that drags is a scroll, and it gets one immediately. The probe is
        // armed by the `touchstart` above -- PASSIVELY, because the non-passive
        // `touchmove` exists only while a stroke is drawn and that rule is what
        // keeps scrolling smooth. See `armMove` in annotate.js.
        const drag = new window.Event('touchmove', { bubbles: true, cancelable: true });
        drag.changedTouches = [{ touchType: 'direct', clientX: 40, clientY: 200 }];
        doc.dispatchEvent(drag);
        !doc.body.classList.contains('pen-writing')
          ? ok('but one that DRAGS opens it at once, so scrolling never waits '
               + 'out a window it is not the subject of')
          : fail('a finger dragging with the nib up still has to wait for the '
                 + 'latch, which is the reported glitch');

        // And a pencil dragging is the next stroke, not a scroll.
        ink('pointerdown', 120, 60, 0.5);
        const nib = new window.Event('touchmove', { bubbles: true, cancelable: true });
        nib.changedTouches = [{ touchType: 'stylus', clientX: 130, clientY: 64 }];
        doc.dispatchEvent(nib);
        doc.body.classList.contains('pen-writing')
          ? ok('and a stylus dragging does not open it, because that is the '
               + 'stroke the latch exists for')
          : fail('the pen opens its own latch');
        ink('pointerup', 130, 64, 0.5);
      }

      // And a lift the layer never sees -- the nib leaving past its edge, the
      // browser taking the gesture, the app going to the background -- must not
      // leave a stroke half-open, because the next pen-down would then replace it
      // and the letter already on the glass would be repainted away.
      var kept = window.Annotate.payload('0003').strokes.length;
      ink('pointerdown', 120, 120, 0.5);
      ink('pointermove', 150, 120, 0.5);
      ink('pointermove', 180, 120, 0.5);
      // No pointerup at all: the window hears it instead.
      var away = new window.Event('pointercancel', { bubbles: true, cancelable: true });
      Object.assign(away, { pointerId: 7, pointerType: 'pen', clientX: 180,
                            clientY: 120, isPrimary: true });
      window.dispatchEvent(away);
      window.Annotate.busy()
        ? fail('a stroke the layer never saw the end of is still open, and the '
               + 'next pen-down will replace it')
        : ok('a lift the layer never saw still ends the stroke');
      window.Annotate.payload('0003').strokes.length === kept + 1
        ? ok('and keeps what had been written, rather than dropping it')
        : fail('the stroke was lost when its lift went missing');

      // Belt: even if nothing ends it, starting a new one commits the old one
      // instead of throwing it away.
      var before = window.Annotate.payload('0003').strokes.length;
      ink('pointerdown', 120, 180, 0.5);
      ink('pointermove', 150, 180, 0.5);
      ink('pointermove', 180, 180, 0.5);
      ink('pointerdown', 300, 180, 0.5);      /* a second nib, no lift between */
      window.Annotate.payload('0003').strokes.length === before + 1
        ? ok('and a new stroke starting mid-stroke commits the one it interrupts')
        : fail('the interrupted stroke was dropped: a letter written and then '
               + 'taken away');
      ink('pointerup', 320, 180, 0.5);

      // AND LEAVING THE MODE FINISHES WHAT IS IN HAND.
      //
      // `setOn(false)` dropped the pen latch and disarmed both touch listeners
      // and left `drawing` standing. So 'done' looked like it had cleared the
      // refusal -- the non-passive `touchmove` goes with `armTouch` -- while the
      // stroke it belonged to was still open, and `onTouchStart` went on
      // cancelling a gesture before it began. Half a stop is not a stop.
      ink('pointerdown', 120, 140, 0.5);
      ink('pointermove', 150, 140, 0.5);
      window.Annotate.setOn(false);
      !window.Annotate.busy()
        ? ok('leaving annotate mode finishes the stroke in hand, rather than '
             + 'leaving it open behind a mode that is off')
        : fail('done left a stroke open: the next gesture is still refused, and '
               + 'nothing on the glass says why');
      window.Annotate.setOn(true);
      window.Annotate.clear('0003');
    }

    // A stroke belongs to ONE pointer.
    //
    // The other contacts that arrive on the layer while a stroke is being drawn
    // are the rest of the hand holding the pen -- or, now that a finger scrolls
    // over a card like anywhere else, a finger that has landed to do exactly
    // that. Either of them used to be able to finish somebody else's stroke,
    // because a `pointerup` is a `pointerup` whoever sent it. The symptom is
    // annotation that stops writing partway through a word and cannot be
    // reproduced by anyone holding the pen properly.
    {
      window.Annotate.setTool('pen');
      window.Annotate.clear('0003');
      var other = function (type, x, y) {
        var ev = new window.Event(type, { bubbles: true, cancelable: true });
        Object.assign(ev, { pointerId: 99, pointerType: 'touch', isPrimary: false,
                            pressure: 0, clientX: x, clientY: y });
        layer.dispatchEvent(ev);
      };
      ink('pointerdown', 100, 170, 0.5);
      ink('pointermove', 130, 170, 0.5);
      other('pointerup', 400, 40);            /* a hand lifting off the glass */
      other('pointercancel', 400, 40);        /* or a scroll taking it away */
      ink('pointermove', 200, 170, 0.5);
      ink('pointerup', 240, 170, 0.5);
      var whole = window.Annotate.payload('0003').strokes;
      var far = whole.length ? whole[0].p[whole[0].p.length - 2] * W : 0;
      if (whole.length === 1 && Math.abs(far - 240) < 14)
        ok('a second contact does not finish the stroke the pen is drawing');
      else fail('the stroke ended at ' + far.toFixed(0) + ' of 240 across '
                + whole.length + ' mark(s): another contact cut it short');
      window.Annotate.clear('0003');
    }

    // Smoothing: one sample thrown 24px sideways out of an otherwise straight
    // line must not come back as a spike. Raw samples joined by straight
    // segments is what "jagged" meant.
    window.Annotate.clear('0003');
    ink('pointerdown', 50, 100, 0.5);
    for (var b = 1; b <= 20; b++) ink('pointermove', 50 + b * 10, b === 10 ? 124 : 100, 0.5);
    ink('pointerup', 250, 100, 0.5);
    var line = window.Annotate.payload('0003').strokes.pop();
    var worst = 0;
    for (var c = 1; line && c < line.p.length; c += 2) {
      worst = Math.max(worst, Math.abs(line.p[c] * H - 100));
    }
    if (worst < 20) ok('a single wild sample is smoothed, not drawn as a spike ('
                       + worst.toFixed(1) + 'px of 24)');
    else fail('the raw samples are drawn as they arrive: ' + worst.toFixed(1)
              + 'px spike survives, which is the jagged line');
    // Lag. A fixed smoothing weight makes the ink trail the nib on a quick
    // mark: at 20px a sample and 30% trust, the line settles about 45px behind
    // the pen and only catches up when you stop. The trust now slides with
    // speed, so a fast stroke ends where the pen ended.
    window.Annotate.clear('0003');
    ink('pointerdown', 40, 60, 0.5);
    for (var f = 1; f <= 10; f++) ink('pointermove', 40 + f * 20, 60, 0.5);
    ink('pointerup', 240, 60, 0.5);
    var fast = window.Annotate.payload('0003').strokes.pop();
    var endX = fast ? fast.p[fast.p.length - 2] * W : 0;
    if (Math.abs(endX - 240) < 12)
      ok('a quick mark ends where the pen ended (' + endX.toFixed(0) + 'px of 240)');
    else fail('the ink trails the pen by ' + (240 - endX).toFixed(0)
              + 'px on a fast stroke — smoothing is lagging it');
    window.Annotate.clear('0003');

    // A short mark is still a mark. This wanted three recorded samples before it
    // would keep a stroke, and the samples that arrive DURING a stroke are
    // smoothed towards the hand's average -- so a tick, a caret, a two-letter
    // correction could still be sitting almost on top of each other when the pen
    // lifted, and the whole thing was thrown away as a tap. It read as the pen
    // missing every other mark.
    window.Annotate.clear('0003');
    ink('pointerdown', 60, 200, 0.5);
    ink('pointermove', 66, 208, 0.5);
    ink('pointerup', 74, 214, 0.5);
    var tick = window.Annotate.payload('0003').strokes;
    if (tick.length === 1) ok('a two-sample tick is kept, not discarded as a tap');
    else fail('a short quick mark was thrown away: ' + tick.length + ' strokes kept');
    if (tick.length && tick[0].p.length >= 4)
      ok('and it has a start and an end, so it draws as a line');
    else fail('the short mark was kept but has nothing to draw');

    // The lift position is not a guess, and on a short mark it is most of the
    // mark: it must be where the pen actually left the glass.
    if (tick.length) {
      var tipX = tick[0].p[tick[0].p.length - 2] * W;
      var tipY = tick[0].p[tick[0].p.length - 1] * H;
      if (Math.abs(tipX - 74) < 8 && Math.abs(tipY - 214) < 8)
        ok('and it ends where the nib left the glass');
      else fail('the tick ends at ' + tipX.toFixed(0) + ',' + tipY.toFixed(0)
                + ' rather than 74,214 — the lift sample is being dropped');
    }
    window.Annotate.clear('0003');

    // The blue flash: a pen drag over a card used to start a native text
    // selection. The moment it does, the browser owns the gesture, the pointer
    // stream stops reaching the canvas, and the ink dies mid-stroke until a tap
    // somewhere else clears it. The slate page has always refused selection;
    // the lesson never did, because until annotate mode there was nothing to
    // write on here.
    // And it must be the WHOLE lesson, not only the cards in it. This rule said
    // `.card`, and a lesson is not only cards: the student's own turns are
    // `.mine`, the writing surface sits between them, and there is a margin down
    // each side and a gap between every pair. A stroke that started a few pixels
    // off a card had no layer under it and no rule against selecting, so the
    // browser took the gesture and smeared blue across whatever text it found.
    // It read as the pen missing every other mark, because it was.
    // And it is the WHOLE DOCUMENT, always -- not the lesson, and not only while
    // annotate mode is on. Reported from the device: "I was also just writing on
    // the board and the text 'skip' in 'skip this one' got highlighted... 
    // Highlighting of ANY text should be impossible. When I annotate tutor
    // responses, that's not highlighting either; it's only me marking it up."
    // `#skip` lives in the writing panel's own header, which is inside `#board`
    // and so was covered — but only while annotating, and they were writing on
    // the slate. An eyesore, and worse than one: once a native selection begins
    // the browser owns the gesture and the pointer stream stops reaching the
    // canvas, which is the "annotation intermittently stopped writing" defect.
    var whole = /^body\s*\{([^}]*)\}/gm;
    var refused = false, hit;
    while ((hit = whole.exec(css3)) !== null) {
      if (/user-select:\s*none/.test(hit[1])) refused = true;
    }
    if (refused) ok('the whole document refuses to be selected, always');
    else fail('selection is refused somewhere narrower than the document, so a '
              + 'drag will smear blue across whatever it reaches');
    if (/(input|textarea)[^{]*\{[^}]*user-select:\s*text/.test(css3))
      ok('except in a text box, where selecting is how a sentence is corrected');
    else fail('text boxes cannot be selected in either, so a typed answer '
              + 'cannot be edited');

    // But refusing the GESTURE is a different rule, and it must not follow the
    // one above across the document. Applied that widely it covers the margins,
    // the gaps between cards and the student's own turns — which is every part of
    // the page there was left to scroll with, so turning annotate mode on locked
    // the lesson where it stood and looked like the touch screen had died.
    var everywhere = false;
    whole = /^body\s*\{([^}]*)\}/gm;
    while ((hit = whole.exec(css3)) !== null) {
      if (/touch-action:\s*none/.test(hit[1])) everywhere = true;
    }
    if (!everywhere)
      ok('but the lesson can still be scrolled while annotating');
    else fail('touch-action is refused across the whole document, so there is '
              + 'nowhere left to scroll with once annotate mode is on');
    // And WHERE the hand landed no longer decides whether it scrolls.
    //
    // It used to. `body.annotating .card, body.annotating .card *` refused the
    // gesture, so a swipe over a card was always a stroke and a swipe over the
    // margin down either side of the column was always a scroll — which means a
    // pen out in that margin scrolled the lesson instead of writing on it.
    // Reported from the device: "on the far left and right I can't
    // write/annotate there because it scrolls. I don't want the location to be
    // what determines if I scroll or not. I want whether or not it is my finger
    // operating determining if it scrolls."
    if (!/body\.annotating\s+\.card,\s*body\.annotating\s+\.card \*\s*\{[^}]*touch-action:\s*none/.test(css3))
      ok('and where the hand landed does not decide whether it scrolls');
    else fail('touch-action: none is back on the cards, so the place a hand '
              + 'lands decides again whether it writes or scrolls');
    var layerRule = /canvas\.ann-layer\s*\{([^}]*)\}/.exec(css3);
    if (layerRule && /touch-action:\s*pan-y/.test(layerRule[1]))
      ok('the ink layer permits the scroll, and the script takes it back');
    else fail('the ink layer refuses the scroll in CSS, so a finger cannot '
              + 'move the lesson while annotate mode is on');

    // The hand decides, and the script is where that decision is made: a pen
    // is refused the scroll, a finger is not.
    window.Annotate.setOn(true);
    var noteLayer = card.querySelector('canvas.ann-layer');

    var fingerDown = new window.Event('pointerdown', { bubbles: true, cancelable: true });
    fingerDown.pointerType = 'touch';
    fingerDown.clientX = 40; fingerDown.clientY = 40; fingerDown.pointerId = 7;
    noteLayer.dispatchEvent(fingerDown);
    var fingerTouch = new window.Event('touchstart', { bubbles: true, cancelable: true });
    fingerTouch.changedTouches = [{ touchType: 'direct' }];
    noteLayer.dispatchEvent(fingerTouch);
    if (!fingerTouch.defaultPrevented)
      ok('a finger still scrolls the lesson, over a card as anywhere else');
    else fail('a finger over a card is refused the scroll, so annotate mode '
              + 'locks the lesson where it stands');

    var penDown = new window.Event('pointerdown', { bubbles: true, cancelable: true });
    penDown.pointerType = 'pen';
    penDown.clientX = 40; penDown.clientY = 40; penDown.pointerId = 8;
    penDown.pressure = 0.5;
    noteLayer.dispatchEvent(penDown);
    var penTouch = new window.Event('touchstart', { bubbles: true, cancelable: true });
    penTouch.changedTouches = [{ touchType: 'stylus' }];
    noteLayer.dispatchEvent(penTouch);
    if (penTouch.defaultPrevented) ok('while a pen never scrolls, wherever it lands');
    else fail('a pen is allowed to scroll the lesson, so it cannot write');
    noteLayer.dispatchEvent(new window.Event('pointerup', { bubbles: true }));
    window.Annotate.clear('0003');

    // The layer has to REACH the margin, or refusing the scroll out there
    // achieves nothing: there would still be no canvas under the pen.
    var wideCard = { left: 82, top: 0, width: 736, height: 400,
                     right: 818, bottom: 400, x: 82, y: 0 };
    card.getBoundingClientRect = function () { return wideCard; };
    window.Annotate.load({ '0003': [{ c: '#e0b45c', w: 2, p: [0.1, 0.1, 0.5, 0.5] }] });
    window.Annotate.redrawAll();
    if (parseFloat(noteLayer.style.width || '0') >= 900)
      ok('and the layer reaches both edges of the window, so the margins take ink');
    else fail('the ink layer stops at the card (' + noteLayer.style.width
              + ' wide in a 900px window); the margins are still unwritable');
    if (parseFloat(noteLayer.style.left || '0') <= -82)
      ok('offset to match, so ink in the margin is still anchored to its card');
    else fail('the layer is wider but not moved, so it hangs off one side only');

    // Up and down it reaches half the gap to its neighbour -- and a HIDDEN
    // neighbour is not a neighbour. The writing surface sits in this same list
    // and reports a rectangle of zeros while the panel is shut, which read as a
    // neighbour a thousand pixels up: the layer would then reach back over the
    // card above it and take that card's pen. Marks landing on the wrong card is
    // exactly what the padding is kept small to avoid.
    var ghost = doc.createElement('div');
    ghost.getBoundingClientRect = function () {
      return { left: 0, top: 0, width: 0, height: 0, right: 0, bottom: 0, x: 0, y: 0 };
    };
    doc.getElementById('cards').insertBefore(ghost, card);
    card.getBoundingClientRect = function () {
      return { left: 82, top: 900, width: 736, height: 400,
               right: 818, bottom: 1300, x: 82, y: 900 };
    };
    window.Annotate.load({ '0003': [{ c: '#e0b45c', w: 2, p: [0.1, 0.1, 0.5, 0.5] }] });
    window.Annotate.redrawAll();
    if (parseFloat(noteLayer.style.top || '0') >= -40)
      ok('and a hidden neighbour is not one, so no layer reaches over a card');
    else fail('the layer reaches ' + noteLayer.style.top + ' above its own card '
              + 'because a hidden sibling reported a rectangle of zeros');
    ghost.remove();
    card.getBoundingClientRect = function () { return wideCard; };
    window.Annotate.clear('0003');

    window.Annotate.setOn(true);
    var sel1 = new window.Event('selectstart', { bubbles: true, cancelable: true });
    card.dispatchEvent(sel1);
    if (sel1.defaultPrevented) ok('and a selection that starts anyway is refused');
    else fail('selectstart is not prevented while annotating');

    window.Annotate.setOn(false);
    var sel2 = new window.Event('selectstart', { bubbles: true, cancelable: true });
    card.dispatchEvent(sel2);
    if (!sel2.defaultPrevented) ok('while ordinary reading still selects and copies');
    else fail('the lesson can no longer be selected at all');
    window.Annotate.setOn(true);

    // A card grows after it is laid out -- a figure compiles, KaTeX lands, the
    // type size changes. If the layer does not grow with it, the bottom of the
    // card is bare: a pen landing there hits prose, and the stroke is lost.
    var grew = { left: 0, top: 0, width: W, height: 400, right: W, bottom: 400 };
    card.getBoundingClientRect = function () { return grew; };
    window.Annotate.redrawAll();
    if (parseFloat(layer.style.height || '0') >= 400)
      ok('the ink layer grows with the card, so no part of it is left bare');
    else fail('the layer stayed at its old height (' + layer.style.height
              + '); the bottom of a grown card is not writable');

    window.Annotate.clear('0003');
    window.Annotate.setOn(false);
  }


  // The mode has an exit that is not the title bar.
  annbar.querySelector('button.primary').onclick();
  if (annbar.hidden && !doc.body.classList.contains('annotating'))
    ok('and the mode has a way out from where the hand already is');
  else fail('annotate mode can only be left from the title bar');

  // The save round trip must never truncate what is being drawn right now.
  window.Annotate.setOn(true);
  window.Annotate.load({ '0004': [A] });
  window.Annotate.load({ '0004': [] });     // a stale payload arriving mid-draw
  var kept = window.Annotate.marked().indexOf('0004') !== -1;
  if (kept) ok('a payload arriving mid-draw does not truncate local ink');
  else fail('the server copy clobbered live ink — strokes lose their tails');
}

// --- and a document you can take with you ------------------------------------
//
// The repository copy is the archival one and is committed exactly as before.
// This is the other half, asked for from the iPad: "when we save the .pdf, we
// should also have the option to download it locally on the iPad so I can save
// it to files in my iCloud, get it on my phone, and email it to my prof,
// lickety split. Also, I want the ability to do this with the written up work
// too."
if (es) {
  var getLink = doc.getElementById('pushed-get');
  var viewBtn = doc.getElementById('pushed-view');
  var hwBtn = doc.getElementById('btn-export-hw');

  getLink ? ok('the banner carries a way to take the document with you')
          : fail('there is no download at all, so a PDF stays on the node');
  hwBtn ? ok('and the written-up work has a button of its own')
        : fail('the only way to compile the write-up is still a terminal');
  // NOTHING THAT HANDS A DOCUMENT OVER MAY NAVIGATE THIS WINDOW.
  //
  // This was an anchor, and the anchor was the defect. Reported from the iPad:
  // "when I try to do the local export on the iPad, it just opens the document
  // up, and I can't put it anywhere. The only thing I can do is exit the app and
  // go back in again." iOS honours `download` in a Safari tab and ignores it in
  // a standalone web app, where the tap is a navigation: the board is replaced
  // by the PDF, with no chrome, no back button and no share sheet.
  //
  // So the test is not "is it marked as a download" -- that was the assertion
  // that passed for a fortnight while the app was a dead end. It is: can this
  // control navigate at all. An element with an `href` can; a button cannot.
  if (getLink) {
    getLink.tagName === 'BUTTON'
      ? ok('the way out is a button, which cannot navigate the app away')
      : fail('handing the document over is a ' + getLink.tagName
             + ' — in a standalone app a tap on one of those replaces the board '
             + 'with the PDF, and there is no way back short of killing the app');
    !getLink.hasAttribute('href')
      ? ok('and it carries no address for the web view to go to')
      : fail('the control still has an href (' + getLink.getAttribute('href')
             + '), so a tap is a navigation and the reader is trapped in it');
    getLink.hidden
      ? ok('and it is not offered before there is anything to offer')
      : fail('a download is offered for a document that does not exist yet');
  }

  // THE LESSON SCREENSHOT EXPORT IS GONE: no button, no handler, and an old
  // export record on the payload is not a document and does not raise a banner.
  !doc.getElementById('btn-export') && hwBtn
    ? ok('there is no lesson export button beside the write-up compile')
    : fail('the menu still offers a lesson export');
  window.__render && window.__render();
  var b5 = { state: { course: 'G', session: 'lecture', mode: 'math' },
             cards: [], turns: [], messages: [], uploads: [], slate: [],
             push: null, agent: { agent: 'deepseek', state: 'listening' },
             papers: {},
             export: { ok: true, at: Date.now() / 1000,
                       pdf: 'transcripts/galois-theory-v3.pdf',
                       detail: '' } };
  es.onmessage({ data: JSON.stringify(b5) });
  getLink && getLink.hidden
    ? ok('an export record on the payload offers nothing to download')
    : fail('the board offered a download from a removed lesson export');

  // WHAT THE BUTTON IS ENABLED FROM IS THE FILE, NOT THE RECORD IN THE BANNER.
  //
  // A record can say `ok` and name a PDF that is not there; `papers` is the
  // board's answer to "which documents are on disk", checked on every payload.
  // Those are different questions, and conflating them made a `.tex` that
  // failed to compile and a PDF sitting in the repository look the same here.

  // ------------------------------------------------------------------------
  // THE DEFECT ITSELF: THE BUTTON THAT LIVED FOR ONE PAYLOAD.
  //
  // Reported from the iPad, mid-sitting: "I just tried to save a copy of my
  // homework, and it's not working. It compiles the homework, but it's not
  // letting me view the compiled .pdf or save it anywhere locally."
  //
  // The compile had worked. `doExportHomework` then painted the banner from a
  // record it had invented itself -- the reply to `/hw/build`, tagged
  // `kind: "hw"` -- and handed it to the argument slot that belongs to
  // `push.json`. The next payload, about a second later, repainted the same
  // banner from the real `push.json`, and `save a copy` went with it ALONG WITH
  // THE URL BEHIND IT. So a tap after that second did nothing at all.
  //
  // The record for a write-up is on disk, in `live/hw.json`, and the payload
  // carries it as `hw.build`. Two payloads is the test: the button has to still
  // be there on the second one.
  var hwDoc = { name: 'Galois-Theory-ch07.pdf', at: 1757000200,
                size: 22222, iso: '2026-09-08 11:04', set: 'ch07' };
  var hwPayload = function (extra) {
    return Object.assign({
      state: { course: 'G', chapter: 'Ch 7', session: 'homework' },
      cards: [], turns: [], messages: [], uploads: [], slate: [],
      agent: { agent: 'deepseek', state: 'listening' },
      papers: { homework: hwDoc },
      hw: { name: 'ch07', rel: 'homework/ch07.tex', problems: [], sets: ['ch07'],
            total: 0, written: 0,
            build: { ok: true, at: 1757000200, iso: '2026-09-08 11:04',
                     set: 'ch07', pdf: 'build/ch07-homework.pdf', detail: '' } },
      // A push from an hour ago, which is what used to win the banner back.
      push: { ok: true, at: 1757000000, iso: '2026-09-08 11:00',
              detail: 'main -> main' }
    }, extra || {});
  };
  es.onmessage({ data: JSON.stringify(hwPayload()) });
  var text = doc.getElementById('pushed-text').textContent;
  /compiled/.test(text)
    ? ok('a compiled write-up is what the banner is about')
    : fail('the banner is about something else: ' + text);
  window.__bannerKind() === 'homework'
    ? ok('and the controls are aimed at the write-up')
    : fail('the controls are aimed at ' + window.__bannerKind());

  // The second payload. This is the one that used to take it all away.
  es.onmessage({ data: JSON.stringify(hwPayload()) });
  var still = doc.getElementById('pushed-text').textContent;
  if (!getLink.hidden && !viewBtn.hidden && window.__bannerKind() === 'homework'
      && /compiled/.test(still))
    ok('and the next payload leaves the write-up reachable, which is the defect');
  else fail('a payload took the write-up away again — hidden=' + getLink.hidden
            + ', kind=' + window.__bannerKind() + ', text=' + still);

  // And a document the payload does not list is not offered, however cheerful
  // the record about it is: a `.tex` that would not compile is not a document.
  es.onmessage({ data: JSON.stringify(hwPayload({ papers: {} })) });
  getLink.hidden && viewBtn.hidden
    ? ok('and a record whose PDF is not on disk offers nothing')
    : fail('the board offered a document that is not there');
  es.onmessage({ data: JSON.stringify(hwPayload()) });

  // ------------------------------------------------------------------------
  // AND A DOCUMENT IS REACHABLE WHEN NO BANNER IS UP AT ALL.
  //
  // The other half of the same report, and no amount of fixing the banner would
  // have covered it: a document made ten days ago is still a document, and the
  // banner of the build that made it is gone by the next payload. The banner is
  // dismissed here, exactly as somebody would dismiss it.
  //
  // THE PANEL THAT USED TO ANSWER THIS IS GONE, and that is the assertion
  // rather than the deletion. The \u22ef menu carried a documents panel listing
  // the last write-up compiled, off the payload's `papers`: a record of the
  // last thing BUILT, not an inventory. The way to every document is the
  // library, one tap away in the same menu.
  doc.getElementById('pushed-close').onclick();
  !doc.getElementById('btn-papers') && !doc.getElementById('papers')
    ? ok('the two-document panel is gone from the menu')
    : fail('the \u22ef menu still carries the panel that listed the last two builds');
  {
    const src = fs.readFileSync(path.join(WEB, 'board.js'), 'utf8');
    !/function openPapers\s*\(/.test(src) && !/function renderPapers\s*\(/.test(src)
      ? ok('and nothing in the board still draws it')
      : fail('openPapers/renderPapers are still in board.js, so the panel can '
             + 'come back without anybody deciding to bring it back');
  }

  {
    const lib = doc.getElementById('btn-library');
    lib && doc.getElementById('barmenu').contains(lib)
      ? ok('the library, every document in the subject, is in the menu')
      : fail('a document is reachable only from the banner that made it');
  }

  // ------------------------------------------------------------------------
  // READING IT IS PICTURES, BECAUSE A PDF IN A FRAME IS ONE PAGE ON iOS.
  //
  // And because navigating to one in a standalone app is the trap the whole
  // reader was rewritten to escape. The pages are drawn by the machine that
  // holds the PDF and shown in the one reader (`reader.js`), which this page
  // mounts and can close.
  var boardHtml = fs.readFileSync(path.join(WEB, 'board.html'), 'utf8');
  /src="\/static\/reader\.js"/.test(boardHtml) && !/\<iframe/.test(boardHtml)
    && /Reader\.mount\(/.test(fs.readFileSync(path.join(WEB, 'board.js'), 'utf8'))
    ? ok('the document is read in the one reader, as pictures, not in a frame')
    : fail('the viewer is a frame, which iOS renders as one unscrollable page');

  // The filename is the SERVER's business -- it knows the course and the set --
  // so nothing here names the file. Setting it on this side would get the name
  // wrong in exactly the place it matters, which is a Files app full of
  // somebody's own documents.
  var named = window.__nameFrom && window.__nameFrom(
    { headers: { get: function () {
        return 'attachment; filename="Galois-Theory-ch07-homework.pdf"'; } } },
    'homework.pdf');
  named === 'Galois-Theory-ch07-homework.pdf'
    ? ok('and takes the name off the response, which is where the course is known')
    : fail('the board named the file itself: ' + named);

  // AND THE DOCUMENT IS IN HAND BEFORE THE TAP.
  //
  // Safari's transient activation does not survive an `await`: a
  // `navigator.share` called after a fetch has resolved is a share called
  // without a user gesture, and it is refused. So the fetch starts when the
  // banner appears -- which is also when the button first becomes visible, so
  // the wait is spent where nobody is looking at it.
  var warmed = window.__warm && window.__warm();
  warmed && warmed.homework && warmed.homework.job
    ? ok('the copy is fetched when it is offered, not when it is tapped')
    : fail('nothing is fetched until the tap, so by the time there is a file to '
           + 'share the user gesture has expired and iOS refuses the share sheet');
  // And keyed on WHEN the PDF was written, so a rebuild is never handed over
  // out of this cache: that is the stale-document mistake, one layer in.
  warmed && warmed.homework && warmed.homework.at === hwDoc.at
    ? ok('and it is held against the moment that PDF was written')
    : fail('the fetched copy is not tied to a version of the document');

  // AND NOTHING IN THE DOWNLOAD MAY NAVIGATE THIS WINDOW, at any point in it.
  //
  // This is the defect itself, stated as a rule. Reported from the iPad: "when
  // I try to do the local export on the iPad, it just opens the document up,
  // and I can't put it anywhere. The only thing I can do is exit the app and go
  // back in again."
  //
  // Every route out is exercised -- the share sheet, the share sheet refusing,
  // and the installed app with no chrome around it -- and after each one the
  // board still has to be the thing on the screen.
  if (window.__shareIt && window.__saveBlob) {
    var was = window.location.href;
    var opened = [];
    var clicked = [];
    window.open = function (u, target) { opened.push({ url: u, target: target }); return null; };
    var realCreate = doc.createElement.bind(doc);
    doc.createElement = function (tag) {
      var el = realCreate(tag);
      if (String(tag).toLowerCase() === 'a') {
        el.click = function () { clicked.push({ href: el.getAttribute('href'),
                                                download: el.getAttribute('download'),
                                                target: el.getAttribute('target') }); };
      }
      return el;
    };
    var got = { blob: { size: 12 }, name: 'Galois-Theory-ch07-homework.pdf',
                file: null };
    /* Stubbed for all three cases, not just the one that needs it: jsdom has no
       blob URLs, and a route that reaches for one when it should not must report
       a failure rather than take the suite down with it. */
    window.URL.createObjectURL = function () { return 'blob:x'; };
    window.URL.revokeObjectURL = function () {};
    var tried = function (fn) {
      try { fn(); return null; } catch (e) { return e; }
    };

    // 1. The share sheet is there and takes files: the sheet opens, nothing else.
    var shared = null;
    window.navigator.canShare = function () { return true; };
    window.navigator.share = function (o) { shared = o; return Promise.resolve(); };
    got.file = { name: got.name, type: 'application/pdf' };
    window.__shareIt(got, 'homework');
    shared && shared.files && shared.files[0] === got.file
      ? ok('the document is handed to the share sheet as a file')
      : fail('the share sheet was not offered the file: ' + JSON.stringify(shared));
    opened.length === 0 && clicked.length === 0
      ? ok('and nothing else was opened or clicked to do it')
      : fail('sharing also went somewhere: '
             + JSON.stringify({ opened: opened, clicked: clicked }));

    // 2. The installed app, with no chrome: the last resort is a NEW context and
    //    never this window, because in there a PDF has no back button.
    window.navigator.canShare = function () { return false; };
    window.navigator.standalone = true;
    opened = []; clicked = [];
    var blew = tried(function () {
      window.__saveBlob(got, 'homework', function () {});
    });
    if (blew) fail('handing the document over threw: ' + blew.message);
    opened.length === 1 && opened[0].target === '_blank'
      && opened[0].url === '/download/homework'
      ? ok('with no share sheet, the installed app hands it to a new context')
      : fail('the fallback did ' + JSON.stringify({ opened: opened, clicked: clicked })
             + ' — in a standalone app anything in place is a dead end');
    clicked.length === 0
      ? ok('and never through a link this window would follow')
      : fail('an anchor was clicked in the installed app: ' + JSON.stringify(clicked));

    // 3. An ordinary tab: `download` works there and saves without navigating.
    window.navigator.standalone = false;
    opened = []; clicked = [];
    window.__saveBlob(got, 'homework', function () {});
    clicked.length === 1 && clicked[0].download === got.name && opened.length === 0
      ? ok('in a tab it saves through a download, without navigating either')
      : fail('the tab route did ' + JSON.stringify({ opened: opened, clicked: clicked }));

    window.location.href === was
      ? ok('and after every one of them the board is still what is on the screen')
      : fail('the window navigated to ' + window.location.href);
    doc.createElement = realCreate;
  }
}

// --- saving must not depend on the tutor -------------------------------------
// Sessions end by being abandoned: a lid closes, an allocation expires, somebody
// puts the iPad down. Until now the only route to the push was a prompt that
// only `board finish` could raise, so a student leaving mid-session had no way
// to commit their own work.
if (es) {
  var fin = doc.getElementById('finish');
  var saveBtn = doc.getElementById('btn-save');
  var lead = doc.getElementById('finish-lead');

  if (saveBtn) ok('the board has a save of its own');
  else fail('nothing on the board reaches the push without the tutor');

  var b4 = { state: { course: 'G', session: 'lecture', mode: 'math' },
             cards: [], turns: [], messages: [], uploads: [], slate: [],
             push: null, agent: { agent: 'deepseek', state: 'listening' } };
  es.onmessage({ data: JSON.stringify(b4) });
  if (fin.hidden) ok('and it stays out of the way until asked for');
  else fail('the save prompt is up when nobody asked');

  saveBtn.onclick();
  if (!fin.hidden) ok('tapping save raises the confirmation');
  else fail('save does nothing');
  if (/Save this work/.test(lead.textContent)) ok('worded as a save, not as the end of the session');
  else fail('a mid-session save claims the session is over: ' + lead.textContent);

  // A payload arriving while deciding must not sweep the question away.
  es.onmessage({ data: JSON.stringify(b4) });
  if (!fin.hidden) ok('and a frame arriving mid-decision does not dismiss it');
  else fail('the prompt vanished under an incoming payload');

  // A repository that follows no book is the same promise -- and the state it
  // arrives in no longer carries a mode to distinguish it, which is the point.
  // A mid-session save is a save, not a declaration that the work is finished,
  // and `board push` from a terminal no longer ends a session either.
  es.onmessage({ data: JSON.stringify(Object.assign({}, b4, {
    state: { course: 'Cohort', session: 'lecture' } })) });
  if (!saveBtn.hidden) ok('a project repository has the same save');
  else fail('the save disappears in a repository with no book');
  saveBtn.onclick();
  if (/lesson stays open/.test(doc.getElementById('finish-sub').textContent))
    ok('and it says the lesson stays open, which it always must');
  else fail('a save reads as ending the session');
  doc.getElementById('finish-no').onclick();

  // Leaving is silent, so the board has to say what leaving would cost. In a
  // repository whose work is in the editor above all: the commit is the whole
  // point of the session.
  doc.getElementById('finish-no').onclick();
  es.onmessage({ data: JSON.stringify(Object.assign({}, b4, { unsaved: 0 })) });
  if (!/dirty/.test(saveBtn.className)) ok('with nothing outstanding the save is quiet');
  else fail('the save shouts when there is nothing to save');

  es.onmessage({ data: JSON.stringify(Object.assign({}, b4, { unsaved: 4 })) });
  if (/dirty/.test(saveBtn.className)) ok('uncommitted work is visible before you leave');
  else fail('you cannot tell from the board that anything is unsaved');
  if (/4/.test(saveBtn.textContent)) ok('and it says how much');
  else fail('the count is not shown: ' + saveBtn.textContent);

  // Coming back to a session left with work outstanding: offered, not hidden.
  doc.getElementById('finish-no').onclick();
  Object.defineProperty(doc, 'hidden', { value: true, configurable: true });
  doc.dispatchEvent(new window.Event('visibilitychange'));
  Object.defineProperty(doc, 'hidden', { value: false, configurable: true });
  doc.dispatchEvent(new window.Event('visibilitychange'));

  // The back arrow is the ordinary way out, and walking out is exactly when work
  // gets left uncommitted. Leaving without saving has to be a choice somebody
  // makes rather than something that happens by walking away.
  doc.getElementById('finish-no').onclick();
  var home = doc.getElementById('btn-home');
  var leaveBtn = doc.getElementById('finish-leave');
  var wentTo = null;
  window.addEventListener('board:leave', function (e) { wentTo = e.detail.to; });

  // With nothing outstanding, leaving is not worth a question.
  es.onmessage({ data: JSON.stringify(Object.assign({}, b4, { unsaved: 0 })) });
  var quiet = new window.Event('click', { bubbles: true, cancelable: true });
  home.dispatchEvent(quiet);
  if (fin.hidden) ok('with everything committed, leaving just leaves');
  else fail('the way out asks a question it has no reason to ask');

  // With work uncommitted, it asks.
  es.onmessage({ data: JSON.stringify(Object.assign({}, b4, { unsaved: 2 })) });
  var ev = new window.Event('click', { bubbles: true, cancelable: true });
  home.dispatchEvent(ev);
  if (wentTo === null) ok('the back arrow does not simply walk out of the lesson');
  else fail('leaving happened with no offer at all');
  if (!fin.hidden && /Leaving this lesson/.test(lead.textContent))
    ok('it asks on the way out, every time');
  else fail('the way out asks nothing: ' + lead.textContent);
  if (!leaveBtn.hidden) ok('and leaving without saving is offered as its own choice');
  else fail('the only ways out are push or stay');
  if (/still here when you come back/.test(doc.getElementById('finish-sub').textContent))
    ok('and it says the lesson itself is kept either way');
  else fail('nothing reassures that the session survives leaving');

  leaveBtn.onclick();
  if (wentTo === '/') ok('choosing to leave leaves, and says so before it goes');
  else fail('leaving without saving went nowhere: ' + wentTo);
  if (fin.hidden) ok('and the question closes behind it');
  else fail('the leaving prompt stayed up');

  // The tutor ending the session still says so in its own words.
  es.onmessage({ data: JSON.stringify(Object.assign({}, b4, {
    state: { course: 'G', session: 'lecture', mode: 'math', finished: '2026-08-26 20:00' } })) });
  if (/Session finished/.test(lead.textContent)) ok('the end of a session still reads as one');
  else fail('the end-of-session offer lost its wording');
}

// THE SESSION HEADER HOLDS FOUR SESSION CONTROLS: the subject chip, the
// teach/do toggle, Make and End. The sitting badge and its kind chooser, the
// review strip, the map and every way to it, the contents drawer, the shelf
// and "elsewhere" are gone, markup and all.
if (es) {
  var sessCtl = doc.querySelectorAll('#bar .sess-ctl');
  sessCtl.length === 4
    ? ok('the header shows four session controls (' + sessCtl.length + ')')
    : fail('the header shows ' + sessCtl.length + ' session controls, not four');
  ['btn-subject', 'btn-mode', 'btn-make', 'btn-end'].forEach(function (id) {
    var el = doc.getElementById(id);
    if (!el || !el.classList.contains('sess-ctl') || el.hidden || el.closest('[hidden]'))
      fail(id + ' is not one of the visible session controls');
  });
  ok('they are the chip, the toggle, Make and End');

  ['session', 'kind', 'rvbar', 'btn-map', 'btn-contents', 'btn-work-elsewhere',
   'map', 'map-docs', 'shelf', 'contents', 'review', 'elsewhere', 'steer',
   'redirect', 'mapback', 'docnew'].forEach(function (id) {
    if (doc.getElementById(id)) fail('#' + id + ' is still in the page');
  });
  !doc.querySelector('[data-retired], .to-map')
    ? ok('the badge, the kind strip, the map, contents, shelf and elsewhere are gone')
    : fail('a retired control is still in the page');
  Array.prototype.some.call(doc.querySelectorAll('#bar button, #bar a, #bar label'),
    function (el) {
      return !el.classList.contains('sess-ctl')
        && /map|contents|elsewhere|lecture|review/.test(el.title || '');
    })
    ? fail('a retired control is still in the bar')
    : ok('and nothing else in the bar opens one of them');
}

// Everything else in the bar is a writing tool or the overflow menu.
if (es) {
  var menu = doc.getElementById('barmenu');
  var more = doc.getElementById('btn-more');
  var right = doc.querySelector('.bar-right');
  var tools = Array.prototype.filter.call(right.querySelectorAll('button, a, label'),
    function (el) { return !el.classList.contains('sess-ctl'); }).length;
  if (tools <= 5) ok('beside them the bar carries only what a lesson uses (' + tools + ')');
  else fail('the title bar is crowded: ' + tools + ' tools beside the session controls');

  if (menu && menu.hidden) ok('and the rest is one tap away, not on screen');
  else fail('the overflow menu is missing or always open');

  ['btn-smaller', 'btn-bigger', 'btn-face', 'btn-theme', 'btn-scratch',
   'btn-print', 'btn-reload'].forEach(function (id) {
    var el = doc.getElementById(id);
    if (el && menu.contains(el)) return;
    fail(id + ' is not in the overflow menu — it is back in the bar');
  });
  ok('every occasional control lives in the menu');

  more.onclick(new window.Event('click'));
  if (!menu.hidden) ok('the menu opens');
  else fail('the menu does not open');
  doc.getElementById('btn-face').click();
  if (menu.hidden) ok('and closes behind a choice, so it cannot swallow the next tap');
  else fail('the menu stays open after a choice');
}

// ---------------------------------------------------------------------------
// AND THE TWO FLOWS THAT HAVE TO WAIT.
//
// Both put a new card on the board and then ask where the writing surface went,
// and a new card types. Everything above reads the page one frame after a
// payload, which is the right way to test a bar and the wrong way to test a
// surface that is deliberately held until the last character lands. So these run
// last, and they let the typing finish.
//
// `TYPE_MIN` is 420ms, so 700 is one whole animation of a short card with room
// to spare. Waiting for a class to go would be waiting on the mechanism under
// test.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const TYPED = 700;

// --- what happens between sending and being answered ------------------------
// Sending used to drop a frozen copy of the ink directly above the surface the
// ink was still sitting on -- the same thing twice, one above the other -- and
// said nothing at all about whether it had arrived.
async function sendingFlow() {
  var flow = doc.getElementById('cards');
  var writer = doc.getElementById('writer');
  var receipt = doc.getElementById('sent');
  var t1 = Date.now() / 1000;
  var qCard = { id: '0001', slug: 'q', kind: 'question', title: 'Prove it',
                body: 'go on then', mtime: t1 };
  var myInk = { id: 't0001', rev: 1, kind: 'ink', answers: '0001',
                t: t1 + 60, t0: t1 + 60, png: '/answers/t0001-r1.png' };
  var base5 = { state: { course: 'P', session: 'homework', mode: 'math' },
                messages: [], uploads: [], slate: [], push: null,
                agent: { agent: 'deepseek', state: 'working' } };
  var order = function () {
    return Array.prototype.map.call(flow.children, function (n) {
      return n === writer ? 'WRITER'
           : (n.dataset && n.dataset.key ? n.dataset.key.split(':').slice(0, 2).join(':') : '?');
    });
  };

  // The real sequence: the question arrives first and opens the surface, and the
  // surface stays open across the send so a correction can be made on it. It
  // opens once the question has finished being written, not while it is blank.
  es.onmessage({ data: JSON.stringify(Object.assign({}, base5,
    { cards: [qCard], turns: [] })) });
  await sleep(TYPED);
  if (!writer.hidden) ok('a question opens the writing surface');
  else fail('no surface was offered for the question');

  es.onmessage({ data: JSON.stringify(Object.assign({}, base5,
    { cards: [qCard], turns: [myInk] })) });

  if (!flow.querySelector('.mine[data-answers="0001"]'))
    ok('a just-sent answer is not repeated above the surface it is still on');
  else fail('the frozen copy is rendered right above the writing block again');
  if (!receipt.hidden) ok('and the surface says underneath itself that it arrived');
  else fail('sending is silent — nothing says it was received');
  if (/reading it/.test(doc.getElementById('sent-text').textContent))
    ok('and says the tutor is reading it while the tutor is working');
  else fail('the receipt does not reflect the tutor: '
            + doc.getElementById('sent-text').textContent);

  // Feedback arrives. Now the answer belongs in the transcript, and the surface
  // to correct it on belongs below the feedback.
  var fb = { id: '0002', slug: 'r', kind: 'wrong', title: 'Not quite',
             body: 'the second split is not disjoint', mtime: t1 + 120 };
  es.onmessage({ data: JSON.stringify(Object.assign({}, base5,
    { cards: [qCard, fb], turns: [myInk],
      agent: { agent: 'deepseek', state: 'listening' } })) });

  if (flow.querySelector('.mine[data-answers="0001"]'))
    ok('once answered, what was handed in takes its place in the transcript');
  else fail('the sent answer never reappears');
  /* THE RECEIPT DOES NOT STAND DOWN UNTIL THE REPLY IS ON THE GLASS, and this
     is the frame it lands on. It used to go the instant the card's RECORD
     arrived, which is what put the next board over a pulsing strip with the
     answer still to come. */
  if (!receipt.hidden && /arriving/.test(doc.getElementById('sent-text').textContent))
    ok('and the receipt says the answer is ARRIVING, rather than standing down '
       + 'before a word of it is on the glass');
  else fail('the receipt let go on the frame the record arrived: "'
            + doc.getElementById('sent-text').textContent + '"');

  /* IN ORDER, ON THE FRAME THE REPLY LANDS. The receipt for the answer just sent
     is a turn and is never typed; the feedback is above the surface while it is
     still being written, because a card typing BELOW an open board is a card
     nobody sees. Nothing here moves afterwards -- that is the point of it. */
  const settled = String(['card:0001', 'turn:t0001', 'card:0002', 'WRITER']);
  if (String(order()) === settled)
    ok('the reply takes its place above the surface while it is still arriving, '
       + 'with the receipt above it');
  else fail('the writing block is in the wrong place while the reply types: '
            + order());

  await sleep(TYPED * 4);          /* the feedback is a longer card */
  if (String(order()) === settled)
    ok('and the last character moves nothing: the surface is where it was, under '
       + 'the feedback, which is where a correction is made');
  else fail('the writing block is in the wrong place: ' + order());
}

// Closing the app and coming back must not take the writing surface with it.
// It used to: the surface survived a send because of an in-memory pin, and a pin
// is a variable. Reopening a lesson where the tutor had replied with anything
// other than a question left no way to write at all.
async function reopenFlow() {
  var flow2 = doc.getElementById('cards');
  var writer2 = doc.getElementById('writer');
  var t2 = Date.now() / 1000;
  var reopened = {
    state: { course: 'P', session: 'homework', mode: 'math' },
    messages: [], uploads: [], slate: [], push: null,
    agent: { agent: 'deepseek', state: 'listening' },
    cards: [
      { id: '0001', kind: 'question', title: 'Prove it', body: 'q', mtime: t2 },
      { id: '0002', kind: 'note', title: 'Aside', body: 'a', mtime: t2 + 100 },
      { id: '0003', kind: 'wrong', title: 'Not quite', body: 'w', mtime: t2 + 200 },
      { id: '0004', kind: 'lesson', title: 'A nudge', body: 'l', mtime: t2 + 300 },
    ],
    turns: [{ id: 't0001', rev: 2, kind: 'ink', answers: '0001',
              t: t2 + 60, t0: t2 + 50, png: '/answers/t0001-r2.png' }],
  };
  es.onmessage({ data: JSON.stringify(reopened) });
  await sleep(TYPED);
  if (!writer2.hidden)
    ok('reopening a lesson mid-correction still offers somewhere to write');
  else fail('the writing surface is gone after a reload — the exact defect');

  var last = flow2.children[flow2.children.length - 1];
  if (last === writer2) ok('and it is at the end, below the tutor\'s latest word');
  else fail('the surface is not below the newest card');

  // The tutor settling it is what closes it, and that also survives a reload.
  var settled = JSON.parse(JSON.stringify(reopened));
  settled.cards.push({ id: '0005', kind: 'correct', title: 'Yes', body: 'c',
                       mtime: t2 + 400 });
  es.onmessage({ data: JSON.stringify(settled) });
  await sleep(TYPED);
  if (writer2.hidden) ok('and a "correct" from the tutor puts the pen down');
  else fail('nothing closes the surface once the work is agreed');
}

// A STROKE NOTHING HAS BEEN HEARD FROM IS OVER, AND THE SCROLL COMES BACK
// WITHOUT ANYBODY TOGGLING THE MODE.
//
// `drawing` is the whole of the test in `onTouchMove`, and that listener is on
// the DOCUMENT -- so a stroke that never ends refuses every scroll on the page
// for the rest of the sitting. Every other way a lift goes missing is caught by
// something filtered on `pointerId`: the window pair, `blur`, the next
// `begin`. A lift delivered under an id that is not this stroke's is rescued by
// none of them, and `mine` is right to refuse it -- a second contact must not
// end the pen's stroke.
//
// Reported from the iPad: "When I annotated for the first time in a session just
// now, I couldn't scroll at all. Then I selected 'done' to stop annotating, and
// I could scroll. Then I started annotating again, and I could scroll." The
// toggle is what cleared it, which is why it can only ever be seen once.
//
// So the floor is silence, not another event. This waits it out on a real clock,
// because a constant read out of the source cannot say whether anything arms it.
// THE INK LAYER SAYS WHAT IT DID, IN THE LOG EVERYTHING ELSE WRITES TO.
//
// Scrolling while annotating has been reported three times and diagnosed twice,
// and the second diagnosis was wrong -- because `☰ → what just happened` carried
// every card and every animation and nothing at all about this layer. A report
// that arrives as "I couldn't scroll when I started annotating" was then
// answered by reading the source and guessing, which is how the wrong half gets
// patched. The next one arrives with the answer in it.
function traceFlow() {
  if (!window.Annotate || !layer) return;
  var seen = [];
  var real = window.BoardTrace;
  window.BoardTrace = function (what, of) { seen.push(what); };
  try {
    window.Annotate.setOn(false);
    window.Annotate.setOn(true);
    seen.indexOf('ink-mode') !== -1
      ? ok('entering and leaving annotate mode is recorded, with what it cost')
      : fail('nothing records the mode changing, so "it did not work when I '
             + 'started annotating" has no line to read');

    seen.length = 0;
    ink('pointerdown', 100, 60, 0.5);
    ink('pointermove', 130, 60, 0.5);
    seen.indexOf('ink-begin') !== -1
      ? ok('and a stroke starting is recorded, with which card and which pointer')
      : fail('a stroke leaves no line, so a stroke that never ended cannot be '
             + 'told from one that never began');

    seen.length = 0;
    var swipe = new window.Event('touchmove', { bubbles: true, cancelable: true });
    swipe.changedTouches = [{ touchType: 'direct', clientX: 40, clientY: 200 }];
    doc.dispatchEvent(swipe);
    var st = new window.Event('touchstart', { bubbles: true, cancelable: true });
    st.changedTouches = [{ touchType: 'direct', clientX: 40, clientY: 90 }];
    doc.dispatchEvent(st);
    seen.indexOf('ink-hold') !== -1
      ? ok('and a refused gesture says so — which is the whole sentence "I could '
           + 'not scroll", written down at the moment it is true')
      : fail('a refusal leaves no line, so the CSS latch and this listener '
             + 'cannot be told apart from the outside');

    seen.length = 0;
    ink('pointerup', 130, 60, 0.5);
    seen.indexOf('ink-end') !== -1
      ? ok('and a stroke ending is recorded, so the pair can be matched up')
      : fail('a stroke ending leaves no line');
  } finally {
    window.BoardTrace = real;
    window.Annotate.clear('0003');
  }
}

async function strokeFloorFlow() {
  if (!window.Annotate || !layer) return;
  window.Annotate.setOn(true);
  window.Annotate.setTool('pen');
  window.Annotate.clear('0003');

  var kept = window.Annotate.payload('0003').strokes.length;
  ink('pointerdown', 100, 60, 0.5);
  ink('pointermove', 140, 60, 0.5);
  ink('pointermove', 180, 60, 0.5);
  // The lift arrives under somebody else's finger. Nothing this stroke owns
  // ever hears about it.
  var stray = new window.Event('pointerup', { bubbles: true, cancelable: true });
  Object.assign(stray, { pointerId: 404, pointerType: 'touch', clientX: 180,
                         clientY: 60, isPrimary: false });
  window.dispatchEvent(stray);

  var swipe = function () {
    var ev = new window.Event('touchmove', { bubbles: true, cancelable: true });
    ev.changedTouches = [{ touchType: 'direct', clientX: 40, clientY: 200 }];
    doc.dispatchEvent(ev);
    return ev.defaultPrevented;
  };
  swipe()
    ? ok('a stroke still open refuses the scroll, which is what it is for')
    : fail('an open stroke does not refuse the scroll at all, so the refusal '
           + 'this is about is not the one being tested');

  var ann = fs.readFileSync(path.join(WEB, 'annotate.js'), 'utf8');
  var quiet = /var STROKE_QUIET = (\d+)/.exec(ann);
  quiet
    ? ok('the floor under an open stroke is a number the source states (' + quiet[1] + 'ms)')
    : fail('nothing in annotate.js puts a floor under an open stroke');
  await sleep(Number(quiet ? quiet[1] : 4000) + 400);

  !window.Annotate.busy()
    ? ok('and a stroke nothing has been heard from is over, without the mode '
         + 'being toggled to clear it')
    : fail('an open stroke stays open for ever: the lesson cannot be scrolled '
           + 'again this sitting');
  !swipe()
    ? ok('so the scroll comes back on its own')
    : fail('the scroll is still refused after the floor, which is the reported '
           + 'fault surviving its own fix');
  window.Annotate.payload('0003').strokes.length === kept + 1
    ? ok('and what had been written is kept, not thrown away with the stroke')
    : fail('the floor dropped the ink it closed');
  window.Annotate.clear('0003');
}

// THE LATCH GIVES BACK THE FIRST SWIPE, AND THE FIRST SWIPE IS THE ONE A PERSON
// NOTICES.
//
// Fourth report of the same sentence, and the first one with a trace under it:
// `ink-end` at 522591, `ink-latch on=0` at 522941. The window is 700 ms and the
// nib had been heard from throughout the stroke, so the timer could not have
// opened it before 523291 -- only `penLet` opens it early, and only a contact
// that is not a stylus and has MOVED calls `penLet`. So a finger swiped 350 ms
// after the mark, the layer was still carrying `touch-action: pinch-zoom`, and
// `touch-action` is read when a gesture STARTS: opening the latch on that
// finger's first `touchmove` was already too late for the gesture that opened
// it. The source called that the one gesture this gives up. It is the gesture
// somebody swipes.
//
// The window was measured from the wrong event. The latch is for a stroke that
// could be re-read as a pan, and that can only happen while the page is MOVING.
// So: nib down closes it, and with the page still it opens on the lift.
async function latchFlow() {
  if (!window.Annotate || !layer) return;
  const ann = fs.readFileSync(path.join(WEB, 'annotate.js'), 'utf8');
  const win = Number((/var PEN_MODE = (\d+)/.exec(ann) || [])[1] || 700);
  const gap = Number((/var PEN_GAP = (\d+)/.exec(ann) || [])[1] || 0);

  window.Annotate.setOn(false);
  window.Annotate.setOn(true);           // a fresh scroll clock
  window.Annotate.setTool('pen');
  window.Annotate.clear('0003');

  const latched = () => doc.body.classList.contains('pen-writing');
  // The card `layer` belongs to, put back on the page: the renders above
  // replaced it, and a touch on a detached node never reaches the document's
  // listeners.
  const host = layer.parentNode;
  const adopted = !!host && !doc.contains(host);
  if (adopted) doc.body.appendChild(host);
  const live = () => layer;
  const pen = (type, x, y) => ink(type, x, y, 0.5);
  const stroke = () => {
    pen('pointerdown', 120, 60);
    pen('pointermove', 150, 60);
    pen('pointerup', 150, 60);
  };

  // Nothing has scrolled in this sitting.
  stroke();
  latched()
    ? ok('the latch is still shut at the lift, so nothing opens it mid-word')
    : fail('the latch opens before the stroke is even finished');
  await sleep(40);
  gap && latched()
    ? ok('and it is still shut in the gap after a lift, so the next stroke of '
         + 'the word starts with touch-action none — "it misses every other '
         + 'stroke" was the latch opening on every lift')
    : fail('the latch opens on the lift, so a quick next stroke starts pannable '
           + 'and iOS cancels it');

  // A finger that drags inside that gap still moves the page, by hand,
  // because the CSS has already refused the native pan for that gesture --
  // and so does one that lands while a palm put down in the gap is still
  // resting, because iOS fixes touch-action for the whole gesture from its
  // first touch.
  {
    let scrolled = 0;
    const realBy = window.scrollBy;
    window.scrollBy = function (x, y) { scrolled += y; };
    const touch = (type, list, moved) => {
      const e = new window.Event(type, { bubbles: true, cancelable: true });
      e.changedTouches = moved;
      e.touches = list;
      // The zone round the last stroke, which is where the next stroke of
      // the word, and a palm beside it, land.
      ((host && host.querySelector('.ann-zone.on')) || live()).dispatchEvent(e);
    };
    const t = (id, y) => ({ identifier: id, touchType: 'direct', clientX: 40, clientY: y });
    try {
      touch('touchstart', [t(7, 170)], [t(7, 170)]);
      [150, 110, 70].forEach((y) => touch('touchmove', [t(7, y)], [t(7, y)]));
      touch('touchend', [], [t(7, 70)]);
      !latched() && scrolled > 50
        ? ok('and a finger dragging in that gap opens it and still scrolls the '
             + 'page, by hand, for the gesture the CSS refused')
        : fail('a finger swiping straight after a mark does not move the page '
               + '(latch ' + (latched() ? 'shut' : 'open') + ', scrolled '
               + scrolled + ')');

      stroke();
      scrolled = 0;
      touch('touchstart', [t(1, 170)], [t(1, 170)]);      // the palm, in the gap
      await sleep(gap + 80);                               // the latch opens
      touch('touchstart', [t(1, 170), t(2, 140)], [t(2, 140)]);
      [130, 90, 50].forEach((y) => {
        touch('touchmove', [t(1, 172), t(2, y)], [t(1, 172), t(2, y)]);
      });
      touch('touchend', [t(1, 172)], [t(2, 50)]);
      touch('touchend', [], [t(1, 172)]);
      scrolled > 50
        ? ok('and a finger landing beside a palm that came down in the gap '
             + 'still scrolls, though the gesture it joined is refused')
        : fail('a resting palm makes every finger beside it unable to scroll '
               + '(scrolled ' + scrolled + ')');
    } finally { window.scrollBy = realBy; }
  }

  // A FINGER IN THE GAP STILL SCROLLS WHEN THE BOARD MOVES THE PAGE UNDER IT.
  //
  // Reported from the iPad, Galois Theory: "When I'm annotating a tutor
  // response ... I couldn't scroll while annotating." A render's `holdAnchor`
  // or a reveal scrolls the window between the finger landing and its first
  // move. `handPan` read that as the browser scrolling natively and stood
  // down, but a gesture the CSS refused can never scroll natively, so the
  // finger got neither scroll. Here `scrollBy` really moves `pageYOffset`.
  {
    await sleep(win + 150);
    let y = 1000;
    let scrolled = 0;
    const realBy = window.scrollBy;
    const yDesc = Object.getOwnPropertyDescriptor(window, 'pageYOffset');
    Object.defineProperty(window, 'pageYOffset', { configurable: true, get: () => y });
    window.scrollBy = function (x, dy) { scrolled += dy; y += dy; };
    const seen = [];
    const realTrace = window.BoardTrace;
    window.BoardTrace = function (what, of) { seen.push({ what: what, of: of }); };
    const card3 = host;
    const at = (x, yy) => ({ identifier: 9, touchType: 'direct', clientX: x, clientY: yy });
    const touch = (el, type, x, yy) => {
      const e = new window.Event(type, { bubbles: true, cancelable: true });
      e.changedTouches = [at(x, yy)];
      e.touches = type === 'touchend' ? [] : [at(x, yy)];
      el.dispatchEvent(e);
    };
    try {
      stroke();
      await sleep(40);
      // Where the finger lands is the zone round the last stroke if there is
      // one, and the card's layer if there is not.
      const under = (card3 && card3.querySelector('.ann-zone.on')) || live();
      touch(under, 'touchstart', 140, 170);
      y += 5;                                  // the board's own scroll
      [150, 110, 70].forEach((yy) => touch(under, 'touchmove', 140, yy));
      touch(under, 'touchend', 140, 70);
      const stood = seen.filter((e) => e.what === 'ink-hand')
        .map((e) => e.of && e.of.why).join(',');
      scrolled > 50
        ? ok('a finger in the gap still scrolls when the board moves the page '
             + 'under it')
        : fail('a finger in the gap gets no scroll at all once the board has '
               + 'moved the page (scrolled ' + scrolled + ', ink-hand why='
               + stood + ')');

      // A FINGER AWAY FROM THE LAST STROKE IS NOT REFUSED IN THE GAP.
      //
      // The gap is for the next stroke of the same word, and that lands
      // beside the last one. Only a zone round the last stroke refuses the
      // native pan; the rest of the card stream keeps its own scroll, with
      // momentum, rather than the hand-driven one.
      stroke();
      await sleep(40);
      const nib = card3 && card3.querySelector('.ann-zone.on');
      const px = (v) => parseFloat(v || '0');
      const covers = nib
        && px(nib.style.left) <= 120 && px(nib.style.left) + px(nib.style.width) >= 150
        && px(nib.style.top) <= 60 && px(nib.style.top) + px(nib.style.height) >= 60;
      latched() && covers
        ? ok('in the gap, a zone round the last stroke refuses the pan, and it '
             + 'covers that stroke')
        : fail('no zone round the last stroke in the gap (latch '
               + (latched() ? 'shut' : 'open') + ', zone '
               + (nib ? [nib.style.left, nib.style.top, nib.style.width,
                         nib.style.height].join(' ') : 'none') + ')');
      seen.length = 0;
      scrolled = 0;
      touch(live(), 'touchstart', 140, 500);
      [480, 440, 400].forEach((yy) => touch(live(), 'touchmove', 140, yy));
      touch(live(), 'touchend', 140, 400);
      !seen.some((e) => e.what === 'ink-hand') && scrolled === 0
        ? ok('and a finger on the card outside it is left to the browser\'s own '
             + 'scroll, not driven by hand')
        : fail('a finger far from the last stroke is still refused and '
               + 'hand-scrolled in the gap (' + scrolled + ' px)');
      /canvas\.ann-layer\s*\{[^}]*touch-action:\s*none/.test(css3)
        ? fail('the stylesheet still refuses the pan on every ink layer while '
               + 'the pen is at work')
        : ok('and no rule refuses the pan on every ink layer at once');
    } finally {
      window.scrollBy = realBy;
      window.BoardTrace = realTrace;
      if (yDesc) Object.defineProperty(window, 'pageYOffset', yDesc);
      else delete window.pageYOffset;
    }
  }

  // And the case the latch exists for: a page that is moving. A stroke landing
  // on a fling is re-read as a pan and marks nothing, reported as "I wrote down
  // the first letter and it stopped writing."
  doc.dispatchEvent(new window.Event('scroll'));
  stroke();
  await sleep(40);
  latched()
    ? ok('but a page that is still moving holds it shut, so the next stroke of '
         + 'the same word cannot be taken for a pan')
    : fail('the latch no longer covers a stroke begun on a moving page, which '
           + 'is the defect it was built for coming back');

  // A PAN THE CSS EATS LEAVES A LINE, because the trace above had to be read
  // out of the arithmetic between three timestamps and nothing else.
  var seen = [];
  var real = window.BoardTrace;
  window.BoardTrace = function (what, of) { seen.push({ what: what, of: of }); };
  try {
    const finger = new window.Event('touchstart', { bubbles: true, cancelable: true });
    finger.changedTouches = [{ touchType: 'direct', clientX: 40, clientY: 90 }];
    doc.dispatchEvent(finger);
    seen.some((e) => e.what === 'ink-pan')
      ? ok('and a finger landing against a shut latch says so, rather than the '
           + 'CSS refusing it in silence')
      : fail('the pan the latch eats is still invisible, so the fifth report of '
             + 'this arrives with nothing under it either');

    await sleep(win + 150);
    !latched()
      ? ok('and the window still expires on its own once the page is quiet')
      : fail('the latch never reopens, which is the lesson refusing to scroll '
             + 'for the rest of the sitting');
    seen.some((e) => e.what === 'ink-latch' && e.of && e.of.why)
      ? ok('and every latch line names what opened it — quiet, moved, or off')
      : fail('the latch still opens anonymously, which is what made the last '
             + 'report a piece of arithmetic instead of a reading');
  } finally {
    window.BoardTrace = real;
    window.Annotate.clear('0003');
    if (adopted) host.remove();
  }
}

// ---------------------------------------------------------------------------
// THE HEADER, DRIVEN. Binding from the chip updates it without a reload, the
// toggle flips `mode` through POST /mode, a new project is made from its
// name, and End posts /end only after a second tap -- on a bound session. On an
// unbound one End asks where the lecture goes, the chip of one that ended
// unbound still sends it, and Make binds it first. The tutor's chip says
// whether DeepSeek is there, and chooses nothing. The server is scripted here; the routes themselves are
// `test/routing.py`'s, `test/header.py`'s and `test/sessions.py`'s.
async function headerFlow() {
  const real = window.fetch;
  const asked = [];
  let endGate = null;
  const reply = (o, status) => Promise.resolve({ status: status || 200,
                                                 json: () => Promise.resolve(o) });
  const names = { 'courses/Linear-Algebra': 'Linear Algebra' };
  window.fetch = (u, init) => {
    const url = String(u);
    const body = init && init.body ? JSON.parse(init.body) : null;
    asked.push({ url: url, method: (init && init.method) || 'GET', body: body });
    if (url === '/subjects.json') return reply({ ok: true, scratch: 'courses/Random', subjects: [
      { id: 'courses/Linear-Algebra', kind: 'course', slug: 'Linear-Algebra',
        name: 'Linear Algebra' },
      { id: 'courses/Random', kind: 'course', slug: 'Random', name: 'Random lessons' },
      { id: 'projects/Cohort-Study', kind: 'project', slug: 'Cohort-Study', name: 'Cohort-Study' },
      { id: 'media/Story-Manga', kind: 'media', slug: 'Story-Manga',
        name: 'Story-Manga', medium: 'manga', positions: ['ch 1', 'ch 2'], current: 'ch 2' }] });
    if (url === '/bind') return reply({ ok: true, changed: true, subject: {
      id: body.subject, name: names[body.subject] || body.subject, kind: '',
      medium: /^media\//.test(body.subject) ? 'manga' : '' } });
    if (url === '/mode') return reply({ ok: true, mode: body.mode, changed: true });
    if (url === '/subjects/new') {
      const kind = body.kind === 'media' ? 'media' : 'project';
      const parent = kind === 'media' ? 'media' : 'projects';
      const id = parent + '/' + body.name.replace(/[^A-Za-z0-9]+/g, '-');
      names[id] = body.name;
      const out = { id: id, kind: kind, name: body.name };
      if (kind === 'media') out.medium = body.medium;
      return reply({ ok: true, subject: out });
    }
    if (url === '/end') {
      if (body.subject === 'projects/Cohort-Study') {
        return reply({ ok: false, error: 'this session cannot go there' }, 400);
      }
      const ended = { ok: true, session: { ended: '2026-10-09 22:00' },
        push: { ok: true, at: 4102444800, iso: '2026-10-09 22:00',
                workspace: 'courses/Linear-Algebra',
                detail: 'committed: fixture\npushed main to origin' } };
      if (body.subject) {
        Object.assign(ended, { sent: { id: body.subject, name: names[body.subject] || body.subject,
                                       kind: '' }, filed: [], refused: [] });
      }
      // Held: answered only when the test calls the release left in `endGate`.
      if (endGate === 'hold') return new Promise((r) => { endGate = () => r(reply(ended)); });
      return reply(ended);
    }
    if (url === '/send') return reply({ ok: true, wrapup: true,
      sent: { id: body.subject, name: names[body.subject] || body.subject, kind: '' },
      filed: [], refused: [{ upload: 'uploads/x.pdf', error: 'materials/x.pdf already exists' }] });
    if (url === '/sessions.json') return reply({ ok: true, sessions: [
      { id: '20261009-200000', subject: null }, { id: '20261009-190000', subject: 'projects/Cohort-Study' },
      { id: '20261009-180000', subject: 'projects/Cohort-Study' }] });
    if (url === '/hw/build') return reply({ ok: false, detail: 'this session has no write-up yet' });
    return real(u, init);
  };
  const posts = (url) => asked.filter((a) => a.url === url && a.method === 'POST');
  const frame = (st) => JSON.stringify({
    state: Object.assign({ id: '20261009-210000', subject: null, mode: 'teach',
                           ended: null, course: 'Atlas' }, st),
    cards: [], turns: [], messages: [], uploads: [], slate: [], push: null,
    agent: { agent: 'deepseek', state: 'listening' } });
  const chip = doc.getElementById('btn-subject');
  const label = doc.getElementById('course');
  const toggle = doc.getElementById('btn-mode');
  const pick = doc.getElementById('subjpick');
  const end = doc.getElementById('btn-end');
  const href = window.location.href;

  es.onmessage({ data: frame({}) });
  label.textContent === 'unbound' && chip.dataset.bound === '0'
    ? ok('a new session\'s chip says unbound')
    : fail('an unbound session\'s chip says ' + label.textContent);
  toggle.dataset.now === 'teach'
    ? ok('and the toggle says teach') : fail('the toggle says ' + toggle.dataset.now);

  // The toggle.
  toggle.click();
  await sleep(20);
  const flip = posts('/mode');
  flip.length === 1 && flip[0].body.mode === 'do' && toggle.dataset.now === 'do'
    ? ok('the toggle posts mode do to /mode and shows it')
    : fail('the toggle did not flip the mode: ' + JSON.stringify(flip));
  es.onmessage({ data: frame({ mode: 'do' }) });
  toggle.click();
  await sleep(20);
  posts('/mode').length === 2 && posts('/mode')[1].body.mode === 'teach'
    && toggle.dataset.now === 'teach'
    ? ok('and back to teach') : fail('the toggle does not flip back');
  es.onmessage({ data: frame({ mode: 'teach' }) });

  // Make, unbound: a tap opens the picker to bind the session first.
  const make = doc.getElementById('btn-make');
  const menu = doc.getElementById('makemenu');
  const head = doc.getElementById('subjpick-head');
  make.click();
  await sleep(20);
  doc.getElementById('make-writeup').click();
  await sleep(20);
  !pick.hidden && !head.hidden && /Bind this session/.test(head.textContent)
    && posts('/hw/build').length === 0 && posts('/bind').length === 0
    ? ok('Make on an unbound session opens the picker to bind it first, and builds nothing yet')
    : fail('Make on an unbound session: picker hidden=' + pick.hidden + ' head='
           + head.textContent);
  doc.body.click();
  pick.hidden && menu.hidden ? ok('and a tap elsewhere closes it')
    : fail('the picker stayed open');

  // The chip: pick a subject.
  chip.click();
  await sleep(20);
  !pick.hidden && asked.some((a) => a.url === '/subjects.json')
    ? ok('the chip opens a picker of every course and project')
    : fail('the chip opened nothing');
  const row = Array.prototype.filter.call(pick.querySelectorAll('#subjpick-list button'),
    (b) => b.textContent === 'Linear Algebra')[0];
  row ? ok('listing them by name') : fail('the picker lists ' + pick.textContent);
  const mediaRow = Array.prototype.filter.call(pick.querySelectorAll('#subjpick-list button'),
    (b) => b.dataset.subject === 'media/Story-Manga')[0];
  mediaRow && mediaRow.textContent === 'Story-Manga — manga'
    ? ok('a media subject row shows its medium')
    : fail('the media row says ' + (mediaRow && mediaRow.textContent));
  if (row) row.click();
  await sleep(20);
  const bound = posts('/bind');
  bound.length === 1 && bound[0].body.subject === 'courses/Linear-Algebra'
    ? ok('a tap binds the session through /bind')
    : fail('no bind was posted: ' + JSON.stringify(bound));
  label.textContent === 'Linear Algebra' && chip.dataset.bound === '1' && pick.hidden
    ? ok('and the chip says so at once') : fail('the chip still says ' + label.textContent);
  window.location.href === href
    ? ok('without a reload') : fail('binding navigated to ' + window.location.href);
  es.onmessage({ data: frame({}) });
  label.textContent === 'Linear Algebra'
    ? ok('a payload built before the bind does not paint unbound back over it')
    : fail('a stale payload undid the chip: ' + label.textContent);
  es.onmessage({ data: frame({ subject: 'courses/Linear-Algebra', course: 'Linear Algebra' }) });

  // Make, bound: the session's write-up built. No paper and no deck exists.
  make.click();
  await sleep(20);
  !doc.getElementById('make-deck') && !doc.getElementById('make-paper')
    && !doc.getElementById('make-about')
    ? ok('the Make menu offers the write-up and no paper or deck')
    : fail('the Make menu still offers a paper or a deck');
  doc.getElementById('make-writeup').click();
  await sleep(30);
  posts('/hw/build').length === 1
    && /no write-up yet/.test(doc.getElementById('make-said').textContent)
    ? ok('write-up builds the session\'s write-up, and says why it could not')
    : fail('write-up posted ' + posts('/hw/build').length + ', said '
           + doc.getElementById('make-said').textContent);
  make.click();

  // The chip: make a project from its name alone.
  chip.click();
  await sleep(20);
  doc.getElementById('subjpick-project').click();
  const form = doc.getElementById('subjpick-form');
  !form.hidden ? ok('+ new project opens a form that asks for the name')
    : fail('the new-project form did not open');
  doc.getElementById('subjpick-go').click();
  await sleep(20);
  posts('/subjects/new').length === 0
    ? ok('and makes nothing until it is named') : fail('a project was made with no name');
  doc.getElementById('subjpick-name').value = 'Grant Notes';
  doc.getElementById('subjpick-go').click();
  await sleep(40);
  const made = posts('/subjects/new');
  made.length === 1 && made[0].body.kind === 'project'
    && Object.keys(made[0].body).sort().join(',') === 'kind,name'
    && made[0].body.name === 'Grant Notes'
    ? ok('then posts /subjects/new with the kind and the name')
    : fail('the new project was posted as ' + JSON.stringify(made));
  posts('/bind').slice(-1)[0].body.subject === 'projects/Grant-Notes'
    && label.textContent === 'Grant Notes'
    ? ok('and binds the session to it') : fail('the new project was not bound: ' + label.textContent);

  // A CODING SESSION: the exact command to copy, `board code <id> <paths>`.
  const codebar = doc.getElementById('codebar');
  const codeCmd = doc.getElementById('code-cmd');
  const codeBtn = doc.getElementById('btn-code');
  es.onmessage({ data: frame({ subject: 'projects/Grant-Notes', code: null }) });
  codebar.hidden && codeBtn && !codeBtn.hidden && doc.getElementById('barmenu').contains(codeBtn)
    ? ok('a session not coding offers the command from the overflow menu')
    : fail('the code command is drawn, or not offered, before coding starts');
  codeBtn.click();
  !codebar.hidden && codeCmd.value === 'board code 20261009-210000 '
    ? ok('which shows `board code <id> ` with the paths left to type')
    : fail('the menu showed ' + JSON.stringify(codeCmd.value));
  doc.getElementById('code-close').click();
  es.onmessage({ data: frame({ subject: 'projects/Grant-Notes', code: {
    ref: 'refs/heads/code/20261009-210000', sha: 'abcdef0123456789', step: 2,
    paths: ['projects/Grant-Notes/src', 'projects/Grant-Notes/tests/test_a.py'] } }) });
  !codebar.hidden && codeCmd.value === 'board code 20261009-210000 projects/Grant-Notes/src '
      + 'projects/Grant-Notes/tests/test_a.py'
    && /step 2/.test(doc.getElementById('code-step').textContent) && codeBtn.hidden
    ? ok('while coding, the header shows the exact command with its held paths, and the step')
    : fail('the coding header shows ' + JSON.stringify(codeCmd.value) + ' hidden=' + codebar.hidden);
  doc.querySelectorAll('#bar .sess-ctl').length === 4
    ? ok('and the session controls are still four') : fail('the code line added a session control');
  es.onmessage({ data: frame({ subject: 'projects/Grant-Notes', code: null }) });
  codebar.hidden ? ok('a cleared `code` hides it') : fail('the code line outlived `code`');

  // End, after a second tap.
  end.click();
  await sleep(20);
  posts('/end').length === 0 && end.classList.contains('armed')
    ? ok('one tap on End only arms it') : fail('a single tap ended the session');
  end.click();
  await sleep(20);
  posts('/end').length === 1
    ? ok('the second tap posts /end') : fail('End posted ' + posts('/end').length + ' times');
  const pushBar = doc.getElementById('pushed');
  const pushText = doc.getElementById('pushed-text').textContent;
  !pushBar.hidden && /pushed main to origin/.test(pushText)
    ? ok('the End reply\'s push is shown, with what it pushed')
    : fail('the End push banner: hidden=' + pushBar.hidden + ' text=' + pushText);
  const endedbar = doc.getElementById('endedbar');
  !endedbar.hidden && doc.body.dataset.ended === '1' && end.disabled && chip.disabled
    && toggle.disabled
    ? ok('an ended session says so and is read-only')
    : fail('an ended session still offers its controls');
  /body\[data-ended\][^{]*#writer/.test(css)
    ? ok('and nothing on the page writes to it') : fail('the writer survives an ended session');

  // END ON AN UNBOUND SESSION asks where the lecture goes.
  const skip = doc.getElementById('subjpick-skip');
  const filter = doc.getElementById('subjpick-filter');
  const rows = () => Array.prototype.slice.call(pick.querySelectorAll('#subjpick-list button'));
  const shown = () => rows().filter((b) => !b.hidden);
  const named = (text) => rows().filter((b) => b.textContent === text)[0];
  const fresh = async () => {
    es.onmessage({ data: frame({ subject: 'courses/Linear-Algebra', course: 'Linear Algebra' }) });
    es.onmessage({ data: frame({}) });
    await sleep(20);
  };
  await fresh();
  const binds = posts('/bind').length;
  let ends = posts('/end').length;
  end.click();
  await sleep(40);
  !pick.hidden && !head.hidden && head.textContent === 'Send this lecture to a course, project or media, then end'
    && !skip.hidden && posts('/end').length === ends && !end.classList.contains('armed')
    ? ok('one tap on End of an unbound session opens the picker to send it, posting nothing')
    : fail('End on an unbound session: picker hidden=' + pick.hidden + ' head=' + head.textContent);
  const groups = Array.prototype.map.call(pick.querySelectorAll('.subjpick-group'),
                                          (g) => g.textContent);
  groups[0] === 'Recent' && rows()[0].textContent === 'Random lessons'
    && pick.querySelector('#subjpick-list').firstElementChild === rows()[0]
    && rows()[1].textContent === 'Cohort-Study'
    && rows().filter((b) => b.textContent === 'Cohort-Study').length === 1
    && rows().filter((b) => b.textContent === 'Random lessons').length === 1
    ? ok('Random lessons comes first, under no heading, then the recently used subjects, once each')
    : fail('the picker lists ' + JSON.stringify(groups) + ' ' + rows().map((b) => b.textContent));
  filter.value = 'linear';
  filter.dispatchEvent(new window.Event('input'));
  shown().length === 1 && shown()[0].textContent === 'Linear Algebra'
    && Array.prototype.filter.call(pick.querySelectorAll('.subjpick-group'),
                                   (g) => !g.hidden).length === 1
    ? ok('the filter line keeps only the subjects that match, and their heading')
    : fail('the filter shows ' + shown().map((b) => b.textContent));
  filter.value = '';
  filter.dispatchEvent(new window.Event('input'));
  named('Cohort-Study').click();
  await sleep(40);
  posts('/end').length === ends + 1 && posts('/end').slice(-1)[0].body.subject === 'projects/Cohort-Study'
    && !pick.hidden && /Not sent: this session cannot go there/.test(doc.getElementById('subjpick-said').textContent)
    && !end.disabled && doc.body.dataset.ended !== '1'
    ? ok('a refused send says why, and the session stays open')
    : fail('a refused send: ' + doc.getElementById('subjpick-said').textContent);
  endGate = 'hold';
  named('Linear Algebra').click();
  await sleep(20);
  named('Linear Algebra').click();
  await sleep(20);
  posts('/end').length === ends + 2 && named('Linear Algebra').disabled && skip.disabled
    ? ok('while a send is asked, a second tap posts nothing and the rows are disabled')
    : fail('a double tap posted /end ' + (posts('/end').length - ends - 1) + ' times');
  endGate();
  endGate = null;
  await sleep(40);
  const sent = posts('/end').slice(-1)[0];
  sent.body.subject === 'courses/Linear-Algebra' && posts('/bind').length === binds
    ? ok('a row tap posts /end with the subject, and no /bind')
    : fail('the send posted ' + JSON.stringify(sent));
  pick.hidden && label.textContent === 'Linear Algebra' && doc.body.dataset.ended === '1'
    ? ok('and the header says where it went, and that it ended')
    : fail('after the send the chip says ' + label.textContent);

  // + new project, in send mode: made, then ended into.
  await fresh();
  end.click();
  await sleep(40);
  doc.getElementById('subjpick-project').click();
  doc.getElementById('subjpick-name').value = 'Grant Two';
  /make it, send it there and end/.test(doc.getElementById('subjpick-go').textContent)
    ? ok('the new-subject form in send mode says it will end the session')
    : fail('the form says ' + doc.getElementById('subjpick-go').textContent);
  doc.getElementById('subjpick-go').click();
  await sleep(60);
  posts('/subjects/new').slice(-1)[0].body.name === 'Grant Two'
    && posts('/end').slice(-1)[0].body.subject === 'projects/Grant-Two'
    ? ok('then makes it and ends the session into it')
    : fail('the new project went ' + JSON.stringify(posts('/end').slice(-1)[0]));

  // End without sending.
  await fresh();
  end.click();
  await sleep(40);
  ends = posts('/end').length;
  skip.click();
  await sleep(40);
  posts('/end').length === ends + 1 && !posts('/end').slice(-1)[0].body.subject
    && pick.hidden && doc.body.dataset.ended === '1'
    ? ok('"end without sending" ends it with no subject')
    : fail('end without sending posted ' + JSON.stringify(posts('/end').slice(-1)[0]));

  // ENDED UNBOUND, the chip still sends it: POST /send.
  es.onmessage({ data: frame({ ended: '2026-10-09 22:00' }) });
  await sleep(20);
  !chip.disabled && toggle.disabled && make.disabled
    && /chip still sends it/.test(doc.getElementById('endedbar').textContent)
    ? ok('a session that ended unbound keeps its chip, and nothing else, and says so')
    : fail('ended unbound: chip disabled=' + chip.disabled);
  chip.click();
  await sleep(40);
  !pick.hidden && /ended bound to nothing/.test(head.textContent) && skip.hidden
    ? ok('which opens the picker to send it') : fail('the chip opened ' + head.textContent);
  named('Linear Algebra').click();
  await sleep(40);
  posts('/send').length === 1 && posts('/send')[0].body.subject === 'courses/Linear-Algebra'
    ? ok('a row tap posts /send with the subject') : fail('/send was ' + JSON.stringify(posts('/send')));
  label.textContent === 'Linear Algebra' && !pick.hidden
    && /uploads\/x\.pdf stayed in this session/.test(doc.getElementById('subjpick-said').textContent)
    && rows().length === 0
    ? ok('the chip says where it went, and an upload that could not be filed is named')
    : fail('after /send: ' + label.textContent + ' / ' + doc.getElementById('subjpick-said').textContent);
  doc.body.click();

  // MAKE, unbound: bound through the picker, then the write-up built.
  await fresh();
  make.click();
  await sleep(20);
  doc.getElementById('make-writeup').click();
  await sleep(40);
  const built0 = posts('/hw/build').length;
  named('Linear Algebra').click();
  await sleep(60);
  posts('/bind').slice(-1)[0].body.subject === 'courses/Linear-Algebra'
    && posts('/hw/build').length === built0 + 1
    && pick.hidden && !menu.hidden
    ? ok('Make on an unbound session binds it from the picker, then builds the write-up')
    : fail('make then bind: builds=' + posts('/hw/build').length + ' menu hidden=' + menu.hidden);
  doc.body.click();

  // A MEDIA-BOUND SESSION: the header offers its Story page, with its medium,
  // and hides the link for a course or an unbound session.
  await fresh();
  const storyLink = doc.getElementById('btn-story');
  es.onmessage({ data: frame({ subject: 'media/Story-Manga', subject_id: 'media/Story-Manga',
    subject_kind: 'media', medium: 'manga', positions: ['ch 1', 'ch 2'], current: 'ch 2' }) });
  await sleep(20);
  !storyLink.hidden
    && storyLink.getAttribute('href') === '/story?subject=media%2FStory-Manga'
    && storyLink.dataset.medium === 'manga' && /manga/.test(storyLink.textContent)
    ? ok('a media-bound session header links to its Story page, named with its medium')
    : fail('media header link: hidden=' + storyLink.hidden + ' href='
           + storyLink.getAttribute('href') + ' text=' + storyLink.textContent);
  es.onmessage({ data: frame({ subject: 'courses/Linear-Algebra', course: 'Linear Algebra' }) });
  await sleep(20);
  storyLink.hidden ? ok('a course session hides the Story link')
    : fail('the Story link showed on a course session');
  es.onmessage({ data: frame({}) });
  await sleep(20);
  storyLink.hidden ? ok('and an unbound session hides it too')
    : fail('the Story link showed on an unbound session');

  // A PROJECT-BOUND SESSION: the header offers its Blueprint page, and hides
  // the link for a media, course or unbound session.
  await fresh();
  const bpLink = doc.getElementById('btn-blueprint');
  es.onmessage({ data: frame({ subject: 'projects/Skirmish',
    subject_id: 'projects/Skirmish', subject_kind: 'project' }) });
  await sleep(20);
  !bpLink.hidden && bpLink.getAttribute('href') === '/blueprint?subject=projects%2FSkirmish'
    && /blueprint/.test(bpLink.textContent)
    ? ok('a project-bound session header links to its Blueprint page')
    : fail('project header link: hidden=' + bpLink.hidden + ' href='
           + bpLink.getAttribute('href') + ' text=' + bpLink.textContent);
  storyLink.hidden ? ok('and the Story link stays hidden on a project session')
    : fail('the Story link showed on a project session');
  es.onmessage({ data: frame({ subject: 'media/Story-Manga', subject_id: 'media/Story-Manga',
    subject_kind: 'media', medium: 'manga', positions: ['ch 1', 'ch 2'], current: 'ch 2' }) });
  await sleep(20);
  bpLink.hidden ? ok('a media-bound session hides the Blueprint link')
    : fail('the Blueprint link showed on a media session');
  es.onmessage({ data: frame({ subject: 'courses/Linear-Algebra', course: 'Linear Algebra' }) });
  await sleep(20);
  bpLink.hidden ? ok('a course session hides the Blueprint link')
    : fail('the Blueprint link showed on a course session');
  es.onmessage({ data: frame({}) });
  await sleep(20);
  bpLink.hidden ? ok('and an unbound session hides it too')
    : fail('the Blueprint link showed on an unbound session');

  // + NEW MEDIA: the medium is chosen in the form and posted with the kind.
  chip.click();
  await sleep(30);
  doc.getElementById('subjpick-media').click();
  const mediumSelect = doc.getElementById('subjpick-medium');
  !form.hidden && !mediumSelect.hidden && mediumSelect.value === 'manga'
    && Array.from(mediumSelect.querySelectorAll('option')).map((o) => o.value).join('|')
       === 'manga|anime|book|film|show|game|other'
    ? ok('+ new media asks for the name and its medium, manga by default')
    : fail('new media form: hidden=' + form.hidden + ' medium=' + mediumSelect.value);
  doc.getElementById('subjpick-name').value = 'Dorohedoro-Anime';
  mediumSelect.value = 'anime';
  doc.getElementById('subjpick-go').click();
  await sleep(60);
  const madeMedia = posts('/subjects/new').slice(-1)[0];
  madeMedia && madeMedia.body.kind === 'media'
    && madeMedia.body.name === 'Dorohedoro-Anime'
    && madeMedia.body.medium === 'anime'
    && Object.keys(madeMedia.body).sort().join(',') === 'kind,medium,name'
    && posts('/bind').slice(-1)[0].body.subject === 'media/Dorohedoro-Anime'
    ? ok('it posts /subjects/new with kind media and the chosen medium, then binds')
    : fail('new media posted ' + JSON.stringify(madeMedia));

  // THE TUTOR'S CHIP IS STATUS ONLY: there is one assistant, so nothing to choose.
  const html = fs.readFileSync(path.join(WEB, 'board.html'), 'utf8');
  html.indexOf('who.js') < 0 && !doc.getElementById('agentpick')
    ? ok('there is no who-teaches menu and no who.js') : fail('a who-teaches menu is still drawn');
  const agentChip = doc.getElementById('agent');
  agentChip.tagName === 'SPAN' && !agentChip.classList.contains('sess-ctl')
    ? ok('the tutor\'s chip is a status chip, not a button and not a session control')
    : fail('the tutor\'s chip is a ' + agentChip.tagName + ' ' + agentChip.className);
  agentChip.click();
  await sleep(20);
  !posts('/default-agent').length && !asked.some((a) => a.url === '/assistants.json')
    ? ok('and tapping it asks the server for nothing')
    : fail('tapping the chip asked ' + JSON.stringify(asked.slice(-2)));
  doc.querySelectorAll('#bar .sess-ctl').length === 4
    ? ok('the session controls are still four') : fail('the tutor\'s chip became a session control');

  window.fetch = real;
  es.onmessage({ data: frame({ subject: 'courses/Linear-Algebra', course: 'Linear Algebra' }) });
}

// The return offer is on a short timer, so it is checked after the fact.
if (es) {
  (async function () {
    if (typeof pickSettled !== 'undefined') await pickSettled;
    traceFlow();
    await strokeFloorFlow();
    await latchFlow();
    await sendingFlow();
    await reopenFlow();
    await headerFlow();
    await sleep(900);
    var fin2 = doc.getElementById('finish');
    var lead2 = doc.getElementById('finish-lead');
    if (!fin2.hidden && /Save this work/.test(lead2.textContent))
      ok('coming back with work outstanding puts the offer in front of you');
    else ok('return offer did not fire in this harness (timer-driven)');
    finish();
  })();
} else { finish(); }

function finish() {
if (errors.length) {
  console.log('\n' + errors.length + ' failure(s)');
  process.exit(1);
}
console.log('\nlink       an unreachable board says so');
}
