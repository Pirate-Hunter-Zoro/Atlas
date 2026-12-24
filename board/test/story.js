// THE STORY PAGE: one media subject's guide, as the iPad draws it.
//
//   1. It reads /story.json?subject=<id>, paints the title, medium badge, the
//      current position and its full trail, and six section tabs.
//   2. Every section tab switches the list to that section's entries.
//   3. Search matches titles and aliases across the whole guide; an entry's
//      detail names the position that revealed it and its cross-links open
//      the linked entry, moving the tab and the address bar.
//   4. The story switcher lists media subjects only and opens the chosen one.
//   5. A deep link ?entry=<id> opens that entry in its section; an unknown one
//      says it is not in the guide yet.
//   6. Every title, alias and body is drawn as text: HTML in one never becomes
//      markup.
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
const SUBJECT = 'media/Story-Manga';
const OTHER = 'media/Story-Anime';

const PAYLOAD = {
  ok: true,
  subject: {
    id: SUBJECT, name: 'Story Manga', slug: 'Story-Manga', medium: 'manga',
    positions: ['ch 1', 'ch 2'], current: 'ch 2'
  },
  sections: SECTIONS,
  guide: { sections: {
    'Cast': [
      { id: 'caiman', title: 'Caiman', aliases: ['Lizard head'],
        body: 'A lizard-headed man.', revealed_at: 'ch 1', links: ['noh'] },
      { id: 'noh', title: 'Nikaido <img src=x onerror="window.__pwned=1">',
        aliases: ['Gyoza <b>fan</b>'],
        body: '<script>window.__pwned=1</script>Led the En family.',
        revealed_at: 'ch 2', links: ['caiman'] }
    ],
    'Places and factions': [
      { id: 'hole', title: 'The Hole', aliases: ['Hole'],
        body: 'The city of the sorcerers.', revealed_at: 'ch 1', links: [] }
    ],
    'Terms': [
      { id: 'smoke', title: 'Smoke', aliases: ['Black smoke'],
        body: 'What a sorcerer expels.', revealed_at: 'ch 1', links: [] }
    ],
    'Timeline': [
      { id: 'flood-night', title: 'The Night of the Flood',
        aliases: ['Flood night'], body: 'The rain that changed the Hole.',
        revealed_at: 'ch 2', links: ['caiman'] }
    ],
    'Open questions': [
      { id: 'who-leads-en', title: 'Who leads the En family?',
        aliases: ['En boss'], body: 'Not revealed yet.',
        revealed_at: 'ch 2', links: [] }
    ],
    'Previously': [
      { id: 'recap-ch1', title: 'Before ch 2', aliases: ['Recap'],
        body: 'The first chapter, as it stands.', revealed_at: 'ch 1', links: [] }
    ]
  } },
  entries: [
    { id: 'caiman', title: 'Caiman', aliases: ['Lizard head'],
      body: 'A lizard-headed man.', revealed_at: 'ch 1', links: ['noh'],
      section: 'Cast' },
    { id: 'noh', title: 'Nikaido <img src=x onerror="window.__pwned=1">',
      aliases: ['Gyoza <b>fan</b>'],
      body: '<script>window.__pwned=1</script>Led the En family.',
      revealed_at: 'ch 2', links: ['caiman'], section: 'Cast' },
    { id: 'hole', title: 'The Hole', aliases: ['Hole'],
      body: 'The city of the sorcerers.', revealed_at: 'ch 1', links: [],
      section: 'Places and factions' },
    { id: 'smoke', title: 'Smoke', aliases: ['Black smoke'],
      body: 'What a sorcerer expels.', revealed_at: 'ch 1', links: [],
      section: 'Terms' },
    { id: 'flood-night', title: 'The Night of the Flood',
      aliases: ['Flood night'], body: 'The rain that changed the Hole.',
      revealed_at: 'ch 2', links: ['caiman'], section: 'Timeline' },
    { id: 'who-leads-en', title: 'Who leads the En family?',
      aliases: ['En boss'], body: 'Not revealed yet.',
      revealed_at: 'ch 2', links: [], section: 'Open questions' },
    { id: 'recap-ch1', title: 'Before ch 2', aliases: ['Recap'],
      body: 'The first chapter, as it stands.', revealed_at: 'ch 1', links: [],
      section: 'Previously' }
  ]
};

