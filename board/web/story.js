/* ==========================================================================
   story.js -- one media subject's Story page.

   GET /story.json?subject=<id> feeds the title, medium, recorded position
   trail, the six fixed guide sections and their entries. All guide and
   subject text is data: it is drawn with textContent/createElement and never
   as HTML. Cross-links only follow entry ids validated against this subject's
   own guide; arbitrary URLs are never rendered. Deep links are
   ?subject=<id>&entry=<entry-id>, kept in the address bar with history.
   ========================================================================== */

(function () {
"use strict";

function $(id) { return document.getElementById(id); }

var SECTIONS = ["Cast", "Places and factions", "Terms", "Timeline",
                "Open questions", "Previously"];
var ID_RE = /^[a-z0-9][a-z0-9-]{0,79}$/;

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function enc(s) { return encodeURIComponent(s); }

function isEntryId(id) {
  return typeof id === "string" && ID_RE.test(id);
}

var els = {
  title: $("story-title"),
  medium: $("story-medium"),
  said: $("story-said"),
  progress: $("story-progress"),
  progressNone: $("story-progress-none"),
  tabs: $("story-tabs"),
  find: $("story-find"),
  list: $("story-list"),
  listNone: $("story-list-none"),
  entry: $("story-entry"),
  entryTitle: $("entry-title"),
  entryAliases: $("entry-aliases"),
  entryRevealed: $("entry-revealed"),
  entryBody: $("entry-body"),
  entryLinks: $("entry-links"),
  entryClose: $("entry-close"),
  switcher: $("story-switch"),
  reload: $("story-reload"),
  mapSection: $("story-map-section"),
  mapError: $("map-error"),
  mapNone: $("map-none"),
  mapBooks: $("map-books"),
  mapBook: $("map-book"),
  mapBookTitle: $("map-book-title"),
  mapBookState: $("map-book-state"),
  mapChapters: $("map-chapters"),
  mapBookFuture: $("map-book-future"),
  mapChapter: $("map-chapter"),
  mapChapterBack: $("map-chapter-back"),
  mapChapterTitle: $("map-chapter-title"),
  mapChapterState: $("map-chapter-state"),
  mapGraph: $("map-graph"),
  mapGraphNone: $("map-graph-none"),
  mapConnections: $("map-connections"),
  mapConnectionExplain: $("map-connection-explain"),
  mapConnectionNames: $("map-connection-names"),
  mapConnectionText: $("map-connection-text"),
  mapConnectionPoint: $("map-connection-point"),
  mapSummary: $("map-summary"),
  mapSummaryNone: $("map-summary-none"),
  askBubble: $("map-ask-bubble"),
  askPanel: $("map-ask-panel"),
  askTitle: $("map-ask-title"),
  askClose: $("map-ask-close"),
  askLog: $("map-ask-log"),
  askStatus: $("map-ask-status"),
  askError: $("map-ask-error"),
  askForm: $("map-ask-form"),
  askInput: $("map-ask-input"),
  askSend: $("map-ask-send"),
  mapProgressForm: $("map-progress-form"),
  mapBookInput: $("map-input-book"),
  mapEventInput: $("map-input-event"),
  mapProgressError: $("map-progress-error"),
  mapProgressSubmit: $("map-progress-submit"),
  mapBuildStatus: $("map-build-status"),
  mapBuildMessage: $("map-build-message"),
  mapBuildProgress: $("map-build-progress"),
  mapBuildError: $("map-build-error"),
  mapBuildQuestionWrap: $("map-build-question-wrap"),
  mapBuildQuestion: $("map-build-question"),
  mapClarifyInput: $("map-input-clarification"),
  mapClarifySubmit: $("map-build-clarify-submit"),
  mapBuildRetry: $("map-build-retry")
};

var params;
try { params = new URLSearchParams(location.search || ""); }
catch (e) { params = { get: function () { return ""; } }; }

var SUBJECT = params.get("subject") || "";
var WANT_ENTRY = params.get("entry") || "";

var state = {
  subject: null,
  positions: [],
  current: "",
  sections: SECTIONS.slice(),
  entries: [],
  byId: {},
  section: SECTIONS[0],
  query: "",
  selected: ""
};

function go(url) { window.location.href = url; }

/* Every focus this page gives a field goes through keyguard.js, which refuses
   it after an Apple Pencil touch. Where keyguard.js did not load, a plain
   focus. */
function focusField(el) {
  if (!el || typeof el.focus !== "function") return false;
  if (window.KeyGuard) return window.KeyGuard.focus(el);
  el.focus();
  return document.activeElement === el;
}

function say(text) {
  if (!els.said) return;
  els.said.hidden = !text;
  els.said.textContent = text || "";
}

/* ------------------------------------------------------------- address */
function storyUrl(entryId) {
  var id = (state.subject && state.subject.id) || SUBJECT;
  var url = "/story?subject=" + enc(id);
  if (entryId && isEntryId(entryId)) url += "&entry=" + enc(entryId);
  return url;
}

function setUrl(entryId, push) {
  if (!window.history || !window.history.pushState) return;
  try {
    window.history.pushState({ entry: entryId || "" }, "", storyUrl(entryId));
  } catch (e) { /* keep the page working without history */ }
}

/* ------------------------------------------------------------- normalize */
function normStrings(list) {
  if (!Array.isArray(list)) return [];
  return list.filter(function (x) { return typeof x === "string" && x.trim(); })
             .map(function (x) { return x.trim(); });
}

function normEntry(raw, fallbackSection, sections) {
  if (!raw || typeof raw !== "object") return null;
  var id = typeof raw.id === "string" ? raw.id : "";
  if (!ID_RE.test(id)) return null;
  var title = typeof raw.title === "string" && raw.title.trim()
    ? raw.title.trim() : id;
  var aliases = normStrings(raw.aliases);
  var body = typeof raw.body === "string" ? raw.body : "";
  var revealed = typeof raw.revealed_at === "string" ? raw.revealed_at : "";
  var links = Array.isArray(raw.links)
    ? raw.links.filter(isEntryId) : [];
  var section = typeof raw.section === "string" && raw.section
    ? raw.section : (fallbackSection || "");
  if (sections.indexOf(section) < 0) section = sections[0] || "";
  return { id: id, title: title, aliases: aliases, body: body,
           revealed_at: revealed, links: links, section: section };
}

function apply(got) {
  got = got || {};
  var subj = got.subject || {};
  var positions = normStrings(subj.positions);
  var current = typeof subj.current === "string" && subj.current
    ? subj.current.trim() : "";
  if (!current && positions.length) current = positions[positions.length - 1];
  if (current && positions.indexOf(current) < 0) positions = positions.concat([current]);

  var sections = [];
  (Array.isArray(got.sections) ? got.sections : []).forEach(function (s) {
    if (typeof s === "string" && s && sections.indexOf(s) < 0) sections.push(s);
  });
  if (!sections.length) sections = SECTIONS.slice();
  SECTIONS.forEach(function (s) { if (sections.indexOf(s) < 0) sections.push(s); });

  state.subject = {
    id: (typeof subj.id === "string" && subj.id) || SUBJECT,
    name: (typeof subj.name === "string" && subj.name)
      || (typeof subj.slug === "string" && subj.slug) || SUBJECT,
    slug: typeof subj.slug === "string" ? subj.slug : "",
    medium: typeof subj.medium === "string" ? subj.medium : ""
  };
  state.positions = positions;
  state.current = current;
  state.sections = sections;

  var rawEntries = [];
  if (Array.isArray(got.entries) && got.entries.length) {
    rawEntries = got.entries.map(function (e) {
      return { raw: e, section: e && e.section ? e.section : "" };
    });
  } else if (got.guide && got.guide.sections
             && typeof got.guide.sections === "object") {
    sections.forEach(function (sec) {
      var list = got.guide.sections[sec];
      if (!Array.isArray(list)) return;
      list.forEach(function (e) { rawEntries.push({ raw: e, section: sec }); });
    });
  }

  var seen = Object.create(null);
  var entries = [];
  rawEntries.forEach(function (pair) {
    var e = normEntry(pair.raw, pair.section || "", sections);
    if (!e || seen[e.id]) return;
    seen[e.id] = true;
    entries.push(e);
  });
  var byId = Object.create(null);
  entries.forEach(function (e) { byId[e.id] = e; });
  entries.forEach(function (e) {
    e.links = e.links.filter(function (id) {
      return id !== e.id && Object.prototype.hasOwnProperty.call(byId, id);
    });
  });
  state.entries = entries;
  state.byId = byId;

  var firstWithEntries = "";
  sections.forEach(function (sec) {
    if (!firstWithEntries && entries.some(function (e) { return e.section === sec; })) {
      firstWithEntries = sec;
    }
  });
  state.section = firstWithEntries || sections[0] || "";
}

/* ------------------------------------------------------------- painting */
function paintHead() {
  var subj = state.subject;
  if (!subj) return;
  if (els.title) els.title.textContent = subj.name;
  if (els.medium) {
    els.medium.textContent = subj.medium || "";
    els.medium.hidden = !subj.medium;
  }
  document.title = subj.name + (subj.medium ? " (" + subj.medium + ")" : "") + " · Story";
}

var svgNS = "http://www.w3.org/2000/svg";
var TRAIL_TILE_MIN = 132;
var TRAIL_TILE_GAP = 22;

function svgEl(tag, cls) {
  var e = document.createElementNS(svgNS, tag);
  if (cls) e.setAttribute("class", cls);
  return e;
}

function pawnSvg() {
  var svg = svgEl("svg", "trail-pawn");
  svg.setAttribute("viewBox", "0 0 24 34");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  var head = svgEl("circle", "trail-pawn-body");
  head.setAttribute("cx", "12");
  head.setAttribute("cy", "7");
  head.setAttribute("r", "5");
  var body = svgEl("path", "trail-pawn-body");
  body.setAttribute("d", "M12 11.5 C8 11.5 6 15 6 19 L4 30 C4 31.5 5 32.5 6 32.5 L18 32.5 C19 32.5 20 31.5 20 30 L18 19 C18 15 16 11.5 12 11.5 Z");
  svg.appendChild(head);
  svg.appendChild(body);
  return svg;
}

function trailBoard() {
  return els.progress ? els.progress.querySelector(".trail-board") : null;
}

function trailCols(board) {
  var stops = board.querySelectorAll(".trail-stop").length;
  if (!stops) return 1;
  var width = els.progress.clientWidth || 0;
  if (!width && els.progress.getBoundingClientRect) {
    width = els.progress.getBoundingClientRect().width || 0;
  }
  if (!width) return Math.min(stops, 3);
  var fit = Math.floor((width + TRAIL_TILE_GAP) / (TRAIL_TILE_MIN + TRAIL_TILE_GAP));
  return Math.max(1, Math.min(stops, fit));
}

function edgePoint(a, b) {
  var dx = b.x - a.x, dy = b.y - a.y;
  var len = Math.sqrt(dx * dx + dy * dy);
  if (!len) return { x: a.x, y: a.y };
  var ux = dx / len, uy = dy / len;
  var tx = ux ? (a.w / 2 + 9) / Math.abs(ux) : Infinity;
  var ty = uy ? (a.h / 2 + 9) / Math.abs(uy) : Infinity;
  var t = Math.min(tx, ty);
  return { x: a.x + ux * t, y: a.y + uy * t };
}

function drawTrailRoad(board, stops) {
  var old = board.querySelector(".trail-road");
  if (old) old.parentNode.removeChild(old);
  var svg = svgEl("svg", "trail-road");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  var defs = svgEl("defs");
  var marker = svgEl("marker", "trail-arrow");
  marker.setAttribute("id", "trail-road-arrow");
  marker.setAttribute("viewBox", "0 0 10 10");
  marker.setAttribute("refX", "7");
  marker.setAttribute("refY", "5");
  marker.setAttribute("markerWidth", "5");
  marker.setAttribute("markerHeight", "5");
  marker.setAttribute("orient", "auto");
  var head = svgEl("path", "trail-arrow-head");
  head.setAttribute("d", "M 0 0 L 10 5 L 0 10 Z");
  marker.appendChild(head);
  defs.appendChild(marker);
  svg.appendChild(defs);
  var br = board.getBoundingClientRect ? board.getBoundingClientRect() : null;
  if (!br || !br.width || !br.height) {
    board.insertBefore(svg, board.firstChild);
    return;
  }
  svg.setAttribute("viewBox", "0 0 " + br.width + " " + br.height);
  var rects = stops.map(function (s) { return s.getBoundingClientRect(); });
  function center(r) {
    return {
      x: r.left - br.left + r.width / 2,
      y: r.top - br.top + r.height / 2,
      w: r.width, h: r.height
    };
  }
  for (var i = 0; i + 1 < stops.length; i++) {
    var a = center(rects[i]), b = center(rects[i + 1]);
    var p1 = edgePoint(a, b), p2 = edgePoint(b, a);
    var dx = p2.x - p1.x, dy = p2.y - p1.y;
    var c1x, c1y, c2x, c2y;
    if (Math.abs(dx) >= Math.abs(dy)) {
      c1x = p1.x + dx * 0.45; c1y = p1.y;
      c2x = p2.x - dx * 0.45; c2y = p2.y;
    } else {
      c1x = p1.x; c1y = p1.y + dy * 0.45;
      c2x = p2.x; c2y = p2.y - dy * 0.45;
    }
    var path = svgEl("path", "trail-road-line");
    path.setAttribute("d", "M " + p1.x.toFixed(1) + " " + p1.y.toFixed(1) +
      " C " + c1x.toFixed(1) + " " + c1y.toFixed(1) + " " +
      c2x.toFixed(1) + " " + c2y.toFixed(1) + " " +
      p2.x.toFixed(1) + " " + p2.y.toFixed(1));
    path.setAttribute("marker-end", "url(#trail-road-arrow)");
    svg.appendChild(path);
  }
  board.insertBefore(svg, board.firstChild);
}

function layoutTrail() {
  var board = trailBoard();
  if (!board) return;
  var stops = Array.prototype.slice.call(board.querySelectorAll(".trail-stop"));
  if (!stops.length) return;
  var cols = trailCols(board);
  board.style.gridTemplateColumns = "repeat(" + cols + ", minmax(0, 1fr))";
  stops.forEach(function (stop, i) {
    var row = Math.floor(i / cols);
    var col = i % cols;
    if (row % 2 === 1) col = cols - 1 - col;
    stop.style.gridRow = String(row + 1);
    stop.style.gridColumn = String(col + 1);
  });
  drawTrailRoad(board, stops);
}

function paintProgress() {
  if (!els.progress) return;
  els.progress.textContent = "";
  var pos = state.positions;
  if (!pos.length) {
    if (els.progressNone) els.progressNone.hidden = false;
    return;
  }
  if (els.progressNone) els.progressNone.hidden = true;
  var board = el("ol", "trail-board");
  board.setAttribute("aria-label", "the path so far");
  pos.forEach(function (p, i) {
    var last = i === pos.length - 1;
    var isCurrent = last && (p === state.current || !state.current);
    var li = el("li", "trail-stop" + (isCurrent ? " current" : last ? "" : " done"));
    if (!i) li.classList.add("start");
    if (isCurrent) li.setAttribute("aria-current", "true");
    var num = el("span", "trail-num", String(i + 1));
    num.setAttribute("aria-hidden", "true");
    var label = el("span", "trail-pos" + (isCurrent ? " current" : ""), p);
    if (isCurrent) label.setAttribute("aria-current", "true");
    label.setAttribute("data-pos", p);
    li.appendChild(num);
    li.appendChild(label);
    if (isCurrent) li.appendChild(pawnSvg());
    board.appendChild(li);
  });
  els.progress.appendChild(board);
  layoutTrail();
}

function paintTabs() {
  if (!els.tabs) return;
  els.tabs.textContent = "";
  state.sections.forEach(function (sec) {
    var b = el("button", "story-tab" + (sec === state.section ? " on" : ""), sec);
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("data-section", sec);
    b.setAttribute("aria-selected", sec === state.section ? "true" : "false");
    b.onclick = function () {
      state.section = sec;
      state.query = "";
      if (els.find) els.find.value = "";
      paintTabs();
      paintList();
    };
    els.tabs.appendChild(b);
  });
}

function entryMatches(e, q) {
  if (!q) return true;
  var names = [e.title].concat(e.aliases);
  return names.some(function (v) {
    return v && String(v).toLowerCase().indexOf(q) >= 0;
  });
}

function paintList() {
  if (!els.list) return;
  els.list.textContent = "";
  var q = String(state.query || "").trim().toLowerCase();
  var out = state.entries.filter(function (e) {
    if (q) return entryMatches(e, q);
    return e.section === state.section;
  });
  out.forEach(function (e) {
    var cls = "row entry-row" + (state.selected === e.id ? " selected" : "");
    var b = el("button", cls);
    b.type = "button";
    b.setAttribute("data-entry", e.id);
    b.setAttribute("data-section", e.section);
    var top = el("span", "row-top");
    top.appendChild(el("span", "row-name", e.title));
    if (q) top.appendChild(el("span", "entry-section", e.section));
    b.appendChild(top);
    if (e.aliases.length) {
      b.appendChild(el("span", "row-sub", "also: " + e.aliases.join(", ")));
    }
    b.onclick = function () { selectEntry(e.id, true); };
    els.list.appendChild(b);
  });
  if (!els.listNone) return;
  if (q) {
    els.listNone.textContent = "No entry matches.";
    els.listNone.hidden = out.length > 0;
  } else if (!state.entries.length) {
    els.listNone.textContent = "No entries yet.";
    els.listNone.hidden = false;
  } else if (!out.length) {
    els.listNone.textContent = "No entries in this section yet.";
    els.listNone.hidden = false;
  } else {
    els.listNone.hidden = true;
  }
}

function paintEntry() {
  if (!els.entry) return;
  var e = state.selected ? state.byId[state.selected] : null;
  if (!e) {
    els.entry.hidden = true;
    return;
  }
  els.entry.hidden = false;
  if (els.entryTitle) els.entryTitle.textContent = e.title;
  if (els.entryAliases) {
    els.entryAliases.textContent = e.aliases.length
      ? "also: " + e.aliases.join(", ") : "";
    els.entryAliases.hidden = !e.aliases.length;
  }
  if (els.entryRevealed) {
    els.entryRevealed.textContent = e.revealed_at
      ? "revealed at: " + e.revealed_at : "";
    els.entryRevealed.hidden = !e.revealed_at;
  }
  if (els.entryBody) {
    els.entryBody.textContent = e.body || "";
    els.entryBody.hidden = !e.body;
  }
  if (els.entryLinks) {
    els.entryLinks.textContent = "";
    var linked = e.links.filter(function (id) {
      return Object.prototype.hasOwnProperty.call(state.byId, id);
    });
    if (linked.length) {
      els.entryLinks.hidden = false;
      els.entryLinks.appendChild(el("p", "entry-links-head", "Related"));
      var row = el("div", "entry-link-row");
      linked.forEach(function (id) {
        var target = state.byId[id];
        var b = el("button", "entry-link", target.title || id);
        b.type = "button";
        b.setAttribute("data-entry", id);
        b.onclick = function () { selectEntry(id, true); };
        row.appendChild(b);
      });
      els.entryLinks.appendChild(row);
    } else {
      els.entryLinks.hidden = true;
    }
  }
}

/* Select one entry by a validated id. Updates the active section, the list
   highlight, the detail panel and (when `push`) the address bar. */
function selectEntry(id, push) {
  if (!isEntryId(id) || !Object.prototype.hasOwnProperty.call(state.byId, id)) {
    return false;
  }
  state.selected = id;
  var e = state.byId[id];
  if (e.section && state.sections.indexOf(e.section) >= 0) {
    state.section = e.section;
  }
  paintTabs();
  paintList();
  paintEntry();
  if (push) setUrl(id, true);
  try {
    if (els.entry && typeof els.entry.scrollIntoView === "function") {
      els.entry.scrollIntoView({ block: "nearest" });
    }
  } catch (err) { /* no scrolling here */ }
  return true;
}

function clearSelected(push) {
  state.selected = "";
  paintList();
  paintEntry();
  if (push) setUrl("", true);
}

/* ==========================================================================
   The Story map: outer book path, inner chapter path, chapter graph,
   summary, transient chapter-scoped ask bubble and the advance-map widget.

   Every string from the map payload, the build status, the ask answer or the
   owner is data drawn with textContent/createElement/createElementNS. Ids are
   validated before addressing books, chapters, characters or connections, and
   id maps have no prototype. The ask conversation lives only in `ask.messages`
   and the open panel's DOM; closing discards both at once.
   ========================================================================== */

var mapState = {
  seq: 0,
  error: "",
  subject: null,
  books: [],
  booksById: Object.create(null),
  chapterById: Object.create(null),
  selectedBook: "",
  chapter: null,
  activeNode: "",
  activeConnection: ""
};

var chapterUi = {
  nodes: Object.create(null),
  edges: Object.create(null),
  chips: Object.create(null),
  names: Object.create(null),
  chars: [],
  conns: []
};

var ask = { open: false, chapter: "", messages: [], busy: false, token: 0 };

var buildState = {
  status: null,
  submitted: { book: "", event: "", clarification: "" },
  pollTimer: null,
  readSeq: 0,
  token: 0,
  posting: false,
  wasActive: false,
  doneHandled: false
};

function mapStr(v) { return typeof v === "string" ? v : ""; }

function mapText(v, fallback) {
  return typeof v === "string" && v.trim() ? v : fallback;
}

function isMapId(id) {
  return typeof id === "string" && ID_RE.test(id)
    && id !== "__proto__" && id !== "constructor" && id !== "prototype";
}

function mapHas(obj, id) {
  return Object.prototype.hasOwnProperty.call(obj, id);
}

function clearChapterUi() {
  chapterUi.nodes = Object.create(null);
  chapterUi.edges = Object.create(null);
  chapterUi.chips = Object.create(null);
  chapterUi.names = Object.create(null);
  chapterUi.chars = [];
  chapterUi.conns = [];
}

/* ------------------------------------------------------------- map data */
function normSummary(raw) {
  if (!Array.isArray(raw)) return [];
  var out = [];
  raw.forEach(function (b) {
    if (typeof b === "string") {
      out.push({ text: b, revealed_at: "" });
      return;
    }
    if (!b || typeof b !== "object" || typeof b.text !== "string") return;
    out.push({ text: b.text, revealed_at: mapStr(b.revealed_at) });
  });
  return out;
}

function normGraph(raw) {
  var chars = [];
  var byId = Object.create(null);
  var rawChars = raw && Array.isArray(raw.characters) ? raw.characters : [];
  rawChars.forEach(function (c) {
    if (!c || typeof c !== "object") return;
    var id = c.id;
    if (!isMapId(id) || mapHas(byId, id)) return;
    var name = mapText(c.name, id);
    var aliases = [];
    if (Array.isArray(c.aliases)) {
      c.aliases.forEach(function (a) {
        if (typeof a === "string" && a.trim()) aliases.push(a);
      });
    }
    var rec = {
      id: id, name: name, aliases: aliases,
      first_known: mapStr(c.first_known)
    };
    chars.push(rec);
    byId[id] = rec;
  });
  var conns = [];
  var seenConn = Object.create(null);
  var rawConns = raw && Array.isArray(raw.connections) ? raw.connections : [];
  rawConns.forEach(function (c) {
    if (!c || typeof c !== "object") return;
    var id = c.id;
    if (!isMapId(id) || mapHas(seenConn, id)) return;
    var between = c.between;
    if (!Array.isArray(between) || between.length !== 2) return;
    var a = between[0], b = between[1];
    if (!isMapId(a) || !isMapId(b) || a === b) return;
    if (!mapHas(byId, a) || !mapHas(byId, b)) return;
    seenConn[id] = true;
    conns.push({
      id: id, between: [a, b],
      explanation: mapStr(c.explanation),
      first_known: mapStr(c.first_known)
    });
  });
  return { characters: chars, connections: conns };
}

function normMapChapter(raw, seenChapter) {
  if (!raw || typeof raw !== "object") return null;
  var id = raw.id;
  if (!isMapId(id) || mapHas(seenChapter, id)) return null;
  seenChapter[id] = true;
  return {
    id: id,
    title: mapText(raw.title, id),
    revealed_at: mapStr(raw.revealed_at),
    summary: normSummary(raw.summary),
    graph: normGraph(raw.graph)
  };
}

function normMap(got) {
  got = got || {};
  var subj = got.subject && typeof got.subject === "object" ? got.subject : {};
  var subject = {
    id: mapText(subj.id, SUBJECT),
    name: mapText(subj.name, mapText(subj.slug, SUBJECT)),
    slug: mapStr(subj.slug),
    medium: mapStr(subj.medium),
    positions: normStrings(subj.positions),
    current: mapStr(subj.current)
  };
  var seenBook = Object.create(null);
  var seenChapter = Object.create(null);
  var books = [];
  (Array.isArray(got.books) ? got.books : []).forEach(function (rb) {
    if (!rb || typeof rb !== "object") return;
    var id = rb.id;
    if (!isMapId(id) || mapHas(seenBook, id)) return;
    seenBook[id] = true;
    var state = rb.state === "finished" || rb.state === "current"
      || rb.state === "future" ? rb.state
      : (rb.revealed_at == null ? "future" : "finished");
    var book = {
      id: id, title: mapText(rb.title, id), state: state,
      revealed_at: mapStr(rb.revealed_at), chapters: []
    };
    if (state !== "future" && Array.isArray(rb.chapters)) {
      rb.chapters.forEach(function (rc) {
        var ch = normMapChapter(rc, seenChapter);
        if (ch) book.chapters.push(ch);
      });
    }
    books.push(book);
  });
  return { subject: subject, books: books };
}

function applyMap(got) {
  var norm = normMap(got);
  var booksById = Object.create(null);
  var chapterById = Object.create(null);
  norm.books.forEach(function (b) {
    booksById[b.id] = b;
    b.chapters.forEach(function (ch) {
      ch.bookId = b.id;
      chapterById[ch.id] = ch;
    });
  });
  mapState.subject = norm.subject;
  mapState.books = norm.books;
  mapState.booksById = booksById;
  mapState.chapterById = chapterById;
  mapState.error = "";
  var pick = "";
  norm.books.forEach(function (b) { if (!pick && b.state === "current") pick = b.id; });
  if (!pick) {
    for (var i = norm.books.length - 1; i >= 0; i--) {
      if (norm.books[i].state === "finished") { pick = norm.books[i].id; break; }
    }
  }
  if (!pick && norm.books.length) pick = norm.books[0].id;
  mapState.selectedBook = pick;
  mapState.chapter = null;
  mapState.activeNode = "";
  mapState.activeConnection = "";
  clearChapterUi();
  discardAsk();
}

/* ------------------------------------------------------------- map paint */
function stateWord(state) {
  if (state === "finished") return "finished";
  if (state === "current") return "current";
  return "not reached yet";
}

function selectedBook() {
  if (mapState.selectedBook
      && mapHas(mapState.booksById, mapState.selectedBook)) {
    return mapState.booksById[mapState.selectedBook];
  }
  return null;
}

function paintBookPath() {
  if (!els.mapBooks) return;
  els.mapBooks.textContent = "";
  if (!mapState.books.length) return;
  var ol = el("ol", "trail-board map-book-path");
  ol.setAttribute("aria-label", "books in this series");
  mapState.books.forEach(function (b, i) {
    var li = el("li", "map-step");
    var btn = el("button", "map-space map-book-space " + b.state);
    btn.type = "button";
    btn.setAttribute("data-book", b.id);
    btn.setAttribute("data-state", b.state);
    btn.setAttribute("aria-pressed",
      b.id === mapState.selectedBook ? "true" : "false");
    if (b.state === "current") btn.setAttribute("aria-current", "true");
    var num = el("span", "map-space-num", String(i + 1));
    num.setAttribute("aria-hidden", "true");
    btn.appendChild(num);
    btn.appendChild(el("span", "map-space-title", b.title));
    btn.appendChild(el("span", "map-space-state", stateWord(b.state)));
    if (b.state === "current") btn.appendChild(pawnSvg());
    btn.onclick = function () { selectBook(b.id); };
    li.appendChild(btn);
    ol.appendChild(li);
  });
  els.mapBooks.appendChild(ol);
}

function paintBookArea() {
  if (!els.mapBook) return;
  var b = selectedBook();
  if (!b || mapState.chapter) {
    els.mapBook.hidden = true;
    return;
  }
  els.mapBook.hidden = false;
  if (els.mapBookTitle) els.mapBookTitle.textContent = b.title;
  if (els.mapBookState) {
    els.mapBookState.textContent = stateWord(b.state);
    els.mapBookState.hidden = false;
  }
  if (els.mapChapters) els.mapChapters.textContent = "";
  if (b.state === "future") {
    if (els.mapBookFuture) {
      els.mapBookFuture.textContent = "Not reached yet.";
      els.mapBookFuture.hidden = false;
    }
    if (els.mapChapters) els.mapChapters.hidden = true;
    return;
  }
  if (els.mapBookFuture) els.mapBookFuture.hidden = true;
  if (els.mapChapters) els.mapChapters.hidden = false;
  if (!els.mapChapters) return;
  if (!b.chapters.length) {
    els.mapChapters.appendChild(el("p", "hint", "No chapters known yet."));
    return;
  }
  var ol = el("ol", "trail-board map-chapter-path");
  ol.setAttribute("aria-label", "chapters in this book");
  b.chapters.forEach(function (ch, i) {
    var currentCh = b.state === "current" && i === b.chapters.length - 1;
    var btn = el("button",
      "map-space map-chapter-space " + (currentCh ? "current" : "done"));
    btn.type = "button";
    btn.setAttribute("data-chapter", ch.id);
    btn.setAttribute("data-state", currentCh ? "current" : "finished");
    if (currentCh) btn.setAttribute("aria-current", "true");
    var num = el("span", "map-space-num", String(i + 1));
    num.setAttribute("aria-hidden", "true");
    btn.appendChild(num);
    btn.appendChild(el("span", "map-space-title", ch.title));
    btn.appendChild(el("span", "map-space-state",
      currentCh ? "current" : "finished"));
    if (currentCh) btn.appendChild(pawnSvg());
    btn.onclick = function () { openChapter(ch.id); };
    var li = el("li", "map-step");
    li.appendChild(btn);
    ol.appendChild(li);
  });
  els.mapChapters.appendChild(ol);
}

function paintMap() {
  if (!els.mapSection) return;
  if (mapState.error) {
    if (els.mapError) {
      els.mapError.textContent = mapState.error;
      els.mapError.hidden = false;
    }
    if (els.mapNone) els.mapNone.hidden = true;
    if (els.mapBooks) els.mapBooks.textContent = "";
    if (els.mapBook) els.mapBook.hidden = true;
    if (els.mapChapter) els.mapChapter.hidden = true;
    discardAsk();
    return;
  }
  if (els.mapError) {
    els.mapError.textContent = "";
    els.mapError.hidden = true;
  }
  if (!mapState.books.length) {
    if (els.mapNone) els.mapNone.hidden = false;
    if (els.mapBooks) els.mapBooks.textContent = "";
    if (els.mapBook) els.mapBook.hidden = true;
    if (els.mapChapter) els.mapChapter.hidden = true;
    discardAsk();
    return;
  }
  if (els.mapNone) els.mapNone.hidden = true;
  paintBookPath();
  paintBookArea();
  paintChapterView();
}

function selectBook(id) {
  if (!isMapId(id) || !mapHas(mapState.booksById, id)) return;
  mapState.selectedBook = id;
  closeChapter();
  paintBookPath();
  paintBookArea();
  paintChapterView();
}

function openChapter(id) {
  if (!isMapId(id) || !mapHas(mapState.chapterById, id)) return;
  var b = selectedBook();
  var ch = mapState.chapterById[id];
  if (!b || !ch || ch.bookId !== b.id || b.state === "future") return;
  discardAsk();
  mapState.chapter = ch;
  mapState.activeNode = "";
  mapState.activeConnection = "";
  clearChapterUi();
  paintBookArea();
  paintChapterView();
  try {
    if (els.mapChapter && typeof els.mapChapter.scrollIntoView === "function") {
      els.mapChapter.scrollIntoView({ block: "nearest" });
    }
  } catch (err) { /* no scrolling here */ }
}

function closeChapter() {
  discardAsk();
  mapState.chapter = null;
  mapState.activeNode = "";
  mapState.activeConnection = "";
  clearChapterUi();
}

function graphPositions(n) {
  var out = [];
  if (!n) return out;
  if (n === 1) { out.push({ x: 500, y: 500 }); return out; }
  if (n === 2) {
    out.push({ x: 270, y: 500 });
    out.push({ x: 730, y: 500 });
    return out;
  }
  var cx = 500, cy = 500, rx = 350, ry = 330;
  for (var i = 0; i < n; i++) {
    var angle = -Math.PI / 2 + (2 * Math.PI * i) / n;
    out.push({ x: cx + rx * Math.cos(angle), y: cy + ry * Math.sin(angle) });
  }
  return out;
}

function connById(id) {
  for (var i = 0; i < chapterUi.conns.length; i++) {
    if (chapterUi.conns[i].id === id) return chapterUi.conns[i];
  }
  return null;
}

function hideConnectionExplain() {
  if (els.mapConnectionExplain) els.mapConnectionExplain.hidden = true;
  if (els.mapConnectionNames) els.mapConnectionNames.textContent = "";
  if (els.mapConnectionText) els.mapConnectionText.textContent = "";
  if (els.mapConnectionPoint) {
    els.mapConnectionPoint.textContent = "";
    els.mapConnectionPoint.hidden = true;
  }
}

function paintConnectionExplain() {
  var conn = mapState.activeConnection
    ? connById(mapState.activeConnection) : null;
  if (!conn) { hideConnectionExplain(); return; }
  var a = chapterUi.names[conn.between[0]];
  var b = chapterUi.names[conn.between[1]];
  if (els.mapConnectionNames) {
    els.mapConnectionNames.textContent =
      (a ? a.name : conn.between[0]) + " — " + (b ? b.name : conn.between[1]);
  }
  if (els.mapConnectionText) {
    els.mapConnectionText.textContent = conn.explanation;
  }
  if (els.mapConnectionPoint) {
    els.mapConnectionPoint.textContent = conn.first_known
      ? "known as of: " + conn.first_known : "";
    els.mapConnectionPoint.hidden = !conn.first_known;
  }
  if (els.mapConnectionExplain) els.mapConnectionExplain.hidden = false;
}

function applyGraphSelection() {
  var activeNode = mapState.activeNode;
  var activeConn = mapState.activeConnection;
  chapterUi.chars.forEach(function (c) {
    var btn = chapterUi.nodes[c.id];
    if (!btn) return;
    btn.classList.remove("active", "endpoint", "dim");
    if (activeNode) {
      if (activeNode === c.id) btn.classList.add("active");
      else btn.classList.add("dim");
    } else if (activeConn) {
      var conn = connById(activeConn);
      if (conn && conn.between.indexOf(c.id) >= 0) btn.classList.add("endpoint");
      else btn.classList.add("dim");
    }
  });
  chapterUi.conns.forEach(function (conn) {
    var line = chapterUi.edges[conn.id];
    var chip = chapterUi.chips[conn.id];
    var incident = !!activeNode && conn.between.indexOf(activeNode) >= 0;
    var cls;
    if (activeConn) {
      cls = activeConn === conn.id ? ["active"] : ["dim"];
    } else if (activeNode) {
      cls = incident ? ["incident"] : ["dim"];
    } else {
      cls = [];
    }
    if (line) {
      line.classList.remove("active", "incident", "dim");
      cls.forEach(function (k) { line.classList.add(k); });
    }
    if (chip) {
      chip.classList.remove("active", "incident", "dim");
      cls.forEach(function (k) { chip.classList.add(k); });
    }
  });
}

function selectCharacter(id) {
  if (!isMapId(id) || !mapHas(chapterUi.nodes, id)) return;
  mapState.activeNode = mapState.activeNode === id ? "" : id;
  mapState.activeConnection = "";
  hideConnectionExplain();
  applyGraphSelection();
}

function selectConnection(id) {
  if (!isMapId(id) || !mapHas(chapterUi.edges, id)) return;
  mapState.activeConnection =
    mapState.activeConnection === id ? "" : id;
  mapState.activeNode = "";
  applyGraphSelection();
  paintConnectionExplain();
}

function paintGraph(ch) {
  clearChapterUi();
  if (!els.mapGraph) return;
  els.mapGraph.textContent = "";
  var graph = ch.graph || { characters: [], connections: [] };
  var chars = graph.characters || [];
  var conns = graph.connections || [];
  chapterUi.chars = chars;
  chapterUi.conns = conns;
  chars.forEach(function (c) { chapterUi.names[c.id] = c; });
  if (els.mapGraphNone) els.mapGraphNone.hidden = chars.length > 0;
  if (!chars.length) {
    if (els.mapConnections) {
      els.mapConnections.textContent = "";
      els.mapConnections.hidden = true;
    }
    hideConnectionExplain();
    return;
  }
  var positions = graphPositions(chars.length);
  var posById = Object.create(null);
  chars.forEach(function (c, i) { posById[c.id] = positions[i]; });

  var svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("class", "map-edges");
  svg.setAttribute("viewBox", "0 0 1000 1000");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  conns.forEach(function (conn) {
    var pa = posById[conn.between[0]];
    var pb = posById[conn.between[1]];
    if (!pa || !pb) return;
    var line = document.createElementNS(svgNS, "line");
    line.setAttribute("class", "map-edge");
    line.setAttribute("x1", pa.x.toFixed(1));
    line.setAttribute("y1", pa.y.toFixed(1));
    line.setAttribute("x2", pb.x.toFixed(1));
    line.setAttribute("y2", pb.y.toFixed(1));
    line.setAttribute("data-connection", conn.id);
    svg.appendChild(line);
    chapterUi.edges[conn.id] = line;
  });
  els.mapGraph.appendChild(svg);

  chars.forEach(function (c, i) {
    var p = positions[i];
    var btn = el("button", "map-node");
    btn.type = "button";
    btn.setAttribute("data-character", c.id);
    btn.style.left = (p.x / 10).toFixed(2) + "%";
    btn.style.top = (p.y / 10).toFixed(2) + "%";
    btn.appendChild(el("span", "map-node-name", c.name));
    if (c.aliases.length) {
      btn.appendChild(el("span", "map-node-alias", c.aliases.join(", ")));
    }
    btn.onclick = function () { selectCharacter(c.id); };
    els.mapGraph.appendChild(btn);
    chapterUi.nodes[c.id] = btn;
  });

  if (els.mapConnections) {
    els.mapConnections.textContent = "";
    if (!conns.length) {
      els.mapConnections.hidden = true;
    } else {
      els.mapConnections.hidden = false;
      conns.forEach(function (conn) {
        var a = chapterUi.names[conn.between[0]];
        var b = chapterUi.names[conn.between[1]];
        var label = (a ? a.name : conn.between[0]) + " — "
          + (b ? b.name : conn.between[1]);
        var chip = el("button", "map-connection", label);
        chip.type = "button";
        chip.setAttribute("data-connection", conn.id);
        chip.onclick = function () { selectConnection(conn.id); };
        els.mapConnections.appendChild(chip);
        chapterUi.chips[conn.id] = chip;
      });
    }
  }
  hideConnectionExplain();
  applyGraphSelection();
}

function paintSummary(ch) {
  if (!els.mapSummary) return;
  els.mapSummary.textContent = "";
  var bullets = ch.summary || [];
  bullets.forEach(function (b) {
    els.mapSummary.appendChild(el("li", "", b.text));
  });
  if (els.mapSummaryNone) els.mapSummaryNone.hidden = bullets.length > 0;
}

function paintChapterView() {
  if (!els.mapChapter) return;
  var ch = mapState.chapter;
  if (!ch) {
    els.mapChapter.hidden = true;
    if (els.mapChapterTitle) els.mapChapterTitle.textContent = "";
    if (els.mapChapterState) {
      els.mapChapterState.textContent = "";
      els.mapChapterState.hidden = true;
    }
    if (els.mapGraph) els.mapGraph.textContent = "";
    if (els.mapGraphNone) els.mapGraphNone.hidden = true;
    if (els.mapConnections) {
      els.mapConnections.textContent = "";
      els.mapConnections.hidden = true;
    }
    if (els.mapSummary) els.mapSummary.textContent = "";
    if (els.mapSummaryNone) els.mapSummaryNone.hidden = true;
    hideConnectionExplain();
    return;
  }
  els.mapChapter.hidden = false;
  var b = mapState.booksById[ch.bookId];
  var isCurrent = !!b && b.state === "current"
    && b.chapters.length > 0
    && b.chapters[b.chapters.length - 1] === ch;
  if (els.mapChapterTitle) els.mapChapterTitle.textContent = ch.title;
  if (els.mapChapterState) {
    els.mapChapterState.textContent = isCurrent ? "still being read" : "finished";
    els.mapChapterState.hidden = false;
  }
  paintGraph(ch);
  paintSummary(ch);
}

function loadMap() {
  if (!SUBJECT) return;
  var seq = ++mapState.seq;
  fetch("/map.json?subject=" + enc(SUBJECT),
        { credentials: "same-origin", cache: "no-store" })
    .then(function (r) {
      if (r.status && r.status >= 400) {
        throw new Error("the map answered " + r.status);
      }
      return r.json().catch(function () {
        throw new Error("the map was not JSON");
      });
    })
    .then(function (got) {
      if (seq !== mapState.seq) return;
      if (!got || got.ok === false) {
        throw new Error((got && (got.error || got.detail))
          || "the map did not come");
      }
      applyMap(got);
      paintMap();
    })
    .catch(function (e) {
      if (seq !== mapState.seq) return;
      mapState.error = (e && e.message) || "The map did not come.";
      paintMap();
    });
}

/* ------------------------------------------------------------- ask bubble */
function setAskStatus(text) {
  if (!els.askStatus) return;
  els.askStatus.textContent = text || "";
  els.askStatus.hidden = !text;
}

function showAskError(text) {
  if (!els.askError) return;
  els.askError.textContent = text || "";
  els.askError.hidden = !text;
}

function setAskBusy(busy) {
  ask.busy = !!busy;
  if (els.askInput) els.askInput.disabled = !!busy;
  if (els.askSend) els.askSend.disabled = !!busy;
}

function appendAskMessage(role, text, refused) {
  if (!els.askLog) return;
  var cls = "map-ask-msg "
    + (role === "user" ? "map-ask-user" : "map-ask-answer");
  if (refused) cls += " map-ask-refused";
  els.askLog.appendChild(el("div", cls, text));
}

function discardAsk() {
  ask.token += 1;
  ask.open = false;
  ask.chapter = "";
  ask.messages = [];
  ask.busy = false;
  if (els.askPanel) els.askPanel.hidden = true;
  if (els.askLog) els.askLog.textContent = "";
  if (els.askTitle) els.askTitle.textContent = "";
  if (els.askInput) {
    els.askInput.value = "";
    els.askInput.disabled = false;
  }
  if (els.askSend) els.askSend.disabled = false;
  if (els.askError) {
    els.askError.textContent = "";
    els.askError.hidden = true;
  }
  setAskStatus("");
  if (els.askBubble) els.askBubble.setAttribute("aria-expanded", "false");
}

function openAsk() {
  if (!mapState.chapter) return;
  ask.token += 1;
  ask.open = true;
  ask.busy = false;
  ask.chapter = mapState.chapter.id;
  ask.messages = [];
  if (els.askPanel) els.askPanel.hidden = false;
  if (els.askTitle) els.askTitle.textContent = "Ask about " + mapState.chapter.title;
  if (els.askLog) els.askLog.textContent = "";
  if (els.askInput) {
    els.askInput.value = "";
    els.askInput.disabled = false;
  }
  if (els.askSend) els.askSend.disabled = false;
  if (els.askError) {
    els.askError.textContent = "";
    els.askError.hidden = true;
  }
  setAskStatus("");
  if (els.askBubble) els.askBubble.setAttribute("aria-expanded", "true");
  focusField(els.askInput);
}

function closeAsk() {
  discardAsk();
}

function submitAsk() {
  if (!ask.open || ask.busy || !mapState.chapter) return;
  if (ask.chapter !== mapState.chapter.id) openAsk();
  var q = ((els.askInput && els.askInput.value) || "").trim();
  if (!q) {
    setAskStatus("Type a question about this chapter.");
    return;
  }
  showAskError("");
  setAskStatus("Thinking…");
  var chapterId = ask.chapter;
  var history = ask.messages.map(function (m) {
    return { role: m.role, text: m.text };
  });
  ask.messages.push({ role: "user", text: q });
  appendAskMessage("user", q, false);
  if (els.askInput) els.askInput.value = "";
  setAskBusy(true);
  var token = ask.token;
  fetch("/map/ask?subject=" + enc(SUBJECT), {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      chapter: chapterId, question: q, history: history
    })
  }).then(function (r) {
    return r.json().catch(function () { return null; }).then(function (got) {
      if (r.status && r.status >= 400) {
        var why = (got && (got.error || got.detail))
          || ("the companion answered " + r.status);
        throw new Error(why);
      }
      return got;
    });
  }).then(function (got) {
    if (!ask.open || ask.token !== token || ask.chapter !== chapterId) return;
    if (!got || got.ok === false) {
      throw new Error((got && (got.error || got.detail))
        || "The companion could not answer.");
    }
    var answer = typeof got.answer === "string" ? got.answer : "";
    var refused = !!got.refused;
    setAskStatus("");
    setAskBusy(false);
    appendAskMessage("assistant", answer, refused);
    ask.messages.push({ role: "assistant", text: answer });
  }).catch(function (e) {
    if (!ask.open || ask.token !== token || ask.chapter !== chapterId) return;
    setAskStatus("");
    setAskBusy(false);
    showAskError((e && e.message) || "The companion could not answer.");
  });
}

