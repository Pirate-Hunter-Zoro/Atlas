// THE STORY MAP SURFACE on the Story page.
//
//   1. Outer book path (finished/current/future), inner chapter path, default
//      selection, future books revealing nothing, back control, empty map and
//      map fetch failure without breaking the guide.
//   2. Chapter view: as-of character graph, connection explanation on tap,
//      character highlighting, summary bullets, partway-chapter visibility.
//   3. Transient ask bubble: chapter scoping, history, refusal/error, close
//      discards conversation and leaves no storage writes or extra fetches.
//   4. Advance-map widget: no chapter-number field, validation, build
//      progress polling, clarification, failure/retry, persisted states on
//      reload, 409/error and later advances.
//   5. Injection: every map/chat/build/status string stays literal text and
//      prototype-colliding or malformed ids are ignored.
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
const check = (m, c, why) => (c ? ok(m) : fail(m + (why ? ' — ' + why : '')));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const SECTIONS = ['Cast', 'Places and factions', 'Terms', 'Timeline',
                  'Open questions', 'Previously'];
const SUBJECT = 'media/Map-Story';
const POS = ['Book One p1', 'Book One p1-mid', 'Book One p2',
             'Book Two p1', 'Book Two p1-mid'];

const SUBJECT_DATA = {
  id: SUBJECT, name: 'Map Story', slug: 'Map-Story', medium: 'book',
  positions: POS, current: POS[POS.length - 1]
};

const STORY = {
  ok: true,
  subject: SUBJECT_DATA,
  sections: SECTIONS,
  guide: { sections: Object.fromEntries(SECTIONS.map((s) => [s, []])) },
  entries: []
};

function hero() {
  return { id: 'hero', name: 'Hero', aliases: ['H', 'The Hero'],
           first_known: POS[0] };
}
function ally() {
  return { id: 'ally', name: 'Ally', aliases: ['A'], first_known: POS[1] };
}
function villain() {
  return { id: 'villain', name: 'Villain', aliases: ['The Villain'],
           first_known: POS[2] };
}
function sidekick() {
  return { id: 'sidekick', name: 'Sidekick', aliases: [], first_known: POS[4] };
}

function mapFixture() {
  return {
    ok: true,
    subject: SUBJECT_DATA,
    books: [
      { id: 'book1', title: 'Book One', state: 'finished',
        revealed_at: POS[0], chapters: [
          { id: 'b1c1', title: 'First Chapter', revealed_at: POS[0],
            summary: [
              { text: 'Hero arrives.', revealed_at: POS[0] },
              { text: 'Ally appears.', revealed_at: POS[1] }],
            graph: {
              characters: [hero(), ally()],
              connections: [
                { id: 'link-b', between: ['hero', 'ally'],
                  explanation: 'Became friends.', first_known: POS[1] }] } },
          { id: 'b1c2', title: 'Second Chapter', revealed_at: POS[2],
            summary: [{ text: 'Twist happens.', revealed_at: POS[2] }],
            graph: {
              characters: [hero(), ally(), villain()],
              connections: [
                { id: 'link-c', between: ['hero', 'ally'],
                  explanation: 'Fell out later.', first_known: POS[2] },
                { id: 'link-v', between: ['hero', 'villain'],
                  explanation: 'Rivals.', first_known: POS[2] }] } }
        ] },
      { id: 'book2', title: 'Book Two', state: 'current',
        revealed_at: POS[3], chapters: [
          { id: 'b2c1', title: 'Book Two First', revealed_at: POS[3],
            summary: [
              { text: 'Book two starts.', revealed_at: POS[3] },
              { text: 'Partway event.', revealed_at: POS[4] }],
            graph: {
              characters: [hero(), ally(), villain(), sidekick()],
              connections: [
                { id: 'link-c2', between: ['hero', 'ally'],
                  explanation: 'Fell out later.', first_known: POS[3] },
                { id: 'link-v2', between: ['hero', 'villain'],
                  explanation: 'Rivals.', first_known: POS[3] },
                { id: 'link-side', between: ['hero', 'sidekick'],
                  explanation: 'Meets sidekick.', first_known: POS[4] }] } }
        ] },
      { id: 'book3', title: 'Book Three', state: 'future',
        revealed_at: null, chapters: [] }
    ]
  };
}

function mapAdvanced() {
  const m = mapFixture();
  m.books[1].chapters.push({
    id: 'b2c2', title: 'Book Two Second', revealed_at: POS[4],
    summary: [{ text: 'Later in book two.', revealed_at: POS[4] }],
    graph: {
      characters: [hero(), ally(), villain(), sidekick()],
      connections: [
        { id: 'link-side2', between: ['hero', 'sidekick'],
          explanation: 'Still together.', first_known: POS[4] }] } });
  return m;
}

function emptyMap() {
  return { ok: true, subject: SUBJECT_DATA, books: [] };
}

const HOSTILE = '<img src=x onerror="window.__pwned=1"> <script>window.__pwned=1</script> '
  + '<b>bold</b> "quoted" \'single\' \\ </textarea></li></div>';
const HOSTILE_POS = 'pos <img src=x onerror="window.__pwned=1"> </b>';