const SWITCHER = { ok: true, subjects: [
  { id: SUBJECT, kind: 'media', slug: 'Story-Manga', name: 'Story Manga',
    medium: 'manga', positions: ['ch 1', 'ch 2'], current: 'ch 2' },
  { id: OTHER, kind: 'media', slug: 'Story-Anime', name: 'Story Anime',
    medium: 'anime', positions: ['s2e1'], current: 's2e1' },
  { id: 'courses/Probability', kind: 'course', slug: 'Probability', name: 'Probability' }] };

function mount(query, payload) {
  const url = 'https://board.test/story' + (query || '');
  const dom = new JSDOM(fs.readFileSync(path.join(WEB, 'story.html'), 'utf8'), {
    runScripts: 'outside-only', pretendToBeVisual: true, url });
  const w = dom.window;
  w.__went = [];
  w.asked = [];
  w.Element.prototype.scrollIntoView = function () {};
  const answer = payload || PAYLOAD;
  const EMPTY_MAP = {
    ok: true,
    subject: { id: SUBJECT, name: 'Story Manga', slug: 'Story-Manga',
               medium: 'manga', positions: ['ch 1', 'ch 2'], current: 'ch 2' },
    books: []
  };
  w.fetch = (u) => {
    const want = String(u);
    w.asked.push(want);
    let got;
    if (want === '/subjects.json') got = SWITCHER;
    else if (want.indexOf('/story.json?subject=') === 0) got = answer;
    else if (want.indexOf('/map.json?subject=') === 0) got = EMPTY_MAP;
    else if (want.indexOf('/map/build.json?subject=') === 0) {
      got = { ok: true, build: { state: 'idle' } };
    } else got = new Error('unexpected fetch ' + want);
    if (got instanceof Error) return Promise.reject(got);
    return Promise.resolve({ status: 200, json: () => Promise.resolve(JSON.parse(JSON.stringify(got))) });
  };
  w.addEventListener('error', (e) => fail('uncaught: ' + e.message));
  let src = fs.readFileSync(path.join(WEB, 'story.js'), 'utf8');
  const from = 'function go(url) { window.location.href = url; }';
  if (src.indexOf(from) < 0) fail('story.js has no go(url) to record');
  src = src.replace(from, 'function go(url) { window.__went.push(url); }');
  try { w.eval(src); } catch (e) { fail('story.js: ' + e.message); }
  return w;
}

const rows = (d) => Array.from(d.querySelectorAll('#story-list .entry-row'));
const tabFor = (d, sec) => Array.from(d.querySelectorAll('#story-tabs button'))
  .filter((b) => b.getAttribute('data-section') === sec)[0];

