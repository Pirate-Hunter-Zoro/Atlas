// The library page: every document a workspace has written, on one surface.
//
// Driven in a real DOM, because everything worth checking here is what the page
// actually SENDS and DRAWS:
//
//   * AN ID, NEVER A PATH. The server holds the only mapping from one to the
//     other, and a page that sends `docs/x.pdf` is a page that invites a name
//     from a browser onto a filesystem.
//   * IT MUST NOT TOUCH THE LESSON. No `/say`, no `/session`, nothing that
//     writes a card -- opening a document must not interrupt somebody mid-proof,
//     and that is the whole reason this is a page rather than a panel over the
//     board.
//   * A DOCUMENT WITH NO PDF CANNOT BE READ, and saying so on the button beats
//     a viewer that opens empty.
//   * INK IS SAVED ON THE PAGE. A page carries `data-ann="doc/<id>/p<n>"` and
//     `annotate.js` takes it, so a ring is drawn on the document being read.
//     Saving is never a send: ink stays on disk under the subject's `.ink/`.
//   * NO FEEDBACK ROUNDS. There is no "say what is wrong", no notes chip, no
//     ledger panel, no stamp poll and no `/library/feedback` request.
//   * THE OPEN READER KEEPS ITS PLACE AND THE INK, and the page stays under
//     the pen through layout changes; the zoom follows the fingers.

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
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const LIBRARY = {
  workspace: 'research/Speech-Lab',
  writeups: 'writeups',
  documents: [
    {
      id: 'docs-stage1-pipeline-walkthrough', dir: 'docs',
      stem: 'stage1_pipeline_walkthrough', title: 'How Audio Becomes a Transcript',
      kind: 'article', formats: ['pdf', 'tex'], rel: 'docs/stage1_pipeline_walkthrough.pdf',
      pages: 14, pdf: true, stale: false, iso: '2026-09-01',
    },
    {
      id: 'docs-stage2-reference-walkthrough', dir: 'docs',
      stem: 'stage2_reference_walkthrough', title: 'Did the Computer Hear It Right?',
      kind: 'article', formats: ['pdf', 'tex'], rel: 'docs/stage2_reference_walkthrough.pdf',
      pages: 33, pdf: true, stale: true, iso: '2026-08-02',
    },
    {
      id: 'writeups-serve-harness-serve-harness', dir: 'writeups/serve-harness',
      stem: 'serve-harness', title: 'How the serve harness works',
      kind: 'markdown', formats: ['tex'], rel: 'writeups/serve-harness/serve-harness.tex',
      pages: 0, pdf: false, stale: false, iso: '',
    },
    {
      id: 'writeups-batch-size-batch-size', dir: 'writeups/batch-size',
      stem: 'batch-size', title: 'What the batch size costs',
      kind: 'markdown', formats: ['pdf', 'tex'], rel: 'writeups/batch-size/batch-size.pdf',
      pages: 6, pdf: true, stale: false, iso: '2026-09-14',
      marks: { pages: 2, strokes: 9 },
    },
  ],
};

let VIEW_PAGES = 2;
// The ink the server hands back with the pages.
let VIEW_INK = { 'doc/docs-stage1-pipeline-walkthrough/p2': [[[0.1, 0.1], [0.3, 0.4]]] };

const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'library.html'), 'utf8'), {
  runScripts: 'outside-only', pretendToBeVisual: true,
  url: 'https://board.test/library',
});
const { window } = dom;
const doc = window.document;

const sent = [];
/* Cleared between checks so one of them can see a single request in isolation. */
window.fetch = (u, opts) => {
  const url = String(u);
  sent.push({ url: url, opts: opts || {} });
  if (/library\.json/.test(url)) {
    return Promise.resolve({ json: () => Promise.resolve(LIBRARY) });
  }
  if (/library\/view\//.test(url)) {
    return Promise.resolve({ json: () => Promise.resolve({
      ok: true, n: VIEW_PAGES, truncated: false,
      pages: ['/paper/abc123-1.png', '/paper/abc123-2.png',
              '/paper/abc123-3.png'].slice(0, VIEW_PAGES),
      /* Marks already on this document, sent WITH the pages: this page holds
         no live payload to read them out of, because it opens no sitting. */
      ink: VIEW_INK,
    }) });
  }
  if (/annotate\/save/.test(url)) {
    return Promise.resolve({ json: () => Promise.resolve({ ok: true }) });
  }
  return new Promise(() => {});
};
window.addEventListener('error', (e) => fail('uncaught: ' + e.message));

// The pen is the board's own, unchanged, so it is loaded the way the page loads
// it. jsdom has no canvas, and everything `annotate.js` does with one is drawing
// -- which is not what is being asserted here.
window.HTMLCanvasElement.prototype.getContext = () =>
  new Proxy({}, { get: () => () => {}, set: () => true });
window.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,';
window.Element.prototype.setPointerCapture = function () {};
window.Element.prototype.releasePointerCapture = function () {};
window.requestAnimationFrame = (fn) => setTimeout(fn, 0);

/* THE SCRIPTS THE PAGE ITSELF LOADS, in the order it loads them, read out of
   its own markup rather than listed here. A hand-kept list is how a suite ends
   up green against a page that is missing a file -- the pen was loaded by both
   for months. `library.js` is evaluated below, after the fixtures are in
   place; `typeface.js` is deferred and only picks a reading face. */
const LIB_HTML = fs.readFileSync(path.join(WEB, 'library.html'), 'utf8');
const LIB_SCRIPTS = (LIB_HTML.match(/src="\/static\/[\w.-]+"/g) || [])
  .map((m) => /static\/([\w.-]+)/.exec(m)[1])
  .filter((f) => f !== 'library.js' && f !== 'typeface.js');
for (const f of LIB_SCRIPTS) {
  try { window.eval(fs.readFileSync(path.join(WEB, f), 'utf8')); }
  catch (e) { fail(f + ': ' + e.message); }
}

/* THE LAYOUT OBSERVER, STOOD IN FOR. jsdom has none; this keeps what the page
   observes, so a test can say "that changed size" the way a browser would. */
const resized = [];
window.ResizeObserver = function (cb) {
  this.observe = (el) => { resized.push({ el: el, cb: cb }); };
  this.disconnect = () => {};
};

try { window.eval(fs.readFileSync(path.join(WEB, 'library.js'), 'utf8')); }
catch (e) { fail('library.js: ' + e.message); }

const tap = (el) => el.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
const rows = () => Array.prototype.slice.call(doc.querySelectorAll('.lib-row'));
const named = (title) => rows().filter(
  (r) => r.querySelector('.lib-name').textContent === title)[0];