/* ------------------------------------------------------------ advance map */
function normBuild(raw) {
  raw = raw && typeof raw === "object" ? raw : {};
  var state = typeof raw.state === "string" && raw.state ? raw.state : "idle";
  var b = {
    state: state,
    book: mapStr(raw.book),
    event: mapStr(raw.event),
    clarification: mapStr(raw.clarification),
    message: mapStr(raw.message),
    question: mapStr(raw.question),
    error: mapStr(raw.error),
    position: mapStr(raw.position),
    retry: raw.retry === true,
    progress: null
  };
  if (raw.progress && typeof raw.progress === "object") {
    var done = Number(raw.progress.done);
    var total = Number(raw.progress.total);
    if (isFinite(done) && isFinite(total)) {
      b.progress = {
        done: Math.max(0, Math.floor(done)),
        total: Math.max(0, Math.floor(total))
      };
    }
  }
  return b;
}

function buildActive(state) {
  return state === "locating" || state === "building"
    || state === "building map";
}

function clearBuildPoll() {
  if (buildState.pollTimer) {
    clearTimeout(buildState.pollTimer);
    buildState.pollTimer = null;
  }
}

function scheduleBuildPoll() {
  if (buildState.pollTimer) return;
  buildState.pollTimer = setTimeout(function () {
    buildState.pollTimer = null;
    readBuild(false);
  }, 600);
}

