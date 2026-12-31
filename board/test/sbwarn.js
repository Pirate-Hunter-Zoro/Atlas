// THE OPENING WARNING ON AN HTML PAGE: the data-warning attribute, the JSON
// `warning` field a reply carries, and the X-Board-Warning header all reach
// the page as TEXT, never as markup.
//
// A warning names why main was not brought up to date, or why a session's
// branch could not be made. The board serves it into the page's own
// <script src="/static/sbwarn.js" data-warning="..."> element (handler.py
// with_warning), sends it in the X-Board-Warning header on that HTML reply
// (percent-encoded, handler.py send_file), and a JSON reply carries it in its
// `warning` field. sbwarn.js reads both back; the board and canvas pages put
// the text in textContent. Whatever the warning carries -- quotes, angle
// brackets, <script>, an ampersand, CR/LF -- it has to stay text.
//
// jsdom is a development-only dependency; without it this skips.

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
const check = (m, cond) => (cond ? ok(m) : fail(m));

// The warning with quotes, angle brackets, a script tag and an ampersand.
const EVIL = 'main unreachable: "><script>alert(1)</script> & <b>x</b>';

function escAttr(s) {
  return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;')
    .replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function sbwarn(w) {
  w.eval(fs.readFileSync(path.join(WEB, 'sbwarn.js'), 'utf8'));
}

function serveWarning(w, text) {
  const holder = w.document.createElement('script');
  holder.setAttribute('data-warning', text);
  holder.setAttribute('src', '/static/sbwarn.js');
  w.document.body.appendChild(holder);
}

// 1. sbwarn.js: the attribute text is read back exactly, no node is made from
//    it, and a kept JSON warning comes back unchanged.
{
  const html = '<!doctype html><html><body><p id="said" hidden></p>'
    + '<script src="/static/sbwarn.js" data-warning="' + escAttr(EVIL) + '"></script>'
    + '</body></html>';
  const dom = new JSDOM(html, { runScripts: 'outside-only',
                                url: 'https://board.test/s/20260101-000000/board' });
  const w = dom.window;
  sbwarn(w);
  check('sbwarn.js: no <script> or <b> from the warning was made a node',
        w.document.querySelectorAll('b').length === 0
        && w.document.querySelectorAll('script').length === 1);
  const el = w.document.querySelector('script[data-warning]');
  check('sbwarn.js: data-warning is read back as the exact warning text',
        !!el && el.getAttribute('data-warning') === EVIL,
        el && el.getAttribute('data-warning'));
  check('sbwarn.js: take() hands back the warning text',
        w.BoardWarning.take() === EVIL);
  w.BoardWarning.keep(EVIL);
  check('sbwarn.js: a kept JSON warning comes back unchanged',
        w.BoardWarning.take() === EVIL);
  w.close();
}

// 2. The board page (the real board.html markup and board.js) says the served
//    warning in the banner's text node; nothing from it becomes an element.
{
  const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'board.html'), 'utf8'), {
    runScripts: 'outside-only', pretendToBeVisual: true,
    url: 'https://board.test/s/20260101-000000/board',
  });
  const w = dom.window;
  const doc = w.document;
  w.HTMLCanvasElement.prototype.getContext = () =>
    new Proxy({}, { get: () => () => {}, set: () => true });
  w.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,';
  Object.defineProperty(w.HTMLElement.prototype, 'clientWidth', { get: () => 900 });
  Object.defineProperty(w.HTMLElement.prototype, 'clientHeight', { get: () => 500 });
  w.HTMLElement.prototype.getBoundingClientRect = function () {
    return { left: 0, top: 0, width: 900, height: 500, right: 900, bottom: 500, x: 0, y: 0 };
  };
  w.Element.prototype.scrollIntoView = function () {};
  w.Element.prototype.setPointerCapture = function () {};
  w.Element.prototype.releasePointerCapture = function () {};
  w.fetch = (u) => (/slate\/state/.test(String(u))
    ? Promise.resolve({ json: () => Promise.resolve({ pages: [] }) })
    : new Promise(() => {}));
  w.renderMathInElement = () => {};
  w.requestAnimationFrame = (fn) => setTimeout(fn, 0);
  w.scrollTo = function () {};
  w.addEventListener('error', (e) => fail('board: uncaught: ' + e.message));
  w.EventSource = function () {
    w.__es = this;
    this.readyState = 1;
    this.close = function () {};
    this.addEventListener = function () {};
  };
  for (const f of ['typeface.js', 'macros.js', 'plane-core.js', 'ink-core.js',
                   'slate-core.js', 'annotate.js', 'board.js']) {
    try { w.eval(fs.readFileSync(path.join(WEB, f), 'utf8')); }
    catch (e) { fail('board: ' + f + ': ' + e.message); }
  }
  const es = w.__es;
  if (!es) {
    fail('board.js never opened a stream');
  } else {
    const before = doc.querySelectorAll('script').length;
    serveWarning(w, EVIL);
    try { sbwarn(w); }
    catch (e) { fail('board: sbwarn.js: ' + e.message); }
    es.onmessage({ data: JSON.stringify({ state: { course: 'C', session: 'x', mode: 'math' },
                                          cards: [], turns: [], agent: null }) });
    const banner = doc.getElementById('pushed-text');
    check('board.html: the warning is said in the banner as text, no markup',
          banner && banner.textContent === EVIL && banner.children.length === 0,
          banner && banner.textContent);
    check('board.html: no <script> or <b> from the warning became an element',
          doc.querySelectorAll('script').length === before + 1
          && doc.querySelectorAll('b').length === 0,
          doc.querySelectorAll('script').length - before);
  }
  w.close();
}

// 3. The canvas page (the real slate.html markup and slate.js's warning glue)
//    says the served warning in its own text line.
{
  const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'slate.html'), 'utf8'), {
    runScripts: 'outside-only', pretendToBeVisual: true,
    url: 'https://board.test/s/20260101-000000/slate',
  });
  const w = dom.window;
  const doc = w.document;
  w.HTMLCanvasElement.prototype.getContext = () =>
    new Proxy({}, { get: () => () => {}, set: () => true });
  w.HTMLCanvasElement.prototype.toDataURL = () => 'data:image/png;base64,';
  w.fetch = () => Promise.resolve({ json: () => Promise.resolve({}) });
  w.requestAnimationFrame = (fn) => setTimeout(fn, 0);
  w.scrollTo = function () {};
  w.addEventListener('error', (e) => fail('canvas: uncaught: ' + e.message));
  serveWarning(w, EVIL);
  try { sbwarn(w); }
  catch (e) { fail('canvas: sbwarn.js: ' + e.message); }
  const slate = fs.readFileSync(path.join(WEB, 'slate.js'), 'utf8');
  const m = /\/\* A warning served into this page[\s\S]*?\n\}\)\(\);/.exec(slate);
  check('slate.js still has the boot-warning glue', !!m);
  if (m) {
    try { w.eval(m[0]); } catch (e) { fail('canvas: the warning glue: ' + e.message); }
  }
  const line = doc.getElementById('notes-boot-warning');
  check('slate.html: the warning line is text, never markup',
        line && line.textContent === EVIL && !line.hidden
        && line.children.length === 0, line && line.textContent);
  check('slate.html: no <script> or <b> from the warning became an element',
        doc.querySelectorAll('#notes-boot-warning script, #notes-boot-warning b').length === 0);
  w.close();
}

console.log(errors.length ? '\n' + errors.length + ' FAILURES'
  : '\nthe opening warning reaches every page as text, never as markup');
process.exit(errors.length ? 1 : 0);