(async function () {
  await sleep(20);

  // 1. It asked for the list, and nothing else.
  sent.filter((r) => /library\.json/.test(r.url)).length === 1
    ? ok('the page asks the board what this workspace has written')
    : fail('the list was not fetched once: ' + JSON.stringify(sent.map((r) => r.url)));
  doc.getElementById('lib-where').textContent === 'research/Speech-Lab'
    ? ok('and says which workspace it is showing')
    : fail('the workspace is not named');

  // 2. Grouped by directory: the directory IS the group, and a flat list of
  //    fifty rows says nothing about which four are one piece of work.
  const heads = Array.prototype.map.call(
    doc.querySelectorAll('.lib-dir'), (d) => d.textContent);
  heads.join('|') === 'docs|writeups/serve-harness|writeups/batch-size'
    ? ok('the documents are grouped by the directory they live in')
    : fail('the groups are: ' + heads.join('|'));
  rows().length === 4
    ? ok('and every document is drawn once, whatever formats it has')
    : fail(rows().length + ' rows for four documents');

  // 3. The states worth seeing without reading, and no feedback rounds.
  /source has changed/.test(named('Did the Computer Hear It Right?').textContent)
    ? ok('a PDF older than its source is marked stale')
    : fail('nothing says the stale document is stale');
  !named('Did the Computer Hear It Right?').querySelector('.lib-rounds')
    && !/round of feedback/.test(named('Did the Computer Hear It Right?').textContent)
    ? ok('a document shows no round of feedback on its row')
    : fail('the rows of feedback are still shown');

  // 4. A document with no PDF cannot be read on the glass.
  named('How the serve harness works').querySelector('.lib-name').disabled
    ? ok('a document with no PDF is not offered to be read')
    : fail('a document with no pages can be opened');
  /no PDF yet/.test(named('How the serve harness works').textContent)
    ? ok('and says why')
    : fail('nothing says why it cannot be read');

  // 4b. INK ON THE PAGE, and a document carrying some says so before it is
  //     opened.
  /marked up on 2 pages, 9 strokes/.test(named('What the batch size costs').textContent)
    ? ok('a document somebody has drawn on says so on its row')
    : fail('nothing says the document has been marked up');

  // 5. Reading one asks for its pages BY ID and draws them.
  tap(named('How Audio Becomes a Transcript').querySelector('.lib-name'));
  await sleep(20);
  const asked = sent.filter((r) => /library\/view\//.test(r.url)).pop();
  asked && asked.url === '/library/view/docs-stage1-pipeline-walkthrough'
    ? ok('the pages are asked for by the id, never by the path')
    : fail('the pages were asked for as: ' + (asked && asked.url));
  doc.querySelectorAll('#reader-pages .lib-page img').length === 2
    ? ok('and the pages are drawn as pictures, the way every other document is')
    : fail('the pages did not appear');

  // 5b. THE PEN, ON THE PAGE BEING READ. Every page is an anchor in the §2.1
  //     grammar, the marks already on the document are put back, and nothing
  //     from here is ever sent as a turn.
  const pages = Array.prototype.slice.call(
    doc.querySelectorAll('#reader-pages .lib-page'));
  pages.map((p) => p.dataset.ann).join('|')
    === 'doc/docs-stage1-pipeline-walkthrough/p1|doc/docs-stage1-pipeline-walkthrough/p2'
    ? ok('every page carries the address a mark on it would be anchored to')
    : fail('the pages are anchored to: ' + pages.map((p) => p.dataset.ann).join('|'));
  window.Annotate.marked().join('|') === 'doc/docs-stage1-pipeline-walkthrough/p2'
    ? ok('and the marks already on the document came back with its pages')
    : fail('restored marks: ' + window.Annotate.marked().join('|'));
  pages.every((p) => p.querySelector('canvas.ann-layer'))
    ? ok('and each one has a layer to take the ink')
    : fail('a page has no ink layer');

  const pen = doc.getElementById('reader-pen');
  !window.Annotate.isOn()
    ? ok('the pen is off until it is asked for, so a long document still scrolls')
    : fail('the page opened in annotate mode');
  tap(pen);
  window.Annotate.isOn() && /done marking/.test(pen.textContent)
    ? ok('one tap turns it on, and the button says which state it is in')
    : fail('the pen did not come on');
  {
    // With the pen on, a selection on the page is refused -- and one in a
    // field is not, or a word typed there could never be fixed.
    const sel = (el) => {
      const e = new window.Event('selectstart', { bubbles: true, cancelable: true });
      el.dispatchEvent(e);
      return e.defaultPrevented;
    };
    const field = doc.createElement('input');
    doc.body.appendChild(field);
    sel(pages[0]) && !sel(field)
      ? ok('the pen refuses a selection on the page, never in a text field')
      : fail('selectstart with the pen on: page ' + sel(pages[0])
             + ', field ' + sel(field));
    field.remove();
  }

  {
    const bar = doc.querySelector('.annbar-doc');
    const has = (t) => bar && Array.prototype.some.call(bar.querySelectorAll('button'),
      (b) => b.textContent === t);
    bar && !bar.hidden && ['Pen', 'Erase', 'Select', 'Copy', 'Cut', 'Paste', 'Delete',
      '↶', '↷', 'clear', 'done', 'Fine', 'Medium', 'Broad'].every(has)
      ? ok('the pen brings the board\'s own tools: loop, clipboard, eraser, nibs, undo')
      : fail('the reader\'s tool bar is missing or short: '
             + (bar ? bar.textContent : 'no bar'));
    const red = bar && bar.querySelector('.ann-ink[data-ink="#e8746c"]');
    if (red) tap(red);
    window.Annotate.colour() === '#e8746c'
      ? ok('a colour on the bar is the colour the next stroke is drawn in')
      : fail('the red ink did not take: ' + window.Annotate.colour());
    bar && bar.querySelector('.ann-custom input[type="color"]')
      ? ok('and any colour at all, from the slate\'s own well')
      : fail('there is no any-colour well');
    const sel = Array.prototype.find.call(bar ? bar.querySelectorAll('button') : [],
      (b) => b.textContent === 'Select');
    if (sel) tap(sel);
    window.Annotate.tool() === 'lasso'
      ? ok('Select is the loop')
      : fail('Select left the tool at ' + window.Annotate.tool());
    window.Annotate.setTool('pen');

    // Pinched in on a slide: both bars come onto the visible part of the glass.
    const top = doc.getElementById('reader-bar');
    window.visualViewport = { scale: 2, offsetLeft: 300, offsetTop: 200,
                              width: 500, height: 350,
                              addEventListener() {} };
    window.ViewPin.update();
    await sleep(40);
    top.style.position === 'fixed' && top.style.top === '200px'
      && top.style.left === '300px' && /scale\(0\.5\)/.test(top.style.transform)
      && /scale\(0\.5\)/.test(bar.style.transform) && bar.style.top !== ''
      ? ok('zoomed in, the reader bar and the tool bar are pinned to what is visible')
      : fail('zoomed in, the bars stayed where the page put them: top '
             + top.style.cssText + ' | tools ' + bar.style.cssText);
    window.visualViewport.scale = 1;
    window.ViewPin.update();
    await sleep(40);
    top.style.position === '' && bar.style.transform === ''
      ? ok('and at no zoom the page places them as it always did')
      : fail('the pin outlived the zoom: ' + top.style.cssText);
    delete window.visualViewport;
  }

  sent.length = 0;
  window.Annotate.setPen('#e0b45c', 2);
  window.Annotate.clear('doc/docs-stage1-pipeline-walkthrough/p1');
  await sleep(1200);
  const saves = sent.filter((r) => /annotate\/save/.test(r.url));
  saves.length
    ? ok('ink reaches disk on its own, shortly after the pen lifts')
    : fail('nothing was saved: ' + JSON.stringify(sent.map((r) => r.url)));
  saves.every((r) => JSON.parse(r.opts.body || '{}').send === false)
    ? ok('and never as a turn -- document ink is saved, not sent')
    : fail('the page sent ink at the tutor: ' + saves.map((r) => r.opts.body).join(' '));
  saves.every((r) => /^doc\//.test(JSON.parse(r.opts.body || '{}').card))
    ? ok('anchored to the page of the document, never to a card in the lesson')
    : fail('a mark was anchored to: '
           + saves.map((r) => JSON.parse(r.opts.body || '{}').card).join(' '));

  tap(pen);
  !window.Annotate.isOn()
    ? ok('and a second tap gives the document back to the reader')
    : fail('the pen would not turn off');

  // Saving asks for the list again, so the row's mark count is right a second
  // after a ring is drawn -- and the record `say` reads must be the NEW one.
  // Left stale, a page you have just drawn on refuses to send the ink.
  await sleep(20);
  const reread = sent.filter((r) => /library\.json/.test(r.url));
  reread.length >= 1
    ? ok('saving ink asks for the list again, so the row says how much is on it')
    : fail('the row would go on saying there is no ink on the document');

  // 6e1. THE PAGE STAYS UNDER THE PEN. The pen reads a page's rectangle once,
  //      at the nib, so a page moved by LAYOUT mid-stroke is ink in the wrong
  //      place. The bar re-wrapping, a line appearing above the pages, a
  //      picture decoding above the glass: the page on the glass is put back.
  {
    const scroller = doc.getElementById('reader-pages');
    const fig = doc.querySelector('#reader-pages .lib-page');
    let figTop = 40;
    fig.getBoundingClientRect = () => ({ top: figTop, bottom: figTop + 900,
                                         left: 0, right: 600 });
    const realNow = window.Date.now;
    window.Date.now = () => realNow() + 60000;   /* past the re-draw's restore */
    scroller.scrollTop = 300;
    scroller.dispatchEvent(new window.Event('scroll'));
    const before = scroller.scrollTop;
    figTop = 72;                          /* the bar grew a row */
    const bar = doc.getElementById('reader-bar');
    const watched = resized.filter((r) => r.el === bar);
    watched.forEach((r) => r.cb([{ target: bar }]));
    window.Date.now = realNow;
    watched.length && scroller.scrollTop === before + 32
      ? ok('a bar that changes height does not move the page being written on')
      : fail('the page moved by layout and nothing put it back: scrollTop '
             + before + ' -> ' + scroller.scrollTop
             + (watched.length ? '' : ' (the bar is not watched)'));
    ['reader-rebuilt', 'reader-copy'].every(
      (id) => resized.some((r) => r.el === doc.getElementById(id)))
      && resized.some((r) => r.el === fig)
      ? ok('and nor does a line above the pages, or a page that decodes')
      : fail('something above the pages can change size unwatched');
    delete fig.getBoundingClientRect;
  }

  // 6e1b. THE READER ZOOMS ITSELF, AND A PALM DOES NOT SCROLL. Safari's own
  //       pinch scaled the bar with the page; here a pinch re-lays the pages
  //       out at a wider width, and with the pen on one contact moves nothing.
  {
    const scroller = doc.getElementById('reader-pages');
    const touch = (name, pts, on) => {
      const ev = new window.Event(name, { bubbles: true, cancelable: true });
      const list = pts.map(([x, y, type, r]) => ({
        clientX: x, clientY: y, touchType: type || 'direct', radiusX: r || 10 }));
      Object.defineProperty(ev, 'touches', { value: list });
      (on || scroller).dispatchEvent(ev);
      return ev;
    };
    touch('touchstart', [[100, 300], [200, 300]]);
    touch('touchmove', [[50, 300], [250, 300]]);
    /transform|scale\(2\)/.test(scroller.style.transform)
      ? ok('a pinch follows the fingers while they are down')
      : fail('nothing moves during a pinch: ' + JSON.stringify(scroller.style.transform));
    touch('touchend', [[250, 300]]);
    const zoomed = scroller.style.getPropertyValue('--zoom');
    const chip = doc.getElementById('reader-zoom');
    zoomed === '2' && !scroller.style.transform
      ? ok('and the lift lays the pages out at twice the width')
      : fail('the pinch did not commit: --zoom=' + zoomed);
    !chip.hidden && chip.textContent === '200%'
      ? ok('the bar says the zoom, and only when it is not the fit')
      : fail('the zoom is not said: ' + chip.hidden + ' ' + chip.textContent);
    tap(chip);
    scroller.style.getPropertyValue('--zoom') === '1' && chip.hidden
      ? ok('and a tap on it puts the page width back')
      : fail('the zoom chip does not reset');
    const palmStart = touch('touchstart', [[100, 300], [200, 300, 'direct', 80]]);
    const palmMove = touch('touchmove', [[50, 300], [250, 300, 'direct', 80]]);
    touch('touchend', []);
    scroller.style.getPropertyValue('--zoom') === '1'
      ? ok('a palm beside a finger is not a pinch')
      : fail('a palm zoomed the page');
    !palmStart.defaultPrevented && palmMove.defaultPrevented
      ? ok('and it is not Safari\'s either: its moves are refused once the pair spreads')
      : fail('a palm beside a finger: start refused ' + palmStart.defaultPrevented
             + ' (a resting palm must not stop a scroll), spreading move refused '
             + palmMove.defaultPrevented);
    const restStart = touch('touchstart', [[400, 500, 'direct', 80], [100, 300]]);
    const restMove = touch('touchmove', [[401, 500, 'direct', 80], [100, 180]]);
    touch('touchend', []);
    !restStart.defaultPrevented && !restMove.defaultPrevented
      ? ok('with the pen off, a finger beside a resting palm scrolls natively')
      : fail('a resting palm stops a finger scrolling: ' + restStart.defaultPrevented
             + '/' + restMove.defaultPrevented);
    /* A REAL BUTTON ON THE BAR. A second finger on it is refused to Safari
       like any other, and a tap there still clicks it, once. */
    {
      const btn = doc.getElementById('reader-pen');
      const at = (target, name, pts, changed) => {
        const ev = new window.Event(name, { bubbles: true, cancelable: true });
        const list = pts.map(([x, y, id]) => ({ identifier: id, clientX: x, clientY: y,
                                               touchType: 'direct', radiusX: 10 }));
        Object.defineProperty(ev, 'touches', { value: list });
        Object.defineProperty(ev, 'changedTouches', { value: changed.map(
          (id) => list.find((p) => p.identifier === id) || { identifier: id }) });
        target.dispatchEvent(ev);
        return ev;
      };
      let clicks = 0;
      const count = (e) => { if (e.target === btn) { clicks++; e.stopPropagation(); } };
      window.addEventListener('click', count, true);
      at(scroller, 'touchstart', [[100, 300, 1]], [1]);
      const s2 = at(btn, 'touchstart', [[100, 300, 1], [400, 40, 2]], [2]);
      at(btn, 'touchend', [[100, 300, 1]], [2]);
      at(scroller, 'touchend', [], [1]);
      window.removeEventListener('click', count, true);
      s2.defaultPrevented && clicks === 1
        ? ok('a second finger on a #reader-bar button is refused to Safari, and a tap there clicks once')
        : fail('a #reader-bar button beside a thumb: start refused ' + s2.defaultPrevented
               + ', clicks ' + clicks);
    }
    doc.body.classList.contains('reading') && !doc.getElementById('reader').hidden
      ? ok('the library behind an open reader is locked, so a finger on the bar pans nothing')
      : fail('the page behind the reader can still scroll: body.reading '
             + doc.body.classList.contains('reading'));
    const g = new window.Event('gesturestart', { bubbles: true, cancelable: true });
    doc.dispatchEvent(g);
    g.defaultPrevented
      ? ok('Safari’s own zoom is refused while a document is open')
      : fail('Safari still zooms the whole page');
    const wasOn = window.Annotate.isOn();
    window.Annotate.setOn(false);
    !touch('touchstart', [[100, 300]]).defaultPrevented
      ? ok('with the pen off, one finger scrolls')
      : fail('one finger cannot scroll with the pen off');
    window.Annotate.setOn(true);
    !touch('touchstart', [[100, 300]]).defaultPrevented
      ? ok('with the pen on, one finger still scrolls')
      : fail('one finger cannot scroll with the pen on');
    touch('touchend', []);
    touch('touchstart', [[100, 300, 'direct', 80]]).defaultPrevented
      ? ok('with the pen on, a palm moves nothing')
      : fail('a palm can still scroll the page while marking');
    touch('touchend', []);
    touch('touchstart', [[100, 300], [300, 300, 'stylus']]).defaultPrevented
      ? ok('and a finger landing beside the Pencil moves nothing')
      : fail('a hand beside the Pencil scrolled the page');
    touch('touchend', []);
    /* The nib only just lifted: the zone round its stroke (`.ann-zone.on`,
       which `annotate.js` puts on the page) is where the heel of the hand
       comes down, and only there is a fingertip refused. */
    doc.body.classList.add('pen-writing');
    const zone = doc.createElement('div');
    zone.className = 'ann-zone on';
    const page1 = scroller.querySelector('.lib-page');
    if (page1) page1.appendChild(zone);
    page1 && touch('touchstart', [[100, 300]], zone).defaultPrevented
      ? ok('nor does one landing, while the nib has only just lifted, in the zone round its stroke')
      : fail('a palm in the zone round a stroke just lifted scrolled the page');
    touch('touchend', [], zone);
    !touch('touchstart', [[100, 300]]).defaultPrevented
      ? ok('but a fingertip elsewhere on the pages then still scrolls, natively')
      : fail('a fingertip away from a stroke just lifted cannot scroll the pages');
    touch('touchend', []);
    /* The trade, pinned: off the zone, the palm is still turned away, at
       `touchstart` only (`readerzoom.js`, `palm`). */
    touch('touchstart', [[100, 300, 'direct', 80]]).defaultPrevented
      ? ok('while a palm away from the stroke is still refused, at touchstart')
      : fail('a palm away from a stroke just lifted scrolled the pages');
    touch('touchend', []);
    zone.remove();
    doc.body.classList.remove('pen-writing');
    window.Annotate.setOn(wasOn);
    const css = fs.readFileSync(path.join(WEB, 'reader.css'), 'utf8');
    /\.lib-page > \.ann-zone \{[^}]*touch-action: none;/.test(css)
      && !/#reader-pages\.zoomable \{ touch-action: none; \}/.test(css)
      ? ok('and the browser is told so before the gesture starts, in the zone and only there')
      : fail('reader.css refuses a finger its scroll on the whole of the pages');
  }

  // 7. NOTHING HERE TOUCHES THE LESSON, AND NO FEEDBACK ROUNDS ARE LEFT.
  const lesson = sent.filter((r) => /\/(say|session|aim|direction|board\.json|events)/
    .test(r.url));
  !lesson.length
    ? ok('the page never sends anything at the lesson')
    : fail('the library touched the lesson: ' + lesson.map((r) => r.url).join(' '));
  const js = fs.readFileSync(path.join(WEB, 'library.js'), 'utf8');
  !/live\/cards|board\/write|\/session/.test(js)
    ? ok('and nothing in it knows how to write a card')
    : fail('library.js reaches for the lesson');
  const gone = sent.filter((r) =>
    /library\/(feedback|ledger|note|stamp|evidence)/.test(r.url));
  !gone.length
    ? ok('and the page asks no feedback, ledger, note or stamp route')
    : fail('the library still asked: ' + gone.map((r) => r.url).join(' '));
  !/library\/(feedback|ledger|note|stamp|evidence)/.test(js)
    && !doc.getElementById('reader-say') && !doc.getElementById('reader-changes')
    && !doc.getElementById('note') && !doc.getElementById('round')
    && !/say what is wrong/.test(fs.readFileSync(path.join(WEB, 'library.html'), 'utf8'))
    ? ok('no feedback, ledger or round UI remains in library.js or library.html')
    : fail('a feedback round or ledger control is still in the library page');

  // 7b. ONE KIND OF INK. No switch says what the next ink is for, and there
  //     is no directions send.
  !doc.getElementById('reader-mode') && !doc.getElementById('reader-direct')
    && !doc.getElementById('ask-direction')
    && !/library\/direction/.test(fs.readFileSync(path.join(WEB, 'library.js'), 'utf8'))
    ? ok('one kind of ink: no ink-mode switch, no directions send, no direction ask')
    : fail('the reader still offers a second kind of ink');

  // 8. The way out, because a full-screen surface needs one. There is no map
  //    to go to.
  doc.getElementById('lib-back').getAttribute('href') === '/board'
    && !doc.getElementById('lib-map')
    ? ok('the board is one tap away, and nothing links to the map')
    : fail('there is no way back to the lesson, or a link to the map is left');

  // 8b. AND IT GOES WHERE YOU CAME FROM.
  // The board's own row into this page is a lesson stepping sideways, so
  // `/board` is right. The FRONT DOOR's "Papers & decks" is not: reading a
  // document nobody is teaching from has nothing to do with the lesson, which
  // is the whole reason that button exists, and dropping somebody into a
  // sitting they never opened in order to get back to the door they tapped
  // from is the trapped-level defect on a different page. The caller says
  // where it came from; this says so in the label.
  const came = new JSDOM(fs.readFileSync(path.join(WEB, 'library.html'), 'utf8'), {
    runScripts: 'outside-only', pretendToBeVisual: true,
    url: 'https://board.test/library?from=home',
  });
  came.window.fetch = () => new Promise(() => {});
  came.window.HTMLCanvasElement.prototype.getContext = () =>
    new Proxy({}, { get: () => () => {}, set: () => true });
  try { came.window.eval(fs.readFileSync(path.join(WEB, 'library.js'), 'utf8')); }
  catch (e) { fail('library.js under ?from=home: ' + e.message); }
  const cameBack = came.window.document.getElementById('lib-back');
  cameBack.getAttribute('href') === '/'
    && /Everything/.test(cameBack.textContent)
    ? ok('reached from the front door, the way back is the front door, and it '
         + 'says Everything rather than naming a lesson nobody opened')
    : fail('the library still sends the front door into a lesson: '
           + cameBack.getAttribute('href') + ' / ' + cameBack.textContent);

  // 8c. AND IT OPENS THE DOCUMENT IT WAS SENT FOR. The front door's deck from
  // sittings lands here with `?doc=<id>`; "Read the deck" that drops somebody
  // on a list of documents has made them go and find it. An id the list does
  // not have opens nothing.
  const opener = (want) => {
    const w = new JSDOM(fs.readFileSync(path.join(WEB, 'library.html'), 'utf8'), {
      runScripts: 'outside-only', pretendToBeVisual: true,
      url: 'https://board.test/library?from=home&doc=' + want,
    });
    const asked = [];
    w.window.fetch = (u) => {
      const url = String(u);
      asked.push(url);
      if (/library\.json/.test(url)) {
        return Promise.resolve({ json: () => Promise.resolve(LIBRARY) });
      }
      return new Promise(() => {});
    };
    w.window.HTMLCanvasElement.prototype.getContext = () =>
      new Proxy({}, { get: () => () => {}, set: () => true });
    /* The one reader, which every document opens in. */
    try { w.window.eval(fs.readFileSync(path.join(WEB, 'reader.js'), 'utf8')); }
    catch (e) { fail('reader.js under ?doc=: ' + e.message); }
    try { w.window.eval(fs.readFileSync(path.join(WEB, 'library.js'), 'utf8')); }
    catch (e) { fail('library.js under ?doc=: ' + e.message); }
    return { w: w, asked: asked };
  };
  const wanted = opener('writeups-batch-size-batch-size');
  const missed = opener('writeups-not-a-deck');
  await sleep(40);
  const wd = wanted.w.window.document;
  !wd.getElementById('reader').hidden
    && wd.getElementById('reader-name').textContent === 'What the batch size costs'
    && wanted.asked.some((u) => /library\/view\/writeups-batch-size-batch-size$/.test(u))
    ? ok('?doc=<id> opens that document in the reader, the way a tap on its '
         + 'row does')
    : fail('?doc= did not open the document: '
           + wd.getElementById('reader-name').textContent);
  missed.w.window.document.getElementById('reader').hidden
    && !missed.asked.some((u) => /library\/view\//.test(u))
    ? ok('and an id the list does not have opens nothing')
    : fail('?doc= with a miss opened something');
  // A THREAD SHEET'S WRITE-UP ROW sends the page its heading is on.
  const paged = opener('writeups-batch-size-batch-size&page=3');
  await sleep(40);
  !paged.w.window.document.getElementById('reader').hidden
    && paged.w.window.placeWanted === 3 && wanted.w.window.placeWanted === 0
    ? ok('&page=<n> opens the document to be put at that page')
    : fail('&page= asked for page ' + paged.w.window.placeWanted);
  {
    /* The place is somebody else's once they touch the pages, and a picture
       whose box was sized before it came does not put them back there. */
    const pw = paged.w.window;
    const pdoc = pw.document;
    const loads = (sized) => {
      const fig = pdoc.createElement('figure');
      const img = pdoc.createElement('img');
      if (sized) { img.setAttribute('width', '1240'); img.setAttribute('height', '1604'); }
      const on = [];
      const add = img.addEventListener;
      img.addEventListener = function (type) { on.push(type); return add.apply(this, arguments); };
      pw.pageMade(fig, img);
      return on.includes('load');
    };
    !loads(true) && loads(false)
      ? ok('a page picture sized before it arrives does not put the place back when it lands')
      : fail('keepPlace on a picture\'s load: sized ' + loads(true) + ', unsized ' + loads(false));
    const ev = new pw.Event('touchstart', { bubbles: true, cancelable: true });
    pdoc.getElementById('reader-pages').dispatchEvent(ev);
    pw.placeWanted === 0
      ? ok('and a touch on the pages gives the place up, so a picture landing cannot yank them back')
      : fail('a touch on the pages left the place wanted at ' + pw.placeWanted);
  }

  const home = fs.readFileSync(path.join(WEB, 'home.js'), 'utf8');
  /"\/library\?subject=" \+ enc\(s\.id\) \+ "&from=home"/.test(home)
    ? ok('and the start screen is what says so, on every subject row')
    : fail('home.js opens the library without saying where from');

  doc.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' }));
  doc.getElementById('reader').hidden
    ? ok('escape closes the reader')
    : fail('escape left the reader open');

  await inkFollowsZoom();
  await inkIsKept();
  await oldInkLoadsInPlace();

  console.log(errors.length ? '\n' + errors.length + ' FAILURES'
                            : '\nthe library draws what a workspace wrote and keeps its ink');
  process.exit(errors.length ? 1 : 0);
})();

/* ==========================================================================
   INK FOLLOWS THE READER'S ZOOM. The case is `test/inkzoom.js`; here it runs
   on a paper's pages, on a DOM of its own so nothing it draws is owed to the
   main page's saves.
   ========================================================================== */
async function inkFollowsZoom() {
  const ID = 'writeups-zoom-zoom';
  const LIB = { workspace: 'research/Cohort-Study', writeups: 'writeups', documents: [{
    id: ID, dir: 'writeups/zoom', stem: 'zoom', title: 'A paper to zoom',
    kind: 'markdown', formats: ['pdf'], rel: 'writeups/zoom/zoom.pdf',
    pages: 2, pdf: true, stale: false, iso: '2026-09-29',
  }] };
  const d = new JSDOM(LIB_HTML, { runScripts: 'outside-only', pretendToBeVisual: true,
                                 url: 'https://board.test/library' });
  const w = d.window;
  w.HTMLCanvasElement.prototype.getContext = () =>
    new Proxy({}, { get: () => () => {}, set: () => true });
  w.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,';
  w.Element.prototype.setPointerCapture = function () {};
  w.Element.prototype.releasePointerCapture = function () {};
  w.requestAnimationFrame = (fn) => setTimeout(fn, 0);
  w.fetch = (u) => {
    const url = String(u);
    if (/library\.json/.test(url)) return Promise.resolve({ json: () => Promise.resolve(LIB) });
    if (/library\/view\//.test(url)) {
      return Promise.resolve({ json: () => Promise.resolve({
        ok: true, n: 2, truncated: false, digest: 'z1',
        pages: ['/paper/z-1.png', '/paper/z-2.png'], ink: {},
        build: { digest: 'z1', at: 1790000000, pages: 2 }, rebuilt: null }) });
    }
    if (/annotate\/save/.test(url)) {
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true }) });
    }
    return new Promise(() => {});
  };
  w.addEventListener('error', (e) => fail('uncaught (zoom page): ' + e.message));
  for (const f of LIB_SCRIPTS) {
    try { w.eval(fs.readFileSync(path.join(WEB, f), 'utf8')); }
    catch (e) { fail(f + ': ' + e.message); }
  }
  try { w.eval(fs.readFileSync(path.join(WEB, 'library.js'), 'utf8')); }
  catch (e) { fail('library.js (zoom page): ' + e.message); }
  await sleep(20);
  w.document.querySelector('.lib-row .lib-name')
    .dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await sleep(30);
  await require('./inkzoom')(w, { ok, fail, name: 'paper', naturalHeight: 1604 });
}