function setMapWidgetDisabled(disabled) {
  if (els.mapBookInput) els.mapBookInput.disabled = !!disabled;
  if (els.mapEventInput) els.mapEventInput.disabled = !!disabled;
  if (els.mapProgressSubmit) els.mapProgressSubmit.disabled = !!disabled;
}

function setClarifyEnabled(enabled) {
  if (els.mapClarifyInput) els.mapClarifyInput.disabled = !enabled;
  if (els.mapClarifySubmit) els.mapClarifySubmit.disabled = !enabled;
}

function showBuildProgress(text) {
  if (!els.mapBuildProgress) return;
  els.mapBuildProgress.textContent = text || "";
  els.mapBuildProgress.hidden = !text;
}

function showBuildError(text) {
  if (!els.mapBuildError) return;
  els.mapBuildError.textContent = text || "";
  els.mapBuildError.hidden = !text;
}

function renderBuild(b, initial) {
  buildState.status = b;
  clearBuildPoll();
  var state = b.state;
  if (state === "idle") {
    if (els.mapBuildStatus) els.mapBuildStatus.hidden = true;
    showBuildError("");
    showBuildProgress("");
    if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = true;
    if (els.mapBuildRetry) els.mapBuildRetry.hidden = true;
    setMapWidgetDisabled(false);
    setClarifyEnabled(true);
    buildState.wasActive = false;
    buildState.doneHandled = true;
    return;
  }
  if (els.mapBuildStatus) els.mapBuildStatus.hidden = false;
  if (buildActive(state)) {
    buildState.wasActive = true;
    buildState.doneHandled = false;
    setMapWidgetDisabled(true);
    if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = true;
    if (els.mapBuildRetry) els.mapBuildRetry.hidden = true;
    showBuildError("");
    if (els.mapBuildMessage) {
      els.mapBuildMessage.textContent = b.message || "Building the map";
    }
    if (b.progress && b.progress.total > 0) {
      showBuildProgress(b.progress.done + " of " + b.progress.total + " steps");
    } else {
      showBuildProgress("");
    }
    scheduleBuildPoll();
    return;
  }
  if (state === "needs_clarification") {
    setMapWidgetDisabled(true);
    setClarifyEnabled(true);
    if (els.mapBuildMessage) {
      els.mapBuildMessage.textContent = b.message
        || "Tell me one more detail about the event";
    }
    showBuildProgress("");
    showBuildError("");
    if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = false;
    if (els.mapBuildQuestion) {
      els.mapBuildQuestion.textContent = b.question || b.message
        || "Tell me one more detail about the event.";
    }
    if (els.mapClarifyInput) els.mapClarifyInput.value = "";
    if (els.mapBuildRetry) els.mapBuildRetry.hidden = true;
    if (b.book) buildState.submitted.book = b.book;
    if (b.event) buildState.submitted.event = b.event;
    return;
  }
  if (state === "failed") {
    setMapWidgetDisabled(false);
    setClarifyEnabled(false);
    if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = true;
    if (els.mapBuildMessage) {
      els.mapBuildMessage.textContent = b.message || "The build failed";
    }
    showBuildProgress("");
    if (els.mapBuildError) {
      els.mapBuildError.textContent = b.error || b.message
        || "The build failed.";
      els.mapBuildError.hidden = false;
    }
    if (els.mapBuildRetry) els.mapBuildRetry.hidden = false;
    buildState.wasActive = false;
    if (b.book) buildState.submitted.book = b.book;
    if (b.event) buildState.submitted.event = b.event;
    if (b.clarification) {
      buildState.submitted.clarification = b.clarification;
    }
    return;
  }
  if (state === "done") {
    setMapWidgetDisabled(false);
    setClarifyEnabled(false);
    if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = true;
    if (els.mapBuildRetry) els.mapBuildRetry.hidden = true;
    showBuildError("");
    showBuildProgress("");
    if (els.mapBuildMessage) {
      els.mapBuildMessage.textContent = b.message
        || "Map built through the recorded point";
    }
    var wasActive = buildState.wasActive;
    if (!buildState.doneHandled) {
      buildState.doneHandled = true;
      if (wasActive) loadMap();
    }
    buildState.wasActive = false;
    if (b.book) buildState.submitted.book = b.book;
    if (b.event) buildState.submitted.event = b.event;
    return;
  }
  setMapWidgetDisabled(false);
  if (els.mapBuildMessage) els.mapBuildMessage.textContent = b.message || "";
}

