// THE BLUEPRINT PAGE: one project subject's blueprint, as the iPad draws it.
//
//   1. It reads /blueprint.json?subject=<id>, paints the title, every component
//      as a labelled box with its status, every relation as a labelled SVG
//      connector, the current component, the next step, the project progress
//      list and the library link.
//   2. Tapping a relation's connector or label shows a panel explaining it.
//   3. Tapping a component opens its inner graph of parts and part relations,
//      with its own progress list, while current, next and the library link
//      stay. The breadcrumb returns to the master, and history keeps the
//      component in the address.
//   4. The next card and the current card open the component they name.
//   5. A deep link ?component=<id> opens that component; an unknown one says so.
//   6. Every name, kind, summary, label, explanation, progress line, next line
//      and subject name is drawn as text: HTML in one never becomes markup.
//      Invalid ids and unknown references are dropped.
//   7. A 404, a failed fetch or a missing ?subject= shows a plain error state.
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

const SUBJECT = 'projects/Skirmish';

const PAYLOAD = {
  ok: true,
  subject: { id: SUBJECT, name: 'Skirmish', slug: 'Skirmish' },
  overview: {
    what: 'A small skirmish game engine.',
    use: 'Run a skirmish with one command.',
    flow: 'Turns resolve damage and rewards.',
    output: 'A battle log and updated vault.'
  },
  components: [
    { id: 'core', name: 'Core Loop', kind: 'engine',
      summary: 'Turn order and board state.', status: 'done' },
    { id: 'combat', name: 'Combat', kind: 'rules',
      summary: 'Damage rolls and team turns.', status: 'active' },
    { id: 'vault', name: 'Vault', kind: 'content',
      summary: 'Item storage.', status: 'planned' }
  ],
  relations: [
    { id: 'core-combat', from: 'core', to: 'combat', label: 'drives',
      explanation: 'The core loop drives combat.' },
    { id: 'combat-vault', from: 'combat', to: 'vault', label: 'earns',
      explanation: 'Combat earns vault items.' }
  ],
  parts: [
    { id: 'damage', component: 'combat', name: 'Damage', kind: 'rule',
      summary: 'Damage rolls.', status: 'done' },
    { id: 'synergy', component: 'combat', name: 'Synergies', kind: 'rule',
      summary: 'Leader skills.', status: 'active' },
    { id: 'turn-order', component: 'core', name: 'Turn Order', kind: 'rule',
      summary: 'Who acts first.', status: 'done' }
  ],
  part_relations: [
    { id: 'damage-synergy', from: 'damage', to: 'synergy', label: 'amplified by',
      explanation: 'Synergies amplify damage.' }
  ],
  progress: [
    { seq: 1, component: 'core', text: 'Turn loop works.' },
    { seq: 3, component: 'vault', text: 'Vault outline drafted.' },
    { seq: 2, component: 'combat', text: 'Damage rolls settled.' }
  ],
  next: { component: 'vault', text: 'Sketch the vault screen.' },
  current: 'combat'
};

function responseOf(status, body) {
  const clone = JSON.parse(JSON.stringify(body === undefined ? { ok: true } : body));
  return {
    status,
    ok: status >= 200 && status < 300,
    json: () => Promise.resolve(JSON.parse(JSON.stringify(clone)))
  };
}

function specResponse(spec) {
  if (spec && typeof spec.then === 'function') {
    return Promise.resolve(spec).then((s) => specResponse(s));
  }
  if (spec && typeof spec === 'object' && typeof spec.json === 'function') {
    return Promise.resolve(spec);
  }
  spec = spec || {};
  if (spec.reject) return Promise.reject(new Error(spec.reject));
  const status = spec.status || (spec.error !== undefined ? 502 : 200);
  const body = spec.body !== undefined ? spec.body
    : spec.error !== undefined ? { ok: false, error: spec.error }
    : { ok: true };
  const resp = responseOf(status, body);
  if (spec.delay) {
    return new Promise((r) => setTimeout(() => r(resp), spec.delay));
  }
  return Promise.resolve(resp);
}

function mount(query, payload, opts) {
  opts = opts || {};
  const url = 'https://board.test/blueprint' + (query || '');
  const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'blueprint.html'), 'utf8'), {
    runScripts: 'outside-only', pretendToBeVisual: true, url });
  const w = dom.window;
  w.__went = [];
  w.asked = [];
  w.calls = [];
  w.posts = [];
  w.Element.prototype.scrollIntoView = function () {};
  const answer = payload || PAYLOAD;

  const defaultPost = (kind, body) => {
    if (kind === 'enter') {
      return { status: 200, body: {
        ok: true, current: body && body.component, blueprint: answer } };
    }
    if (kind === 'ask') {
      const reply = opts.askAnswer !== undefined ? opts.askAnswer : 'A worked answer.';
      return { status: 200, body: { ok: true, answer: reply } };
    }
    if (kind === 'start-tutor') {
      return { status: 200, body: {
        ok: true, id: '20260101-120000',
        url: '/s/20260101-120000/board',
        component: body && body.component } };
    }
    return { status: 200, body: {
      ok: true, blueprint: answer, applied: {}, memo: { written: [] } } };
  };
  let getCount = 0;

  w.fetch = (u, init) => {
    const want = String(u);
    const method = (init && init.method) ? String(init.method).toUpperCase() : 'GET';
    let body = null;
    if (init && typeof init.body === 'string') {
      try { body = JSON.parse(init.body); } catch (e) { body = init.body; }
    }
    const call = { method, url: want, body, init: init || {} };
    w.asked.push(want);
    w.calls.push(call);

    if (method === 'GET') {
      if (want.indexOf('/blueprint.json?subject=') !== 0) {
        return Promise.reject(new Error('unexpected fetch ' + want));
      }
      if (opts.reject) return Promise.reject(new Error(opts.reject));
      if (opts.status && opts.status >= 400) {
        const b = opts.error || { ok: false, error: 'no such subject' };
        return Promise.resolve(responseOf(opts.status, b));
      }
      const which = typeof opts.get === 'function' ? opts.get(getCount) : answer;
      getCount += 1;
      return Promise.resolve(responseOf(200, which));
    }

    if (method !== 'POST') {
      return Promise.reject(new Error('unexpected fetch ' + want));
    }
    w.posts.push(call);
    const kind = want.indexOf('/blueprint/enter?subject=') === 0 ? 'enter'
      : want.indexOf('/blueprint/leave?subject=') === 0 ? 'leave'
      : want.indexOf('/blueprint/ask?subject=') === 0 ? 'ask'
      : want.indexOf('/blueprint/start-tutor?subject=') === 0 ? 'start-tutor' : '';
    if (!kind) return Promise.reject(new Error('unexpected fetch ' + want));
    let spec = opts[kind];
    if (typeof spec === 'function') spec = spec(body, call);
    if (spec === undefined || spec === null) spec = defaultPost(kind, body);
    return specResponse(spec);
  };

  w.addEventListener('error', (e) => fail('uncaught: ' + e.message));
  let src = fs.readFileSync(path.join(WEB, 'blueprint.js'), 'utf8');
  const from = 'function go(url) { window.location.href = url; }';
  if (src.indexOf(from) < 0) fail('blueprint.js has no go(url) to record');
  src = src.replace(from, 'function go(url) { window.__went.push(url); }');
  try { w.eval(src); } catch (e) { fail('blueprint.js: ' + e.message); }
  return w;
}

const click = (w, el) => el.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
const names = (d, sel) => Array.from(d.querySelectorAll(sel))
  .map((e) => e.textContent);
const encId = encodeURIComponent;
const postsOf = (w, kind) => w.posts.filter(
  (c) => c.url === '/blueprint/' + kind + '?subject=' + encId(SUBJECT));