/* ==========================================================================
   INK IN THE READER SAYS IT IS KEPT, AND CAN BE KEPT AS A COPY.

   Asked as: *"if I'm in the middle of marking up a paper ... but then I go to
   bed, is there a way to save my markups without overwriting the original?"*
   The strokes were already on disk a second after the pen lifted. What nobody
   could see was that, or a save that failed; the typed half was not kept at
   all; and there was no copy to take away.

   A page of its own, on a DOM of its own, because two of the things asserted
   are what survives a RELOAD -- a second page handed the first one's storage
   -- and what a network that says no does to the bar.
   ========================================================================== */
async function inkIsKept() {
  const ID = 'writeups-notes-notes';
  const P1 = 'doc/' + ID + '/p1';
  const P2 = 'doc/' + ID + '/p2';
  const LIB = { workspace: 'research/Cohort-Study', writeups: 'writeups', documents: [{
    id: ID, dir: 'writeups/notes', stem: 'notes', title: 'Notes on the cohort',
    kind: 'markdown', formats: ['pdf', 'tex'], rel: 'writeups/notes/notes.pdf',
    pages: 2, pdf: true, stale: false, iso: '2026-09-28',
    marks: { pages: 0, strokes: 0 },
  }] };
  const BUILD = { digest: 'abc123def4567890', at: 1790000000, pages: 2 };
  const S = { c: '#e8746c', w: 2, p: [0.1, 0.1, 0.3, 0.4], pr: [0.5, 0.5] };
  const net = { save: 'ok', rebuilt: null };
  let pageWin = null;

  function answer(url) {
    if (/library\.json/.test(url)) return Promise.resolve({ json: () => Promise.resolve(LIB) });
    if (/library\/view\//.test(url)) {
      return Promise.resolve({ json: () => Promise.resolve({
        ok: true, n: 2, truncated: false, digest: BUILD.digest,
        pages: ['/paper/abc-1.png', '/paper/abc-2.png'], ink: {},
        build: BUILD, rebuilt: net.rebuilt }) });
    }
    if (/annotate\/save/.test(url)) {
      if (net.save === 'down') return Promise.reject(new TypeError('Failed to fetch'));
      if (net.save === 'slow') {
        return new Promise((res) => { net.release = () => res(
          { ok: true, json: () => Promise.resolve({ ok: true }) }); });
      }
      if (net.save === 'refused') {
        return Promise.resolve({ ok: false, status: 500,
                                 json: () => Promise.resolve({ ok: false }) });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true }) });
    }
    if (/annotate\/burn/.test(url)) {
      return Promise.resolve({ ok: true, json: () => Promise.resolve({
        ok: true, mode: 'new', name: 'notes-marked.pdf',
        url: '/library/marked/' + ID + '/notes-marked.pdf',
        path: 'writeups/notes/notes-marked.pdf', pages: 2,
        detail: 'Kept as notes-marked.pdf. The ink stays on the page.' }) });
    }
    if (/library\/marked\//.test(url)) {
      return Promise.resolve({ ok: true, blob: () => Promise.resolve(
        new pageWin.Blob(['%PDF-1.4'], { type: 'application/pdf' })) });
    }
    return new Promise(() => {});
  }

  async function open(storage) {
    const d = new JSDOM(LIB_HTML, { runScripts: 'outside-only', pretendToBeVisual: true,
                                   url: 'https://board.test/library' });
    const w = d.window;
    pageWin = w;
    Object.keys(storage || {}).forEach((k) => w.localStorage.setItem(k, storage[k]));
    w.HTMLCanvasElement.prototype.getContext = () =>
      new Proxy({}, { get: () => () => {}, set: () => true });
    w.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,';
    w.Element.prototype.setPointerCapture = function () {};
    w.Element.prototype.releasePointerCapture = function () {};
    w.requestAnimationFrame = (fn) => setTimeout(fn, 0);
    let hidden = false;
    Object.defineProperty(w.document, 'visibilityState',
                          { configurable: true, get: () => (hidden ? 'hidden' : 'visible') });
    const log = [];
    w.fetch = (u, o) => { log.push({ url: String(u), opts: o || {} }); return answer(String(u)); };
    w.addEventListener('error', (e) => fail('uncaught (ink page): ' + e.message));
    for (const f of LIB_SCRIPTS) {
      try { w.eval(fs.readFileSync(path.join(WEB, f), 'utf8')); }
      catch (e) { fail(f + ': ' + e.message); }
    }
    w.INK_RETRY_MS = 100000;
    try { w.eval(fs.readFileSync(path.join(WEB, 'library.js'), 'utf8')); }
    catch (e) { fail('library.js (ink page): ' + e.message); }
    await sleep(20);
    const click = (el) => el.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    const row = w.document.querySelector('.lib-row .lib-name');
    if (row) click(row);
    await sleep(30);
    return {
      w, doc: w.document, log, click,
      byId(id) { return w.document.getElementById(id); },
      hide(v) { hidden = v; w.document.dispatchEvent(new w.Event('visibilitychange')); },
      saves() { return log.filter((r) => /annotate\/save/.test(r.url)); },
      kept() { const k = w.document.getElementById('reader-kept'); return k.hidden ? '' : k.textContent; },
      reopen() {
        click(w.document.getElementById('reader-close'));
        click(w.document.querySelector('.lib-row .lib-name'));
      },
      /* A stroke on a page, the way the pen leaves one: on the page, and owed. */
      draw(key) {
        w.Annotate.load({ [key]: [S] });
        w.Annotate.clear(key);
        w.Annotate.undo();
      },
    };
  }

  // ---- 1. THE BAR SAYS WHERE THE INK IS --------------------------------
  const p = await open();
  !p.byId('reader').hidden && p.w.Annotate
    ? ok('ink: the reader is open on the document')
    : fail('ink: the reader did not open');
  p.kept() === ''
    ? ok('a document with no ink on it says nothing about ink')
    : fail('a clean document says: ' + p.kept());
  p.byId('reader-keep').disabled
    ? ok('and there is no marked copy to keep yet')
    : fail('a marked copy is offered of a document with no marks');

  p.draw(P1);
  /saving/.test(p.kept())
    ? ok('a stroke not yet on disk reads “saving…” on the bar')
    : fail('a fresh stroke reads: ' + p.kept());
  await sleep(1000);
  const first = p.saves().pop();
  first && (JSON.parse(first.opts.body).build || {}).digest === BUILD.digest
    ? ok('a saved page carries the build it was drawn on')
    : fail('the save named no build: ' + (first && first.opts.body));
  p.kept() === 'saved · 1 page marked'
    ? ok('and once it lands the bar says “saved · 1 page marked”')
    : fail('a landed save reads: ' + p.kept());
  !p.byId('reader-keep').disabled
    ? ok('and a marked copy can be kept now')
    : fail('the keep button is dead on a marked document');

  // ---- 2. A SAVE THAT FAILS IS SHOWN, KEPT OWED, AND RETRIED -----------
  net.save = 'down';
  p.draw(P2);
  await sleep(1000);
  p.kept() === 'not saved — retrying'
    ? ok('a save that fails is shown: “not saved — retrying”')
    : fail('a failed save reads: ' + p.kept());
  p.byId('reader-kept').classList.contains('bad')
    ? ok('in the colour that makes somebody look')
    : fail('the failure is not marked');
  p.w.Annotate.unsaved().indexOf(P2) >= 0
    ? ok('and the page stays unsaved rather than being counted as kept')
    : fail('a failed page was cleared from unsaved');

  net.save = 'refused';
  let before = p.saves().length;
  p.hide(false);                              // looked at again: a retry
  await sleep(30);
  p.saves().length > before && p.w.Annotate.unsaved().indexOf(P2) >= 0
    && p.kept() === 'not saved — retrying'
    ? ok('back to visible is a retry, and a board that answers 500 is still '
         + 'not a save')
    : fail('visible retry: ' + (p.saves().length - before) + ' saves, bar '
           + p.kept());

  net.save = 'ok';
  before = p.saves().length;
  p.w.dispatchEvent(new p.w.Event('online'));
  await sleep(30);
  p.saves().length > before
    ? ok('the network coming back is a retry')
    : fail('nothing was retried on `online`');
  p.w.Annotate.unsaved().indexOf(P2) < 0 && p.kept() === 'saved · 2 pages marked'
    ? ok('and only that success takes the page off unsaved')
    : fail('after a good retry: unsaved ' + p.w.Annotate.unsaved().join(',')
           + ', bar ' + p.kept());

  // On a timer, with nobody touching anything.
  p.w.INK_RETRY_MS = 40;
  net.save = 'down';
  p.draw(P1);
  await sleep(1000);
  before = p.saves().length;
  net.save = 'ok';
  await sleep(250);
  p.saves().length > before && !p.w.Annotate.unsaved().length
    ? ok('and a failed save is retried on a timer, on its own')
    : fail('no timed retry: ' + (p.saves().length - before) + ' saves');
  p.w.INK_RETRY_MS = 100000;

  // ---- 3. A HIDDEN PAGE FLUSHES WITH KEEPALIVE -------------------------
  p.draw(P2);
  before = p.saves().length;
  p.hide(true);
  await sleep(10);
  const flushed = p.saves().slice(before);
  flushed.length && flushed.every((r) => r.opts.keepalive === true)
    && JSON.parse(flushed[0].opts.body).card === P2
    ? ok('a page going hidden flushes what is owed at once, with keepalive -- '
         + 'the event iOS fires when the lid shuts')
    : fail('the hidden flush: ' + JSON.stringify(flushed.map((r) => r.opts.keepalive)));
  p.hide(false);
  await sleep(30);

  // A page too heavy for the browser's keepalive allowance still goes.
  const heavy = { c: '#e8746c', w: 2, p: Array.from({ length: 12000 }, (_, i) => (i % 97) / 97),
                  pr: [0.5] };
  const P3 = 'doc/' + ID + '/p3';
  p.w.Annotate.load({ [P3]: [heavy] });
  p.w.Annotate.clear(P3);
  p.w.Annotate.undo();
  before = p.saves().length;
  p.hide(true);
  await sleep(10);
  const big = p.saves().slice(before);
  big.length === 1 && big[0].opts.body.length > 64000 && !big[0].opts.keepalive
    ? ok('a hidden flush too heavy for keepalive goes as an ordinary request '
         + 'rather than being refused by the browser')
    : fail('the heavy flush: ' + JSON.stringify(big.map((r) => [r.opts.body.length, r.opts.keepalive])));
  p.hide(false);
  await sleep(30);

  // Closed while the board is down: the ink is still owed afterwards.
  net.save = 'down';
  p.draw(P1);
  p.click(p.byId('reader-close'));
  await sleep(30);
  p.byId('reader').hidden && !p.w.document.body.classList.contains('reading')
    ? ok('closing the reader gives the library its scroll back')
    : fail('the library stays locked after the reader closed');
  net.save = 'ok';
  before = p.saves().length;
  p.w.dispatchEvent(new p.w.Event('online'));
  await sleep(30);
  p.saves().slice(before).some((r) => JSON.parse(r.opts.body).card === P1
                                    && JSON.parse(r.opts.body).strokes.length)
    ? ok('ink whose save failed as the reader closed is still retried, not let go')
    : fail('closing the reader dropped the owed ink');

  // ---- 4. KEEP A MARKED COPY -------------------------------------------
  const share = [];
  Object.defineProperty(p.w.navigator, 'canShare', { configurable: true, value: () => true });
  Object.defineProperty(p.w.navigator, 'share', { configurable: true,
    value: (d) => { share.push(d); return Promise.resolve(); } });
  p.click(p.doc.querySelector('.lib-row .lib-name'));
  await sleep(30);
  p.draw(P1);
  before = p.log.length;
  p.click(p.byId('reader-keep'));
  await sleep(60);
  const after = p.log.slice(before);
  const burnAt = after.findIndex((r) => /annotate\/burn/.test(r.url));
  const saveAt = after.findIndex((r) => /annotate\/save/.test(r.url));
  burnAt >= 0 && saveAt >= 0 && saveAt < burnAt
    ? ok('⤓ keep a marked copy puts the ink on disk first, then burns it')
    : fail('keep a copy sent: ' + after.map((r) => r.url).join(' '));
  const burnBody = burnAt >= 0 ? JSON.parse(after[burnAt].opts.body) : {};
  burnBody.kind === 'library/' + ID && burnBody.mode === 'new'
    ? ok('as a NEW file of the library document, never over it')
    : fail('the burn asked for: ' + JSON.stringify(burnBody));
  !after.some((r) => /library\/(feedback|ledger|note|stamp|evidence|direction)/.test(r.url))
    && after.every((r) => !/annotate\/save/.test(r.url)
                          || JSON.parse(r.opts.body).send === false)
    ? ok('and keeping a copy is not sending: no feedback request, no turn')
    : fail('keeping a copy sent something: ' + after.map((r) => r.url).join(' '));
  const copyLine = p.byId('reader-copy');
  !copyLine.hidden && /Kept as notes-marked/.test(copyLine.textContent)
    && /stays on the page/.test(copyLine.textContent)
    ? ok('the reader names the copy, and says the ink stays on the page')
    : fail('after keeping a copy the reader says: ' + copyLine.textContent);
  after.some((r) => r.url === '/library/marked/' + ID + '/notes-marked.pdf')
    ? ok('and fetches it straight away, so the share sheet can open on the tap')
    : fail('the copy was never fetched');
  const saveBtn = p.byId('reader-copy-save');
  !saveBtn.hidden ? ok('it offers save a copy') : fail('there is no save a copy');
  p.click(saveBtn);
  await sleep(20);
  share.length === 1 && share[0].files
    && share[0].files[0].name === 'notes-marked.pdf'
    ? ok('save a copy hands the file to the share sheet, so it can go to Files')
    : fail('the share sheet got: ' + JSON.stringify(share.map((s) => s.title)));

  // A save still in the air when the copy is asked for: the burn waits for it.
  net.save = 'slow';
  p.draw(P2);
  await sleep(1000);                          // the pen's own save is now in flight
  before = p.log.length;
  p.click(p.byId('reader-keep'));
  await sleep(60);
  !p.log.slice(before).some((r) => /annotate\/burn/.test(r.url))
    ? ok('keep a marked copy waits for a save already in the air')
    : fail('the copy was burned before the ink in the air had landed');
  net.save = 'ok';
  if (net.release) net.release();
  await sleep(60);
  p.log.slice(before).some((r) => /annotate\/burn/.test(r.url))
    ? ok('and burns once it has landed')
    : fail('the copy never went after the save landed');
  net.release = null;

  // ---- 5. REBUILT SINCE ------------------------------------------------
  const flag = p.byId('reader-rebuilt');
  flag.hidden
    ? ok('a document whose marks were drawn on the build it is showing says nothing')
    : fail('a flag is up on an unrebuilt document: ' + flag.textContent);
  net.rebuilt = { at: 1790000000, when: '28 Sep 21:40', was: 2, pages: [1],
                  copy: true, detail: '' };
  p.reopen();
  await sleep(30);
  !flag.hidden && /these marks were drawn on the 28 Sep 21:40 build; the document has been rebuilt since/i
    .test(flag.textContent)
    ? ok('reopened after a rebuild, the reader says above the pages which build '
         + 'the marks were drawn on')
    : fail('the rebuilt flag reads: ' + (flag.hidden ? '(hidden)' : flag.textContent));
  !p.byId('reader-rebuilt-keep').hidden
    ? ok('and offers a marked copy of that build while it can be made')
    : fail('no copy of the older build is offered');
  flag.compareDocumentPosition(p.byId('reader-pages'))
    & p.w.Node.DOCUMENT_POSITION_FOLLOWING
    ? ok('above the pages, where it is read before the marks are')
    : fail('the flag is not above the pages');
  net.rebuilt = { at: 1790000000, when: '28 Sep 21:40', was: 2, pages: [1],
                  copy: false,
                  detail: 'The 28 Sep 21:40 build these marks were drawn on is no '
                    + 'longer in the page cache, so a marked copy of it cannot be made.' };
  p.reopen();
  await sleep(30);
  /cannot be made/.test(flag.textContent) && p.byId('reader-rebuilt-keep').hidden
    ? ok('and says a copy cannot be made once that build has left the page cache')
    : fail('an uncachable build reads: ' + flag.textContent);
  net.rebuilt = null;
}