function readBuild(initial) {
  if (!SUBJECT) return;
  var seq = ++buildState.readSeq;
  fetch("/map/build.json?subject=" + enc(SUBJECT),
        { credentials: "same-origin", cache: "no-store" })
    .then(function (r) {
      if (r.status && r.status >= 400) {
        throw new Error("the build status answered " + r.status);
      }
      return r.json().catch(function () {
        throw new Error("the build status was not JSON");
      });
    })
    .then(function (got) {
      if (seq !== buildState.readSeq) return;
      if (!got || got.ok === false) {
        throw new Error((got && (got.error || got.detail))
          || "the build status did not come");
      }
      renderBuild(normBuild(got.build), !!initial);
    })
    .catch(function (e) {
      if (seq !== buildState.readSeq) return;
      clearBuildPoll();
      setMapWidgetDisabled(false);
      if (els.mapBuildStatus) els.mapBuildStatus.hidden = false;
      if (els.mapBuildMessage) {
        els.mapBuildMessage.textContent = "The build status is unavailable.";
      }
      if (els.mapBuildError) {
        els.mapBuildError.textContent = (e && e.message)
          || "The build status did not come.";
        els.mapBuildError.hidden = false;
      }
      if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = true;
      if (els.mapBuildRetry) els.mapBuildRetry.hidden = true;
    });
}