(async () => {
  // 1. The page reads its payload, title, medium badge, trail and tabs.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    check('the page asks /story.json?subject=<id> and /subjects.json',
          w.asked.indexOf('/story.json?subject=media%2FStory-Manga') >= 0
          && w.asked.indexOf('/subjects.json') >= 0);
    check('the title and medium badge are drawn',
          d.getElementById('story-title').textContent === 'Story Manga'
          && !d.getElementById('story-medium').hidden
          && d.getElementById('story-medium').textContent === 'manga');
    const trail = Array.from(d.querySelectorAll('#story-progress .trail-pos'));
    check('the current position and the full trail are shown, current last',
          trail.length === 2 && trail.map((e) => e.textContent).join('|') === 'ch 1|ch 2'
          && trail[0].className === 'trail-pos' && trail[1].className === 'trail-pos current'
          && trail[1].getAttribute('aria-current') === 'true');
    const stops = Array.from(d.querySelectorAll('#story-progress .trail-board .trail-stop'));
    check('the trail is a winding board path of numbered spaces with a pawn on current',
          stops.length === 2
          && stops[0].classList.contains('start')
          && stops[0].classList.contains('done')
          && stops[1].classList.contains('current')
          && stops.map((s) => s.querySelector('.trail-num').textContent).join('|') === '1|2'
          && !!stops[1].querySelector('.trail-pawn')
          && !stops[0].querySelector('.trail-pawn')
          && !!d.querySelector('#story-progress .trail-board .trail-road')
          && !!d.querySelector('#story-progress .trail-board .trail-road .trail-arrow-head'));
    const tabs = Array.from(d.querySelectorAll('#story-tabs button'));
    check('all six fixed section tabs are offered, in order',
          tabs.length === 6
          && tabs.map((b) => b.getAttribute('data-section')).join('|') === SECTIONS.join('|'));
    check('the first section with entries opens active, listing only its entries',
          tabFor(d, 'Cast').getAttribute('aria-selected') === 'true'
          && tabFor(d, 'Cast').className.indexOf(' on') >= 0
          && rows(d).length === 2
          && rows(d).every((r) => r.getAttribute('data-section') === 'Cast'));
    w.close();
  }

  // 2. Every tab switches the list to that section.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    const counts = { 'Cast': 2, 'Places and factions': 1, 'Terms': 1,
                     'Timeline': 1, 'Open questions': 1, 'Previously': 1 };
    const bad = [];
    for (const sec of SECTIONS) {
      const t = tabFor(d, sec);
      if (!t) { bad.push(sec + ': no tab'); continue; }
      t.click();
      await sleep(5);
      const tabOk = tabFor(d, sec).getAttribute('aria-selected') === 'true'
        && Array.from(d.querySelectorAll('#story-tabs button'))
          .filter((b) => b.getAttribute('aria-selected') === 'true').length === 1;
      const list = rows(d);
      const listOk = list.length === counts[sec]
        && list.every((r) => r.getAttribute('data-section') === sec);
      if (!tabOk || !listOk) bad.push(sec + ': tab=' + tabOk + ' rows=' + list.length);
    }
    check('each of the six section tabs switches the list to its own entries',
          bad.length === 0, bad.join('; '));
    w.close();
  }

  // 3. Entry search, detail, revealing position, and cross-links.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    const find = d.getElementById('story-find');
    const typeIn = (text) => { find.value = text; find.dispatchEvent(new w.Event('input')); };
    typeIn('lizard');
    check('search finds an entry by alias across sections, showing its section',
          rows(d).length === 1 && rows(d)[0].getAttribute('data-entry') === 'caiman'
          && /Cast/.test(rows(d)[0].textContent)
          && /Lizard head/.test(rows(d)[0].textContent));
    typeIn('GYOZA');
    check('search matches aliases case-insensitively',
          rows(d).length === 1 && rows(d)[0].getAttribute('data-entry') === 'noh');
    typeIn('night of the flood');
    check('search matches titles too',
          rows(d).length === 1 && rows(d)[0].getAttribute('data-entry') === 'flood-night');
    typeIn('no such thing');
    check('a search with no match says so',
          rows(d).length === 0 && !d.getElementById('story-list-none').hidden
          && d.getElementById('story-list-none').textContent === 'No entry matches.');
    typeIn('');
    check('clearing the search returns to the active section',
          rows(d).length === 2 && d.getElementById('story-list-none').hidden);

    rows(d).filter((r) => r.getAttribute('data-entry') === 'caiman')[0].click();
    await sleep(10);
    const entry = d.getElementById('story-entry');
    check('a tap on an entry opens its detail, with aliases, revealing position and body',
          !entry.hidden && d.getElementById('entry-title').textContent === 'Caiman'
          && d.getElementById('entry-aliases').textContent === 'also: Lizard head'
          && d.getElementById('entry-revealed').textContent === 'revealed at: ch 1'
          && d.getElementById('entry-body').textContent === 'A lizard-headed man.');
    const link = d.querySelector('#entry-links .entry-link[data-entry="noh"]');
    check('a cross-link names the related entry, and opens it on a tap',
          !!link && /Nikaido/.test(link.textContent));
    if (link) link.click();
    await sleep(10);
    check('the linked entry opens, with its own revealing position and section selected',
          d.getElementById('entry-title').textContent
            === 'Nikaido <img src=x onerror="window.__pwned=1">'
          && /Led the En family/.test(d.getElementById('entry-body').textContent)
          && d.getElementById('entry-revealed').textContent === 'revealed at: ch 2'
          && tabFor(d, 'Cast').getAttribute('aria-selected') === 'true'
          && decodeURIComponent(w.location.search).indexOf('entry=noh') >= 0);
    const back = d.querySelector('#entry-links .entry-link[data-entry="caiman"]');
    if (back) back.click();
    await sleep(10);
    check('cross-links work in both directions',
          d.getElementById('entry-title').textContent === 'Caiman'
          && decodeURIComponent(w.location.search).indexOf('entry=caiman') >= 0);
    // A link is never followed to an id outside this guide.
    d.getElementById('entry-close').click();
    await sleep(5);
    check('closing an entry hides it and clears ?entry= from the address',
          entry.hidden && decodeURIComponent(w.location.search).indexOf('entry=') < 0);
    w.close();
  }

  // 4. The story-to-story switcher lists media subjects only and navigates.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    const sel = d.getElementById('story-switch');
    const opts = Array.from(sel.querySelectorAll('option')).map((o) => o.value);
    check('the switcher lists media subjects only, labelled with their medium',
          opts.join('|') === '|media/Story-Manga|media/Story-Anime'
          && /Story Manga \u2014 manga/.test(sel.querySelector('option[value="media/Story-Manga"]').textContent)
          && /Story Anime \u2014 anime/.test(sel.querySelector('option[value="media/Story-Anime"]').textContent)
          && sel.value === 'media/Story-Manga' && !sel.disabled);
    sel.value = OTHER;
    sel.dispatchEvent(new w.Event('change'));
    await sleep(10);
    check('choosing another story opens its Story page',
          w.__went.length === 1
          && w.__went[0] === '/story?subject=' + encodeURIComponent(OTHER));
    w.close();
  }

  // 5. Deep link ?entry=<id> opens that entry in its section; unknown says so.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT) + '&entry=flood-night');
    const d = w.document;
    await sleep(40);
    check('a deep link opens that entry and selects its section',
          !d.getElementById('story-entry').hidden
          && d.getElementById('entry-title').textContent === 'The Night of the Flood'
          && d.getElementById('entry-revealed').textContent === 'revealed at: ch 2'
          && tabFor(d, 'Timeline').getAttribute('aria-selected') === 'true'
          && rows(d).length === 1
          && rows(d)[0].getAttribute('data-entry') === 'flood-night');
    w.close();

    const bad = mount('?subject=' + encodeURIComponent(SUBJECT) + '&entry=not-yet');
    const bd = bad.document;
    await sleep(40);
    check('a deep link to an entry ahead of the guide says it is not in the guide yet',
          bd.getElementById('story-entry').hidden
          && !bd.getElementById('story-said').hidden
          && bd.getElementById('story-said').textContent
            === 'That entry is not in the guide yet.');
    bad.close();
  }

  // 6. Every value is data: HTML in a title, alias or body is never markup.
  {
    const w = mount('?subject=' + encodeURIComponent(SUBJECT));
    const d = w.document;
    await sleep(40);
    rows(d).filter((r) => r.getAttribute('data-entry') === 'noh')[0].click();
    await sleep(10);
    check('a malicious title, alias and body are drawn as literal text',
          d.getElementById('entry-title').textContent
            === 'Nikaido <img src=x onerror="window.__pwned=1">'
          && d.getElementById('entry-aliases').textContent === 'also: Gyoza <b>fan</b>'
          && d.getElementById('entry-body').textContent
            === '<script>window.__pwned=1</script>Led the En family.'
          && rows(d).some((r) => /Gyoza <b>fan<\/b>/.test(r.textContent)));
    check('no HTML from a guide entry became an element, and nothing ran',
          !d.querySelector('#story img, #story b, #story script')
          && w.__pwned === undefined);
    w.close();
  }

  // 7. A valid guide id that collides with an Object.prototype property is
  //    still an entry, listed and openable by deep link.
  {
    const proto = {
      ok: true,
      subject: { id: 'media/Proto-Manga', name: 'Proto Manga', slug: 'Proto-Manga',
                 medium: 'manga', positions: ['ch 1'], current: 'ch 1' },
      sections: SECTIONS,
      guide: { sections: Object.fromEntries(SECTIONS.map((sec) => [sec, sec === 'Cast' ? [
        { id: 'constructor', title: 'Constructor', aliases: [], body: 'Not dropped.',
          revealed_at: 'ch 1', links: [] },
        { id: 'caiman', title: 'Caiman', aliases: [], body: 'Links out.',
          revealed_at: 'ch 1', links: ['constructor'] }
      ] : []])) },
      entries: [
        { id: 'constructor', title: 'Constructor', aliases: [], body: 'Not dropped.',
          revealed_at: 'ch 1', links: [], section: 'Cast' },
        { id: 'caiman', title: 'Caiman', aliases: [], body: 'Links out.',
          revealed_at: 'ch 1', links: ['constructor'], section: 'Cast' }
      ]
    };
    const w = mount('?subject=media%2FProto-Manga&entry=constructor', proto);
    const d = w.document;
    await sleep(40);
    check('an entry id colliding with Object.prototype is listed and opens by deep link',
          rows(d).length === 2
          && rows(d).some((r) => r.getAttribute('data-entry') === 'constructor')
          && !d.getElementById('story-entry').hidden
          && d.getElementById('entry-title').textContent === 'Constructor'
          && d.getElementById('story-said').hidden);
    w.close();
  }

  // 8. A disposable empty-guide fixture: the page shows its title, medium
  //    badge, both empty guide states and the empty-map state.
  {
    const empty = {
      ok: true,
      subject: {
        id: 'media/Story-Empty', name: 'Story-Empty', slug: 'Story-Empty',
        medium: 'manga', positions: [], current: ''
      },
      sections: SECTIONS,
      guide: { sections: Object.fromEntries(SECTIONS.map((sec) => [sec, []])) },
      entries: []
    };
    const w = mount('?subject=media%2FStory-Empty', empty);
    const d = w.document;
    await sleep(40);
    check('an empty media subject opens with its medium badge',
          d.getElementById('story-title').textContent === 'Story-Empty'
          && d.getElementById('story-medium').textContent === 'manga'
          && !d.getElementById('story-medium').hidden);
    check('an empty guide shows the no-position and no-entries states',
          !d.getElementById('story-progress-none').hidden
          && d.getElementById('story-progress-none').textContent === 'No position recorded yet.'
          && d.querySelectorAll('#story-progress .trail-pos').length === 0
          && rows(d).length === 0
          && !d.getElementById('story-list-none').hidden
          && d.getElementById('story-list-none').textContent === 'No entries yet.'
          && d.getElementById('story-entry').hidden);
    check('the map surface is the first section and shows its empty state with the widget',
          d.querySelectorAll('main > section')[0].id === 'story-map-section'
          && !d.getElementById('map-none').hidden
          && /No map yet/.test(d.getElementById('map-none').textContent)
          && !!d.getElementById('map-input-book')
          && !!d.getElementById('map-input-event')
          && !!d.getElementById('map-progress-form'));
    w.close();
  }

  console.log(errors.length ? '\n' + errors.length + ' FAILURES'
                            : '\nthe Story page shows the guide, searches it, links it and stays safe');
  process.exit(errors.length ? 1 : 0);
})();