/* ==========================================================================
   OLD INK LOADS IN PLACE. A stroke stored with the retired direction field is
   ordinary ink, drawn as any other and kept with the rest. A stale view does
   not put back an older page, and a library stroke is the slate's densified
   curve.
   ========================================================================== */
async function oldInkLoadsInPlace() {
  const ID = 'writeups-lazy-lazy';
  const key = (n) => 'doc/' + ID + '/p' + n;
  const FIX = { c: '#e0b45c', w: 2, pg: 1, p: [0.2, 0.2, 0.5, 0.2], pr: [0.5, 0.5] };
  const OLD_C = '#3366cc';
  /* As a retired kind stored it on disk: the field is in the JSON. */
  const OLD = JSON.parse('{"c":"' + OLD_C + '","w":2,"pg":1,"dir":1,'
                         + '"p":[0.2,0.6,0.5,0.6],"pr":[0.5,0.5]}');
  const HALO = 'rgba(47,125,79,0.22)';
  const LIB = { workspace: 'research/Cohort-Study', writeups: 'writeups', documents: [{
    id: ID, dir: 'writeups/lazy', stem: 'lazy', title: 'A long deck',
    kind: 'article', formats: ['pdf', 'tex'], rel: 'writeups/lazy/lazy.pdf',
    pages: 4, pdf: true, stale: false, iso: '2026-10-01',
    marks: { pages: 4, strokes: 4 },
  }] };
  const net = { view: { [key(1)]: [FIX], [key(3)]: [OLD], [key(4)]: [OLD], [key(5)]: [OLD] },
                save: 'ok' };
  const log = [];
  const d = new JSDOM(LIB_HTML, { runScripts: 'outside-only', pretendToBeVisual: true,
                                 url: 'https://board.test/library' });
  const w = d.window;
  const D = w.document;
  w.HTMLCanvasElement.prototype.getContext = function () {
    const cv = this;
    cv._ops = cv._ops || [];
    const st = { strokeStyle: '', fillStyle: '' };
    return new Proxy({}, {
      get: (o, k) => {
        if (k === 'stroke') return () => cv._ops.push(st.strokeStyle);
        if (k === 'fill') return () => cv._ops.push(st.fillStyle);
        return k in st ? st[k] : () => {};
      },
      set: (o, k, v) => { st[k] = v; return true; },
    });
  };
  w.HTMLCanvasElement.prototype.toDataURL = function () {
    return 'data:image/png;base64,'
      + Buffer.from(JSON.stringify(Array.from(new Set(this._ops || [])))).toString('base64');
  };
  w.Element.prototype.setPointerCapture = function () {};
  w.Element.prototype.releasePointerCapture = function () {};
  w.requestAnimationFrame = (fn) => setTimeout(fn, 0);
  const saves = () => log.filter((r) => /annotate\/save/.test(r.url))
    .map((r) => JSON.parse(r.opts.body || '{}'));
  w.fetch = (u, o) => {
    const url = String(u);
    log.push({ url: url, opts: o || {} });
    const reply = (x) => Promise.resolve({ ok: true, json: () => Promise.resolve(x) });
    if (/library\.json/.test(url)) return reply(LIB);
    if (/library\/view\//.test(url)) {
      return reply({ ok: true, n: 5, truncated: false, digest: 'z1',
                     pages: [1, 2, 3, 4, 5].map((n) => '/paper/z-' + n + '.png'),
                     ink: JSON.parse(JSON.stringify(net.view)),
                     build: { digest: 'z1', at: 1790000000, pages: 5 }, rebuilt: null });
    }
    if (/annotate\/save/.test(url)) {
      return net.save === 'down' ? Promise.reject(new Error('down')) : reply({ ok: true });
    }
    return new Promise(() => {});
  };
  w.addEventListener('error', (e) => fail('uncaught (lazy page): ' + e.message));
  for (const f of LIB_SCRIPTS) {
    try { w.eval(fs.readFileSync(path.join(WEB, f), 'utf8')); }
    catch (e) { fail(f + ': ' + e.message); }
  }
  w.INK_RETRY_MS = 100000;
  try { w.eval(fs.readFileSync(path.join(WEB, 'library.js'), 'utf8')); }
  catch (e) { fail('library.js (lazy page): ' + e.message); }
  await sleep(20);
  const click = (el) => el.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  const byId = (id) => D.getElementById(id);
  const A = w.Annotate;
  const n = (id) => (A.marked().indexOf(id) >= 0 ? A.payload(id, false).strokes.length : 0);
  const rect = (l, t, wd, ht) => ({ left: l, top: t, width: wd, height: ht,
                                    right: l + wd, bottom: t + ht, x: l, y: t });
  const fig = (n) => D.querySelector('.lib-page[data-page="' + n + '"]');
  const layer = (n) => fig(n).querySelector('canvas.ann-layer');
  const decodedPage = (n) => {
    const img = fig(n).querySelector('img');
    Object.defineProperty(img, 'naturalWidth', { configurable: true, value: 1240 });
    Object.defineProperty(img, 'naturalHeight', { configurable: true, value: 930 });
    fig(n).getBoundingClientRect = () => rect(50, 100 + (n - 1) * 700, 800, 600);
    img.getBoundingClientRect = () => rect(50, 100 + (n - 1) * 700, 800, 600);
  };

  click(D.querySelector('.lib-row .lib-name'));
  await sleep(30);
  decodedPage(1);
  decodedPage(2);
  const lazyAtFirst = fig(3).querySelector('img').getAttribute('loading') === 'lazy'
    && fig(4).querySelector('img').getAttribute('loading') === 'lazy';
  A.redrawAll();
  lazyAtFirst && [1, 3, 4, 5].every((p) => n(key(p)) === 1)
    ? ok('old ink: strokes stored with the retired direction field load in place, '
         + 'on pages never scrolled to too')
    : fail('old ink: pages 3, 4 load ' + fig(3).querySelector('img').getAttribute('loading')
           + '; marked ' + A.marked().join(', '));
  A.redrawAll();
  const painted = (p) => (layer(p)._ops || []);
  painted(3).indexOf(OLD_C) >= 0 && painted(3).indexOf(HALO) < 0
    ? ok('old ink: and is drawn as ordinary ink, in its own colour and with no halo')
    : fail('old ink: page 3 painted ' + JSON.stringify(painted(3)));

  // ---- A STALE VIEW DOES NOT PUT BACK AN OLDER PAGE ----------------------
  // A stroke drawn on page 1 and saved; the view that comes back next was
  // read before that save landed, so it holds page 1 with one stroke.
  click(byId('reader-pen'));
  const pointer = (type, target, x, y) => {
    const e = new w.Event(type, { bubbles: true, cancelable: true });
    Object.defineProperties(e, {
      clientX: { value: x }, clientY: { value: y }, pointerType: { value: 'pen' },
      pointerId: { value: 9 }, pressure: { value: 0.5 },
    });
    target.dispatchEvent(e);
  };
  const r1 = fig(1).getBoundingClientRect();
  const cv1 = layer(1);
  /* THE LIBRARY'S INK IS THE SLATE'S INK. The page loads ink-core.js, and the
     live stroke is a Catmull-Rom curve resampled to about a pixel, not the ten
     pointer samples joined by straight lines. */
  const curve = w.InkCore && w.InkCore.catmullRom;
  let curved = 0;
  if (curve) w.InkCore.catmullRom = function () { curved += 1; return curve.apply(this, arguments); };
  pointer('pointerdown', cv1, r1.left + 200, r1.top + 400);
  for (let x = 220; x <= 400; x += 20) pointer('pointermove', cv1, r1.left + x, r1.top + 400);
  await sleep(30);
  pointer('pointerup', w, r1.left + 400, r1.top + 400);
  if (curve) w.InkCore.catmullRom = curve;
  LIB_SCRIPTS.indexOf('ink-core.js') >= 0
    && LIB_SCRIPTS.indexOf('ink-core.js') < LIB_SCRIPTS.indexOf('annotate.js')
    && curved > 10 * 10
    ? ok('a library stroke comes out densified: ' + curved + ' curve points for 10 samples')
    : fail('a library stroke is not densified: ink-core.js at '
           + LIB_SCRIPTS.indexOf('ink-core.js') + ', annotate.js at '
           + LIB_SCRIPTS.indexOf('annotate.js') + ', ' + curved + ' curve points');
  await sleep(1300);
  const savedTwo = n(key(1)) === 2 && A.unsaved().indexOf(key(1)) < 0;
  net.view = { [key(1)]: [FIX], [key(4)]: [OLD] };
  click(D.querySelector('.lib-row .lib-name'));
  await sleep(40);
  savedTwo && n(key(1)) === 2 && n(key(4)) === 1
    ? ok('lazy: a stale view of a page drawn on since leaves this device\'s newer copy')
    : fail('lazy: saved ' + savedTwo + '; after the stale view page 1 has ' + n(key(1)));
  net.view = { [key(4)]: [OLD] };
  click(D.querySelector('.lib-row .lib-name'));
  await sleep(40);
  A.marked().indexOf(key(1)) < 0
    ? ok('lazy: while a page the view no longer has is dropped')
    : fail('lazy: page 1 stayed after the view dropped it: ' + n(key(1)));
  await sleep(50);
  saves();
  click(byId('reader-close'));
}