function submitBuild(book, eventText, clarification) {
  if (buildState.posting) return;
  buildState.posting = true;
  buildState.token += 1;
  var token = buildState.token;
  clearBuildPoll();
  setMapWidgetDisabled(true);
  setClarifyEnabled(false);
  if (els.mapBuildStatus) els.mapBuildStatus.hidden = false;
  if (els.mapBuildMessage) {
    els.mapBuildMessage.textContent = "Starting the build…";
  }
  showBuildProgress("");
  showBuildError("");
  if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = true;
  if (els.mapBuildRetry) els.mapBuildRetry.hidden = true;
  buildState.submitted = {
    book: book, event: eventText, clarification: clarification || ""
  };
  var payload = { book: book, event: eventText };
  if (clarification) payload.clarification = clarification;
  fetch("/map/build?subject=" + enc(SUBJECT), {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  }).then(function (r) {
    return r.json().catch(function () { return null; }).then(function (got) {
      if (r.status === 409) {
        throw new Error((got && (got.error || got.detail))
          || "a map build is already running");
      }
      if (r.status && r.status >= 400) {
        throw new Error((got && (got.error || got.detail))
          || ("the build answered " + r.status));
      }
      return got;
    });
  }).then(function (got) {
    if (buildState.token !== token) return;
    buildState.posting = false;
    if (!got || got.ok === false || !got.started) {
      throw new Error((got && (got.error || got.detail))
        || "The build did not start.");
    }
    buildState.wasActive = true;
    buildState.doneHandled = false;
    setMapWidgetDisabled(true);
    readBuild(false);
  }).catch(function (e) {
    if (buildState.token !== token) return;
    buildState.posting = false;
    clearBuildPoll();
    setMapWidgetDisabled(false);
    setClarifyEnabled(false);
    if (els.mapBuildStatus) els.mapBuildStatus.hidden = false;
    if (els.mapBuildMessage) {
      els.mapBuildMessage.textContent = "The build could not start.";
    }
    showBuildProgress("");
    if (els.mapBuildQuestionWrap) els.mapBuildQuestionWrap.hidden = true;
    if (els.mapBuildRetry) els.mapBuildRetry.hidden = true;
    showBuildError((e && e.message) || "The build could not start.");
  });
}