(async () => {
  // 1. Master view: components, relations, current, next, progress, library.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    check('the page asks /blueprint.json?subject=<encoded id>',
          w.asked.indexOf('/blueprint.json?subject=projects%2FSkirmish') >= 0);
    check('the title and document title are drawn',
          d.getElementById('bp-title').textContent === 'Skirmish'
          && /Skirmish/.test(d.title) && /Blueprint/.test(d.title));
    check('the project overview renders all four labelled fields',
          !d.getElementById('project-overview').hidden
          && names(d, '#project-overview .overview-label').join('|')
             === 'What this is|How you use it|What happens|What you get'
          && d.getElementById('overview-what').textContent === PAYLOAD.overview.what
          && d.getElementById('overview-use').textContent === PAYLOAD.overview.use
          && d.getElementById('overview-flow').textContent === PAYLOAD.overview.flow
          && d.getElementById('overview-output').textContent === PAYLOAD.overview.output
          && !d.getElementById('overview-what-card').hidden
          && !d.getElementById('overview-use-card').hidden
          && !d.getElementById('overview-flow-card').hidden
          && !d.getElementById('overview-output-card').hidden);
    const nodes = Array.from(d.querySelectorAll('#graph-board .comp-node'));
    check('all components are drawn as labelled boxes with name, kind and status',
          nodes.length === 3
          && nodes.map((n) => n.getAttribute('data-component')).join('|')
             === 'core|combat|vault'
          && nodes.every((n) => n.querySelector('.node-name')
            && n.querySelector('.node-kind') && n.querySelector('.node-status'))
          && names(d, '#graph-board .comp-node .node-name').join('|')
             === 'Core Loop|Combat|Vault'
          && names(d, '#graph-board .comp-node .node-kind').join('|')
             === 'engine|rules|content'
          && names(d, '#graph-board .comp-node .node-status').join('|')
             === 'done|active|planned');
    check('each status has its own class, and only the current component is marked',
          nodes[0].classList.contains('st-done')
          && nodes[1].classList.contains('st-active')
          && nodes[2].classList.contains('st-planned')
          && nodes[1].classList.contains('current')
          && !nodes[0].classList.contains('current')
          && nodes.filter((n) => n.classList.contains('current')).length === 1
          && nodes[1].querySelector('.node-current').textContent === 'current');
    const edges = Array.from(d.querySelectorAll('#graph-board .edge'));
    check('every relation is a clean arrowed SVG connector with no inline text label',
          edges.length === 2
          && edges.map((e) => e.getAttribute('data-relation-id')).join('|')
             === 'core-combat|combat-vault'
          && edges.every((e) => e.getAttribute('data-edge') === 'relation')
          && d.querySelectorAll('#graph-board .edge-label, #graph-board text').length === 0
          && edges.every((e) => {
            const line = e.querySelector('.edge-line');
            const dd = (line && line.getAttribute('d')) || '';
            return /^M [-\d.]+ [-\d.]+ C /.test(dd)
              && (line.getAttribute('marker-end') || '').indexOf('bp-rel-arrow') >= 0;
          })
          && !!d.querySelector('#graph-board .graph-road .edge-arrow-head'));
    check('component relations are shown as touch chips under the graph',
          !d.getElementById('graph-relations').hidden
          && names(d, '#graph-relations .relation-chip').join('|')
             === 'Core Loop — Combat · drives|Combat — Vault · earns'
          && Array.from(d.querySelectorAll('#graph-relations .relation-chip'))
             .every((c) => c.tagName === 'BUTTON'
               && c.getAttribute('data-edge') === 'relation'
               && c.getAttribute('data-relation-id')));
    check('the current component is shown prominently',
          !d.getElementById('current-card').hidden
          && d.getElementById('current-open').textContent === 'Combat'
          && d.getElementById('current-open').getAttribute('data-component') === 'combat'
          && d.getElementById('current-none').hidden);
    check('the next recommendation names its component and text',
          !d.getElementById('next-card').hidden
          && d.getElementById('next-component').textContent === 'Vault'
          && d.getElementById('next-text').textContent === 'Sketch the vault screen.'
          && d.getElementById('next-none').hidden);
    const prows = Array.from(d.querySelectorAll('#progress-list .progress-row'));
    check('the project-wide progress list is drawn in seq order with component and text',
          prows.length === 3
          && prows.map((r) => r.getAttribute('data-seq')).join('|') === '1|2|3'
          && prows.map((r) => r.getAttribute('data-component')).join('|')
             === 'core|combat|vault'
          && names(d, '#progress-list .progress-seq').join('|') === '1|2|3'
          && names(d, '#progress-list .progress-component').join('|')
             === 'Core Loop|Combat|Vault'
          && names(d, '#progress-list .progress-text').join('|')
             === 'Turn loop works.|Damage rolls settled.|Vault outline drafted.'
          && d.getElementById('progress-none').hidden);
    const lib = d.getElementById('library-link');
    check('the library link is an ordinary anchor for this subject',
          !lib.hidden && lib.tagName === 'A'
          && lib.getAttribute('href') === '/library?subject=projects%2FSkirmish');
    check('the master graph is open, with no breadcrumb or component view',
          !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('crumb').hidden
          && d.getElementById('graph-none').hidden);
    d.getElementById('bp-reload').click();
    check('reload goes through go(url) with the current address',
          w.__went.length === 1
          && w.__went[0] === '/blueprint?subject=projects%2FSkirmish');
    w.close();
  }

  // 2. Tapping a relation's label or connector explains it.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    const chip = d.querySelector('#graph-relations .relation-chip[data-relation-id="core-combat"]');
    click(w, chip);
    const panel = d.getElementById('relation-panel');
    check('tapping a relation chip shows a panel explaining it',
          !panel.hidden && panel.getAttribute('data-relation-id') === 'core-combat'
          && d.getElementById('relation-label').textContent === 'drives'
          && d.getElementById('relation-explanation').textContent
             === 'The core loop drives combat.'
          && /Core Loop/.test(d.getElementById('relation-route').textContent)
          && /Combat/.test(d.getElementById('relation-route').textContent));
    d.getElementById('relation-close').click();
    check('closing the panel hides it',
          panel.hidden && !panel.hasAttribute('data-relation-id'));
    const edge2 = d.querySelector('#graph-board .edge[data-relation-id="combat-vault"]');
    click(w, edge2.querySelector('.edge-hit'));
    check('tapping a relation connector explains that one too',
          !panel.hidden && panel.getAttribute('data-relation-id') === 'combat-vault'
          && d.getElementById('relation-label').textContent === 'earns'
          && d.getElementById('relation-explanation').textContent
             === 'Combat earns vault items.');
    w.close();
  }

  // 3. Component view: inner graph, part explanation, progress, breadcrumb, popstate.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    check('tapping a component opens its inner graph',
          d.getElementById('master-view').hidden
          && !d.getElementById('component-view').hidden
          && !d.getElementById('crumb').hidden
          && d.getElementById('crumb-here').textContent === 'Combat');
    check('the component header shows name, kind, summary and status',
          d.getElementById('component-name').textContent === 'Combat'
          && d.getElementById('component-kind').textContent === 'rules'
          && !d.getElementById('component-kind').hidden
          && d.getElementById('component-summary').textContent
             === 'Damage rolls and team turns.'
          && d.getElementById('component-status').textContent === 'active'
          && d.getElementById('component-status').classList.contains('st-active'));
    check('the address bar carries ?component=combat',
          /component=combat/.test(w.location.search));
    const pnodes = Array.from(d.querySelectorAll('#part-board .part-node'));
    check('only this component\'s parts are drawn, with their statuses',
          pnodes.length === 2
          && pnodes.map((p) => p.getAttribute('data-part')).join('|')
             === 'damage|synergy'
          && names(d, '#part-board .part-node .node-name').join('|')
             === 'Damage|Synergies'
          && pnodes[0].classList.contains('st-done')
          && pnodes[1].classList.contains('st-active')
          && names(d, '#part-board .part-node .node-status').join('|')
             === 'done|active');
    check('part summaries are drawn in their boxes',
          names(d, '#part-board .part-node .node-summary').join('|')
          === 'Damage rolls.|Leader skills.');
    const pedges = Array.from(d.querySelectorAll('#part-board .edge'));
    check('part relations are clean arrowed SVG connectors without inline labels',
          pedges.length === 1
          && pedges[0].getAttribute('data-relation-id') === 'damage-synergy'
          && pedges[0].getAttribute('data-edge') === 'part-relation'
          && !pedges[0].querySelector('.edge-label')
          && d.querySelectorAll('#part-board .edge-label, #part-board text').length === 0
          && /^M [-\d.]+ [-\d.]+ C /.test(
            pedges[0].querySelector('.edge-line').getAttribute('d') || ''));
    check('part relations are shown as touch chips under the parts graph',
          !d.getElementById('part-relations').hidden
          && names(d, '#part-relations .relation-chip').join('|')
             === 'Damage — Synergies · amplified by'
          && d.querySelector('#part-relations .relation-chip')
             .getAttribute('data-edge') === 'part-relation');
    click(w, d.querySelector('#part-relations .relation-chip[data-relation-id="damage-synergy"]'));
    const panel = d.getElementById('relation-panel');
    check('tapping a part relation chip explains it',
          !panel.hidden && panel.getAttribute('data-relation-kind') === 'part'
          && panel.getAttribute('data-relation-id') === 'damage-synergy'
          && d.getElementById('relation-label').textContent === 'amplified by'
          && d.getElementById('relation-explanation').textContent
             === 'Synergies amplify damage.'
          && /Damage/.test(d.getElementById('relation-route').textContent)
          && /Synergies/.test(d.getElementById('relation-route').textContent));
    d.getElementById('relation-close').click();
    click(w, pedges[0].querySelector('.edge-hit'));
    check('tapping a part relation connector explains it too',
          !panel.hidden && panel.getAttribute('data-relation-kind') === 'part'
          && panel.getAttribute('data-relation-id') === 'damage-synergy'
          && d.getElementById('relation-explanation').textContent
             === 'Synergies amplify damage.');
    const rows = Array.from(d.querySelectorAll('#progress-list .progress-row'));
    check('only the open component\'s progress entries are listed',
          rows.length === 1
          && rows[0].getAttribute('data-component') === 'combat'
          && rows[0].querySelector('.progress-seq').textContent === '2'
          && rows[0].querySelector('.progress-text').textContent
             === 'Damage rolls settled.'
          && /Combat/.test(d.getElementById('progress-head').textContent)
          && d.getElementById('progress-none').hidden);
    check('current, next and the library link stay in the component view',
          !d.getElementById('current-card').hidden
          && d.getElementById('current-open').textContent === 'Combat'
          && !d.getElementById('next-card').hidden
          && d.getElementById('next-component').textContent === 'Vault'
          && !d.getElementById('library-link').hidden
          && d.getElementById('library-link').getAttribute('href')
             === '/library?subject=projects%2FSkirmish');
    d.getElementById('crumb-master').click();
    await sleep(10);
    check('the breadcrumb returns to the master graph and clears ?component=',
          !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('crumb').hidden
          && panel.hidden
          && w.location.search.indexOf('component=') < 0
          && d.querySelectorAll('#graph-board .comp-node').length === 3);
    w.history.pushState({}, '', '/blueprint?subject=projects%2FSkirmish&component=vault');
    w.dispatchEvent(new w.Event('popstate'));
    check('popstate re-reads ?component= and opens that component',
          !d.getElementById('component-view').hidden
          && d.getElementById('component-name').textContent === 'Vault'
          && d.getElementById('crumb-here').textContent === 'Vault'
          && d.getElementById('master-view').hidden);
    w.close();
  }

  // 4. The next card and the current card open the components they name.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    d.getElementById('next-card').click();
    await sleep(10);
    check('the next card opens the component it names',
          !d.getElementById('component-view').hidden
          && d.getElementById('component-name').textContent === 'Vault'
          && d.getElementById('crumb-here').textContent === 'Vault'
          && /component=vault/.test(w.location.search)
          && d.querySelectorAll('#part-board .part-node').length === 0
          && !d.getElementById('part-none').hidden);
    d.getElementById('crumb-master').click();
    await sleep(5);
    d.getElementById('current-open').click();
    await sleep(10);
    check('the current card opens the current component',
          !d.getElementById('component-view').hidden
          && d.getElementById('component-name').textContent === 'Combat'
          && /component=combat/.test(w.location.search));
    w.close();
  }

  // 5. Deep link ?component=<id>; an unknown one stays on the master and says so.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT) + '&component=vault');
    const d = w.document;
    await sleep(40);
    check('a deep link opens that component',
          !d.getElementById('component-view').hidden
          && d.getElementById('master-view').hidden
          && d.getElementById('component-name').textContent === 'Vault'
          && d.getElementById('crumb-here').textContent === 'Vault'
          && d.getElementById('bp-said').hidden);
    w.close();

    const bad = mount('?subject=' + encodeURIComponent(SUBJECT) + '&component=not-yet');
    const bd = bad.document;
    await sleep(40);
    check('an unknown component deep link stays on the master and says so',
          !bd.getElementById('master-view').hidden
          && bd.getElementById('component-view').hidden
          && !bd.getElementById('bp-said').hidden
          && bd.getElementById('bp-said').textContent
             === 'That component is not in the blueprint yet.');
    bad.close();
  }

  // 6. Every field is data: HTML in any of them stays literal text.
  {
    const EVIL = '<img src=x onerror="window.__pwned=1">';
    const EVILB = '<script>window.__pwned=1</script>';
    const INJECT = {
      ok: true,
      subject: { id: SUBJECT, name: 'Proj ' + EVIL, slug: 'Proj' },
      components: [
        { id: 'one', name: 'One ' + EVIL, kind: 'Kind ' + EVILB,
          summary: 'Summary ' + EVILB, status: 'done' },
        { id: 'two', name: 'Two', kind: 'k', summary: 's', status: 'planned' },
        { id: 'three', name: 'Three', kind: 'k', summary: 's', status: 'planned' },
        { id: 'Bad_Id', name: 'dropped bad id', kind: 'k', summary: 's', status: 'done' },
        { id: '<script>window.__pwned=1</script>', name: 'dropped evil id',
          kind: 'k', summary: 's', status: 'done' },
        { id: 'one', name: 'dropped duplicate', kind: 'k', summary: 's', status: 'done' }
      ],
      relations: [
        { id: 'bad-ref', from: 'one', to: 'ghost', label: 'dropped ref', explanation: 'x' },
        { id: 'self-link', from: 'one', to: 'one', label: 'dropped self', explanation: 'x' },
        { id: 'evil-rel', from: 'one', to: 'two', label: 'Label ' + EVIL,
          explanation: 'Explain ' + EVILB },
        { id: '<b>badrel</b>', from: 'one', to: 'two', label: 'dropped id', explanation: 'x' },
        { id: 'evil-rel', from: 'two', to: 'three', label: 'dropped duplicate', explanation: 'x' },
        { id: 'bad-comp-ref', from: 'Bad_Id', to: 'two', label: 'dropped bad endpoint',
          explanation: 'x' }
      ],
      parts: [
        { id: 'part-one', component: 'one', name: 'Part ' + EVIL,
          kind: 'PKind ' + EVILB, summary: 'PSum ' + EVILB, status: 'active' },
        { id: 'part-two', component: 'one', name: 'Part Two', kind: 'pk',
          summary: 'ps', status: 'planned' },
        { id: 'ghost-part', component: 'ghost', name: 'dropped unknown component',
          kind: 'pk', summary: 'ps', status: 'planned' },
        { id: 'Bad_Part', component: 'one', name: 'dropped bad part id',
          kind: 'pk', summary: 'ps', status: 'planned' }
      ],
      part_relations: [
        { id: 'part-rel', from: 'part-one', to: 'part-two', label: 'PLabel ' + EVIL,
          explanation: 'PExplain ' + EVILB },
        { id: 'cross', from: 'part-one', to: 'ghost-part', label: 'dropped unknown',
          explanation: 'x' },
        { id: 'part-self', from: 'part-one', to: 'part-one', label: 'dropped self',
          explanation: 'x' }
      ],
      progress: [
        { seq: 1, component: 'one', text: 'Progress ' + EVIL + EVILB },
        { seq: 2, component: 'ghost', text: 'dropped unknown component' },
        { seq: 0, component: 'one', text: 'dropped bad seq' },
        { seq: 3, component: 'Bad_Id', text: 'dropped bad component id' }
      ],
      next: { component: 'one', text: 'Next ' + EVILB + EVIL },
      current: 'Bad_Id'
    };
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), INJECT);
    const d = w.document;
    await sleep(40);
    check('every injected text field on the master is literal text',
          d.getElementById('bp-title').textContent === 'Proj ' + EVIL
          && d.querySelector('#graph-board .comp-node[data-component="one"] .node-name')
             .textContent === 'One ' + EVIL
          && d.querySelector('#graph-board .comp-node[data-component="one"] .node-kind')
             .textContent === 'Kind ' + EVILB
          && d.querySelector('#graph-relations .relation-chip[data-relation-id="evil-rel"]')
             .textContent === 'One ' + EVIL + ' — Two · Label ' + EVIL
          && d.querySelectorAll('#graph-board .edge-label, #graph-board text').length === 0
          && d.getElementById('project-overview').hidden
          && d.querySelector('#progress-list .progress-text').textContent
             === 'Progress ' + EVIL + EVILB
          && d.getElementById('next-component').textContent === 'One ' + EVIL
          && d.getElementById('next-text').textContent === 'Next ' + EVILB + EVIL);
    check('invalid ids, duplicates and unknown references are dropped',
          d.querySelectorAll('#graph-board .comp-node').length === 3
          && d.querySelectorAll('#graph-board .comp-node[data-component="three"]').length === 1
          && d.querySelectorAll('#graph-board .edge').length === 1
          && d.querySelectorAll('#progress-list .progress-row').length === 1
          && d.getElementById('current-card').hidden
          && !d.getElementById('current-none').hidden);
    check('no payload HTML became an element and nothing ran',
          !d.querySelector('#blueprint img, #blueprint b, #blueprint script')
          && w.__pwned === undefined);
    check('no attribute carries unvalidated payload text',
          Array.from(d.querySelectorAll('#blueprint *')).every((node) =>
            Array.from(node.attributes).every((a) => a.value.indexOf('<') < 0)));

    click(w, d.querySelector('#graph-relations .relation-chip[data-relation-id="evil-rel"]'));
    check('a relation explanation is drawn as literal text too',
          d.getElementById('relation-label').textContent === 'Label ' + EVIL
          && d.getElementById('relation-explanation').textContent === 'Explain ' + EVILB
          && w.__pwned === undefined);

    click(w, d.querySelector('#graph-board .comp-node[data-component="one"]'));
    await sleep(10);
    check('the component header and parts stay literal text',
          d.getElementById('component-name').textContent === 'One ' + EVIL
          && d.getElementById('component-kind').textContent === 'Kind ' + EVILB
          && d.getElementById('component-summary').textContent === 'Summary ' + EVILB
          && d.querySelectorAll('#part-board .part-node').length === 2
          && d.querySelector('#part-board .part-node[data-part="part-one"] .node-name')
             .textContent === 'Part ' + EVIL
          && d.querySelector('#part-board .part-node[data-part="part-one"] .node-kind')
             .textContent === 'PKind ' + EVILB
          && d.querySelector('#part-board .part-node[data-part="part-one"] .node-summary')
             .textContent === 'PSum ' + EVILB
          && d.querySelectorAll('#part-board .edge').length === 1
          && d.querySelector('#part-relations .relation-chip[data-relation-id="part-rel"]')
             .textContent === 'Part ' + EVIL + ' — Part Two · PLabel ' + EVIL
          && d.querySelectorAll('#part-board .edge-label, #part-board text').length === 0);
    click(w, d.querySelector('#part-relations .relation-chip[data-relation-id="part-rel"]'));
    check('a part relation explanation is literal text, and nothing ran',
          d.getElementById('relation-label').textContent === 'PLabel ' + EVIL
          && d.getElementById('relation-explanation').textContent === 'PExplain ' + EVILB
          && !d.querySelector('#blueprint img, #blueprint b, #blueprint script')
          && w.__pwned === undefined);
    w.close();
  }

  // 7. A 404, a failed fetch, an empty blueprint, and no subject named.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT), null,
                    { status: 404, error: { ok: false, error: 'no such subject' } });
    const d = w.document;
    await sleep(40);
    check('a 404 shows a plain error state naming the failure',
          !d.getElementById('bp-said').hidden
          && /404/.test(d.getElementById('bp-said').textContent)
          && d.querySelectorAll('#graph-board .comp-node').length === 0
          && d.getElementById('current-card').hidden
          && d.getElementById('next-card').hidden
          && d.getElementById('library-link').hidden);
    w.close();

    const nw = mount('?subject=' + encodeURIComponent(SUBJECT), null,
                     { reject: 'the board did not answer' });
    const nd = nw.document;
    await sleep(40);
    check('a failed fetch shows the failure in the error state',
          !nd.getElementById('bp-said').hidden
          && nd.getElementById('bp-said').textContent === 'the board did not answer');
    nw.close();

    const empty = {
      ok: true, subject: { id: SUBJECT, name: 'Empty Project', slug: 'Empty' },
      components: [], relations: [], parts: [], part_relations: [],
      progress: [], next: null, current: null
    };
    const ew = mount('?subject=' + encodeURIComponent(SUBJECT), empty);
    const ed = ew.document;
    await sleep(40);
    check('an empty blueprint shows its empty states and keeps the library link',
          !ed.getElementById('graph-none').hidden
          && !ed.getElementById('current-none').hidden
          && !ed.getElementById('next-none').hidden
          && !ed.getElementById('progress-none').hidden
          && !ed.getElementById('library-link').hidden
          && ed.getElementById('library-link').getAttribute('href')
             === '/library?subject=projects%2FSkirmish'
          && ed.getElementById('project-overview').hidden
          && ed.getElementById('bp-said').hidden);
    ew.close();

    const partial = mount('?subject=' + encodeURIComponent(SUBJECT),
      Object.assign({}, PAYLOAD, {
        overview: { what: 'Only what.', use: '', flow: '   ', output: 5 }
      }));
    const pd = partial.document;
    await sleep(40);
    check('an overview card shows only when its field has text',
          !pd.getElementById('project-overview').hidden
          && pd.getElementById('overview-what').textContent === 'Only what.'
          && !pd.getElementById('overview-what-card').hidden
          && pd.getElementById('overview-use-card').hidden
          && pd.getElementById('overview-flow-card').hidden
          && pd.getElementById('overview-output-card').hidden);
    partial.close();

    const mal = mount('?subject=' + encodeURIComponent(SUBJECT),
      Object.assign({}, PAYLOAD, { overview: { what: 3, use: ['x'] } }));
    const md = mal.document;
    await sleep(40);
    check('a malformed overview leaves the overview hidden',
          md.getElementById('project-overview').hidden
          && md.getElementById('overview-what').textContent === "");
    mal.close();

    const none = mount('');
    await sleep(20);
    check('a page opened with no ?subject= says so and fetches nothing',
          !none.document.getElementById('bp-said').hidden
          && none.document.getElementById('bp-said').textContent
             === 'No blueprint was named.'
          && none.asked.length === 0);
    none.close();
  }

  // 8. Component ask: transient chat, answer shown, close/reopen empty.
  {
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      askAnswer: 'Start with the first character and one attack.'
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    check('the component view has a floating ask button that opens the chat',
          !d.getElementById('ask-open').hidden
          && d.getElementById('ask-panel').hidden);
    click(w, d.getElementById('ask-open'));
    check('the ask panel opens scoped to the component and starts empty',
          !d.getElementById('ask-panel').hidden
          && /Combat/.test(d.getElementById('ask-title').textContent)
          && d.getElementById('ask-log').children.length === 0);
    d.getElementById('ask-input').value = 'Where do I start?';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const asks = postsOf(w, 'ask');
    check('sending asks /blueprint/ask with the component and the messages',
          asks.length === 1
          && asks[0].method === 'POST'
          && asks[0].url === '/blueprint/ask?subject=' + encId(SUBJECT)
          && asks[0].body.component === 'combat'
          && Array.isArray(asks[0].body.messages)
          && asks[0].body.messages.length === 1
          && asks[0].body.messages[0].role === 'user'
          && asks[0].body.messages[0].text === 'Where do I start?');
    const msgs = Array.from(d.querySelectorAll('#ask-log .ask-msg'));
    check('the answer is appended and shown as text',
          msgs.length === 2
          && msgs[0].querySelector('.ask-text').textContent === 'Where do I start?'
          && msgs[1].querySelector('.ask-text').textContent
             === 'Start with the first character and one attack.');
    check('nothing is written to localStorage, sessionStorage or cookies',
          w.localStorage.length === 0 && w.sessionStorage.length === 0
          && d.cookie === '');
    click(w, d.getElementById('ask-close'));
    check('closing the chat discards its DOM text at once',
          d.getElementById('ask-panel').hidden
          && d.getElementById('ask-log').textContent === ''
          && d.getElementById('ask-log').children.length === 0
          && d.getElementById('ask-input').value === '');
    click(w, d.getElementById('ask-open'));
    check('reopening the chat starts empty',
          !d.getElementById('ask-panel').hidden
          && d.querySelectorAll('#ask-log .ask-msg').length === 0);
    d.getElementById('ask-input').value = 'Second question?';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const asks2 = postsOf(w, 'ask');
    check('the reopened chat sends only its new conversation',
          asks2.length === 2
          && asks2[1].body.messages.length === 1
          && asks2[1].body.messages[0].text === 'Second question?');
    w.close();
  }

  // 9. Switching components discards the open chat.
  {
    const w = mount('?subject=' + encId(SUBJECT));
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Combat question';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    check('the component chat has its messages before switching',
          d.querySelectorAll('#ask-log .ask-msg').length === 2);
    click(w, d.getElementById('next-card'));
    await sleep(10);
    check('switching component closes and discards the previous chat',
          d.getElementById('ask-panel').hidden
          && d.getElementById('ask-log').textContent === ''
          && d.getElementById('component-name').textContent === 'Vault');
    click(w, d.getElementById('ask-open'));
    check('the new component chat starts empty',
          d.querySelectorAll('#ask-log .ask-msg').length === 0);
    d.getElementById('ask-input').value = 'Vault question';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const asks = postsOf(w, 'ask');
    check('the new component chat posts its own component and messages',
          asks.length === 2
          && asks[1].body.component === 'vault'
          && asks[1].body.messages.length === 1
          && asks[1].body.messages[0].text === 'Vault question');
    w.close();
  }

  // 10. Master ask sends component null and is cleared on close.
  {
    const w = mount('?subject=' + encId(SUBJECT));
    const d = w.document;
    await sleep(40);
    click(w, d.getElementById('master-ask-open'));
    check('the master view has an ask button that opens a project chat',
          !d.getElementById('ask-panel').hidden
          && /Skirmish/.test(d.getElementById('ask-title').textContent));
    d.getElementById('ask-input').value = 'What is next for the project?';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const asks = postsOf(w, 'ask');
    check('master ask posts component null and the messages',
          asks.length === 1
          && asks[0].url === '/blueprint/ask?subject=' + encId(SUBJECT)
          && asks[0].body.component === null
          && asks[0].body.messages.length === 1
          && asks[0].body.messages[0].text === 'What is next for the project?');
    check('the master answer is shown',
          names(d, '#ask-log .ask-text').join('|')
          === 'What is next for the project?|A worked answer.');
    click(w, d.getElementById('ask-close'));
    check('closing the master chat discards it',
          d.getElementById('ask-panel').hidden
          && d.getElementById('ask-log').textContent === '');
    w.close();
  }

  // 11. Ask failure shows a plain error and Retry resends the pending messages.
  {
    let n = 0;
    const seen = [];
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      ask: (body) => {
        n += 1;
        seen.push(JSON.parse(JSON.stringify(body)));
        if (n === 1) {
          return { status: 502,
            body: { ok: false, error: 'the helper could not answer', retry: true } };
        }
        return { status: 200, body: { ok: true, answer: 'Second time lucky.' } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.getElementById('master-ask-open'));
    d.getElementById('ask-input').value = 'Try this';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    check('a failed ask shows a plain error and Retry while the bubble stays open',
          !d.getElementById('ask-panel').hidden
          && !d.getElementById('ask-error').hidden
          && d.getElementById('ask-error').textContent === 'the helper could not answer'
          && !d.getElementById('ask-retry').hidden
          && d.querySelectorAll('#ask-log .ask-msg').length === 1);
    click(w, d.getElementById('ask-retry'));
    await sleep(10);
    check('Retry resends the pending messages and shows the answer',
          n === 2
          && JSON.stringify(seen[1].messages) === JSON.stringify(seen[0].messages)
          && d.getElementById('ask-error').hidden
          && d.getElementById('ask-retry').hidden
          && names(d, '#ask-log .ask-text').join('|')
             === 'Try this|Second time lucky.');
    w.close();

    const nw = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      ask: () => ({ reject: 'the board is down' })
    });
    const nd = nw.document;
    await sleep(40);
    click(nw, nd.getElementById('master-ask-open'));
    nd.getElementById('ask-input').value = 'Network question';
    click(nw, nd.getElementById('ask-send'));
    await sleep(10);
    check('a network failure also shows an error and Retry',
          !nd.getElementById('ask-error').hidden
          && /could not be reached/.test(nd.getElementById('ask-error').textContent)
          && !nd.getElementById('ask-retry').hidden
          && !nd.getElementById('ask-panel').hidden);
    nw.close();
  }

  // 12. Entering a component POSTs /blueprint/enter; failure is non-fatal.
  {
    const w = mount('?subject=' + encId(SUBJECT));
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    let enters = postsOf(w, 'enter');
    check('tapping a component box POSTs /blueprint/enter with its id',
          enters.length === 1
          && enters[0].url === '/blueprint/enter?subject=' + encId(SUBJECT)
          && enters[0].body.component === 'combat');
    w.close();

    const w2 = mount('?subject=' + encId(SUBJECT));
    const d2 = w2.document;
    await sleep(40);
    click(w2, d2.getElementById('next-card'));
    await sleep(10);
    enters = postsOf(w2, 'enter');
    check('the next card POSTs /blueprint/enter',
          enters.length === 1 && enters[0].body.component === 'vault');
    check('the enter response updates current, the current card and the current marker',
          d2.getElementById('current-open').textContent === 'Vault'
          && d2.getElementById('current-open').getAttribute('data-component') === 'vault'
          && !d2.getElementById('current-card').hidden);
    w2.close();

    const w3 = mount('?subject=' + encId(SUBJECT) + '&component=vault');
    const d3 = w3.document;
    await sleep(40);
    enters = postsOf(w3, 'enter');
    check('a deep link POSTs /blueprint/enter',
          enters.length === 1 && enters[0].body.component === 'vault'
          && !d3.getElementById('component-view').hidden);
    w3.close();

    const w4 = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      enter: { status: 502, body: { ok: false, error: 'the blueprint could not be read' } }
    });
    const d4 = w4.document;
    await sleep(40);
    click(w4, d4.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    check('an enter failure leaves the component open and shows a notice',
          !d4.getElementById('component-view').hidden
          && d4.getElementById('component-name').textContent === 'Combat'
          && !d4.getElementById('bp-said').hidden
          && /could not be read/.test(d4.getElementById('bp-said').textContent));
    w4.close();
  }

  // 13. Leave on breadcrumb: transcript posted, success applies and goes master.
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      progress: PAYLOAD.progress.concat([
        { seq: 4, component: 'combat', text: 'Damage rolls agreed.' }
      ]),
      next: { component: 'combat', text: 'Continue the damage work.' },
      current: null
    });
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: { status: 200,
        body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'What is damage?';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    click(w, d.getElementById('crumb-master'));
    await sleep(10);
    const leaves = postsOf(w, 'leave');
    check('the breadcrumb runs the leave sync with component and transcript',
          leaves.length === 1
          && leaves[0].url === '/blueprint/leave?subject=' + encId(SUBJECT)
          && leaves[0].body.component === 'combat'
          && Array.isArray(leaves[0].body.transcript)
          && leaves[0].body.transcript.length === 2
          && leaves[0].body.transcript[0].role === 'user'
          && leaves[0].body.transcript[0].text === 'What is damage?'
          && leaves[0].body.transcript[1].role === 'assistant'
          && leaves[0].body.transcript[1].text === 'A worked answer.');
    check('leave success applies the returned blueprint and returns to master',
          !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('crumb').hidden
          && w.location.search.indexOf('component=') < 0
          && d.getElementById('next-component').textContent === 'Combat'
          && d.getElementById('next-text').textContent === 'Continue the damage work.'
          && d.getElementById('current-card').hidden
          && d.querySelectorAll('#progress-list .progress-row').length === 4
          && d.getElementById('ask-panel').hidden
          && d.getElementById('ask-log').textContent === '');
    check('nothing is stored after a leave',
          w.localStorage.length === 0 && w.sessionStorage.length === 0
          && d.cookie === '');
    w.close();
  }

  // 14. Save progress: pending note, empty transcript, returns to master.
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'New next.' },
      current: null
    });
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: { delay: 30, status: 200,
        body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('save-progress'));
    await sleep(5);
    check('save progress shows saving progress... while pending',
          !d.getElementById('leave-note').hidden
          && d.getElementById('leave-note').textContent === 'saving progress...'
          && !d.getElementById('component-view').hidden);
    await sleep(60);
    const leaves = postsOf(w, 'leave');
    check('save progress sends an empty transcript when no chat opened and returns to master',
          leaves.length === 1
          && leaves[0].body.component === 'combat'
          && Array.isArray(leaves[0].body.transcript)
          && leaves[0].body.transcript.length === 0
          && !d.getElementById('master-view').hidden
          && d.getElementById('leave-note').hidden);
    w.close();
  }

  // 15. Leave failure keeps the transcript and Retry resends it.
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'After retry next.' },
      current: null
    });
    let n = 0;
    const seen = [];
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: (body) => {
        n += 1;
        seen.push(JSON.parse(JSON.stringify(body)));
        if (n === 1) {
          return { status: 502,
            body: { ok: false, error: 'the helper could not answer', retry: true } };
        }
        return { status: 200,
          body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Explain damage';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    click(w, d.getElementById('crumb-master'));
    await sleep(10);
    check('a failed leave stays in the component with its transcript and Retry',
          !d.getElementById('component-view').hidden
          && d.getElementById('master-view').hidden
          && d.getElementById('component-name').textContent === 'Combat'
          && !d.getElementById('leave-box').hidden
          && d.getElementById('leave-error').textContent === 'the helper could not answer'
          && !d.getElementById('leave-retry').hidden
          && d.getElementById('next-card').getAttribute('data-component') === 'vault'
          && d.getElementById('next-text').textContent === 'Sketch the vault screen.'
          && d.getElementById('current-open').textContent === 'Combat'
          && d.querySelectorAll('#ask-log .ask-msg').length === 2
          && !d.getElementById('ask-panel').hidden);
    check('a failed leave alters no address or state',
          /component=combat/.test(w.location.search)
          && d.getElementById('component-status').textContent === 'active');
    click(w, d.getElementById('leave-retry'));
    await sleep(10);
    check('Retry resends the kept transcript and a success applies the blueprint',
          n === 2
          && JSON.stringify(seen[1]) === JSON.stringify(seen[0])
          && seen[1].transcript.length === 2
          && !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('next-text').textContent === 'After retry next.'
          && d.getElementById('current-card').hidden
          && d.getElementById('leave-box').hidden
          && d.getElementById('ask-panel').hidden
          && d.getElementById('ask-log').textContent === '');
    w.close();
  }

  // 15c. A delayed enter response after a successful leave is dropped.
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'After leave next.' },
      current: null
    });
    let releaseEnter = null;
    const enterDeferred = new Promise((resolve) => {
      releaseEnter = () => resolve({ status: 200, body: {
        ok: true, current: 'combat',
        blueprint: Object.assign({}, PAYLOAD, { current: 'combat' }) } });
    });
    const w = mount('?subject=' + encId(SUBJECT),
      Object.assign({}, PAYLOAD, { current: null }), {
        enter: () => enterDeferred,
        leave: { status: 200, body: {
          ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } }
      });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('crumb-master'));
    await sleep(10);
    check('leave completes and returns to master while enter is still pending',
          !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('current-card').hidden
          && d.getElementById('next-text').textContent === 'After leave next.');
    releaseEnter();
    await sleep(20);
    check('a stale enter response arriving after leave is dropped',
          !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('current-card').hidden
          && d.querySelectorAll('#graph-board .comp-node.current').length === 0
          && d.getElementById('next-text').textContent === 'After leave next.');
    w.close();
  }

  // 16. Popstate from a component to master runs the leave sync.
  {
    const w = mount('?subject=' + encId(SUBJECT) + '&component=vault');
    const d = w.document;
    await sleep(40);
    w.history.pushState({}, '', '/blueprint?subject=' + encId(SUBJECT));
    w.dispatchEvent(new w.Event('popstate'));
    await sleep(10);
    const leaves = postsOf(w, 'leave');
    check('popstate from a component to master runs the leave sync',
          leaves.length === 1
          && leaves[0].body.component === 'vault'
          && Array.isArray(leaves[0].body.transcript)
          && leaves[0].body.transcript.length === 0
          && !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden);
    w.close();
  }

  // 15b. Retry after opening and closing the helper still sends the kept transcript.
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'After retry next.' },
      current: null
    });
    let n = 0;
    const seen = [];
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: (body) => {
        n += 1;
        seen.push(JSON.parse(JSON.stringify(body)));
        if (n === 1) {
          return { status: 502,
            body: { ok: false, error: 'the helper could not answer', retry: true } };
        }
        return { status: 200,
          body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Explain damage';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    click(w, d.getElementById('crumb-master'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    click(w, d.getElementById('ask-close'));
    click(w, d.getElementById('leave-retry'));
    await sleep(10);
    check('Retry after reopening and closing the helper resends the failed transcript',
          n === 2 && seen[1].transcript.length === 2
          && seen[1].transcript[0].text === 'Explain damage'
          && JSON.stringify(seen[1]) === JSON.stringify(seen[0])
          && !d.getElementById('master-view').hidden,
          JSON.stringify(seen));
    w.close();
  }

  // 15c. Leaving a component by tapping the next card syncs first, then opens.
  {
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: { status: 200,
        body: { ok: true, blueprint: PAYLOAD, applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Before switching';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    click(w, d.getElementById('next-card'));
    await sleep(20);
    const leaves = postsOf(w, 'leave');
    const enters = postsOf(w, 'enter');
    check('switching to another component runs the leave sync for the current one first',
          leaves.length === 1 && leaves[0].body.component === 'combat'
          && leaves[0].body.transcript.length === 2
          && leaves[0].body.transcript[0].text === 'Before switching'
          && enters.length === 2 && enters[0].body.component === 'combat'
          && enters[1].body.component === 'vault'
          && !d.getElementById('component-view').hidden
          && d.getElementById('component-name').textContent === 'Vault'
          && /component=vault/.test(w.location.search)
          && d.getElementById('current-open').textContent === 'Vault',
          (leaves.map((c) => c.body), enters.map((c) => c.body)));
    w.close();
  }

  // 15d. Popstate from one component to another syncs the old one first.
  {
    const w = mount('?subject=' + encId(SUBJECT) + '&component=vault');
    const d = w.document;
    await sleep(40);
    w.history.pushState({}, '', '/blueprint?subject=' + encId(SUBJECT)
      + '&component=combat');
    w.dispatchEvent(new w.Event('popstate'));
    await sleep(20);
    const leaves = postsOf(w, 'leave');
    const enters = postsOf(w, 'enter');
    check('popstate between components runs the leave sync for the previous one',
          leaves.length === 1 && leaves[0].body.component === 'vault'
          && Array.isArray(leaves[0].body.transcript)
          && enters.length === 2 && enters[0].body.component === 'vault'
          && enters[1].body.component === 'combat'
          && d.getElementById('component-name').textContent === 'Combat',
          (leaves.map((c) => c.body), enters.map((c) => c.body)));
    w.close();
  }

  // 16b. The visible home and project-documents links post leave from a component.
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'After home leave.' },
      current: null
    });
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: { status: 200,
        body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Leaving via home';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const ev = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    d.getElementById('bp-home').dispatchEvent(ev);
    await sleep(10);
    const leaves = postsOf(w, 'leave');
    check('the header home link posts /blueprint/leave with the transcript and prevents default',
          ev.defaultPrevented && leaves.length === 1
          && leaves[0].body.component === 'combat'
          && leaves[0].body.transcript.length === 2
          && leaves[0].body.transcript[0].text === 'Leaving via home');
    check('home leave success applies the blueprint and navigates home',
          w.__went.indexOf('/') >= 0
          && !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('next-text').textContent === 'After home leave.'
          && d.getElementById('current-card').hidden
          && d.getElementById('ask-panel').hidden
          && d.getElementById('ask-log').textContent === '');
    w.close();
  }
  {
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: { status: 200,
        body: { ok: true, blueprint: Object.assign({}, PAYLOAD, { current: null }),
          applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const ev = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    d.getElementById('library-link').dispatchEvent(ev);
    await sleep(10);
    const leaves = postsOf(w, 'leave');
    check('the project documents link posts /blueprint/leave and then navigates there',
          ev.defaultPrevented && leaves.length === 1
          && leaves[0].body.component === 'combat'
          && Array.isArray(leaves[0].body.transcript)
          && leaves[0].body.transcript.length === 0
          && w.__went.indexOf('/library?subject=' + encId(SUBJECT)) >= 0);
    w.close();
  }
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'After retry home.' },
      current: null
    });
    let n = 0;
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: () => {
        n += 1;
        if (n === 1) {
          return { status: 502,
            body: { ok: false, error: 'the helper could not answer', retry: true } };
        }
        return { status: 200,
          body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Retry then home';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const ev = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    d.getElementById('bp-home').dispatchEvent(ev);
    await sleep(10);
    check('a failed home leave stays in the component with Retry and does not navigate',
          ev.defaultPrevented && n === 1
          && !d.getElementById('component-view').hidden
          && !d.getElementById('leave-box').hidden
          && !d.getElementById('leave-retry').hidden
          && w.__went.length === 0);
    click(w, d.getElementById('leave-retry'));
    await sleep(10);
    check('Retry of a home leave keeps the transcript, applies and navigates home',
          n === 2 && w.__went.indexOf('/') >= 0
          && !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('next-text').textContent === 'After retry home.'
          && d.getElementById('current-card').hidden);
    w.close();
  }

  // 11b. A blank assistant answer is a failure with Retry and keeps pending messages.
  {
    let n = 0;
    const seen = [];
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      ask: (body) => {
        n += 1;
        seen.push(JSON.parse(JSON.stringify(body)));
        if (n === 1) return { status: 200, body: { ok: true, answer: '  \n\t ' } };
        return { status: 200, body: { ok: true, answer: 'Real answer.' } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.getElementById('master-ask-open'));
    d.getElementById('ask-input').value = 'Blank answer test';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    check('a blank assistant answer is rejected as a failure with Retry and stays pending',
          n === 1
          && !d.getElementById('ask-error').hidden
          && d.getElementById('ask-error').textContent
             === 'The helper could not answer.'
          && !d.getElementById('ask-retry').hidden
          && d.querySelectorAll('#ask-log .ask-msg').length === 1
          && d.querySelectorAll('#ask-log .ask-assistant').length === 0
          && names(d, '#ask-log .ask-text').join('|') === 'Blank answer test');
    click(w, d.getElementById('ask-retry'));
    await sleep(10);
    check('Retry after a blank answer resends the pending messages and shows the answer',
          n === 2
          && JSON.stringify(seen[1]) === JSON.stringify(seen[0])
          && d.getElementById('ask-error').hidden
          && d.getElementById('ask-retry').hidden
          && names(d, '#ask-log .ask-text').join('|')
             === 'Blank answer test|Real answer.');
    w.close();
  }

  // 12b. Enter response updates the current card and master current marker at once.
  {
    const w = mount('?subject=' + encId(SUBJECT));
    const d = w.document;
    await sleep(40);
    click(w, d.getElementById('next-card'));
    await sleep(20);
    check('the next card enter updates the current card and master current marker before any reload',
          !d.getElementById('current-card').hidden
          && d.getElementById('current-open').textContent === 'Vault'
          && d.getElementById('current-open').getAttribute('data-component') === 'vault'
          && d.querySelector('#graph-board .comp-node.current')
             .getAttribute('data-component') === 'vault'
          && d.querySelectorAll('#graph-board .comp-node.current').length === 1);
    w.close();

    const bw = mount('?subject=' + encId(SUBJECT));
    const bd = bw.document;
    await sleep(40);
    click(bw, bd.querySelector('#graph-board .comp-node[data-component="vault"]'));
    await sleep(20);
    check('opening a component box updates the current card and master current marker before any reload',
          !bd.getElementById('current-card').hidden
          && bd.getElementById('current-open').textContent === 'Vault'
          && bd.getElementById('current-open').getAttribute('data-component') === 'vault'
          && bd.querySelector('#graph-board .comp-node.current')
             .getAttribute('data-component') === 'vault'
          && bd.querySelectorAll('#graph-board .comp-node.current').length === 1);
    bw.close();
  }

  // 15e. A failed component-to-component switch stays on the first with Retry.
  {
    let n = 0;
    const seen = [];
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: (body) => {
        n += 1;
        seen.push(JSON.parse(JSON.stringify(body)));
        if (n === 1) {
          return { status: 502,
            body: { ok: false, error: 'the helper could not answer', retry: true } };
        }
        return { status: 200,
          body: { ok: true, blueprint: PAYLOAD, applied: {}, memo: { written: [] } } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Switch question';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const before = postsOf(w, 'enter').length;
    click(w, d.getElementById('next-card'));
    await sleep(10);
    check('a failed switch to another component stays on the first with Retry, transcript and no enter',
          n === 1 && seen[0].component === 'combat'
          && seen[0].transcript.length === 2
          && !d.getElementById('component-view').hidden
          && d.getElementById('component-name').textContent === 'Combat'
          && !d.getElementById('leave-box').hidden
          && d.getElementById('leave-error').textContent === 'the helper could not answer'
          && !d.getElementById('leave-retry').hidden
          && d.querySelectorAll('#ask-log .ask-msg').length === 2
          && /component=combat/.test(w.location.search)
          && postsOf(w, 'enter').length === before);
    click(w, d.getElementById('leave-retry'));
    await sleep(20);
    const enters = postsOf(w, 'enter');
    check('Retry of a failed switch resends the transcript, enters the target and goes to it',
          n === 2 && JSON.stringify(seen[1]) === JSON.stringify(seen[0])
          && enters.length === before + 1
          && enters[enters.length - 1].body.component === 'vault'
          && d.getElementById('component-name').textContent === 'Vault'
          && /component=vault/.test(w.location.search)
          && d.getElementById('leave-box').hidden
          && d.getElementById('ask-panel').hidden);
    w.close();
  }

  // 15f. Tapping the current card inside another component syncs leave first.
  {
    const w = mount('?subject=' + encId(SUBJECT) + '&component=vault', PAYLOAD, {
      enter: (body) => ({ status: 200, body: {
        ok: true, current: 'combat', blueprint: PAYLOAD } }),
      leave: { status: 200,
        body: { ok: true, blueprint: PAYLOAD, applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.getElementById('current-open'));
    await sleep(20);
    const leaves = postsOf(w, 'leave');
    const enters = postsOf(w, 'enter');
    check('tapping the current card inside a component runs leave sync then enters the card component',
          leaves.length === 1 && leaves[0].body.component === 'vault'
          && enters.length === 2
          && enters[0].body.component === 'vault'
          && enters[1].body.component === 'combat'
          && d.getElementById('component-name').textContent === 'Combat'
          && /component=combat/.test(w.location.search));
    w.close();
  }

  // 15g. A failed component-to-component popstate restores the address and Retry opens the target.
  {
    let n = 0;
    const w = mount('?subject=' + encId(SUBJECT) + '&component=vault', PAYLOAD, {
      leave: () => {
        n += 1;
        if (n === 1) {
          return { status: 502, body: { ok: false, error: 'popstate leave failed' } };
        }
        return { status: 200,
          body: { ok: true, blueprint: PAYLOAD, applied: {}, memo: { written: [] } } };
      }
    });
    const d = w.document;
    await sleep(40);
    w.history.pushState({}, '', '/blueprint?subject=' + encId(SUBJECT)
      + '&component=combat');
    w.dispatchEvent(new w.Event('popstate'));
    await sleep(20);
    check('a failed component-to-component popstate stays on the previous component with Retry',
          n === 1
          && d.getElementById('component-name').textContent === 'Vault'
          && /component=vault/.test(w.location.search)
          && !d.getElementById('leave-box').hidden
          && !d.getElementById('leave-retry').hidden);
    click(w, d.getElementById('leave-retry'));
    await sleep(20);
    check('Retry after a failed popstate leave enters the target and replaces the address',
          n === 2
          && d.getElementById('component-name').textContent === 'Combat'
          && /component=combat/.test(w.location.search)
          && d.getElementById('leave-box').hidden);
    w.close();
  }

  // 15h. Retry resends the failed transcript even while the reopened helper stays open.
  {
    let n = 0;
    const seen = [];
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: (body) => {
        n += 1;
        seen.push(JSON.parse(JSON.stringify(body)));
        if (n === 1) {
          return { status: 502, body: { ok: false, error: 'leave still failed' } };
        }
        return { status: 200,
          body: { ok: true, blueprint: PAYLOAD, applied: {}, memo: { written: [] } } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Keep this transcript';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    click(w, d.getElementById('crumb-master'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    click(w, d.getElementById('leave-retry'));
    await sleep(10);
    check('Retry with the reopened helper left open resends the exact failed transcript',
          n === 2 && seen[1].transcript.length === 2
          && seen[1].transcript[0].text === 'Keep this transcript'
          && JSON.stringify(seen[1]) === JSON.stringify(seen[0])
          && d.getElementById('ask-panel').hidden
          && !d.getElementById('master-view').hidden,
          JSON.stringify(seen));
    w.close();
  }

  // 15i. A delayed enter resolved after a home-link leave is dropped.
  {
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'After home next.' },
      current: null
    });
    let releaseEnter = null;
    const enterDeferred = new Promise((resolve) => {
      releaseEnter = () => resolve({ status: 200, body: {
        ok: true, current: 'combat',
        blueprint: Object.assign({}, PAYLOAD, { current: 'combat' }) } });
    });
    const w = mount('?subject=' + encId(SUBJECT),
      Object.assign({}, PAYLOAD, { current: null }), {
        enter: () => enterDeferred,
        leave: { status: 200, body: {
          ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } }
      });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const ev = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    d.getElementById('bp-home').dispatchEvent(ev);
    await sleep(10);
    releaseEnter();
    await sleep(20);
    check('a stale enter resolved after a home-link leave keeps the leave state',
          ev.defaultPrevented
          && w.__went.indexOf('/') >= 0
          && d.getElementById('current-card').hidden
          && d.querySelectorAll('#graph-board .comp-node.current').length === 0
          && d.getElementById('next-text').textContent === 'After home next.'
          && !d.getElementById('master-view').hidden);
    w.close();
  }

  // 16c. Master-view navigation anchors still navigate immediately without leave sync.
  {
    const w = mount('?subject=' + encId(SUBJECT));
    const d = w.document;
    await sleep(40);
    const seen = {};
    d.addEventListener('click', function (ev) {
      const id = ev.target && ev.target.id;
      if (id === 'bp-home' || id === 'library-link') {
        seen[id] = ev.defaultPrevented;
        if (ev.preventDefault) ev.preventDefault();
      }
    });
    const homeEv = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    d.getElementById('bp-home').dispatchEvent(homeEv);
    const libEv = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    d.getElementById('library-link').dispatchEvent(libEv);
    await sleep(10);
    check('in master view home and library anchors are not intercepted and post no leave',
          seen['bp-home'] === false && seen['library-link'] === false
          && postsOf(w, 'leave').length === 0
          && w.__went.length === 0);
    w.close();
  }

  // 16d. A failed library-link leave stays with Retry and navigates after Retry succeeds.
  {
    const UPDATED = Object.assign({}, PAYLOAD, { current: null });
    let n = 0;
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: () => {
        n += 1;
        if (n === 1) {
          return { status: 502, body: { ok: false, error: 'library leave failed' } };
        }
        return { status: 200,
          body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } };
      }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const ev = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    d.getElementById('library-link').dispatchEvent(ev);
    await sleep(10);
    check('a failed library-link leave stays in the component with Retry and does not navigate',
          ev.defaultPrevented && n === 1
          && d.getElementById('leave-error').textContent === 'library leave failed'
          && !d.getElementById('leave-box').hidden
          && !d.getElementById('leave-retry').hidden
          && w.__went.length === 0);
    click(w, d.getElementById('leave-retry'));
    await sleep(10);
    check('Retry of a library-link leave applies, returns master and navigates to the library',
          n === 2
          && w.__went.indexOf('/library?subject=' + encId(SUBJECT)) >= 0
          && !d.getElementById('master-view').hidden
          && d.getElementById('component-view').hidden
          && d.getElementById('leave-box').hidden);
    w.close();
  }

  // 16e. Any other navigation anchor leaving the page from a component runs leave first.
  {
    const UPDATED = Object.assign({}, PAYLOAD, { current: null });
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: { status: 200,
        body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const a = d.createElement('a');
    a.id = 'extra-nav';
    a.href = '/elsewhere';
    d.body.appendChild(a);
    const ev = new w.MouseEvent('click', { bubbles: true, cancelable: true });
    a.dispatchEvent(ev);
    await sleep(10);
    check('another navigation anchor from a component runs leave sync then goes to its href',
          ev.defaultPrevented
          && postsOf(w, 'leave').length === 1
          && w.__went.indexOf('/elsewhere') >= 0
          && d.getElementById('component-view').hidden);
    w.close();
  }

  // 17. Injected text in answers, transcripts, errors and returned fields stays text.
  {
    const EVIL = '<img src=x onerror="window.__pwned=1">';
    const EVILB = '<script>window.__pwned=1</script>';
    const UPDATED = Object.assign({}, PAYLOAD, {
      next: { component: 'vault', text: 'Next ' + EVIL },
      progress: PAYLOAD.progress.concat([
        { seq: 4, component: 'combat', text: 'Progress ' + EVILB }
      ])
    });
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      ask: { status: 200, body: { ok: true, answer: 'Answer ' + EVIL } },
      leave: { status: 200,
        body: { ok: true, blueprint: UPDATED, applied: {}, memo: { written: [] } } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Question ' + EVILB;
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    const chatTexts = names(d, '#ask-log .ask-text');
    check('injected chat text and answers stay literal text and nothing runs',
          chatTexts.length === 2
          && chatTexts[0] === 'Question ' + EVILB
          && chatTexts[1] === 'Answer ' + EVIL
          && !d.querySelector('#ask-panel img, #ask-panel script')
          && w.__pwned === undefined);
    click(w, d.getElementById('crumb-master'));
    await sleep(10);
    check('injected returned blueprint fields stay literal text and nothing runs',
          d.getElementById('next-text').textContent === 'Next ' + EVIL
          && names(d, '#progress-list .progress-text').indexOf('Progress ' + EVILB) >= 0
          && !d.querySelector('#blueprint img, #blueprint script')
          && Array.from(d.querySelectorAll('#blueprint *')).every((node) =>
            Array.from(node.attributes).every((a) => a.value.indexOf('<') < 0))
          && w.__pwned === undefined);
    w.close();

    const w2 = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      ask: { status: 502,
        body: { ok: false, error: 'Error ' + EVIL, retry: true } }
    });
    const d2 = w2.document;
    await sleep(40);
    click(w2, d2.getElementById('master-ask-open'));
    d2.getElementById('ask-input').value = 'q';
    click(w2, d2.getElementById('ask-send'));
    await sleep(10);
    check('an injected error message stays literal text',
          d2.getElementById('ask-error').textContent === 'Error ' + EVIL
          && !d2.querySelector('#ask-panel img')
          && w2.__pwned === undefined);
    w2.close();
  }

  // 17b. Start a tutoring session from the open component.
  {
    const w = mount('?subject=' + encId(SUBJECT));
    const d = w.document;
    await sleep(40);
    check('the start-tutor button is hidden on the master view',
          d.getElementById('start-tutor').hidden);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const btn = d.getElementById('start-tutor');
    check('the component view offers a start tutoring button with a hint',
          !btn.hidden && btn.tagName === 'BUTTON'
          && /tutoring/i.test(btn.textContent)
          && /walk through/i.test(btn.textContent)
          && !btn.disabled);
    click(w, btn);
    await sleep(10);
    const starts = postsOf(w, 'start-tutor');
    check('tapping it POSTs /blueprint/start-tutor with the component',
          starts.length === 1
          && starts[0].method === 'POST'
          && starts[0].url === '/blueprint/start-tutor?subject=' + encId(SUBJECT)
          && starts[0].body.component === 'combat');
    check('a successful start navigates to the returned session url',
          w.__went.length === 1 && w.__went[0] === '/s/20260101-120000/board');
    w.close();
  }
  {
    let release = null;
    const deferred = new Promise((resolve) => {
      release = () => resolve({ status: 200, body: {
        ok: true, id: '20260101-120000',
        url: '/s/20260101-120000/board', component: 'combat' } });
    });
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      'start-tutor': () => deferred
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const btn = d.getElementById('start-tutor');
    click(w, btn);
    await sleep(5);
    check('start-tutor is disabled while the request is in flight',
          btn.disabled && w.__went.length === 0);
    release();
    await sleep(10);
    check('start-tutor navigates once the response lands',
          w.__went.length === 1 && w.__went[0] === '/s/20260101-120000/board');
    w.close();
  }
  {
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      'start-tutor': { status: 404,
        body: { ok: false, error: 'no such component' } }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const btn = d.getElementById('start-tutor');
    click(w, btn);
    await sleep(10);
    check('a failed start shows the server error in #bp-said and re-enables the button',
          !d.getElementById('bp-said').hidden
          && d.getElementById('bp-said').textContent === 'no such component'
          && !btn.disabled && w.__went.length === 0);
    w.close();
  }
  {
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      'start-tutor': () => ({ status: 200, body: {
        ok: true, id: 'evil',
        url: 'https://evil.example/s/1/board', component: 'combat' } })
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const btn = d.getElementById('start-tutor');
    click(w, btn);
    await sleep(10);
    check('an unsafe navigation url is refused and reported as text',
          !d.getElementById('bp-said').hidden
          && /could not be started/.test(d.getElementById('bp-said').textContent)
          && !btn.disabled && w.__went.length === 0);
    w.close();
  }
  {
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      'start-tutor': () => ({ reject: 'the board is down' })
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    const btn = d.getElementById('start-tutor');
    click(w, btn);
    await sleep(10);
    check('a network failure of start-tutor shows an error and re-enables the button',
          !d.getElementById('bp-said').hidden
          && /could not be reached/.test(d.getElementById('bp-said').textContent)
          && !btn.disabled && w.__went.length === 0);
    w.close();
  }

  // 17c. Returning to the page refreshes the blueprint from the server.
  {
    const LATER = Object.assign({}, PAYLOAD, {
      overview: Object.assign({}, PAYLOAD.overview, { what: 'Updated what.' }),
      components: PAYLOAD.components.map((c) => c.id === 'vault'
        ? Object.assign({}, c, { status: 'active' }) : c),
      progress: PAYLOAD.progress.concat([
        { seq: 4, component: 'vault', text: 'Fresh vault progress.' }
      ]),
      next: { component: 'vault', text: 'A newer next step.' }
    });
    let n = 0;
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      get: () => (n++ === 0 ? PAYLOAD : LATER)
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="vault"]'));
    await sleep(10);
    click(w, d.getElementById('ask-open'));
    d.getElementById('ask-input').value = 'Keep this chat';
    click(w, d.getElementById('ask-send'));
    await sleep(10);
    check('before refresh the component shows the old state',
          d.getElementById('component-status').textContent === 'planned'
          && d.querySelectorAll('#progress-list .progress-row').length === 1
          && d.getElementById('next-text').textContent === 'Sketch the vault screen.');
    d.dispatchEvent(new w.Event('visibilitychange'));
    await sleep(20);
    check('visibilitychange refreshes progress, status and overview without closing the chat',
          d.getElementById('component-status').textContent === 'active'
          && d.getElementById('component-status').classList.contains('st-active')
          && names(d, '#progress-list .progress-text')
             .indexOf('Fresh vault progress.') >= 0
          && d.querySelectorAll('#progress-list .progress-row').length === 2
          && d.getElementById('next-text').textContent === 'A newer next step.'
          && d.getElementById('overview-what').textContent === 'Updated what.'
          && !d.getElementById('component-view').hidden
          && d.getElementById('component-name').textContent === 'Vault'
          && !d.getElementById('ask-panel').hidden
          && names(d, '#ask-log .ask-text').join('|')
             === 'Keep this chat|A worked answer.');
    const getsBeforeFocus = w.calls.filter((c) => c.method === 'GET').length;
    w.dispatchEvent(new w.Event('focus'));
    await sleep(20);
    check('window focus also refreshes the blueprint',
          w.calls.filter((c) => c.method === 'GET').length === getsBeforeFocus + 1);
    w.close();
  }
  {
    let releaseLeave = null;
    const pendingLeave = new Promise((resolve) => {
      releaseLeave = () => resolve({ status: 200, body: {
        ok: true, blueprint: PAYLOAD, applied: {}, memo: { written: [] } } });
    });
    let gets = 0;
    const w = mount('?subject=' + encId(SUBJECT), PAYLOAD, {
      leave: () => pendingLeave,
      get: () => { gets += 1; return PAYLOAD; }
    });
    const d = w.document;
    await sleep(40);
    click(w, d.querySelector('#graph-board .comp-node[data-component="combat"]'));
    await sleep(10);
    click(w, d.getElementById('crumb-master'));
    await sleep(5);
    const before = gets;
    w.dispatchEvent(new w.Event('focus'));
    await sleep(15);
    check('a refresh does not fire while a leave sync is under way',
          gets === before && !d.getElementById('component-view').hidden);
    releaseLeave();
    await sleep(20);
    w.close();
  }

  // 18. The real seeded projects: their committed blueprint.json files render
  //     on the page, with the current component, next step and inner parts.
  for (const seeded of [
    { dir: 'Mini-CI', name: 'Mini CI' },
    { dir: 'Zig-GameBoy', name: 'Zig Game Boy' },
    { dir: 'Go-Algorithms', name: 'Go Algorithms' }
  ]) {
    const id = 'projects/' + seeded.dir;
    let raw = null;
    try {
      raw = JSON.parse(fs.readFileSync(
        path.join(__dirname, '..', '..', 'projects', seeded.dir, 'blueprint.json'),
        'utf8'));
    } catch (e) {
      check('seeded project ' + seeded.name + ' blueprint.json parses', false, e.message);
      continue;
    }
    check('seeded project ' + seeded.name + ' blueprint.json has components, relations, parts',
          raw.components.length > 0 && raw.relations.length > 0 && raw.parts.length > 0,
          raw.components.length);
    check('seeded project ' + seeded.name + ' carries a complete project overview',
          raw.overview && typeof raw.overview === 'object'
          && ['what', 'use', 'flow', 'output'].every((k) =>
            typeof raw.overview[k] === 'string' && raw.overview[k].trim().length > 0),
          JSON.stringify(raw.overview || null));
    check('seeded project ' + seeded.name + ' gives every component a complete inner map',
          raw.components.every((c) => {
            const ps = raw.parts.filter((p) => p.component === c.id);
            if (ps.length < 2) return false;
            if (!ps.every((p) => typeof p.summary === 'string'
                  && p.summary.trim()
                  && ['planned', 'active', 'done'].indexOf(p.status) >= 0)) {
              return false;
            }
            const ids = new Set(ps.map((p) => p.id));
            return raw.part_relations.some(
              (r) => ids.has(r.from) && ids.has(r.to));
          }),
          raw.components.map((c) => c.id + ':'
            + raw.parts.filter((p) => p.component === c.id).length).join(', '));
    const payload = Object.assign({
      ok: true,
      subject: { id: id, name: seeded.name, slug: seeded.dir }
    }, raw);
    const w = mount('?subject=' + encodeURIComponent(id), payload);
    const d = w.document;
    await sleep(40);
    const compNodes = Array.from(d.querySelectorAll('#graph-board .comp-node'));
    check('seeded ' + seeded.name + ' renders its title and every component with its status',
          d.getElementById('bp-title').textContent === seeded.name
          && compNodes.length === raw.components.length
          && compNodes.every((n, i) => {
            const c = raw.components[i];
            return n.getAttribute('data-component') === c.id
              && n.classList.contains('st-' + c.status);
          }),
          compNodes.length + ' of ' + raw.components.length);
    const current = raw.current
      ? raw.components.find((c) => c.id === raw.current) : null;
    check('seeded ' + seeded.name + ' marks its current component and next step',
          (!raw.current || (compNodes.filter((n) => n.classList.contains('current')).length === 1
            && d.querySelector('#graph-board .comp-node.current')
              .getAttribute('data-component') === raw.current
            && d.getElementById('current-open').textContent === current.name))
          && (!raw.next || (d.getElementById('next-card')
              .getAttribute('data-component') === raw.next.component
            && d.getElementById('next-text').textContent === raw.next.text)));
    check('seeded ' + seeded.name + ' renders its project overview',
          raw.overview && !d.getElementById('project-overview').hidden
          && ['what', 'use', 'flow', 'output'].every((k) =>
            d.getElementById('overview-' + k).textContent
              === (raw.overview[k] || '').trim()));
    const edges = Array.from(d.querySelectorAll('#graph-board .edge'));
    const chips = Array.from(d.querySelectorAll('#graph-relations .relation-chip'));
    check('seeded ' + seeded.name + ' renders every relation as an arrowed connector and a chip',
          edges.length === raw.relations.length
          && edges.map((e) => e.getAttribute('data-relation-id')).join('|')
             === raw.relations.map((r) => r.id).join('|')
          && d.querySelectorAll('#graph-board .edge-label, #graph-board text').length === 0
          && chips.length === raw.relations.length
          && chips.map((c) => c.getAttribute('data-relation-id')).join('|')
             === raw.relations.map((r) => r.id).join('|')
          && chips.every((c, i) => c.getAttribute('data-edge') === 'relation'
            && c.textContent.indexOf(raw.relations[i].label) >= 0),
          edges.length + ' of ' + raw.relations.length);
    check('seeded ' + seeded.name + ' renders its progress count',
          raw.progress.length === 0
            ? !d.getElementById('progress-none').hidden
            : d.querySelectorAll('#progress-list .progress-row').length === raw.progress.length);
    if (raw.current) {
      click(w, d.querySelector('#graph-board .comp-node[data-component="'
        + raw.current + '"]'));
      await sleep(10);
      const compParts = raw.parts.filter((p) => p.component === raw.current);
      const partIds = new Set(compParts.map((p) => p.id));
      const compPartRels = raw.part_relations.filter(
        (r) => partIds.has(r.from) && partIds.has(r.to));
      const partNodes = Array.from(d.querySelectorAll('#part-board .part-node'));
      const partEdges = Array.from(d.querySelectorAll('#part-board .edge'));
      const partChips = Array.from(d.querySelectorAll('#part-relations .relation-chip'));
      check('seeded ' + seeded.name + ' opens a component and renders its parts and part relations',
            !d.getElementById('component-view').hidden
            && d.getElementById('component-name').textContent === current.name
            && partNodes.length === compParts.length
            && partNodes.every((n, i) => n.getAttribute('data-part') === compParts[i].id
              && n.querySelector('.node-name') && n.querySelector('.node-kind')
              && n.querySelector('.node-summary') && n.querySelector('.node-status'))
            && partEdges.length === compPartRels.length
            && d.querySelectorAll('#part-board .edge-label, #part-board text').length === 0
            && partChips.length === compPartRels.length
            && partChips.every((c, i) => c.getAttribute('data-edge') === 'part-relation'
              && c.getAttribute('data-relation-id') === compPartRels[i].id
              && c.textContent.indexOf(compPartRels[i].label) >= 0),
            partNodes.length + ' parts, ' + partEdges.length + ' part relations');
    }
    w.close();
  }

  console.log(errors.length ? '\n' + errors.length + ' FAILURES'
                            : '\nthe Blueprint page draws the graphs, explains relations and stays safe');
  process.exit(errors.length ? 1 : 0);
})();
