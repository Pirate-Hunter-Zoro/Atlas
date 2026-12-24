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

function mount(query, payload, opts) {
  opts = opts || {};
  const url = 'https://board.test/blueprint' + (query || '');
  const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'blueprint.html'), 'utf8'), {
    runScripts: 'outside-only', pretendToBeVisual: true, url });
  const w = dom.window;
  w.__went = [];
  w.asked = [];
  w.Element.prototype.scrollIntoView = function () {};
  const answer = payload || PAYLOAD;
  w.fetch = (u) => {
    const want = String(u);
    w.asked.push(want);
    if (want.indexOf('/blueprint.json?subject=') !== 0) {
      return Promise.reject(new Error('unexpected fetch ' + want));
    }
    if (opts.reject) return Promise.reject(new Error(opts.reject));
    if (opts.status && opts.status >= 400) {
      const body = opts.error || { ok: false, error: 'no such subject' };
      return Promise.resolve({ status: opts.status,
        json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
    }
    return Promise.resolve({ status: 200,
      json: () => Promise.resolve(JSON.parse(JSON.stringify(answer))) });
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
    check('every relation is a labelled SVG connector with a drawn line',
          edges.length === 2
          && edges.map((e) => e.getAttribute('data-relation-id')).join('|')
             === 'core-combat|combat-vault'
          && edges.map((e) => e.querySelector('.edge-label').tagName.toLowerCase())
             .join('|') === 'text|text'
          && names(d, '#graph-board .edge .edge-label').join('|') === 'drives|earns'
          && edges.every((e) => {
            const dd = e.querySelector('.edge-line').getAttribute('d') || '';
            return /^M [-\d.]+ [-\d.]+ C /.test(dd);
          })
          && !!d.querySelector('#graph-board .graph-road .edge-arrow-head'));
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
    const edge = d.querySelector('#graph-board .edge[data-relation-id="core-combat"]');
    click(w, edge.querySelector('.edge-label'));
    const panel = d.getElementById('relation-panel');
    check('tapping a relation label shows a panel explaining it',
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
    check('part relations are labelled SVG connectors',
          pedges.length === 1
          && pedges[0].getAttribute('data-relation-id') === 'damage-synergy'
          && pedges[0].querySelector('.edge-label').textContent === 'amplified by'
          && /^M [-\d.]+ [-\d.]+ C /.test(
            pedges[0].querySelector('.edge-line').getAttribute('d') || ''));
    click(w, pedges[0].querySelector('.edge-label'));
    const panel = d.getElementById('relation-panel');
    check('tapping a part relation explains it',
          !panel.hidden && panel.getAttribute('data-relation-kind') === 'part'
          && panel.getAttribute('data-relation-id') === 'damage-synergy'
          && d.getElementById('relation-label').textContent === 'amplified by'
          && d.getElementById('relation-explanation').textContent
             === 'Synergies amplify damage.'
          && /Damage/.test(d.getElementById('relation-route').textContent)
          && /Synergies/.test(d.getElementById('relation-route').textContent));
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
          && d.querySelector('#graph-board .edge[data-relation-id="evil-rel"] .edge-label')
             .textContent === 'Label ' + EVIL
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

    click(w, d.querySelector('#graph-board .edge[data-relation-id="evil-rel"] .edge-label'));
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
          && d.querySelector('#part-board .edge .edge-label').textContent
             === 'PLabel ' + EVIL);
    click(w, d.querySelector('#part-board .edge .edge-label'));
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
          && ed.getElementById('bp-said').hidden);
    ew.close();

    const none = mount('');
    await sleep(20);
    check('a page opened with no ?subject= says so and fetches nothing',
          !none.document.getElementById('bp-said').hidden
          && none.document.getElementById('bp-said').textContent
             === 'No blueprint was named.'
          && none.asked.length === 0);
    none.close();
  }

  console.log(errors.length ? '\n' + errors.length + ' FAILURES'
                            : '\nthe Blueprint page draws the graphs, explains relations and stays safe');
  process.exit(errors.length ? 1 : 0);
})();
