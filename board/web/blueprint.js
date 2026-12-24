/* ==========================================================================
   blueprint.js -- one project subject's Blueprint page.

   GET /blueprint.json?subject=<id> feeds the project's components, relations,
   parts, part relations, progress, current component and next step. Every
   payload string is data: it is drawn with textContent/createElement and SVG
   text nodes, never as HTML. Component, part and relation ids are validated
   against ID_RE before they become data attributes and are never used as CSS
   selectors. Deep links are ?subject=<id> and ?component=<id>, kept in the
   address bar with history.
   ========================================================================== */

(function () {
"use strict";

function $(id) { return document.getElementById(id); }

var ID_RE = /^[a-z0-9][a-z0-9-]{0,63}$/;
var SUBJECT_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._-]*\/[A-Za-z0-9][A-Za-z0-9._-]*$/;
var STATUSES = ["planned", "active", "done"];
var svgNS = "http://www.w3.org/2000/svg";

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function svgEl(tag, cls) {
  var e = document.createElementNS(svgNS, tag);
  if (cls) e.setAttribute("class", cls);
  return e;
}

function enc(s) { return encodeURIComponent(s); }

function str(v) { return typeof v === "string" ? v : ""; }

function isId(v) { return typeof v === "string" && ID_RE.test(v); }

function has(obj, key) {
  return !!obj && Object.prototype.hasOwnProperty.call(obj, key);
}

function cleanStatus(v) {
  return STATUSES.indexOf(v) >= 0 ? v : "planned";
}

var els = {
  title: $("bp-title"),
  said: $("bp-said"),
  reload: $("bp-reload"),
  crumb: $("crumb"),
  crumbMaster: $("crumb-master"),
  crumbHere: $("crumb-here"),
  currentCard: $("current-card"),
  currentOpen: $("current-open"),
  currentNone: $("current-none"),
  nextCard: $("next-card"),
  nextComponent: $("next-component"),
  nextText: $("next-text"),
  nextNone: $("next-none"),
  masterView: $("master-view"),
  graphBoard: $("graph-board"),
  graphNone: $("graph-none"),
  componentView: $("component-view"),
  componentName: $("component-name"),
  componentKind: $("component-kind"),
  componentStatus: $("component-status"),
  componentSummary: $("component-summary"),
  partBoard: $("part-board"),
  partNone: $("part-none"),
  relationPanel: $("relation-panel"),
  relationLabel: $("relation-label"),
  relationRoute: $("relation-route"),
  relationExplanation: $("relation-explanation"),
  relationClose: $("relation-close"),
  progressHead: $("progress-head"),
  progressList: $("progress-list"),
  progressNone: $("progress-none"),
  libraryLink: $("library-link")
};

var params;
try { params = new URLSearchParams(location.search || ""); }
catch (e) { params = { get: function () { return ""; } }; }

var SUBJECT = params.get("subject") || "";
var WANT_COMPONENT = params.get("component") || "";

var state = {
  subject: null,
  components: [],
  relations: [],
  parts: [],
  partRelations: [],
  progress: [],
  next: null,
  current: "",
  byComp: Object.create(null),
  byPart: Object.create(null),
  component: ""
};

function go(url) { window.location.href = url; }

function say(text) {
  if (!els.said) return;
  els.said.hidden = !text;
  els.said.textContent = text || "";
}

/* ------------------------------------------------------------- address */
function subjectIdForLinks() {
  var id = state.subject && state.subject.id;
  if (typeof id === "string" && SUBJECT_ID_RE.test(id)) return id;
  if (SUBJECT && SUBJECT_ID_RE.test(SUBJECT)) return SUBJECT;
  return "";
}

function blueprintUrl(componentId) {
  var id = (state.subject && state.subject.id) || SUBJECT;
  var url = "/blueprint?subject=" + enc(id);
  if (componentId && isId(componentId)) url += "&component=" + enc(componentId);
  return url;
}

function setUrl(componentId, push) {
  if (!window.history || !window.history.pushState) return;
  try {
    window.history.pushState({ component: componentId || "" }, "",
                             blueprintUrl(componentId));
  } catch (e) { /* keep the page working without history */ }
}

/* ------------------------------------------------------------- normalize */
function normComponent(raw) {
  if (!raw || typeof raw !== "object") return null;
  if (!isId(raw.id)) return null;
  return {
    id: raw.id,
    name: str(raw.name).trim() || raw.id,
    kind: str(raw.kind),
    summary: str(raw.summary),
    status: cleanStatus(raw.status)
  };
}

function normRelation(raw, byComp) {
  if (!raw || typeof raw !== "object") return null;
  if (!isId(raw.id)) return null;
  if (!isId(raw.from) || !isId(raw.to) || raw.from === raw.to) return null;
  if (!has(byComp, raw.from) || !has(byComp, raw.to)) return null;
  return {
    id: raw.id, from: raw.from, to: raw.to,
    label: str(raw.label), explanation: str(raw.explanation)
  };
}

function normPart(raw, byComp) {
  if (!raw || typeof raw !== "object") return null;
  if (!isId(raw.id) || !isId(raw.component)) return null;
  if (!has(byComp, raw.component)) return null;
  return {
    id: raw.id,
    component: raw.component,
    name: str(raw.name).trim() || raw.id,
    kind: str(raw.kind),
    summary: str(raw.summary),
    status: cleanStatus(raw.status)
  };
}

function normPartRelation(raw, byPart) {
  if (!raw || typeof raw !== "object") return null;
  if (!isId(raw.id)) return null;
  if (!isId(raw.from) || !isId(raw.to) || raw.from === raw.to) return null;
  if (!has(byPart, raw.from) || !has(byPart, raw.to)) return null;
  if (byPart[raw.from].component !== byPart[raw.to].component) return null;
  return {
    id: raw.id, from: raw.from, to: raw.to,
    label: str(raw.label), explanation: str(raw.explanation)
  };
}

function apply(got) {
  got = got || {};
  var subj = (got.subject && typeof got.subject === "object") ? got.subject : {};
  var subjId = typeof subj.id === "string" && subj.id ? subj.id : SUBJECT;
  state.subject = {
    id: subjId,
    name: (typeof subj.name === "string" && subj.name)
      || (typeof subj.slug === "string" && subj.slug)
      || subjId || "Blueprint",
    slug: typeof subj.slug === "string" ? subj.slug : ""
  };

  var byComp = Object.create(null);
  var components = [];
  (Array.isArray(got.components) ? got.components : []).forEach(function (raw) {
    var c = normComponent(raw);
    if (!c || has(byComp, c.id)) return;
    byComp[c.id] = c;
    components.push(c);
  });

  var seenRel = Object.create(null);
  var relations = [];
  (Array.isArray(got.relations) ? got.relations : []).forEach(function (raw) {
    var r = normRelation(raw, byComp);
    if (!r || seenRel[r.id]) return;
    seenRel[r.id] = true;
    relations.push(r);
  });

  var byPart = Object.create(null);
  var parts = [];
  (Array.isArray(got.parts) ? got.parts : []).forEach(function (raw) {
    var p = normPart(raw, byComp);
    if (!p || has(byPart, p.id)) return;
    byPart[p.id] = p;
    parts.push(p);
  });

  var seenPRel = Object.create(null);
  var partRelations = [];
  (Array.isArray(got.part_relations) ? got.part_relations : []).forEach(function (raw) {
    var r = normPartRelation(raw, byPart);
    if (!r || seenPRel[r.id]) return;
    seenPRel[r.id] = true;
    partRelations.push(r);
  });

  var progress = [];
  (Array.isArray(got.progress) ? got.progress : []).forEach(function (raw) {
    if (!raw || typeof raw !== "object") return;
    if (!isId(raw.component) || !has(byComp, raw.component)) return;
    if (typeof raw.seq !== "number" || !isFinite(raw.seq)
        || raw.seq <= 0 || Math.floor(raw.seq) !== raw.seq) return;
    if (!str(raw.text).trim()) return;
    progress.push({ seq: raw.seq, component: raw.component, text: str(raw.text) });
  });
  progress.sort(function (a, b) { return a.seq - b.seq; });

  var next = null;
  if (got.next && typeof got.next === "object"
      && isId(got.next.component) && has(byComp, got.next.component)
      && str(got.next.text).trim()) {
    next = { component: got.next.component, text: str(got.next.text) };
  }

  var current = "";
  if (typeof got.current === "string" && isId(got.current)
      && has(byComp, got.current)) {
    current = got.current;
  }

  state.components = components;
  state.relations = relations;
  state.parts = parts;
  state.partRelations = partRelations;
  state.progress = progress;
  state.next = next;
  state.current = current;
  state.byComp = byComp;
  state.byPart = byPart;
  if (state.component && !has(byComp, state.component)) state.component = "";
}

/* ------------------------------------------------------------- painting */
function paintSubject() {
  var subj = state.subject || { name: SUBJECT || "Blueprint", id: "" };
  if (els.title) els.title.textContent = subj.name || "Blueprint";
  document.title = (subj.name || "Blueprint") + " · Blueprint";
  var sid = subjectIdForLinks();
  if (els.libraryLink) {
    if (sid) {
      els.libraryLink.hidden = false;
      els.libraryLink.setAttribute("href", "/library?subject=" + enc(sid));
    } else {
      els.libraryLink.hidden = true;
      els.libraryLink.setAttribute("href", "/library");
    }
  }
}

function paintCards() {
  var cur = has(state.byComp, state.current) ? state.byComp[state.current] : null;
  if (els.currentCard) {
    els.currentCard.hidden = !cur;
    if (cur && els.currentOpen) {
      els.currentOpen.textContent = cur.name;
      els.currentOpen.setAttribute("data-component", cur.id);
      els.currentOpen.onclick = function () { openComponent(cur.id, true); };
    }
  }
  if (els.currentNone) els.currentNone.hidden = !!cur;

  var nxt = (state.next && has(state.byComp, state.next.component)) ? state.next : null;
  if (els.nextCard) {
    els.nextCard.hidden = !nxt;
    if (nxt) {
      var target = state.byComp[nxt.component];
      els.nextCard.setAttribute("data-component", nxt.component);
      if (els.nextComponent) els.nextComponent.textContent = target.name;
      if (els.nextText) els.nextText.textContent = nxt.text;
      els.nextCard.onclick = function () { openComponent(nxt.component, true); };
    }
  }
  if (els.nextNone) els.nextNone.hidden = !!nxt;
}

function paintProgress() {
  if (!els.progressList) return;
  var openComp = state.component && has(state.byComp, state.component)
    ? state.byComp[state.component] : null;
  var rows = state.progress.filter(function (row) {
    if (!openComp) return true;
    return row.component === openComp.id;
  });
  els.progressList.textContent = "";
  rows.forEach(function (row) {
    var li = el("li", "progress-row");
    li.setAttribute("data-seq", String(row.seq));
    li.setAttribute("data-component", row.component);
    li.appendChild(el("span", "progress-seq", String(row.seq)));
    var body = el("span", "progress-body");
    var comp = has(state.byComp, row.component) ? state.byComp[row.component] : null;
    body.appendChild(el("span", "progress-component",
                        comp ? comp.name : row.component));
    body.appendChild(el("span", "progress-text", row.text));
    li.appendChild(body);
    els.progressList.appendChild(li);
  });
  if (els.progressHead) {
    els.progressHead.textContent = openComp
      ? "progress · " + openComp.name : "progress";
  }
  if (els.progressNone) {
    els.progressNone.textContent = openComp
      ? "No progress for this component yet." : "No progress recorded yet.";
    els.progressNone.hidden = rows.length > 0;
  }
}

function showRelation(kind, rel) {
  if (!els.relationPanel || !rel) return;
  var fromName = rel.from, toName = rel.to;
  if (kind === "part") {
    if (has(state.byPart, rel.from)) fromName = state.byPart[rel.from].name;
    if (has(state.byPart, rel.to)) toName = state.byPart[rel.to].name;
  } else {
    if (has(state.byComp, rel.from)) fromName = state.byComp[rel.from].name;
    if (has(state.byComp, rel.to)) toName = state.byComp[rel.to].name;
  }
  if (els.relationLabel) els.relationLabel.textContent = rel.label || rel.id;
  if (els.relationRoute) els.relationRoute.textContent = fromName + " → " + toName;
  if (els.relationExplanation) {
    els.relationExplanation.textContent = rel.explanation || "";
    els.relationExplanation.hidden = !rel.explanation;
  }
  els.relationPanel.hidden = false;
  els.relationPanel.setAttribute("data-relation-id", rel.id);
  els.relationPanel.setAttribute("data-relation-kind", kind);
}

function hideRelation() {
  if (!els.relationPanel) return;
  els.relationPanel.hidden = true;
  els.relationPanel.removeAttribute("data-relation-id");
  els.relationPanel.removeAttribute("data-relation-kind");
  if (els.relationLabel) els.relationLabel.textContent = "";
  if (els.relationRoute) els.relationRoute.textContent = "";
  if (els.relationExplanation) els.relationExplanation.textContent = "";
}

/* ---------------------------------------------------------- graph layout */
var SYNTH_W = 640;
var SYNTH_PAD = 8;
var SYNTH_GAP_X = 26;
var SYNTH_GAP_Y = 96;
var SYNTH_NODE_H = 84;

function colsFor(count) {
  if (count <= 1) return 1;
  if (count <= 4) return 2;
  if (count <= 9) return 3;
  return 4;
}

function placeNodes(board, nodes, cols) {
  nodes.forEach(function (node, i) {
    var row = Math.floor(i / cols);
    var col = i % cols;
    node.style.gridRow = String(row + 1);
    node.style.gridColumn = String(col + 1);
  });
  board.style.gridTemplateColumns = "repeat(" + cols + ", minmax(0, 1fr))";
}

function measure(board, nodes, cols) {
  var br = board.getBoundingClientRect ? board.getBoundingClientRect() : null;
  var width = br && br.width ? br.width : 0;
  var height = br && br.height ? br.height : 0;
  if (width > 0 && height > 0) {
    var geo = nodes.map(function (node) {
      var r = node.getBoundingClientRect();
      return {
        x: r.left - br.left + r.width / 2,
        y: r.top - br.top + r.height / 2,
        w: r.width, h: r.height
      };
    });
    return { width: width, height: height, geo: geo };
  }
  var rows = Math.max(1, Math.ceil(nodes.length / cols));
  var usable = SYNTH_W - SYNTH_PAD * 2;
  var colW = Math.max(40, (usable - SYNTH_GAP_X * (cols - 1)) / cols);
  var H = SYNTH_PAD * 2 + rows * SYNTH_NODE_H + (rows - 1) * SYNTH_GAP_Y;
  var out = nodes.map(function (node, i) {
    var row = Math.floor(i / cols), col = i % cols;
    return {
      x: SYNTH_PAD + colW / 2 + col * (colW + SYNTH_GAP_X),
      y: SYNTH_PAD + SYNTH_NODE_H / 2 + row * (SYNTH_NODE_H + SYNTH_GAP_Y),
      w: colW, h: SYNTH_NODE_H
    };
  });
  return { width: SYNTH_W, height: H, geo: out };
}

function edgePoint(a, b) {
  var dx = b.x - a.x, dy = b.y - a.y;
  var len = Math.sqrt(dx * dx + dy * dy);
  if (!len) return { x: a.x, y: a.y };
  var ux = dx / len, uy = dy / len;
  var tx = ux ? (a.w / 2 + 4) / Math.abs(ux) : Infinity;
  var ty = uy ? (a.h / 2 + 4) / Math.abs(uy) : Infinity;
  var t = Math.min(tx, ty);
  return { x: a.x + ux * t, y: a.y + uy * t };
}

/* Draws the labelled relation connectors over a board. `relations` are
   already normalized, so both endpoints are in `nodeById`. */
function drawEdges(board, nodes, relations, kind, markerId) {
  var old = board.querySelector(".graph-road");
  if (old && old.parentNode) old.parentNode.removeChild(old);
  if (!relations.length) return;
  var cols = colsFor(nodes.length);
  var sized = measure(board, nodes, cols);
  if (!sized.geo.length) return;
  var nodeById = Object.create(null);
  nodes.forEach(function (node, i) {
    var id = node.getAttribute("data-part") || node.getAttribute("data-component");
    if (id) nodeById[id] = sized.geo[i];
  });
  var svg = svgEl("svg", "graph-road");
  svg.setAttribute("viewBox", "0 0 " + sized.width + " " + sized.height);
  svg.setAttribute("focusable", "false");
  var defs = svgEl("defs");
  var marker = svgEl("marker", "edge-arrow");
  marker.setAttribute("id", markerId);
  marker.setAttribute("viewBox", "0 0 10 10");
  marker.setAttribute("refX", "8");
  marker.setAttribute("refY", "5");
  marker.setAttribute("markerWidth", "5");
  marker.setAttribute("markerHeight", "5");
  marker.setAttribute("orient", "auto");
  var head = svgEl("path", "edge-arrow-head");
  head.setAttribute("d", "M 0 0 L 10 5 L 0 10 Z");
  marker.appendChild(head);
  defs.appendChild(marker);
  svg.appendChild(defs);

  relations.forEach(function (rel) {
    var a = nodeById[rel.from], b = nodeById[rel.to];
    if (!a || !b) return;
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
    var d = "M " + p1.x.toFixed(1) + " " + p1.y.toFixed(1)
      + " C " + c1x.toFixed(1) + " " + c1y.toFixed(1) + " "
      + c2x.toFixed(1) + " " + c2y.toFixed(1) + " "
      + p2.x.toFixed(1) + " " + p2.y.toFixed(1);
    var mx = (p1.x + 3 * c1x + 3 * c2x + p2.x) / 8;
    var my = (p1.y + 3 * c1y + 3 * c2y + p2.y) / 8;
    // A same-row label sits above the boxes in the row gap so no box can
    // cover it or take its taps.
    var labelY = my - 8;
    if (Math.abs(a.y - b.y) < 1) {
      var rowTop = Math.min(a.y - a.h / 2, b.y - b.h / 2);
      labelY = Math.max(12, rowTop - 12);
    }

    var group = svgEl("g", "edge");
    group.setAttribute("data-relation-id", rel.id);
    group.setAttribute("data-edge", kind === "part" ? "part-relation" : "relation");
    group.setAttribute("role", "button");
    group.setAttribute("tabindex", "0");
    var title = svgEl("title");
    title.textContent = rel.label || rel.id;
    group.appendChild(title);
    var hit = svgEl("path", "edge-hit");
    hit.setAttribute("d", d);
    var line = svgEl("path", "edge-line");
    line.setAttribute("d", d);
    line.setAttribute("marker-end", "url(#" + markerId + ")");
    var labelHit = svgEl("rect", "edge-label-hit");
    var label = svgEl("text", "edge-label");
    label.setAttribute("x", mx.toFixed(1));
    label.setAttribute("y", labelY.toFixed(1));
    label.setAttribute("text-anchor", "middle");
    label.textContent = rel.label || "";
    group.appendChild(hit);
    group.appendChild(line);
    group.appendChild(labelHit);
    group.appendChild(label);
    group.addEventListener("click", function (ev) {
      if (ev && ev.stopPropagation) ev.stopPropagation();
      showRelation(kind, rel);
    });
    group.addEventListener("keydown", function (ev) {
      var key = ev && ev.key;
      if (key === "Enter" || key === " ") {
        if (ev.preventDefault) ev.preventDefault();
        showRelation(kind, rel);
      }
    });
    svg.appendChild(group);
  });
  if (board.firstChild && board.insertBefore) board.insertBefore(svg, board.firstChild);
  else board.appendChild(svg);
  fitEdgeLabels(svg);
}

/* Sizes each label's tap rect to the drawn text, once the SVG is in the page. */
function fitEdgeLabels(svg) {
  var groups = svg.querySelectorAll ? svg.querySelectorAll(".edge") : [];
  Array.prototype.forEach.call(groups, function (group) {
    var label = group.querySelector(".edge-label");
    var rect = group.querySelector(".edge-label-hit");
    if (!label || !rect) return;
    var w = 0;
    try {
      if (label.getComputedTextLength) w = label.getComputedTextLength();
    } catch (e) { w = 0; }
    if (!w || !isFinite(w)) {
      w = (label.textContent || "").length * 7.6;
    }
    w = Math.max(24, w + 12);
    var x = parseFloat(label.getAttribute("x")) || 0;
    var y = parseFloat(label.getAttribute("y")) || 0;
    rect.setAttribute("x", (x - w / 2).toFixed(1));
    rect.setAttribute("y", (y - 14).toFixed(1));
    rect.setAttribute("width", w.toFixed(1));
    rect.setAttribute("height", "20");
  });
}

function paintMasterGraph() {
  if (!els.graphBoard) return;
  els.graphBoard.textContent = "";
  var comps = state.components;
  if (els.graphNone) els.graphNone.hidden = comps.length > 0;
  if (!comps.length) return;
  var nodes = [];
  comps.forEach(function (c) {
    var node = el("button", "node comp-node st-" + c.status
      + (c.id === state.current ? " current" : ""));
    node.type = "button";
    node.setAttribute("data-component", c.id);
    node.setAttribute("data-status", c.status);
    node.appendChild(el("span", "node-name", c.name));
    if (c.kind) node.appendChild(el("span", "node-kind", c.kind));
    var statusRow = el("span", "node-status", c.status);
    statusRow.setAttribute("data-status", c.status);
    node.appendChild(statusRow);
    if (c.id === state.current) node.appendChild(el("span", "node-current", "current"));
    node.onclick = function () { openComponent(c.id, true); };
    nodes.push(node);
    els.graphBoard.appendChild(node);
  });
  placeNodes(els.graphBoard, nodes, colsFor(nodes.length));
  drawEdges(els.graphBoard, nodes, state.relations, "component", "bp-rel-arrow");
}

function paintComponent() {
  var comp = has(state.byComp, state.component) ? state.byComp[state.component] : null;
  if (!comp) return;
  if (els.crumbHere) els.crumbHere.textContent = comp.name;
  if (els.componentName) els.componentName.textContent = comp.name;
  if (els.componentKind) {
    els.componentKind.textContent = comp.kind || "";
    els.componentKind.hidden = !comp.kind;
  }
  if (els.componentStatus) {
    els.componentStatus.textContent = comp.status;
    els.componentStatus.className = "status-badge st-" + comp.status;
  }
  if (els.componentSummary) {
    els.componentSummary.textContent = comp.summary || "";
    els.componentSummary.hidden = !comp.summary;
  }
  var subjName = (state.subject && state.subject.name) || "";
  document.title = comp.name + (subjName ? " · " + subjName : "") + " · Blueprint";
}

function paintPartGraph() {
  if (!els.partBoard) return;
  els.partBoard.textContent = "";
  var compId = state.component;
  var parts = state.parts.filter(function (p) { return p.component === compId; });
  if (els.partNone) els.partNone.hidden = parts.length > 0;
  if (!parts.length) return;
  var partIds = Object.create(null);
  parts.forEach(function (p) { partIds[p.id] = true; });
  var nodes = [];
  parts.forEach(function (p) {
    var node = el("div", "node part-node st-" + p.status);
    node.setAttribute("data-part", p.id);
    node.setAttribute("data-component", p.component);
    node.setAttribute("data-status", p.status);
    node.appendChild(el("span", "node-name", p.name));
    if (p.kind) node.appendChild(el("span", "node-kind", p.kind));
    if (p.summary) node.appendChild(el("span", "node-summary", p.summary));
    var statusRow = el("span", "node-status", p.status);
    statusRow.setAttribute("data-status", p.status);
    node.appendChild(statusRow);
    nodes.push(node);
    els.partBoard.appendChild(node);
  });
  var edges = state.partRelations.filter(function (r) {
    return partIds[r.from] && partIds[r.to]
      && has(state.byPart, r.from) && has(state.byPart, r.to)
      && state.byPart[r.from].component === compId
      && state.byPart[r.to].component === compId;
  });
  placeNodes(els.partBoard, nodes, colsFor(nodes.length));
  drawEdges(els.partBoard, nodes, edges, "part", "bp-part-arrow");
}

function render() {
  var open = state.component && has(state.byComp, state.component);
  if (!open) state.component = "";
  hideRelation();
  paintSubject();
  if (els.masterView) els.masterView.hidden = !!open;
  if (els.componentView) els.componentView.hidden = !open;
  if (els.crumb) els.crumb.hidden = !open;
  paintCards();
  if (open) {
    paintComponent();
    paintPartGraph();
  } else {
    paintMasterGraph();
  }
  paintProgress();
}

/* ------------------------------------------------------------- navigation */
function openComponent(id, push) {
  if (!isId(id) || !has(state.byComp, id)) return false;
  state.component = id;
  render();
  if (push) setUrl(id, true);
  return true;
}

function openMaster(push) {
  state.component = "";
  render();
  if (push) setUrl("", true);
}

/* ----------------------------------------------------------------- load */
function paintEmptyPage() {
  state.subject = null;
  state.components = [];
  state.relations = [];
  state.parts = [];
  state.partRelations = [];
  state.progress = [];
  state.next = null;
  state.current = "";
  state.byComp = Object.create(null);
  state.byPart = Object.create(null);
  state.component = "";
  if (els.title) els.title.textContent = SUBJECT || "Blueprint";
  document.title = (SUBJECT || "Blueprint") + " · Blueprint";
  hideRelation();
  if (els.masterView) els.masterView.hidden = false;
  if (els.componentView) els.componentView.hidden = true;
  if (els.crumb) els.crumb.hidden = true;
  if (els.currentCard) els.currentCard.hidden = true;
  if (els.currentNone) els.currentNone.hidden = true;
  if (els.nextCard) els.nextCard.hidden = true;
  if (els.nextNone) els.nextNone.hidden = true;
  if (els.graphBoard) els.graphBoard.textContent = "";
  if (els.graphNone) els.graphNone.hidden = true;
  if (els.partBoard) els.partBoard.textContent = "";
  if (els.partNone) els.partNone.hidden = true;
  if (els.progressList) els.progressList.textContent = "";
  if (els.progressHead) els.progressHead.textContent = "progress";
  if (els.progressNone) els.progressNone.hidden = true;
  if (els.libraryLink) {
    els.libraryLink.hidden = true;
    els.libraryLink.setAttribute("href", "/library");
  }
}

function load() {
  if (!SUBJECT) {
    say("No blueprint was named.");
    paintEmptyPage();
    return;
  }
  fetch("/blueprint.json?subject=" + enc(SUBJECT),
        { credentials: "same-origin", cache: "no-store" })
    .then(function (r) {
      if (r.status && r.status >= 400) {
        throw new Error("the blueprint answered " + r.status);
      }
      return r.json().catch(function () {
        throw new Error("the blueprint was not JSON");
      });
    })
    .then(function (got) {
      if (!got || got.ok === false) {
        throw new Error((got && (got.error || got.detail)) || "the blueprint did not come");
      }
      apply(got);
      paintSubject();
      if (WANT_COMPONENT) {
        if (isId(WANT_COMPONENT) && has(state.byComp, WANT_COMPONENT)) {
          state.component = WANT_COMPONENT;
        } else {
          say("That component is not in the blueprint yet.");
        }
      }
      render();
    })
    .catch(function (e) {
      say((e && e.message) || "The board did not answer.");
      paintEmptyPage();
    });
}

/* -------------------------------------------------------------- wiring */
if (els.reload) {
  els.reload.onclick = function () {
    go((location.pathname || "/blueprint") + (location.search || ""));
  };
}
if (els.crumbMaster) {
  els.crumbMaster.onclick = function () { openMaster(true); };
}
if (els.relationClose) {
  els.relationClose.onclick = hideRelation;
}

/* Redraws the visible graph's connectors to fit the current box sizes. */
function redrawEdges() {
  if (!state.subject) return;
  if (state.component && has(state.byComp, state.component)) {
    if (!els.partBoard) return;
    var nodes = Array.prototype.slice.call(
      els.partBoard.querySelectorAll(".part-node"));
    if (!nodes.length) return;
    var edges = state.partRelations.filter(function (r) {
      return has(state.byPart, r.from) && has(state.byPart, r.to)
        && state.byPart[r.from].component === state.component
        && state.byPart[r.to].component === state.component;
    });
    drawEdges(els.partBoard, nodes, edges, "part", "bp-part-arrow");
  } else if (els.graphBoard && state.components.length) {
    var compNodes = Array.prototype.slice.call(
      els.graphBoard.querySelectorAll(".comp-node"));
    if (!compNodes.length) return;
    drawEdges(els.graphBoard, compNodes, state.relations,
              "component", "bp-rel-arrow");
  }
}

var resizeTimer = null;
window.addEventListener("resize", function () {
  if (!state.subject) return;
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeTimer = setTimeout(redrawEdges, 120);
});

if (document.fonts && document.fonts.ready && document.fonts.ready.then) {
  document.fonts.ready.then(redrawEdges)
    .catch(function () { /* connectors still draw on the next resize */ });
}

window.addEventListener("popstate", function () {
  if (!state.subject) return;
  var p;
  try { p = new URLSearchParams(location.search || ""); }
  catch (e) { return; }
  var id = p.get("component") || "";
  state.component = (isId(id) && has(state.byComp, id)) ? id : "";
  render();
});

load();
})();