function onMapProgressSubmit(e) {
  if (e && typeof e.preventDefault === "function") e.preventDefault();
  var book = ((els.mapBookInput && els.mapBookInput.value) || "").trim();
  var eventText = ((els.mapEventInput && els.mapEventInput.value) || "").trim();
  if (!book || !eventText) {
    var msg;
    if (!book && !eventText) {
      msg = "Name the book you are on and the most recent event you remember.";
    } else if (!book) {
      msg = "Name the book you are on.";
    } else {
      msg = "Describe the most recent event you remember.";
    }
    if (els.mapProgressError) {
      els.mapProgressError.textContent = msg;
      els.mapProgressError.hidden = false;
    }
    return false;
  }
  if (els.mapProgressError) {
    els.mapProgressError.textContent = "";
    els.mapProgressError.hidden = true;
  }
  submitBuild(book, eventText, "");
  return false;
}

function onClarifySubmit(e) {
  if (e && typeof e.preventDefault === "function") e.preventDefault();
  var clar = ((els.mapClarifyInput && els.mapClarifyInput.value) || "").trim();
  if (!clar) {
    showBuildError("Add one more detail about the event.");
    return false;
  }
  showBuildError("");
  var st = buildState.status || {};
  var book = st.book || buildState.submitted.book;
  var eventText = st.event || buildState.submitted.event;
  if (!book || !eventText) {
    showBuildError("The book or event could not be recovered; say it again above.");
    return false;
  }
  submitBuild(book, eventText, clar);
  return false;
}

