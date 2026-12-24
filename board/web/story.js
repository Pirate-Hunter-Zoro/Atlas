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
  reload: $("story-reload")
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