function hostileMap() {
  return {
    ok: true,
    subject: {
      id: SUBJECT, name: HOSTILE, slug: 'Map-Story', medium: HOSTILE,
      positions: [HOSTILE_POS], current: HOSTILE_POS
    },
    books: [
      { id: '__proto__', title: HOSTILE, state: 'finished',
        revealed_at: HOSTILE_POS, chapters: [] },
      { id: 'constructor', title: HOSTILE, state: 'finished',
        revealed_at: HOSTILE_POS, chapters: [] },
      { id: '<bad id>', title: HOSTILE, state: 'finished',
        revealed_at: HOSTILE_POS, chapters: [] },
      { id: 'safe-book', title: HOSTILE, state: 'current',
        revealed_at: HOSTILE_POS, chapters: [
          { id: 'safe-ch', title: HOSTILE, revealed_at: HOSTILE_POS,
            summary: [{ text: HOSTILE, revealed_at: HOSTILE_POS }],
            graph: {
              characters: [
                { id: '__proto__', name: HOSTILE, aliases: [HOSTILE],
                  first_known: HOSTILE_POS },
                { id: 'constructor', name: HOSTILE, aliases: [HOSTILE],
                  first_known: HOSTILE_POS },
                { id: '<char>', name: HOSTILE, aliases: [HOSTILE],
                  first_known: HOSTILE_POS },
                { id: 'good-a', name: HOSTILE, aliases: [HOSTILE],
                  first_known: HOSTILE_POS },
                { id: 'good-b', name: HOSTILE, aliases: [HOSTILE],
                  first_known: HOSTILE_POS }],
              connections: [
                { id: '__proto__', between: ['good-a', 'good-b'],
                  explanation: HOSTILE, first_known: HOSTILE_POS },
                { id: 'constructor', between: ['good-a', 'good-b'],
                  explanation: HOSTILE, first_known: HOSTILE_POS },
                { id: 'good-link', between: ['good-a', 'good-b'],
                  explanation: HOSTILE, first_known: HOSTILE_POS },
                { id: 'link-bad', between: ['good-a', 'ghost'],
                  explanation: HOSTILE, first_known: HOSTILE_POS }] } }
        ] },
      { id: 'future-book', title: HOSTILE, state: 'future',
        revealed_at: null, chapters: [
          { id: 'should-not-show', title: HOSTILE, revealed_at: HOSTILE_POS,
            summary: [{ text: HOSTILE, revealed_at: HOSTILE_POS }],
            graph: { characters: [], connections: [] } }] }
    ]
  };
}

function respond(spec) {
  if (spec instanceof Error) return Promise.reject(spec);
  let status = 200;
  let body = spec;
  if (spec && typeof spec === 'object'
      && (Object.prototype.hasOwnProperty.call(spec, 'status')
          || Object.prototype.hasOwnProperty.call(spec, 'body'))) {
    status = spec.status === undefined ? 200 : spec.status;
    body = Object.prototype.hasOwnProperty.call(spec, 'body') ? spec.body : spec;
  }
  return Promise.resolve({
    status: status,
    ok: status >= 200 && status < 300,
    json: () => Promise.resolve(body === undefined ? null
      : JSON.parse(JSON.stringify(body)))
  });
}

function mount(query, options) {
  options = options || {};
  const url = 'https://board.test/story' + (query || '');
  const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'story.html'), 'utf8'), {
    runScripts: 'outside-only', pretendToBeVisual: true, url });
  const w = dom.window;
  w.__went = [];
  w.__fetches = [];
  w.__asks = [];
  w.__buildPosts = [];
  w.__mapReads = 0;
  w.__buildReads = 0;
  w.__storageWrites = [];
  w.Element.prototype.scrollIntoView = function () {};
  try {
    const blocked = () => {
      w.__storageWrites.push('storage-access');
      return { getItem: () => null, setItem() {}, removeItem() {}, clear() {},
               key: () => null, length: 0 };
    };
    Object.defineProperty(w, 'localStorage', { configurable: true, get: blocked });
    Object.defineProperty(w, 'sessionStorage', { configurable: true, get: blocked });
  } catch (e) { /* jsdom may fix these; prototype spies below cover writes */ }
  try {
    const proto = w.Storage && w.Storage.prototype;
    if (proto) {
      proto.setItem = function (k) { w.__storageWrites.push('setItem:' + k); };
      proto.removeItem = function (k) { w.__storageWrites.push('removeItem:' + k); };
      proto.clear = function () { w.__storageWrites.push('clear'); };
    }
  } catch (e) { /* ignore */ }
  try {
    let cookieVal = '';
    Object.defineProperty(w.document, 'cookie', {
      configurable: true,
      get() { return cookieVal; },
      set(v) { w.__storageWrites.push('cookie'); cookieVal = String(v); }
    });
  } catch (e) { /* ignore */ }

  w.fetch = (u, init) => {
    const want = String(u);
    const method = ((init && init.method) || 'GET').toUpperCase();
    let body = null;
    if (init && typeof init.body === 'string') {
      try { body = JSON.parse(init.body); } catch (e) { body = init.body; }
    }
    w.__fetches.push({ url: want, method: method, body: body });
    if (want === '/subjects.json') {
      return respond({ ok: true, subjects: [] });
    }
    if (method === 'GET' && want.indexOf('/story.json?subject=') === 0) {
      return respond(options.story || STORY);
    }
    if (method === 'GET' && want.indexOf('/map.json?subject=') === 0) {
      w.__mapReads += 1;
      const spec = options.map ? options.map(w.__mapReads)
        : { status: 200, body: mapFixture() };
      return respond(spec);
    }
    if (method === 'GET' && want.indexOf('/map/build.json?subject=') === 0) {
      w.__buildReads += 1;
      const spec = options.build ? options.build(w.__buildReads)
        : { status: 200, body: { ok: true, build: { state: 'idle' } } };
      return respond(spec);
    }
    if (method === 'POST' && want.indexOf('/map/build?subject=') === 0) {
      w.__buildPosts.push(body);
      const spec = options.postBuild
        ? options.postBuild(body, w.__buildPosts.length)
        : { status: 200, body: { ok: true, started: true } };
      return respond(spec);
    }
    if (method === 'POST' && want.indexOf('/map/ask?subject=') === 0) {
      w.__asks.push(body);
      const spec = options.ask
        ? options.ask(body, w.__asks.length)
        : { status: 200, body: { ok: true, refused: false,
                                 answer: 'Answer ' + w.__asks.length + '.' } };
      if (spec && typeof spec.then === 'function') {
        return spec.then((resolved) => respond(resolved));
      }
      return respond(spec);
    }
    return respond(new Error('unexpected fetch ' + method + ' ' + want));
  };

  w.addEventListener('error', (e) => fail('uncaught: ' + e.message));
  let src = fs.readFileSync(path.join(WEB, 'story.js'), 'utf8');
  const from = 'function go(url) { window.location.href = url; }';
  if (src.indexOf(from) < 0) fail('story.js has no go(url) to record');
  src = src.replace(from, 'function go(url) { window.__went.push(url); }');
  try { w.eval(src); } catch (e) { fail('story.js: ' + e.message); }
  return w;
}

const bookButtons = (d) => Array.from(d.querySelectorAll('#map-books .map-book-space'));
const bookBtn = (d, id) => bookButtons(d).filter((b) => b.getAttribute('data-book') === id)[0];
const chapterButtons = (d) => Array.from(d.querySelectorAll('#map-chapters .map-chapter-space'));
const chapterBtn = (d, id) => chapterButtons(d).filter((b) => b.getAttribute('data-chapter') === id)[0];
const nodeBtn = (d, id) => Array.from(d.querySelectorAll('#map-graph .map-node'))
  .filter((b) => b.getAttribute('data-character') === id)[0];