function onBuildRetry() {
  var st = buildState.status || {};
  var book = st.book || buildState.submitted.book;
  var eventText = st.event || buildState.submitted.event;
  var clar = st.clarification || buildState.submitted.clarification;
  if (!book || !eventText) {
    showBuildError("The book or event could not be recovered; say it again above.");
    return;
  }
  submitBuild(book, eventText, clar || "");
}

/* ------------------------------------------------------------- switcher */
function loadSwitch() {
  if (!els.switcher) return;
  fetch("/subjects.json", { credentials: "same-origin", cache: "no-store" })
    .then(function (r) { return r.json(); })
    .then(function (got) {
      var list = ((got && got.subjects) || []).filter(function (s) {
        return s && s.kind === "media" && typeof s.id === "string" && s.id;
      });
      els.switcher.textContent = "";
      var first = el("option", "", list.length ? "switch story…" : "no media subjects");
      first.value = "";
      els.switcher.appendChild(first);
      list.forEach(function (s) {
        var label = (s.name || s.slug || s.id) + (s.medium ? " — " + s.medium : "");
        var o = el("option", "", label);
        o.value = s.id;
        els.switcher.appendChild(o);
      });
      var cur = (state.subject && state.subject.id) || SUBJECT;
      var has = list.some(function (s) { return s.id === cur; });
      if (has) els.switcher.value = cur;
      els.switcher.disabled = list.length === 0;
    })
    .catch(function () {
      els.switcher.textContent = "";
      var o = el("option", "", "stories unavailable");
      o.value = "";
      els.switcher.appendChild(o);
      els.switcher.disabled = true;
    });
}