const chipBtn = (d, id) => Array.from(d.querySelectorAll('#map-connections .map-connection'))
  .filter((b) => b.getAttribute('data-connection') === id)[0];
const submitProgress = (w) => {
  const form = w.document.getElementById('map-progress-form');
  form.dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
};

(async () => {
  // 1. Empty map and map fetch failure keep the guide and widget alive.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      map: () => ({ status: 200, body: emptyMap() })
    });
    const d = w.document;
    await sleep(40);
    check('map requests are addressed by subject id',
          w.__fetches.some((f) => f.url
            === '/map.json?subject=media%2FMap-Story')
          && w.__fetches.some((f) => f.url
            === '/map/build.json?subject=media%2FMap-Story'));
    check('an empty map shows the No map yet hint and the progress widget',
          !d.getElementById('map-none').hidden
          && /No map yet/.test(d.getElementById('map-none').textContent)
          && !d.getElementById('map-progress-widget').hidden
          && !!d.getElementById('map-input-book')
          && !!d.getElementById('map-input-event')
          && d.getElementById('map-books').children.length === 0);
    check('the guide still renders beside an empty map',
          d.getElementById('story-title').textContent === 'Map Story'
          && d.querySelectorAll('#story-tabs button').length === 6);
    w.close();

    const wf = mount('?subject=' + encodeURIComponent(SUBJECT), {
      map: () => ({ status: 500, body: { ok: false, error: 'boom' } })
    });
    const df = wf.document;
    await sleep(40);
    check('a map fetch failure shows a text error without breaking the guide',
          !df.getElementById('map-error').hidden
          && /map answered 500|boom/i.test(df.getElementById('map-error').textContent)
          && df.getElementById('story-title').textContent === 'Map Story'
          && df.querySelectorAll('#story-tabs button').length === 6
          && !!df.getElementById('map-progress-form'));
    wf.close();
  }

  // 2. Outer book path: states, default selection, inner path, future silence.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    const books = bookButtons(d);
    check('the outer book path lists every book in order with distinct states',
          books.length === 3
          && books.map((b) => b.getAttribute('data-book')).join('|') === 'book1|book2|book3'
          && books[0].classList.contains('finished')
          && books[1].classList.contains('current')
          && books[2].classList.contains('future')
          && /finished/i.test(books[0].textContent)
          && /current/i.test(books[1].textContent)
          && /not reached yet/i.test(books[2].textContent)
          && books[1].getAttribute('aria-current') === 'true'
          && !!books[1].querySelector('.trail-pawn'));
    check('the current book opens by default with only its revealed chapters',
          d.getElementById('map-book-title').textContent === 'Book Two'
          && chapterButtons(d).length === 1
          && chapterButtons(d)[0].getAttribute('data-chapter') === 'b2c1'
          && chapterButtons(d)[0].classList.contains('current')
          && chapterButtons(d)[0].getAttribute('aria-current') === 'true'
          && !!chapterButtons(d)[0].querySelector('.trail-pawn'));
    check('the chapter path contains only chapters from the payload (future omitted)',
          !d.querySelector('[data-chapter="b3c1"]')
          && !d.querySelector('[data-chapter="__proto__"]'));

    bookBtn(d, 'book1').click();
    await sleep(10);
    check('tapping a finished book opens its own chapter path',
          d.getElementById('map-book-title').textContent === 'Book One'
          && chapterButtons(d).map((b) => b.getAttribute('data-chapter')).join('|')
            === 'b1c1|b1c2'
          && chapterButtons(d).every((b) => b.classList.contains('done'))
          && bookBtn(d, 'book1').getAttribute('aria-pressed') === 'true');
    chapterBtn(d, 'b1c1').click();
    await sleep(10);
    check('tapping a chapter opens the chapter view and hides the inner path',
          !d.getElementById('map-chapter').hidden
          && d.getElementById('map-book').hidden
          && d.getElementById('map-chapter-title').textContent === 'First Chapter');
    d.getElementById('map-chapter-back').click();
    await sleep(10);
    check('the back control returns to the book chapter path',
          d.getElementById('map-chapter').hidden
          && !d.getElementById('map-book').hidden
          && chapterButtons(d).length === 2);

    bookBtn(d, 'book3').click();
    await sleep(10);
    check('tapping a future book reveals no chapters, graph or summary',
          d.getElementById('map-book-title').textContent === 'Book Three'
          && d.getElementById('map-book-state').textContent === 'not reached yet'
          && !d.getElementById('map-book-future').hidden
          && /Not reached yet/.test(d.getElementById('map-book-future').textContent)
          && d.getElementById('map-chapters').hidden
          && chapterButtons(d).length === 0
          && d.querySelectorAll('#map-chapters [data-chapter]').length === 0
          && d.getElementById('map-chapter').hidden
          && d.querySelectorAll('#map-graph .map-node').length === 0
          && d.querySelectorAll('#map-summary li').length === 0);
    w.close();
  }

  // 2b. Future book payload with smuggled chapters still shows no inner detail.
  {
    const m = mapFixture();
    m.books[2].chapters = [{
      id: 'smuggled', title: 'Smuggled Chapter', revealed_at: POS[0],
      summary: [{ text: 'Should not show.', revealed_at: POS[0] }],
      graph: {
        characters: [{ id: 'smuggled-char', name: 'Smuggled', aliases: [],
                       first_known: POS[0] }], connections: [] }
    }];
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      map: () => ({ status: 200, body: m })
    });
    const d = w.document;
    await sleep(40);
    bookBtn(d, 'book3').click();
    await sleep(10);
    check('a future book carrying chapters in the payload still shows none of them',
          chapterButtons(d).length === 0
          && !/Smuggled/.test(d.getElementById('map-chapter').textContent)
          && !/Smuggled/.test(d.getElementById('map-chapters').textContent)
          && d.getElementById('map-chapter').hidden);
    w.close();
  }

  // 3. Chapter view: graph as-of, connection tap, character tap, summary.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    bookBtn(d, 'book1').click();
    await sleep(10);
    chapterBtn(d, 'b1c1').click();
    await sleep(10);
    const nodes = Array.from(d.querySelectorAll('#map-graph .map-node'));
    const edges = Array.from(d.querySelectorAll('#map-graph .map-edges .map-edge'));
    const chips = Array.from(d.querySelectorAll('#map-connections .map-connection'));
    check('the chapter graph shows only characters known by that chapter, with aliases',
          nodes.length === 2
          && nodes.map((n) => n.getAttribute('data-character')).join('|') === 'hero|ally'
          && nodeBtn(d, 'hero').textContent.indexOf('Hero') >= 0
          && nodeBtn(d, 'hero').textContent.indexOf('H, The Hero') >= 0
          && nodeBtn(d, 'ally').textContent.indexOf('Ally') >= 0
          && !d.querySelector('#map-graph [data-character="villain"]')
          && !/Villain|Sidekick/.test(d.getElementById('map-chapter').textContent));
    check('the chapter graph draws only the as-of connections as edges and chips',
          edges.length === 1
          && edges[0].getAttribute('data-connection') === 'link-b'
          && chips.length === 1
          && chips[0].getAttribute('data-connection') === 'link-b'
          && /Hero/.test(chips[0].textContent) && /Ally/.test(chips[0].textContent)
          && !d.querySelector('[data-connection="link-v"]')
          && !/Fell out later|Rivals/.test(d.getElementById('map-chapter').textContent));
    check('nodes are laid out deterministically with inline positions',
          nodes.every((n) => /%$/.test(n.style.left) && /%$/.test(n.style.top))
          && nodeBtn(d, 'hero').style.left !== nodeBtn(d, 'ally').style.left);
    check('chapter summary bullets render as a list of text',
          Array.from(d.querySelectorAll('#map-summary li')).map((li) => li.textContent)
            .join('|') === 'Hero arrives.|Ally appears.');
    check('connection explanation is hidden until a connection is tapped',
          d.getElementById('map-connection-explain').hidden);

    chips[0].click();
    await sleep(10);
    check('tapping a connection opens its as-of explanation',
          !d.getElementById('map-connection-explain').hidden
          && d.getElementById('map-connection-names').textContent === 'Hero — Ally'
          && d.getElementById('map-connection-text').textContent === 'Became friends.'
          && /known as of: Book One p1-mid/.test(d.getElementById('map-connection-point').textContent)
          && !/Fell out later/.test(d.getElementById('map-connection-text').textContent)
          && chipBtn(d, 'link-b').classList.contains('active')
          && edges[0].classList.contains('active'));

    nodeBtn(d, 'hero').click();
    await sleep(10);
    check('tapping a character highlights it and its incident connections',
          nodeBtn(d, 'hero').classList.contains('active')
          && nodeBtn(d, 'ally').classList.contains('dim')
          && chipBtn(d, 'link-b').classList.contains('incident')
          && edges[0].classList.contains('incident')
          && d.getElementById('map-connection-explain').hidden);
    nodeBtn(d, 'hero').click();
    await sleep(10);
    check('tapping the character again clears the highlight',
          !nodeBtn(d, 'hero').classList.contains('active')
          && !nodeBtn(d, 'ally').classList.contains('dim')
          && !chipBtn(d, 'link-b').classList.contains('incident'));

    d.getElementById('map-chapter-back').click();
    await sleep(10);
    chapterBtn(d, 'b1c2').click();
    await sleep(10);
    check('a later chapter shows its own later-as-of graph and explanation',
          Array.from(d.querySelectorAll('#map-graph .map-node'))
            .map((n) => n.getAttribute('data-character')).join('|')
            === 'hero|ally|villain'
          && !d.querySelector('#map-graph [data-character="sidekick"]')
          && Array.from(d.querySelectorAll('#map-connections .map-connection'))
            .map((c) => c.getAttribute('data-connection')).join('|')
            === 'link-c|link-v'
          && Array.from(d.querySelectorAll('#map-summary li'))
            .map((li) => li.textContent).join('|') === 'Twist happens.');
    chipBtn(d, 'link-c').click();
    await sleep(10);
    check('the later connection explanation is the newer as-of text',
          d.getElementById('map-connection-text').textContent === 'Fell out later.');
    d.getElementById('map-chapter-back').click();
    await sleep(10);
    bookBtn(d, 'book2').click();
    await sleep(10);
    chapterBtn(d, 'b2c1').click();
    await sleep(10);
    check('the current book chapter shows a partway summary and still-being-read state',
          d.getElementById('map-chapter-title').textContent === 'Book Two First'
          && /still being read/.test(d.getElementById('map-chapter-state').textContent)
          && Array.from(d.querySelectorAll('#map-summary li'))
            .map((li) => li.textContent).join('|')
            === 'Book two starts.|Partway event.'
          && !!nodeBtn(d, 'sidekick')
          && !!chipBtn(d, 'link-side'));
    w.close();
  }

  // 4. Ask bubble: scoping, history, close discards, refusal, errors, no storage.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      ask: (body, n) => {
        if (n === 1) return { status: 200, body: { ok: true, refused: false,
                                                   answer: 'Answer one.' } };
        if (n === 2) return { status: 200, body: { ok: true, refused: false,
                                                   answer: 'Answer two.' } };
        if (n === 3) return { status: 200, body: { ok: true, refused: true,
                                                   answer: 'Not revealed yet.' } };
        if (n === 4) return { status: 200, body: { ok: true, refused: false,
                                                   answer: 'Fresh answer.' } };
        if (n === 5) return { status: 502, body: { ok: false,
                                                   error: 'the companion could not answer' } };
        return { status: 200, body: { ok: true, refused: false,
                                      answer: 'Later answer.' } };
      }
    });
    const d = w.document;
    await sleep(40);
    bookBtn(d, 'book1').click();
    await sleep(10);
    chapterBtn(d, 'b1c1').click();
    await sleep(10);

    d.getElementById('map-ask-bubble').click();
    await sleep(5);
    check('the ask bubble opens a compact empty chat scoped to the chapter',
          !d.getElementById('map-ask-panel').hidden
          && /First Chapter/.test(d.getElementById('map-ask-title').textContent)
          && d.getElementById('map-ask-log').children.length === 0
          && d.getElementById('map-ask-input').value === '');
    const input = d.getElementById('map-ask-input');
    input.value = 'Who is Hero?';
    d.getElementById('map-ask-send').click();
    await sleep(30);
    check('sending a question POSTs the subject chapter question and empty history',
          w.__asks.length === 1
          && w.__fetches.filter((f) => f.method === 'POST'
               && f.url.indexOf('/map/ask') === 0).length === 1
          && w.__asks[0].chapter === 'b1c1'
          && w.__asks[0].question === 'Who is Hero?'
          && Array.isArray(w.__asks[0].history)
          && w.__asks[0].history.length === 0
          && w.__asks[0].history !== undefined);
    check('the question and answer append as literal text',
          d.querySelectorAll('#map-ask-log .map-ask-msg').length === 2
          && d.querySelector('#map-ask-log .map-ask-user').textContent === 'Who is Hero?'
          && d.querySelector('#map-ask-log .map-ask-answer').textContent === 'Answer one.'
          && input.value === '' && !d.getElementById('map-ask-send').disabled);
    input.value = 'What did Ally do?';
    d.getElementById('map-ask-send').click();
    await sleep(30);
    check('a second question carries the prior conversation as history',
          w.__asks.length === 2
          && w.__asks[1].question === 'What did Ally do?'
          && w.__asks[1].history.length === 2
          && w.__asks[1].history[0].role === 'user'
          && w.__asks[1].history[0].text === 'Who is Hero?'
          && w.__asks[1].history[1].role === 'assistant'
          && w.__asks[1].history[1].text === 'Answer one.'
          && d.querySelectorAll('#map-ask-log .map-ask-msg').length === 4);

    input.value = 'Who is Villain?';
    d.getElementById('map-ask-send').click();
    await sleep(30);
    const refusedRow = d.querySelector('#map-ask-log .map-ask-refused');
    check('a refused answer is marked and drawn as text',
          !!refusedRow && refusedRow.textContent === 'Not revealed yet.'
          && refusedRow.classList.contains('map-ask-answer'));

    const fetchesBeforeClose = w.__fetches.length;
    d.getElementById('map-ask-close').click();
    await sleep(10);
    const fetchesAfterClose = w.__fetches.length;
    check('closing the chat discards the conversation and panel without fetching',
          d.getElementById('map-ask-panel').hidden
          && d.getElementById('map-ask-log').children.length === 0
          && fetchesAfterClose === fetchesBeforeClose
          && d.getElementById('map-ask-bubble').getAttribute('aria-expanded') === 'false');
    d.getElementById('map-ask-bubble').click();
    await sleep(5);
    check('reopening the bubble starts empty with no prior messages',
          !d.getElementById('map-ask-panel').hidden
          && d.getElementById('map-ask-log').children.length === 0);
    input.value = 'What happens next?';
    d.getElementById('map-ask-send').click();
    await sleep(30);
    check('the first question after reopening sends empty history',
          w.__asks.length === 4
          && w.__asks[3].question === 'What happens next?'
          && w.__asks[3].history.length === 0
          && d.getElementById('map-ask-error').hidden
          && !d.getElementById('map-ask-send').disabled);

    input.value = 'Another question?';
    d.getElementById('map-ask-send').click();
    await sleep(30);
    check('an ask error is shown as plain text and the chat stays usable',
          !d.getElementById('map-ask-error').hidden
          && d.getElementById('map-ask-error').textContent
            === 'the companion could not answer'
          && !d.getElementById('map-ask-send').disabled
          && !d.getElementById('map-ask-input').disabled);

    input.value = 'A question in flight';
    check('no question text ever enters the URL or query string',
          w.location.href.indexOf('Who') < 0
          && w.location.search.indexOf('question') < 0
          && w.location.search.indexOf('A%20question') < 0);

    d.getElementById('map-ask-bubble').click();
    await sleep(10);
    check('no localStorage, sessionStorage or cookie writes occurred',
          w.__storageWrites.length === 0, w.__storageWrites.join(','));
    const askUrls = w.__fetches.filter((f) => f.url.indexOf('/map/ask') === 0);
    check('the ask bubble never wakes a lesson or build endpoint',
          askUrls.every((f) => f.url === '/map/ask?subject=media%2FMap-Story'
            && f.method === 'POST')
          && w.__buildPosts.length === 0
          && !w.__fetches.some((f) => f.url.indexOf('/sessions') === 0));
    w.close();
  }

  // 4b. Switching chapters discards an open chat and an in-flight answer.
  {
    let resolvePending;
    const pending = new Promise((res) => { resolvePending = res; });
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      ask: (body, n) => {
        if (n === 1) return pending;
        return { status: 200, body: { ok: true, refused: false,
                                      answer: 'Answer ' + n + '.' } };
      }
    });
    const d = w.document;
    await sleep(40);
    bookBtn(d, 'book1').click();
    await sleep(10);
    chapterBtn(d, 'b1c1').click();
    await sleep(10);
    d.getElementById('map-ask-bubble').click();
    await sleep(5);
    d.getElementById('map-ask-input').value = 'slow question';
    d.getElementById('map-ask-send').click();
    await sleep(10);
    check('while waiting the send control is disabled and a status is shown',
          d.getElementById('map-ask-send').disabled
          && d.getElementById('map-ask-input').disabled
          && !d.getElementById('map-ask-status').hidden
          && d.getElementById('map-ask-status').textContent.length > 0);
    d.getElementById('map-chapter-back').click();
    await sleep(10);
    check('switching away from a chapter closes and discards its chat',
          d.getElementById('map-ask-panel').hidden
          && d.getElementById('map-ask-log').children.length === 0);
    resolvePending({ status: 200, body: { ok: true, refused: false,
                                          answer: 'Too late.' } });
    await sleep(20);
    chapterBtn(d, 'b1c2').click();
    await sleep(10);
    d.getElementById('map-ask-bubble').click();
    await sleep(5);
    check('a closed conversation gets no late answer and reopens empty',
          d.getElementById('map-ask-log').children.length === 0
          && !/Too late/.test(d.getElementById('map-ask-log').textContent));
    d.getElementById('map-ask-input').value = 'Fresh chapter question';
    d.getElementById('map-ask-send').click();
    await sleep(30);
    check('the next chapter asks with its own chapter id and empty history',
          w.__asks.length === 2
          && w.__asks[1].chapter === 'b1c2'
          && w.__asks[1].history.length === 0);
    w.close();
  }

  // 4c. Busy state resolves to an answer.
  {
    let resolveAsk;
    const pending = new Promise((res) => { resolveAsk = res; });
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      ask: () => pending
    });
    const d = w.document;
    await sleep(40);
    bookBtn(d, 'book1').click();
    await sleep(10);
    chapterBtn(d, 'b1c1').click();
    await sleep(10);
    d.getElementById('map-ask-bubble').click();
    await sleep(5);
    d.getElementById('map-ask-input').value = 'Wait for it';
    d.getElementById('map-ask-send').click();
    await sleep(10);
    resolveAsk({ status: 200, body: { ok: true, refused: false,
                                      answer: 'A late answer.' } });
    await sleep(20);
    check('a resolved ask appends its answer and re-enables the chat',
          d.querySelector('#map-ask-log .map-ask-answer').textContent === 'A late answer.'
          && !d.getElementById('map-ask-send').disabled
          && !d.getElementById('map-ask-input').disabled
          && d.getElementById('map-ask-status').hidden);
    w.close();
  }

  // 5. Advance-map widget: fields, validation, building -> done -> map update.
  {
    const reads = [
      { state: 'building map', message: 'Building the map',
        book: 'Book One', event: 'early in chapter 1',
        progress: { done: 1, total: 3 } },
      { state: 'done', message: 'Map built through the recorded point',
        book: 'Book One', event: 'early in chapter 1',
        progress: { done: 3, total: 3 } }
    ];
    let buildCalls = 0;
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => {
        buildCalls += 1;
        if (buildCalls === 1) return { status: 200, body: { ok: true,
          build: { state: 'idle' } } };
        return { status: 200, body: { ok: true,
          build: reads[Math.min(buildCalls - 2, reads.length - 1)] } };
      },
      map: (n) => ({ status: 200, body: n === 1 ? mapFixture() : mapAdvanced() })
    });
    const d = w.document;
    await sleep(40);
    const form = d.getElementById('map-progress-form');
    const controls = Array.from(form.querySelectorAll('input, textarea, select'));
    const widgetText = d.getElementById('map-progress-widget').textContent
      + ' ' + controls.map((c) => (c.id || '') + ' ' + (c.placeholder || '')).join(' ');
    check('the widget has exactly book and event fields and a submit, no chapter-number field',
          controls.length === 2
          && controls[0].id === 'map-input-book' && controls[0].type === 'text'
          && controls[1].id === 'map-input-event'
          && !!d.getElementById('map-progress-submit')
          && !/chapter\s*(number|no\.?|#)/i.test(widgetText)
          && !/chapter number/i.test(d.getElementById('map-progress-widget').textContent)
          && /tutor locates/i.test(d.getElementById('map-progress-widget').textContent));

    submitProgress(w);
    await sleep(10);
    check('empty book and event fail client-side with a text error and no POST',
          w.__buildPosts.length === 0
          && !d.getElementById('map-progress-error').hidden
          && /book/i.test(d.getElementById('map-progress-error').textContent)
          && /event/i.test(d.getElementById('map-progress-error').textContent));
    d.getElementById('map-input-book').value = 'Book One';
    submitProgress(w);
    await sleep(10);
    check('a missing event is refused client-side',
          w.__buildPosts.length === 0
          && /event/i.test(d.getElementById('map-progress-error').textContent));
    d.getElementById('map-input-book').value = '';
    d.getElementById('map-input-event').value = 'the start';
    submitProgress(w);
    await sleep(10);
    check('a missing book is refused client-side',
          w.__buildPosts.length === 0
          && /book/i.test(d.getElementById('map-progress-error').textContent));

    d.getElementById('map-input-book').value = 'Book One';
    d.getElementById('map-input-event').value = 'early in chapter 1';
    submitProgress(w);
    await sleep(30);
    check('submitting posts book and event and shows building progress',
          w.__buildPosts.length === 1
          && w.__buildPosts[0].book === 'Book One'
          && w.__buildPosts[0].event === 'early in chapter 1'
          && !Object.prototype.hasOwnProperty.call(w.__buildPosts[0], 'chapter')
          && !d.getElementById('map-build-status').hidden
          && /Building the map/.test(d.getElementById('map-build-message').textContent)
          && !d.getElementById('map-build-progress').hidden
          && d.getElementById('map-build-progress').textContent === '1 of 3 steps'
          && d.getElementById('map-input-book').disabled
          && d.getElementById('map-input-event').disabled
          && d.getElementById('map-progress-submit').disabled);
    await sleep(750);
    check('polling reaches done, re-fetches /map.json and renders the updated map',
          w.__buildReads >= 3
          && w.__mapReads >= 2
          && /Map built through the recorded point/.test(d.getElementById('map-build-message').textContent)
          && !d.getElementById('map-input-book').disabled
          && !d.getElementById('map-progress-submit').disabled
          && chapterButtons(d).length === 2
          && chapterButtons(d)[1].getAttribute('data-chapter') === 'b2c2'
          && chapterButtons(d)[1].classList.contains('current')
          && d.getElementById('map-book-title').textContent === 'Book Two');

    // A later submission advances the map again.
    d.getElementById('map-input-book').value = 'Book Three';
    d.getElementById('map-input-event').value = 'the end';
    submitProgress(w);
    await sleep(30);
    check('a later submission posts the new book and event',
          w.__buildPosts.length === 2
          && w.__buildPosts[1].book === 'Book Three'
          && w.__buildPosts[1].event === 'the end');
    await sleep(750);
    check('a later build completes and the widget is usable again',
          w.__buildPosts.length === 2
          && !d.getElementById('map-progress-submit').disabled
          && w.__mapReads >= 3);
    w.close();
  }

  // 6. needs_clarification and clarification POST keep the same book/event.
  {
    let calls = 0;
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => {
        calls += 1;
        if (calls === 1) return { status: 200, body: { ok: true,
          build: { state: 'idle' } } };
        if (calls === 2) return { status: 200, body: { ok: true,
          build: { state: 'needs_clarification',
                   message: 'Tell me one more detail about the event',
                   question: 'Which early event do you mean?',
                   book: 'Book One', event: 'the beginning' } } };
        return { status: 200, body: { ok: true,
          build: { state: 'done', message: 'Map built through the recorded point',
                   book: 'Book One', event: 'the beginning' } } };
      }
    });
    const d = w.document;
    await sleep(40);
    d.getElementById('map-input-book').value = 'Book One';
    d.getElementById('map-input-event').value = 'the beginning';
    submitProgress(w);
    await sleep(40);
    check('needs_clarification shows the server question and a clarification input',
          !d.getElementById('map-build-question-wrap').hidden
          && d.getElementById('map-build-question').textContent
            === 'Which early event do you mean?'
          && !d.getElementById('map-input-clarification').hidden
          && d.getElementById('map-input-book').disabled
          && w.__buildPosts.length === 1);
    d.getElementById('map-input-clarification').value = 'the first arrival';
    d.getElementById('map-build-clarify-submit').click();
    await sleep(40);
    check('the clarification POST repeats the same book and event plus clarification',
          w.__buildPosts.length === 2
          && w.__buildPosts[1].book === 'Book One'
          && w.__buildPosts[1].event === 'the beginning'
          && w.__buildPosts[1].clarification === 'the first arrival'
          && d.getElementById('map-build-question-wrap').hidden
          && !d.getElementById('map-progress-submit').disabled);
    w.close();
  }

  // 7. Failure surfaces an error and Retry re-POSTs the same details.
  {
    let calls = 0;
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => {
        calls += 1;
        if (calls === 1) return { status: 200, body: { ok: true,
          build: { state: 'idle' } } };
        if (calls === 2) return { status: 200, body: { ok: true,
          build: { state: 'failed', message: 'The build failed',
                   error: 'the map could not be located',
                   retry: true, book: 'Book Two', event: 'a fire',
                   clarification: 'on the hill' } } };
        return { status: 200, body: { ok: true,
          build: { state: 'done', message: 'Map built through the recorded point' } } };
      }
    });
    const d = w.document;
    await sleep(40);
    d.getElementById('map-input-book').value = 'Book Two';
    d.getElementById('map-input-event').value = 'a fire';
    submitProgress(w);
    await sleep(40);
    check('a failed build shows its error text and a Retry button and re-enables the widget',
          !d.getElementById('map-build-error').hidden
          && d.getElementById('map-build-error').textContent === 'the map could not be located'
          && !d.getElementById('map-build-retry').hidden
          && !d.getElementById('map-input-book').disabled
          && !d.getElementById('map-progress-submit').disabled);
    d.getElementById('map-build-retry').click();
    await sleep(40);
    check('Retry re-POSTs the same book, event and clarification',
          w.__buildPosts.length === 2
          && w.__buildPosts[1].book === 'Book Two'
          && w.__buildPosts[1].event === 'a fire'
          && w.__buildPosts[1].clarification === 'on the hill');
    w.close();
  }

  // 8. Reload with persisted build status renders it without POSTing.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => ({ status: 200, body: { ok: true,
        build: { state: 'building map', message: 'Building the map',
                 progress: { done: 2, total: 5 }, book: 'X', event: 'Y' } } })
    });
    const d = w.document;
    await sleep(40);
    check('a reload during a build shows its state and progress without POSTing',
          w.__buildPosts.length === 0
          && !d.getElementById('map-build-status').hidden
          && /Building the map/.test(d.getElementById('map-build-message').textContent)
          && d.getElementById('map-build-progress').textContent === '2 of 5 steps'
          && d.getElementById('map-input-book').disabled
          && d.getElementById('map-progress-submit').disabled);
    const before = w.__buildReads;
    await sleep(700);
    check('a persisted build keeps polling after reload',
          w.__buildReads > before);
    w.close();

    const wf = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => ({ status: 200, body: { ok: true,
        build: { state: 'failed', message: 'The build failed',
                 error: 'the build was interrupted', retry: true,
                 book: 'Book X', event: 'an event' } } })
    });
    const df = wf.document;
    await sleep(40);
    check('a reload of a failed build shows the error and retry without POSTing',
          wf.__buildPosts.length === 0
          && !df.getElementById('map-build-error').hidden
          && df.getElementById('map-build-error').textContent
            === 'the build was interrupted'
          && !df.getElementById('map-build-retry').hidden);
    df.getElementById('map-build-retry').click();
    await sleep(40);
    check('retry after reload posts the persisted book and event',
          wf.__buildPosts.length === 1
          && wf.__buildPosts[0].book === 'Book X'
          && wf.__buildPosts[0].event === 'an event'
          && !Object.prototype.hasOwnProperty.call(wf.__buildPosts[0], 'clarification'));
    wf.close();

    const wc = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => ({ status: 200, body: { ok: true,
        build: { state: 'needs_clarification',
                 message: 'Tell me one more detail about the event',
                 question: 'Which event was it?',
                 book: 'Book Y', event: 'an event' } } })
    });
    const dc = wc.document;
    await sleep(40);
    check('a reload of a clarification request shows it with no POST',
          wc.__buildPosts.length === 0
          && !dc.getElementById('map-build-question-wrap').hidden
          && dc.getElementById('map-build-question').textContent === 'Which event was it?'
          && !dc.getElementById('map-input-clarification').disabled);
    wc.close();

    const wd = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => ({ status: 200, body: { ok: true,
        build: { state: 'done', message: 'Map built through the recorded point' } } })
    });
    const dd = wd.document;
    await sleep(40);
    check('a reload of a done build shows the done state with no POST and no polling',
          wd.__buildPosts.length === 0
          && wd.__buildReads === 1
          && !dd.getElementById('map-build-status').hidden
          && /Map built through the recorded point/.test(dd.getElementById('map-build-message').textContent)
          && !dd.getElementById('map-progress-submit').disabled);
    wd.close();
  }

  // 9. 409 and validation errors show text and re-enable the widget.
  {
    let n = 0;
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      postBuild: () => {
        n += 1;
        if (n === 1) {
          return { status: 409, body: { ok: false,
            error: 'a map build is already running' } };
        }
        return { status: 400, body: { ok: false,
          error: 'event is at most 2000 characters' } };
      }
    });
    const d = w.document;
    await sleep(40);
    d.getElementById('map-input-book').value = 'Book One';
    d.getElementById('map-input-event').value = 'an event';
    submitProgress(w);
    await sleep(30);
    check('a 409 shows the conflict text and re-enables the widget',
          !d.getElementById('map-build-error').hidden
          && d.getElementById('map-build-error').textContent
            === 'a map build is already running'
          && !d.getElementById('map-input-book').disabled
          && !d.getElementById('map-input-event').disabled
          && !d.getElementById('map-progress-submit').disabled
          && w.__mapReads === 1);
    submitProgress(w);
    await sleep(30);
    check('a 400 shows the validation error text and stays usable',
          d.getElementById('map-build-error').textContent
            === 'event is at most 2000 characters'
          && !d.getElementById('map-progress-submit').disabled
          && !d.getElementById('map-input-book').disabled);
    w.close();
  }

  // 10. Injection: every map/chat/build string stays literal and ids are safe.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      map: () => ({ status: 200, body: hostileMap() }),
      ask: (body, n) => {
        if (n === 1) {
          return { status: 200, body: { ok: true, refused: false,
                                        answer: HOSTILE } };
        }
        if (n === 2) {
          return { status: 502, body: { ok: false, error: HOSTILE } };
        }
        return { status: 200, body: { ok: true, refused: false,
                                      answer: 'ok' } };
      }
    });
    const d = w.document;
    await sleep(40);
    const books = bookButtons(d);
    check('malformed and prototype-colliding book ids are ignored safely',
          books.length === 2
          && books.map((b) => b.getAttribute('data-book')).join('|')
            === 'safe-book|future-book'
          && !d.querySelector('[data-book="__proto__"]')
          && !d.querySelector('[data-book="constructor"]')
          && !d.querySelector('[data-book="<bad id>"]')
          && bookBtn(d, 'safe-book').textContent.indexOf(HOSTILE) >= 0);
    chapterButtons(d).forEach((c) => {
      check('only the valid chapter id is used', c.getAttribute('data-chapter') === 'safe-ch');
    });
    // Wait: current book safe-book should already be selected (current).
    chapterBtn(d, 'safe-ch').click();
    await sleep(10);
    check('hostile chapter title and summary render literally as text',
          d.getElementById('map-chapter-title').textContent === HOSTILE
          && d.querySelectorAll('#map-summary li').length === 1
          && d.querySelector('#map-summary li').textContent === HOSTILE
          && d.querySelector('#map-summary li').children.length === 0);
    const nodeIds = Array.from(d.querySelectorAll('#map-graph .map-node'))
      .map((n) => n.getAttribute('data-character')).join('|');
    const connIds = Array.from(d.querySelectorAll('#map-connections .map-connection'))
      .map((c) => c.getAttribute('data-connection')).join('|');
    check('invalid and prototype-colliding graph ids are ignored',
          nodeIds === 'good-a|good-b'
          && connIds === 'good-link'
          && !d.querySelector('[data-character="<char>"]')
          && !d.querySelector('[data-connection="link-bad"]'));
    check('hostile names, aliases and explanations render literally as text',
          nodeBtn(d, 'good-a').textContent.indexOf(HOSTILE) >= 0
          && nodeBtn(d, 'good-a').querySelector('.map-node-alias').textContent === HOSTILE
          && chipBtn(d, 'good-link').textContent.indexOf(HOSTILE) >= 0
          && chipBtn(d, 'good-link').children.length === 0);
    chipBtn(d, 'good-link').click();
    await sleep(10);
    check('the hostile connection explanation stays literal text',
          d.getElementById('map-connection-text').textContent === HOSTILE
          && d.getElementById('map-connection-point').textContent
            === 'known as of: ' + HOSTILE_POS
          && d.querySelectorAll('#map-connection-explain img, #map-connection-explain script, #map-connection-explain b').length === 0);

    bookBtn(d, 'future-book').click();
    await sleep(10);
    check('a hostile future book shows no smuggled chapters',
          d.getElementById('map-chapters').hidden
          && !d.querySelector('[data-chapter="should-not-show"]')
          && !/should-not-show/.test(d.getElementById('map-chapters').textContent));

    bookBtn(d, 'safe-book').click();
    await sleep(10);
    chapterBtn(d, 'safe-ch').click();
    await sleep(10);
    d.getElementById('map-ask-bubble').click();
    await sleep(5);
    d.getElementById('map-ask-input').value = HOSTILE;
    d.getElementById('map-ask-send').click();
    await sleep(30);
    check('hostile chat question and answer render literally as text',
          d.querySelector('#map-ask-log .map-ask-user').textContent === HOSTILE
          && d.querySelector('#map-ask-log .map-ask-answer').textContent === HOSTILE
          && d.querySelector('#map-ask-log .map-ask-msg').children.length === 0
          && d.querySelectorAll('#map-ask-log img, #map-ask-log script, #map-ask-log b').length === 0);
    d.getElementById('map-ask-input').value = 'second';
    d.getElementById('map-ask-send').click();
    await sleep(30);
    check('a hostile ask error renders literally as text',
          d.getElementById('map-ask-error').textContent === HOSTILE
          && d.querySelectorAll('#map-ask-error img, #map-ask-error script, #map-ask-error b').length === 0);
    d.getElementById('map-ask-close').click();
    await sleep(5);

    check('no HTML from any map, graph, chat or error field became an element or ran',
          !d.querySelector('#story-map-section img, #story-map-section script, #story-map-section b')
          && !d.querySelector('#story-map-section [onerror]')
          && w.__pwned === undefined);
    w.close();
  }

  // 10b. Hostile build status and build POST error stay literal.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), {
      build: () => ({ status: 200, body: { ok: true,
        build: { state: 'needs_clarification', message: HOSTILE,
                 question: HOSTILE, book: HOSTILE, event: HOSTILE } } }),
      postBuild: () => ({ status: 400, body: { ok: false, error: HOSTILE } })
    });
    const d = w.document;
    await sleep(40);
    check('hostile build status strings render literally as text',
          d.getElementById('map-build-message').textContent === HOSTILE
          && d.getElementById('map-build-question').textContent === HOSTILE
          && d.querySelectorAll('#map-build-status img, #map-build-status script, #map-build-status b').length === 0);
    d.getElementById('map-input-clarification').value = HOSTILE;
    d.getElementById('map-build-clarify-submit').click();
    await sleep(30);
    check('hostile build request/error strings stay literal and sent as data',
          w.__buildPosts.length === 1
          && w.__buildPosts[0].book === HOSTILE
          && w.__buildPosts[0].event === HOSTILE
          && w.__buildPosts[0].clarification === HOSTILE
          && d.getElementById('map-build-error').textContent === HOSTILE
          && d.querySelectorAll('#map-build-status img, #map-build-status script, #map-build-status b').length === 0
          && w.__pwned === undefined);
    w.close();
  }

  console.log(errors.length ? '\n' + errors.length + ' FAILURES'
                            : '\nthe Story map renders, explains, asks transiently, advances and stays safe');
  process.exit(errors.length ? 1 : 0);
})();