/* ----------------------------------------------------------------- load */
function paintEmptyPage() {
  if (els.title) els.title.textContent = SUBJECT || "Story";
  if (els.medium) els.medium.hidden = true;
  state.sections = SECTIONS.slice();
  paintProgress();
  paintTabs();
  paintList();
  paintEntry();
}

function load() {
  loadSwitch();
  if (!SUBJECT) {
    say("No story was named.");
    paintEmptyPage();
    return;
  }
  loadMap();
  readBuild(true);
  fetch("/story.json?subject=" + enc(SUBJECT),
        { credentials: "same-origin", cache: "no-store" })
    .then(function (r) {
      if (r.status && r.status >= 400) {
        throw new Error("the story answered " + r.status);
      }
      return r.json().catch(function () { throw new Error("the story was not JSON"); });
    })
    .then(function (got) {
      if (!got || got.ok === false) {
        throw new Error((got && (got.error || got.detail)) || "the story did not come");
      }
      apply(got);
      paintHead();
      paintProgress();
      paintTabs();
      paintList();
      paintEntry();
      if (WANT_ENTRY) {
        if (!selectEntry(WANT_ENTRY, false)) {
          say("That entry is not in the guide yet.");
        }
      }
    })
    .catch(function (e) {
      say((e && e.message) || "The board did not answer.");
      paintEmptyPage();
    });
}

/* -------------------------------------------------------------- wiring */
if (els.find) {
  els.find.addEventListener("input", function () {
    state.query = els.find.value || "";
    paintList();
  });
}
if (els.entryClose) {
  els.entryClose.onclick = function () { clearSelected(true); };
}
if (els.switcher) {
  els.switcher.onchange = function () {
    var id = els.switcher.value;
    if (!id) return;
    var cur = (state.subject && state.subject.id) || SUBJECT;
    if (id === cur) return;
    go("/story?subject=" + enc(id));
  };
}
if (els.reload) {
  els.reload.onclick = function () { window.location.reload(); };
}
if (els.mapChapterBack) {
  els.mapChapterBack.onclick = function () {
    closeChapter();
    paintBookPath();
    paintBookArea();
    paintChapterView();
  };
}
if (els.askBubble) {
  els.askBubble.onclick = function () {
    if (ask.open && mapState.chapter
        && ask.chapter === mapState.chapter.id) {
      closeAsk();
    } else {
      openAsk();
    }
  };
}
if (els.askClose) {
  els.askClose.onclick = function () { closeAsk(); };
}
if (els.askForm) {
  els.askForm.addEventListener("submit", function (e) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    submitAsk();
  });
}
if (els.askSend) {
  els.askSend.onclick = function () { submitAsk(); };
}
if (els.mapProgressForm) {
  els.mapProgressForm.addEventListener("submit", function (e) {
    onMapProgressSubmit(e);
  });
}
if (els.mapClarifySubmit) {
  els.mapClarifySubmit.onclick = function (e) { onClarifySubmit(e); };
}
if (els.mapBuildRetry) {
  els.mapBuildRetry.onclick = function () { onBuildRetry(); };
}

var trailResizeTimer = null;
window.addEventListener("resize", function () {
  if (!trailBoard()) return;
  if (trailResizeTimer) clearTimeout(trailResizeTimer);
  trailResizeTimer = setTimeout(layoutTrail, 120);
});
if (document.fonts && document.fonts.ready && document.fonts.ready.then) {
  document.fonts.ready.then(function () { if (trailBoard()) layoutTrail(); })
    .catch(function () { /* the trail still lays out on the next resize */ });
}

window.addEventListener("popstate", function () {
  var p;
  try { p = new URLSearchParams(location.search || ""); }
  catch (e) { return; }
  var id = p.get("entry") || "";
  if (id && Object.prototype.hasOwnProperty.call(state.byId, id)) {
    state.selected = id;
    var e = state.byId[id];
    if (e.section && state.sections.indexOf(e.section) >= 0) state.section = e.section;
    paintTabs();
    paintList();
    paintEntry();
  } else {
    state.selected = "";
    paintList();
    paintEntry();
  }
});

load();
})();
