/* ==========================================================================
   library.js -- every document this workspace has written, on one surface.

   Seven rules this page keeps:

     1. AN ID, NEVER A PATH. What goes over the wire is the id `library.py`
        handed out, and the server looks it up in what it discovered. Nothing
        here builds a path, and a miss is a miss.
     2. IT NEVER TOUCHES THE LESSON. No card, no sitting, no `state.json`, so
        somebody mid-proof is never interrupted by a deck correction; that is
        why this is a page rather than a panel.
     3. FEEDBACK IS NOT JUST FILED. One tap writes the note where the document
        is and asks for the revision.
     4. INK IS FEEDBACK. Marked pages go into the note as the pages and a
        picture of each, so the send button is live with an empty textarea
        and says so.
     5. NOTHING THE READER WAITS ON IS SILENT. The page polls a stats-only
        STAMP (`GET /library/stamp`) every few seconds while visible, says the
        turn is running, and redraws the open document when its bytes move.
        Not the hub's stream: that payload is the lesson's, and this page opens
        no sitting.
     6. A REDRAW KEEPS THE READER'S PLACE AND THE INK. Marks are kept, and
        where the page count moved the page says they were drawn on an older
        version.
     7. THE RING IS DRAWN HERE. Each page carries `data-ann="doc/<id>/p<n>"`,
        `annotate.js`'s anchor, and strokes go to `/annotate/save` as a card's
        do. `send` is never set from this page: ink here becomes a turn when
        the note goes, not when the pen lifts.
   ========================================================================== */

/* WHOSE LIBRARY THIS IS. Under `/s/<id>/library` it is that session's subject,
   and every route goes back under the prefix. Unprefixed, `?subject=<id>`
   names the subject and rides on every subject route. `libUrl` is the one
   place either is added; `libFetch` fetches through it. */
function sessionBase() {
  var m = /^\/s\/[^\/]+/.exec(location.pathname || "");
  return m ? m[0] : "";
}
var BASE = sessionBase();
var SUBJECT = "";
try { SUBJECT = new URLSearchParams(location.search).get("subject") || ""; }
catch (e) { SUBJECT = ""; }

function libUrl(path) {
  if (typeof path !== "string" || path.charAt(0) !== "/" || path.charAt(1) === "/"
      || path.indexOf("/static/") === 0) return path;
  if (BASE) return path.indexOf(BASE + "/") === 0 ? path : BASE + path;
  if (!SUBJECT || /[?&]subject=/.test(path)) return path;
  return path + (path.indexOf("?") === -1 ? "?" : "&")
    + "subject=" + encodeURIComponent(SUBJECT);
}

function libFetch(path, init) { return fetch(libUrl(path), init); }

/* Every focus this page gives a text field goes through keyguard.js, which
   refuses it after an Apple Pencil touch: on an iPad a keyboard opened from a
   Pencil gesture is Scribble's small one. Where keyguard.js did not load, a
   plain focus. */
function focusField(el) {
  if (window.KeyGuard) return window.KeyGuard.focus(el);
  el.focus();
  return document.activeElement === el;
}

/* One origin serves every session and subject, so what this device remembers
   about a library is kept per session, or per subject outside one. `scoped`
   adds that to a key; with neither, the key is as written. */
var LIB_SCOPE = BASE ? "s:" + decodeURIComponent(BASE.slice(3))
              : SUBJECT ? "subject:" + SUBJECT : "";
function scoped(key) { return LIB_SCOPE ? key + LIB_SCOPE + ":" : key; }

var els = {
  back: document.getElementById("lib-back"),
  where: document.getElementById("lib-where"),
  count: document.getElementById("lib-count"),
  list: document.getElementById("lib-list"),
  none: document.getElementById("lib-none"),
  book: document.getElementById("lib-book"),
  bookLine: document.getElementById("lib-book-line"),
  bookAdd: document.getElementById("lib-book-add"),
  bookFile: document.getElementById("lib-book-file"),
  reader: document.getElementById("reader"),
  readerName: document.getElementById("reader-name"),
  readerSub: document.getElementById("reader-sub"),
  readerPages: document.getElementById("reader-pages"),
  readerPen: document.getElementById("reader-pen"),
  readerSay: document.getElementById("reader-say"),
  readerChanges: document.getElementById("reader-changes"),
  readerClose: document.getElementById("reader-close"),
  readerZoom: document.getElementById("reader-zoom"),
  readerSaid: document.getElementById("reader-said"),
  readerKept: document.getElementById("reader-kept"),
  readerKeep: document.getElementById("reader-keep"),
  readerCopy: document.getElementById("reader-copy"),
  readerCopySaid: document.getElementById("reader-copy-said"),
  readerCopySave: document.getElementById("reader-copy-save"),
  readerRebuilt: document.getElementById("reader-rebuilt"),
  readerRebuiltSaid: document.getElementById("reader-rebuilt-said"),
  readerRebuiltKeep: document.getElementById("reader-rebuilt-keep"),
  note: document.getElementById("note"),
  noteTitle: document.getElementById("note-title"),
  noteWhere: document.getElementById("note-where"),
  noteBody: document.getElementById("note-body"),
  noteText: document.getElementById("note-text"),
  notePage: document.getElementById("note-page"),
  noteMarks: document.getElementById("note-marks"),
  noteItems: document.getElementById("note-items"),
  noteSaid: document.getElementById("note-said"),
  noteCancel: document.getElementById("note-cancel"),
  noteSend: document.getElementById("note-send"),
  round: document.getElementById("round"),
  roundTitle: document.getElementById("round-title"),
  roundList: document.getElementById("round-list"),
  roundText: document.getElementById("round-text"),
  roundClose: document.getElementById("round-close"),
};

/* The way back goes where you came from: the board's row leads back to
   `/board`, the front door's *Papers & decks* back to the front door, since
   landing in a sitting nobody opened is a trap. The caller says which in one
   query parameter, which survives a reload, a share and a cached shell. */
var CAME_FROM = { home: { href: "/", text: "\u2039 Everything",
                          title: "back to everything" },
                  /* The board reopens on the map it was left on. */
                  map: { href: BASE + "/board", text: "\u2039 Map",
                         title: "back to the map" } };

(function backWhereYouCameFrom() {
  var el = els.back;
  if (!el) return;
  /* Under a session, its board; a subject's library outside one has no board
     to go back to, so it goes back to everything. */
  if (BASE) {
    Array.prototype.forEach.call(document.querySelectorAll('a[href^="/board"]'),
      function (a) { a.setAttribute("href", BASE + a.getAttribute("href")); });
  }
  var from = "";
  try { from = new URLSearchParams(location.search).get("from") || ""; }
  catch (e) { from = ""; }
  var want = CAME_FROM[from] || (!BASE && SUBJECT ? CAME_FROM.home : null);
  if (!want) return;
  el.href = want.href;
  el.textContent = want.text;
  el.title = want.title;
})();

/* The board's own theme is `typeface.js`'s (`Typeface.theme`), applied
   before this page draws: one choice that follows the person from surface to
   surface. */

var docs = [];
var openDoc = null;          /* the document being read */
var openPages = 0;           /* how many pages it turned out to have */
var drawnPages = 0;          /* how many it had when the ink on it was drawn */
var noteFor = null;          /* the document a note is being written about */
var notePage = 0;

/* HOW OFTEN THE CHEAP QUESTION IS ASKED, and only while the page is visible.
   The stamp is a walk and a stat per document with no `pdfinfo` in it, so this
   is affordable where `/library.json` -- which reads titles out of sources --
   is not. A backgrounded tab asks nothing at all. */
var STAMP_EVERY = 4000;
var stampTimer = null;
var stamps = {};             /* id -> hash of where that document is and when */
var stampAll = "";           /* one hash of all of it */

/* WHAT WAS ASKED FOR AND HAS NOT LANDED. A turn was dispatched in the same
   request that filed the note, and it runs for a minute or for an hour. Kept
   where a reload finds it again, because a tablet put down and picked up is the
   normal case and "the board forgot you asked" is the silence this removes. */
var FLIGHT_KEY = LIB_SCOPE ? "library.flight:" + LIB_SCOPE : "library.flight";
var flight = null;           /* {id, ask, at, stamp} */

try { flight = JSON.parse(localStorage.getItem(FLIGHT_KEY) || "null"); }
catch (e) { flight = null; }

function remember(what) {
  flight = what;
  try {
    if (what) localStorage.setItem(FLIGHT_KEY, JSON.stringify(what));
    else localStorage.removeItem(FLIGHT_KEY);
  } catch (e) { /* a private window. The state still holds for this page. */ }
}

/* HOW LONG AGO, in the largest unit that is still true. A line that says "asked
   1440 minutes ago" is a line nobody reads, and this one is read while waiting. */
function since(at) {
  var mins = Math.max(0, Math.round((Date.now() - (at || 0)) / 60000));
  if (!mins) return "just now";
  if (mins === 1) return "a minute ago";
  if (mins < 60) return mins + " minutes ago";
  var hours = Math.round(mins / 60);
  if (hours < 24) return hours === 1 ? "an hour ago" : hours + " hours ago";
  var days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : days + " days ago";
}

function load() {
  return libFetch("/library.json", { credentials: "same-origin" })
    .then(function (r) { return r.json(); })
    .then(function (got) { paint(got || {}); })
    .catch(function () {
      /* The board is not answering. Say so here rather than leaving an empty
         page, which reads as a workspace with nothing in it. */
      els.none.hidden = false;
      els.none.textContent = "The board is not answering. Nothing is serving "
        + "this address at the moment.";
    });
}

function paint(got) {
  docs = got.documents || [];
  /* THE OPEN DOCUMENT IS A RECORD, AND THIS IS A NEW ONE OF IT. The reader
     stays open across a reload -- ink saved while drawing asks for the list
     again, so the row's mark count is right a second later -- and the record
     `say` reads to decide whether an empty note can be sent is whichever one
     was captured when the document was tapped. Leaving it stale is a page you
     have just drawn on refusing to send the ink. */
  if (openDoc) {
    docs.forEach(function (d) { if (d.id === openDoc.id) openDoc = d; });
    /* A WIPE CAN HAPPEN IN THIS VERY REPLY, with nothing moved on disk that
       would re-draw the reader, so what it took comes off the glass here. */
    if (openDoc.wiped) takeInk(openDoc, null, openDoc.wiped);
    if (ledger && !els.reader.hidden) ledger.open(openDoc);
  }
  if (noteFor) {
    docs.forEach(function (d) { if (d.id === noteFor.id) noteFor = d; });
  }
  els.where.textContent = got.workspace || "this workspace";
  els.count.textContent = docs.length
    ? docs.length + (docs.length === 1 ? " document" : " documents")
    : "";
  els.list.innerHTML = "";
  els.none.hidden = !!docs.length;
  if (!docs.length) {
    els.none.textContent = "Nothing has been written up in this workspace yet.";
    return;
  }

  openWanted();

  /* THE WRITE-UP THE SESSION IS ON, ABOVE THE LIST. The list is every
     document this workspace has written, so the set being compiled was
     somewhere in the middle of it and the owner landed on an old one. */
  paintCurrent(got);

  /* ROOT DOCUMENTS FIRST, WITH NO HEADING. A document at the workspace root
     has no directory to head it with, so it is simply the first row. */
  subject = got.subject || "";
  var rootDocs = [], grouped = [];
  docs.forEach(function (d) {
    if (d.dir) grouped.push(d); else rootDocs.push(d);
  });
  rootDocs.forEach(function (doc) { els.list.appendChild(row(doc)); });

  /* THREE GROUPS, IN THE SERVER'S ORDER: what the board made (each with its
     doc.json), what was already here, and the materials put here to be read.
     A heading only once there is more than one of them. Inside each group,
     GROUPED BY DIRECTORY, because the directory is the group: four stems in
     `paper1-trd-prediction/` are one piece of work, and a flat list of fifty
     rows says nothing about which those four are. */
  var groups = {};
  grouped.forEach(function (d) { groups[d.group || "legacy"] = true; });
  var many = Object.keys(groups).length > 1;
  var seenGroup = {};
  var here = null, part = null;
  grouped.forEach(function (doc) {
    var g = doc.group || "legacy";
    if (many && g !== part) {
      part = g;
      here = null;
      if (!seenGroup[g]) {
        seenGroup[g] = true;
        var gh = document.createElement("div");
        gh.className = "lib-group";
        gh.textContent = GROUP_WORDS[g] || g;
        els.list.appendChild(gh);
      }
    }
    if (doc.dir !== here) {
      here = doc.dir;
      var head = document.createElement("div");
      head.className = "lib-dir";
      head.textContent = here;
      els.list.appendChild(head);
    }
    els.list.appendChild(row(doc));
  });
}

/* THE CURRENT WRITE-UP, AT THE TOP. `got.current` is the compiled PDF the
   newest session on this subject pinned, and the server has already matched it
   to the document record whose `rel` it resolved to. The card opens that same
   record, so it goes through the one reader every other row uses. */
function paintCurrent(got) {
  var cur = got && got.current;
  if (!cur) return;
  var doc = null;
  docs.forEach(function (d) {
    if (!doc && ((cur.id && d.id === cur.id) || (cur.rel && d.rel === cur.rel))) {
      doc = d;
    }
  });
  var box = document.createElement("div");
  box.className = "lib-current";
  box.style.cssText = "border:1px solid var(--rule);border-radius:.5rem;"
    + "background:var(--paper-2);padding:.9rem;margin:0 .2rem 1rem;"
    + "display:flex;flex-direction:column;gap:.35rem";

  var head = document.createElement("div");
  head.textContent = "Current homework";
  head.style.cssText = "font-size:.66rem;font-weight:700;letter-spacing:.12em;"
    + "text-transform:uppercase;color:var(--ink-3)";
  box.appendChild(head);

  var title = document.createElement("strong");
  title.textContent = cur.title || (doc && doc.title) || "the current write-up";
  box.appendChild(title);

  var meta = document.createElement("span");
  meta.className = "lib-meta";
  meta.textContent = [
    cur.set || "",
    doc ? (doc.group === "material" ? "material"
      : (doc.type || doc.kind || "document")) : "",
    cur.iso ? "built " + cur.iso : "",
    doc && doc.pages ? doc.pages + (doc.pages === 1 ? " page" : " pages") : ""
  ].filter(Boolean).join("  ·  ");
  box.appendChild(meta);

  var acts = document.createElement("div");
  acts.className = "lib-acts";
  var open = act("Open the current writeup", "", function () {
    if (doc) read(doc);
  });
  open.disabled = !doc || !doc.pdf;
  acts.appendChild(open);
  if (doc && doc.group !== "material") {
    acts.appendChild(act("say what is wrong", "quiet", function () {
      say(doc, 0);
    }));
  }
  box.appendChild(acts);
  if (!doc) {
    var note = document.createElement("span");
    note.className = "lib-stale";
    note.textContent = "It is not in this library's list, so it cannot be "
      + "opened here.";
    box.appendChild(note);
  }
  els.list.insertBefore(box, els.list.firstChild);
}

/* THE DOCUMENT THE CALLER CAME FOR, opened once, with `?doc=<id>`, because
   a link that drops somebody on a list of forty documents has made them find
   it. An id the list does not have is a miss and opens nothing; asked once, so a reload of the
   list does not reopen a reader somebody has closed. */
var docAsked = null;
/* AND THE PAGE, where the caller named one: a thread sheet's write-up row asks
   for the page its heading is on, with `&page=<n>`. */
var pageAsked = 0;

function openWanted() {
  if (docAsked === null) {
    try {
      var q = new URLSearchParams(location.search);
      docAsked = q.get("doc") || "";
      pageAsked = Math.max(0, parseInt(q.get("page") || "0", 10) || 0);
    } catch (e) { docAsked = ""; }
  }
  if (!docAsked) return;
  var want = docAsked;
  docs.forEach(function (d) {
    if (d.id === want && d.pdf && docAsked) {
      docAsked = "";
      read(d, false, pageAsked);
      pageAsked = 0;
    }
  });
}

/* ------------------------------------------------- has anything moved yet */
/* ONE HASH, ASKED OFTEN. `/library.json` walks the workspace, reads a title out
   of every source and runs `pdfinfo` per PDF, and is cached for thirty seconds
   for that reason -- it is the wrong thing to poll. `/library/stamp` is stats
   only: where each document is, when its source and its PDF last changed, and
   how big they are. Nothing else is in it, so filing a note cannot move it and
   the page cannot redraw on its own feedback.

   DO NOT REACH FOR THE HUB'S STREAM HERE. `/events` carries the LESSON's
   payload, and this page opens no sitting on purpose. */
function poll() {
  if (stampTimer) clearTimeout(stampTimer);
  stampTimer = null;
  if (document.hidden) return;       /* a backgrounded tab asks nothing */
  libFetch("/library/stamp", { credentials: "same-origin" })
    .then(function (r) { return r.json(); })
    .then(function (got) { moved(got || {}); })
    .catch(function () { /* the poll is quiet about a board that is down; the
                            list's own fetch is what says so on the glass. */ })
    .then(function () {
      if (!document.hidden) stampTimer = setTimeout(poll, STAMP_EVERY);
    });
}

function moved(got) {
  if (!got.ok) return;
  var was = stamps;
  var now = got.documents || {};
  var first = !stampAll;
  stamps = now;
  /* WHAT LANDED. The overall hash says "ask for the list again"; the
     per-document one says "the document being read is the one that moved", and
     redrawing a 33-page deck because a different document was rebuilt is its
     own defect. */
  var changed = got.stamp !== stampAll;
  stampAll = got.stamp;
  if (first) { paintFlight(); return; }   /* the first answer is the baseline */
  if (!changed) { paintFlight(); return; }
  load();
  if (openDoc && now[openDoc.id] !== was[openDoc.id]) redraw();
  paintFlight();
}

/* WHAT WAS ASKED FOR, AND WHETHER IT HAS LANDED. Cleared by the document's own
   bytes moving -- not by a timer and not by the reply to the send, which says
   only that the turn was woken. */
function paintFlight() {
  if (flight && stamps[flight.id] && flight.stamp
      && stamps[flight.id] !== flight.stamp) {
    remember(null);
  }
  /* The document is gone (an overhaul may rename its source), so a turn held
     against it would wait for ever. Only once a stamp has been read, or the
     first pass clears what a reload just restored. */
  if (flight && stampAll && !stamps[flight.id]) remember(null);
  if (flight && !flight.stamp && stamps[flight.id]) {
    /* The send landed before the first stamp did. Take this one as the
       baseline, or the very next poll reads as the revision arriving. */
    flight.stamp = stamps[flight.id];
    remember(flight);
  }
  paintReaderSaid();
  var rows = els.list.querySelectorAll(".lib-flight");
  for (var i = 0; i < rows.length; i++) {
    rows[i].textContent = flightWords(rows[i].dataset.id);
    rows[i].hidden = !rows[i].textContent;
  }
}

function flightWords(id) {
  if (!flight || flight.id !== id) return "";
  return "being revised — asked " + since(flight.at)
    + ". This page re-draws it the moment the file changes.";
}

/* THE ONE LINE IN THE READER, and it carries both things a reader can be owed:
   that a turn is running on this document, and that the ink on it was drawn on
   a version with a different number of pages. */
function paintReaderSaid() {
  if (!openDoc) { els.readerSaid.hidden = true; return; }
  var said = [];
  var running = flightWords(openDoc.id);
  if (running) said.push(running);
  if (drawnPages && openPages && drawnPages !== openPages
      && window.Annotate && window.Annotate.marked().length) {
    /* Kept, not cleared: a ring somebody drew is theirs. But the mark on page 7
       may now be about a different page 7, and the page says so. */
    said.push("Your marks were drawn on a version with " + drawnPages
      + (drawnPages === 1 ? " page" : " pages")
      + "; this one has " + openPages
      + ". They are still here, on the page numbers they were made on.");
  }
  els.readerSaid.textContent = said.join(" ");
  els.readerSaid.hidden = !said.length;
}

var GROUP_WORDS = { artifact: "Made here", legacy: "Already here",
                    material: "Materials" };
var subject = "";            /* the subject this library is of, from the server */

/* WHERE AN ASKED-FOR DOCUMENT GOT TO, from its doc.json and mtimes. */
var STATUS_WORDS = { writing: "being written", failed: "did not land" };

function row(doc) {
  var box = document.createElement("div");
  box.className = "lib-row";
  box.dataset.group = doc.group || "legacy";

  var name = document.createElement("button");
  name.type = "button";
  name.className = "lib-name";
  name.textContent = doc.title || doc.stem;
  /* A document with no PDF cannot be read on the glass, and saying so on the
     button beats a viewer that opens empty. */
  name.disabled = !doc.pdf;
  name.onclick = function () { read(doc); };
  box.appendChild(name);

  var meta = document.createElement("span");
  meta.className = "lib-meta";
  meta.textContent = [
    doc.group === "material" ? "material"
      : (doc.type || doc.kind || "document"),
    doc.stem,
    (doc.formats || []).join(" · "),
    doc.pages ? doc.pages + (doc.pages === 1 ? " page" : " pages") : "",
    doc.pdf ? (doc.iso ? "built " + doc.iso : "") : "no PDF yet"
  ].filter(Boolean).join("  ·  ");
  box.appendChild(meta);

  /* THE ROW THE CARD ABOVE POINTS AT. The server sorts it first, and this says
     why it is first. */
  if (doc.current) {
    var current = document.createElement("span");
    current.className = "lib-current-tag";
    current.textContent = "current homework";
    current.style.cssText = "font-size:.74rem;font-weight:600;color:var(--note)";
    box.appendChild(current);
  }

  if (STATUS_WORDS[doc.status]) {
    var st = document.createElement("span");
    st.className = "lib-status";
    st.dataset.status = doc.status;
    st.textContent = STATUS_WORDS[doc.status];
    box.appendChild(st);
  }

  /* STALE IS ARITHMETIC, not a record: the source is newer than the PDF, so
     what is on the glass is not what the file says any more. */
  if (doc.stale) {
    var old = document.createElement("span");
    old.className = "lib-stale";
    old.textContent = "the source has changed since this PDF was built";
    box.appendChild(old);
  }

  if (doc.marks && doc.marks.pages) {
    var ink = document.createElement("span");
    ink.className = "lib-marks";
    ink.textContent = "marked up on " + doc.marks.pages
      + (doc.marks.pages === 1 ? " page" : " pages")
      + ", " + doc.marks.strokes
      + (doc.marks.strokes === 1 ? " stroke" : " strokes");
    box.appendChild(ink);
  }

  /* THE ROUNDS ARE READABLE. The turn writes `## What was changed` at the
     bottom of the feedback file, which is the answer to *did it do what I
     asked* -- and the row could say a document had had three rounds and not a
     word of what any of them did. */
  if ((doc.notes || []).length) {
    var rounds = document.createElement("button");
    rounds.type = "button";
    rounds.className = "lib-rounds";
    rounds.textContent = doc.notes.length
      + (doc.notes.length === 1 ? " round of feedback" : " rounds of feedback")
      + ", last on " + doc.notes[doc.notes.length - 1].day
      + " — read what changed";
    rounds.addEventListener("click", function () { openRounds(doc); });
    box.appendChild(rounds);
  }

  /* HOW MANY REQUESTS ARE STILL OPEN, and the way to them: the reader, with
     the changes pinned. A request is closed by accepting it, not by a round
     having happened. */
  if (doc.ledger && doc.ledger.rounds) {
    var open = document.createElement("button");
    open.type = "button";
    open.className = "lib-ledger";
    open.textContent = (doc.ledger.open
      ? doc.ledger.open + " of " + doc.ledger.items
        + (doc.ledger.items === 1 ? " request" : " requests") + " open"
      : "every request accepted")
      + (doc.pdf ? " — see the changes" : "");
    open.disabled = !doc.pdf;
    open.addEventListener("click", function () { read(doc, true); });
    box.appendChild(open);
  }

  /* WHAT IS RUNNING ON IT. Painted from the row rather than only from the
     reader, because the document being worked on is usually not the one open. */
  var going = document.createElement("span");
  going.className = "lib-flight";
  going.dataset.id = doc.id;
  going.textContent = flightWords(doc.id);
  going.hidden = !going.textContent;
  box.appendChild(going);

  var acts = document.createElement("div");
  acts.className = "lib-acts";
  if (doc.pdf) {
    acts.appendChild(act("read it", "quiet", function () { read(doc); }));
  }
  /* A WRITE-UP HAS TWO PDFs: the accessible reading copy above, and the formal
     turn-in copy beside it. Both are one row, both open in the reader, and the
     turn-in one saves as the file itself rather than a marked copy. */
  if (doc.turnin_pdf) {
    acts.appendChild(act("turn-in", "quiet", function () {
      read(doc, false, 0, true);
    }));
    acts.appendChild(act("save turn-in", "quiet", function () {
      window.open(libUrl("/library/download/" + encodeURIComponent(doc.id)),
                  "_blank", "noopener");
    }));
  }
  if (doc.group !== "material") {
    acts.appendChild(act("say what is wrong", "quiet", function () {
      say(doc, 0);
    }));
  }
  /* DELETE TAKES A SECOND TAP, and only a document with a doc.json or a
     material offers it: what was already here is somebody's own tree. A
     material is named by its path below materials/, never a path of the
     page's choosing; the server matches it against what it listed. */
  if (doc.artifact) {
    acts.appendChild(deleteButton(doc, "/doc/delete",
                                  { subject: subject, id: doc.id }));
  } else if (doc.group === "material" && /^materials\//.test(doc.rel || "")) {
    acts.appendChild(deleteButton(doc, "/material/delete",
      { subject: subject, name: doc.rel.slice("materials/".length) }));
  }
  box.appendChild(acts);
  return box;
}

function deleteButton(doc, route, body) {
  var armed = null;
  var b = act("delete", "quiet lib-delete", function () {
    if (!armed) {
      b.textContent = "tap again to delete";
      b.classList.add("armed");
      armed = setTimeout(function () {
        armed = null;
        b.textContent = "delete";
        b.classList.remove("armed");
      }, 4000);
      return;
    }
    clearTimeout(armed);
    armed = null;
    b.disabled = true;
    b.textContent = "deleting";
    libFetch(route, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().catch(function () { return {}; });
    }).then(function (got) {
      if (got && got.ok) {
        if (openDoc && openDoc.id === doc.id) closeReader();
        load();
        return;
      }
      b.disabled = false;
      b.classList.remove("armed");
      b.textContent = (got && got.error) || "could not delete";
    }).catch(function () {
      b.disabled = false;
      b.classList.remove("armed");
      b.textContent = "the board is not answering";
    });
  });
  return b;
}

/* DELETE THIS SUBJECT, from its own page outside any session. Its name must
   be typed, and the server refuses (409, with the reason) while anything is
   open on it. The
   directory goes to the trash for 30 days; its tracked files leave git in one
   commit. */
function paintDrop() {
  var box = document.getElementById("lib-drop");
  if (!box) return;
  var slug = SUBJECT.split("/")[1] || "";
  box.hidden = !!BASE || !slug || SUBJECT.split("/").length !== 2;
  if (box.hidden) return;
  var input = document.getElementById("lib-drop-name");
  var go = document.getElementById("lib-drop-go");
  var said = document.getElementById("lib-drop-said");
  document.getElementById("lib-drop-slug").textContent = slug;
  input.oninput = function () {
    go.disabled = input.value !== slug;
    said.hidden = true;
  };
  go.onclick = function () {
    if (input.value !== slug) return;
    go.disabled = true;
    said.hidden = false;
    said.textContent = "deleting " + SUBJECT + "…";
    fetch("/subject/delete", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: SUBJECT, typed: input.value })
    }).then(function (r) {
      return r.json().catch(function () { return {}; });
    }).then(function (got) {
      if (got && got.ok) {
        said.textContent = SUBJECT + " is in the trash.";
        goHome();
        return;
      }
      go.disabled = false;
      said.textContent = (got && got.error) || "it was not deleted";
    }).catch(function () {
      go.disabled = false;
      said.textContent = "the board did not answer; nothing was deleted";
    });
  };
}

/* ------------------------------------------------------------ the textbook */
/* A COURSE'S BOOK, IN ONE LINE: what `/textbook.json` says its index holds,
   the run going, or "Add the textbook". Adding needs the session this page is
   under, because this page opens no sitting: the PDF is uploaded into it, and
   `/textbook` files and indexes it. A `[textbook]` card arrives on that
   session's board when the index is done. */
var bookTimer = null;
var bookBusy = false;

function loadBook() {
  return libFetch("/textbook.json", { credentials: "same-origin" })
    .then(function (r) { return r.json(); })
    .then(function (got) { paintBook(got || {}); })
    .catch(function () { /* the documents' own load says the board is down */ });
}

function paintBook(got) {
  if (bookTimer) { clearTimeout(bookTimer); bookTimer = null; }
  if (!got.course) { els.book.hidden = true; return; }
  els.book.hidden = false;
  var prog = got.progress || {};
  var pdf = (got.pdfs || [])[0] || "";
  var line = "", add = false, state = "";
  if (got.running || prog.state === "running") {
    line = "Textbook: indexing " + (pdf || "the PDF")
      + (prog.step ? " (" + prog.step
         + (prog.total ? ", " + prog.done + " of " + prog.total : "") + ")" : "")
      + "…";
    bookTimer = setTimeout(loadBook, 5000);
  } else if (got.indexed) {
    line = "Textbook: " + (got.pdf || pdf) + ", " + got.chapters + " chapters, "
      + got.sections + " sections, " + got.exercises + " exercises"
      + ((got.doubts || []).length ? ", " + got.doubts.length + " doubt"
         + (got.doubts.length === 1 ? "" : "s") : "");
  } else if (prog.state === "failed") {
    state = "failed";
    line = "Textbook: indexing " + (pdf || "it") + " failed: " + (prog.error || "");
  } else if (pdf) {
    line = "Textbook: " + pdf + ", not indexed yet";
  } else if (BASE) {
    add = true;
  } else {
    line = "No textbook yet. Open this library from a session on the course "
      + "to add one.";
  }
  els.book.setAttribute("data-state", state);
  els.bookLine.textContent = line;
  els.bookLine.hidden = !line;
  els.bookAdd.hidden = !add;
  els.bookAdd.disabled = bookBusy;
}

function postLib(path, body) {
  return fetch(path, {
    method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {})
  }).then(function (r) { return r.json().catch(function () { return { ok: false }; }); });
}

function addBook(file) {
  if (!file || bookBusy || !BASE) return;
  if (!/\.pdf$/i.test(file.name || "")) {
    els.bookLine.hidden = false;
    els.bookLine.textContent = "That is not a PDF.";
    return;
  }
  bookBusy = true;
  els.bookAdd.disabled = true;
  els.bookLine.hidden = false;
  els.bookLine.textContent = "Uploading " + file.name + "…";
  var form = new FormData();
  form.append("f0", file, file.name);
  fetch(BASE + "/upload", { method: "POST", credentials: "same-origin", body: form })
    .then(function (r) { return r.json().catch(function () { return {}; }); })
    .then(function (up) {
      var one = (up && up.files || [])[0];
      if (!up || !up.ok || !one) throw new Error((up && up.error) || "the upload failed");
      return postLib(BASE + "/textbook", { upload: one.name });
    }).then(function (t) {
      if (!t || !t.ok) throw new Error((t && t.error) || "the textbook was not taken");
      bookBusy = false;
      loadBook();
    }).catch(function (e) {
      bookBusy = false;
      els.bookAdd.disabled = false;
      els.bookLine.textContent = (e && e.message) || "the board did not answer";
    });
}

els.bookAdd.onclick = function () { els.bookFile.click(); };
els.bookFile.onchange = function () {
  var f = els.bookFile.files && els.bookFile.files[0];
  els.bookFile.value = "";
  addBook(f);
};

function goHome() { window.location.href = "/"; }

function act(label, cls, fn) {
  var b = document.createElement("button");
  b.type = "button";
  b.className = cls;
  b.textContent = label;
  b.addEventListener("click", fn);
  return b;
}

/* ------------------------------------------------------- reading one */
/* THE ONE READER, `reader.js`: the pages, the pinch, the marked copy and every
   save of the ink are its. What is this page's own is the ledger's pins, the
   place kept across a re-draw, and the flag for ink drawn on another build. */
var reader = window.Reader ? window.Reader.mount({
  url: libUrl,
  /* A pinch takes the document off the re-draw's restore, and the page it
     lands on is the new anchor. */
  committed: function () { placeWanted = 0; noteAnchor(); },
  keep: {
    /* Only for the document on the glass: that is the only build this page
       knows it drew. */
    build: function (id) {
      if (!openBuild || !mineKey(id)) return null;
      /* Ink saved now is ink drawn on this build: the server stamps it so. */
      inkBuilds[id] = openBuild.digest;
      return openBuild;
    },
    url: libUrl("/annotate/save"),
    paint: function () { paintKept(); },
    saved: function (done) {
      if (done.some(function (d) { return d.ok; })) load();
    }
  }
}) : null;
var zoomer = reader ? reader.zoomer : null;

/* Whether the copy on offer is the formal turn-in file: it must not linger
   onto the reading copy of the same document, which has no such save. */
var offeredTurnin = false;

function read(doc, changes, page, turnin) {
  openDoc = doc;
  /* THE ROUNDS' REQUESTS, as pins on these pages -- on from the row's "see the
     changes", off (and one tap away) otherwise. */
  if (ledger) ledger.open(doc, !!changes);
  openBuild = null;
  inkBuilds = {};
  paintRebuilt(null);
  openPages = 0;
  drawnPages = 0;
  if (!reader) return;
  /* THE TURN-IN COPY IS THE SAME DOCUMENT'S OTHER PDF. Its pages are a
     different route, and the formal file is what gets saved; the reading copy
     is the default. */
  var formal = !!(turnin && doc.turnin_pdf);
  /* A page asked for is a place to be put, the way a re-draw puts the reader
     back: `keepPlace` lands on it as the pictures above it arrive. */
  reader.open({
    pagesUrl: libUrl(formal
      ? "/library/turnin/" + encodeURIComponent(doc.id)
      : "/library/view/" + encodeURIComponent(doc.id)),
    id: doc.id,
    title: formal ? (doc.turnin_title || doc.title || doc.stem)
                  : (doc.title || doc.stem),
    burn: formal ? "" : "library/" + doc.id,
    place: page > 1 ? page : 0,
    src: libUrl,
    drawing: drawing, page: pageMade, ink: inkCame, drawn: drawn,
    paint: paintKept,
    onClose: closed
  });
  /* The formal file is served as an attachment, so it can be saved without
     being burned into a new copy. */
  if (formal && reader.offerCopy) {
    offeredTurnin = true;
    reader.offerCopy({
      id: doc.id,
      name: doc.turnin_name || (doc.id + "-turn-in.pdf"),
      url: "/library/download/" + encodeURIComponent(doc.id),
      said: "The turn-in copy, ready to save."
    });
  } else if (offeredTurnin) {
    /* The reading copy has no separate file to save; drop the turn-in's. */
    offeredTurnin = false;
    if (reader.showCopy) reader.showCopy(null);
  }
}

/* THE SAME DOCUMENT AGAIN, BECAUSE ITS BYTES MOVED. Asked for by the stamp
   poll, never by the reader: a revision was dispatched in the same request that
   filed the note, and this is the half where it appears in front of you.

   The render cache is keyed on the PDF's own modification time -- `paper._digest`
   -- so a re-fetch gets the new pages rather than the old ones out of a cache. */
function redraw() {
  if (!openDoc || !reader || !reader.current) return;
  /* Never under a nib. Emptying the pages mid-stroke takes the page the stroke
     is on away from it, so the re-draw waits for the lift. */
  if (window.Annotate && window.Annotate.busy && window.Annotate.busy()) {
    setTimeout(redraw, 250);
    return;
  }
  var page = pageInView();
  reader.redraw(page, page ? pageOffset(page) : 0);
}

/* How far the page's top edge sits below the scroller's, so a re-draw puts it
   back to the pixel rather than to the top of the page. */
function pageOffset(n) {
  var el = els.readerPages.querySelector('.lib-page[data-page="' + n + '"]');
  if (!el) return 0;
  return el.getBoundingClientRect().top
    - els.readerPages.getBoundingClientRect().top;
}

/* WHERE THE READER WAS, PUT BACK. A picture has no height until it has decoded,
   so a scroll position set the instant the markup exists lands nowhere: the
   page is restored as the images above it arrive, and stops being restored once
   they all have. Otherwise a 33-page deck comes back at page 1 after a one-line
   fix, which is its own defect. */
var placeWanted = 0;
var placeAt = 0;
var placeUntil = 0;

function keepPlace() {
  if (!placeWanted || Date.now() > placeUntil) { placeWanted = 0; return; }
  var want = els.readerPages.querySelector(
    '.lib-page[data-page="' + placeWanted + '"]');
  if (!want) return;
  /* Against the SCROLLER'S OWN rectangle, for the reason `pageInView` gives:
     `offsetTop` is measured from whichever ancestor happens to be positioned. */
  var top = els.readerPages.getBoundingClientRect().top + placeAt;
  els.readerPages.scrollTop += want.getBoundingClientRect().top - top;
  noteAnchor();
}

/* THE PAGE STAYS UNDER THE PEN. The pen reads a page's rectangle once, when
   the nib lands (`annotate.js`, `follow`), and corrects it only for a scroll --
   so anything that moves the pages by LAYOUT puts the rest of the stroke off by
   exactly that much, and puts the next word somewhere the hand did not aim.
   Here the pages move by layout all the time: the bar re-wraps as *saved · 12
   pages* grows, a line above the pages appears or re-words itself on every
   stamp poll, and a picture that decodes above the glass pushes everything
   under it down. iOS Safari has no scroll anchoring, so this is it by hand:
   the page on the glass keeps its place on the screen, whatever above it
   changed size. `overflow-anchor: none` in `library.css` keeps a browser that
   has its own from correcting twice. */
var anchor = null;          /* { el, top }: a page and where it was on screen */
var anchorWatch = null;

function noteAnchor() {
  var pages = els.readerPages.querySelectorAll(".lib-page");
  var top = els.readerPages.getBoundingClientRect().top;
  anchor = null;
  for (var i = 0; i < pages.length; i++) {
    var r = pages[i].getBoundingClientRect();
    if (r.bottom > top) { anchor = { el: pages[i], top: r.top }; return; }
  }
}

function holdAnchor() {
  if (els.reader.hidden) return;
  if (placeWanted && Date.now() <= placeUntil) { keepPlace(); return; }
  if (!anchor || !anchor.el.isConnected) { noteAnchor(); return; }
  var moved = anchor.el.getBoundingClientRect().top - anchor.top;
  if (moved) els.readerPages.scrollTop += moved;
  noteAnchor();
}

function watchLayout(el) {
  if (!el) return;
  if (!anchorWatch) {
    if (typeof window.ResizeObserver !== "function") return;
    anchorWatch = new window.ResizeObserver(holdAnchor);
  }
  anchorWatch.observe(el);
}

els.readerPages.addEventListener("scroll", noteAnchor, { passive: true });
[document.getElementById("reader-bar"), els.readerSaid, els.readerRebuilt,
 els.readerCopy].forEach(watchLayout);

/* THE ROUND AS PAIRS -- what was written, and what was done -- with a pip on
   the page for each: `ledger.js`. A pair judged asks for the list again,
   because the row says how many are open; a jump is a scroll of our own, so
   the anchor is taken where it landed; and "not fixed — send them" is the
   filing panel, which carries every reopened pair. */
var ledger = window.Ledger ? window.Ledger.make({
  pages: els.readerPages, button: els.readerChanges, changed: load, url: libUrl,
  zoom: zoomer,
  send: function (doc) { say(doc, 0); },
  scrolled: function () { placeWanted = 0; noteAnchor(); },
}) : null;

/* The reader's hooks for one drawing of the open document. */
function drawing(h, place, at) {
  openPages = 0;
  placeWanted = place || 0;
  placeAt = at || 0;
  /* Eight seconds is the whole budget for putting somebody back where they
     were. Past that they have scrolled somewhere themselves and a jump is
     the page taking the document off them. */
  placeUntil = Date.now() + 8000;
  paintReaderSaid();
}

/* A picture landing moves the place only when its box had no shape before it:
   a reply without `sizes`. With them every page is its own height from the
   start, `drawn` lands the place once, and a load putting it back again is a
   yank -- the reader asks for the pages ahead as somebody scrolls (`reader.js`,
   `ahead`), so each would snap them back to the place mid-swipe. */
function pageMade(fig, img) {
  watchLayout(fig);
  if (!img.hasAttribute("width")) img.addEventListener("load", keepPlace);
}

/* AND THE PLACE IS GIVEN UP THE MOMENT SOMEBODY TOUCHES THE PAGES. A finger,
   the Pencil or a wheel on them is the person taking the document, and from
   then on `holdAnchor` keeps the page they have on the glass where it is
   rather than taking them back to the one the re-draw wanted. Passive: it
   only forgets a number, and must not put a scroll on the main thread. */
["touchstart", "wheel"].forEach(function (type) {
  els.readerPages.addEventListener(type, function () {
    if (placeWanted) { placeWanted = 0; noteAnchor(); }
  }, { passive: true });
});

/* Marks made on this document before, put back. They came with the pages:
   this page holds no live payload to read them out of, because it opens no
   sitting. KEPT ACROSS A RE-DRAW for the same reason -- the keys are
   `doc/<id>/p<n>` and are the document's, not this drawing's. */
function inkCame(got) {
  if (openDoc) takeInk(openDoc, got.ink || {}, got.wiped || null);
}

function drawn(got, h) {
  openPages = h.pages;
  /* THE BUILD ON THE GLASS, handed back with every save of this document's
     ink -- and the flag, when ink on it was drawn on another. */
  openBuild = got.build || null;
  inkBuilds = got.builds || {};
  paintRebuilt(got.rebuilt || null);
  /* HOW MANY PAGES THE INK WAS DRAWN ON. Taken the first time this document
     is drawn with marks on it, so a later re-draw can say out loud that the
     deck reflowed under them. */
  if (!drawnPages && window.Annotate && window.Annotate.marked().length) {
    drawnPages = openPages;
  }
  keepPlace();
  paintPen();
  paintKept();
  paintReaderSaid();
  /* The pins go on the pages just drawn, and are asked for again: a re-draw
     is a rebuild, and a rebuild is where a round's answers land. */
  if (ledger) { ledger.redraw(); ledger.refresh(); }
}

/* ONE STROKE, COMPARABLE. Every field but the `_` caches, keys sorted: the
   glass's copy and the server's buried one both parse from the same JSON. */
function inkSig(s) {
  var o = {};
  Object.keys(s || {}).sort().forEach(function (k) {
    if (k.charAt(0) !== "_") o[k] = s[k];
  });
  return JSON.stringify(o);
}

/* The server's ink for `doc`, put on the glass, minus spent ink, because
   `load` never takes a mark away (this device's copy wins). A saved page the
   server lacks is dropped. A page the server still has keeps this device's
   copy, since a view can be older than the last save, unless the server says
   it changed it: `wiped`, the strokes a landed round took off
   (`library.wiped`). A saved page showing any of those is dropped and taken
   again; a page still owed a save sheds just those strokes (`Annotate.shed`)
   so its save cannot write them back. With no `have`, every page sheds them. */
function takeInk(doc, have, wiped) {
  if (!window.Annotate) return;
  var A = window.Annotate;
  if (A.drop) {
    var owed = A.unsaved();
    var mine = "doc/" + doc.id + "/";
    A.marked().forEach(function (id) {
      if (id.indexOf(mine) !== 0) return;
      var gone = wiped && wiped[id] ? wiped[id].map(inkSig) : [];
      var taken = function (s) { return gone.indexOf(inkSig(s)) >= 0; };
      var shows = gone.length > 0 && A.payload(id, false).strokes.some(taken);
      if (!have || owed.indexOf(id) >= 0) {
        if (shows && A.shed) A.shed(id, taken);
        return;
      }
      if (!(id in have) || shows) {
        A.drop(id);
      }
    });
  }
  if (have) A.load(have);
}

/* Shut, by the reader's ✕ or Escape. What is owed is saved by the reader
   first; this is what is the page's to let go of. */
function closeReader() { if (reader) reader.close(); }

function closed() {
  if (window.Annotate) {
    window.Annotate.setOn(false);
    /* The store outlives the document, and the next one opened has its own
       page 1. Keeping last document's ink keyed against it would draw one
       paper's marks over another's. */
    window.Annotate.forget();
  }
  openDoc = null;
  openBuild = null;
  inkBuilds = {};
  openPages = 0;
  drawnPages = 0;
  placeWanted = 0;
  offeredTurnin = false;
  if (ledger) ledger.close();
  els.readerSaid.hidden = true;
  paintRebuilt(null);
  paintPen();
  paintKept();
}

/* ------------------------------------------------------------- the pen */
/* ON THE PAGE, NOT ON A SECOND SURFACE. The layer is inert until this is on,
   so scrolling a long document behaves exactly as it did before. */
function paintPen() {
  var on = !!(window.Annotate && window.Annotate.isOn());
  els.readerPen.disabled = !window.Annotate || !openPages || !!penHeld;
  els.readerPen.classList.toggle("on", on);
  els.readerPen.classList.toggle("sending", !!penHeld);
  els.readerPen.textContent = penHeld ? "sending…"
    : on ? "✎ done marking" : "✎ mark it up";
  if (annBar) annBar.show(on);
  if (window.ViewPin) window.ViewPin.update();
}

els.readerPen.onclick = function () {
  if (!window.Annotate || penHeld) return;
  setPen(!window.Annotate.isOn());
};

/* THE PEN WAITS WHILE A SEND IS IN THE AIR, from its pictures to its reply.
   A stroke drawn then is either missing from a picture already taken or on a
   page the reply is about to take off the glass, and a second tap would send
   the same ink twice. So the pen is switched off and the button says
   *sending…*; it comes back on afterwards if it was on and the same document
   is still open. */
var penHeld = null;                  /* { doc, was }: the send holding the pen */

function holdPen() {
  if (!window.Annotate || penHeld) return;
  penHeld = { doc: openDoc ? openDoc.id : "", was: window.Annotate.isOn() };
  window.Annotate.setOn(false);
  paintPen();
}

function freePen() {
  if (!penHeld) return;
  var was = penHeld;
  penHeld = null;
  if (was.was && window.Annotate && openDoc && openDoc.id === was.doc) {
    window.Annotate.setOn(true);
  }
  paintPen();
}

function setPen(next) {
  window.Annotate.setOn(next);
  if (!next) savePen();
  paintPen();
}

/* THE BOARD'S OWN TOOLS, on the page. Pen, eraser, loop, clipboard, colours,
   nibs and undo, built by `annbar.js`; its "done" is this switch turned off. */
var annBar = window.AnnBar && window.Annotate
  ? window.AnnBar.mount({ onDone: function () { setPen(false); } })
  : null;

/* And both bars stay on the glass while a slide is pinched (`viewpin.js`), so
   finishing and sending stay reachable when zoomed in. */
if (window.ViewPin) {
  window.ViewPin.pin(document.getElementById("reader-bar"),
                     { edge: "top", spacer: document.getElementById("reader"), z: "5" });
  if (annBar) window.ViewPin.pin(annBar.node, { edge: "bottom" });
}

/* HOW LONG A SEND WAITS FOR ONE PAGE'S IMAGE. A page is rendered by the board
   on first ask, so this is generous; past it the page goes without a picture,
   and the note goes without that page's picture.
   `window.PICTURE_WAIT_MS` overrides it. */
var PICTURE_WAIT = 10000;

function decoded(img) { return !!img && img.naturalWidth > 0; }

/* ONE PAGE'S IMAGE, LOADED AND DECODED, before a picture is made of it. Pages
   past the second are `loading="lazy"`, so one never scrolled to has no pixels
   and no height, and `Annotate.picture` makes nothing of it. So the image is
   asked for now and waited on, all within one `PICTURE_WAIT`. Switching lazy
   to eager can start a new request, which rejects a `decode()` already
   waiting; a rejection waits for the image's `load` and decodes once more.
   Resolves to whether it decoded. */
function decodePage(img) {
  if (!img) return Promise.resolve(false);
  if (decoded(img)) return Promise.resolve(true);
  img.setAttribute("loading", "eager");
  return new Promise(function (resolve) {
    var done = false;
    var finish = function () {
      if (done) return;
      done = true;
      clearTimeout(timer);
      img.removeEventListener("load", again);
      img.removeEventListener("error", finish);
      resolve(decoded(img));
    };
    var again = function () {
      img.removeEventListener("load", again);
      if (done) return;
      if (typeof img.decode !== "function") { finish(); return; }
      img.decode().then(finish, finish);
    };
    var timer = setTimeout(finish, window.PICTURE_WAIT_MS || PICTURE_WAIT);
    if (typeof img.decode === "function") {
      img.decode().then(finish, function () {
        if (done) return;
        if (img.complete && decoded(img)) again();
        else {
          img.addEventListener("load", again);
          img.addEventListener("error", finish);
        }
      });
    } else {
      img.addEventListener("load", finish);
      img.addEventListener("error", finish);
    }
  });
}

/* Each page of `docId` with ink on it, saved with a picture of the page and
   its ink (`Annotate.picture`), so the note's "open the image" has an image to
   open. EVERY SUCH PAGE IS DECODED FIRST (`decodePage`), and the layers are
   sized against the decoded pages, because a page with no picture is a page
   the send cannot carry. A page not drawn in the reader has no picture to make
   and is left alone: its strokes are already on disk. Never a send -- the
   note is the send. INK DRAWN ON ANOTHER BUILD IS NOT PICTURED: the page on
   the glass is the new build's, and old ink burned over it points at words
   that have moved; the round crops it from its own build instead. Resolves
   to the keys whose picture the board took. */
function savePictures(docId) {
  if (!window.Annotate || !window.Annotate.picture || !openDoc
      || openDoc.id !== docId) return Promise.resolve([]);
  var mine = "doc/" + docId + "/p";
  var imgOf = function (id) {
    var n = id.slice(mine.length);
    var fig = els.readerPages.querySelector('.lib-page[data-page="' + n + '"]');
    return fig && fig.querySelector("img");
  };
  var ids = window.Annotate.marked().filter(function (id) {
    return id.indexOf(mine) === 0
      && !(openBuild && inkBuilds[id] && inkBuilds[id] !== openBuild.digest);
  });
  var waited = ids.some(function (id) { return !decoded(imgOf(id)); });
  return Promise.all(ids.map(function (id) { return decodePage(imgOf(id)); }))
  .then(function () {
    if (waited) window.Annotate.redrawAll();
    return Promise.all(ids.map(function (id) {
      var img = imgOf(id);
      var png = img ? window.Annotate.picture(id, img) : "";
      if (!png) return Promise.resolve(null);
      var body = window.Annotate.payload(id, false);
      body.png = png;
      return libFetch("/annotate/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(body)
      }).then(function (r) { return r && r.ok ? id : null; },
              function () { return null; });
    }));
  }).then(function (got) { return got.filter(Boolean); });
}

/* WHERE THE INK IS, SAID ON THE BAR. The save itself -- kept owed on a
   failure, retried on a timer, on `online` and on the page being looked at
   again, flushed with `keepalive` when the page goes hidden -- is
   `inkkeep.js`, the one path every reader's ink takes, made by `reader.js`.
   What is this page's own is which build a key was drawn on, and the re-draw
   after a save lands: the row carries how many pages are marked, and the note
   dialog decides whether the send button is live off the same number. */
var openBuild = null;                /* the build on the glass: `got.build` */
var inkBuilds = {};                  /* key -> the digest its ink was drawn on */
var keeper = reader ? reader.keeper : null;

function mineKey(id) {
  return !!openDoc && id.indexOf("doc/" + openDoc.id + "/") === 0;
}

function savePen(opts) {
  return keeper ? keeper.save(opts) : Promise.resolve([]);
}

function inkOwed() { return !!keeper && keeper.owed(); }

function pagesMarked() {
  if (!window.Annotate || !openDoc) return 0;
  return window.Annotate.marked().filter(mineKey).length;
}

function paintKept() {
  if (!els.readerKept) return;
  var n = pagesMarked();
  var said = window.InkKeep
    ? window.InkKeep.words(inkOwed(), !!keeper && keeper.failed(), n)
    : { text: "", cls: "" };
  els.readerKept.textContent = said.text;
  els.readerKept.className = "reader-kept" + (said.cls ? " " + said.cls : "");
  els.readerKept.hidden = !said.text;
  if (reader) reader.paintKeep();
}

if (keeper) {
  window.Annotate.onChange(function () {
    keeper.queue();
    paintPen();
    paintKept();
  });
}
/* ------------------------------------------------ ⤓ keep a marked copy */
/* THE INK, BURNED INTO A NEW PDF, and never over the original: the reader's
   `keepCopy`, with `library/<id>`, which writes it where the library does not
   list it and git does not carry it. The rebuilt flag offers the same. */
if (els.readerRebuiltKeep) {
  els.readerRebuiltKeep.onclick = function () { if (reader) reader.keepCopy(); };
}

/* INK KNOWS ITS BUILD. A document rebuilt since its marks were drawn moves its
   text under them without a word, so the reader says so above the pages -- and
   offers the marked copy, which is burned from the build they were drawn on
   while that rendering is still in the page cache, and otherwise says it
   cannot be. */
function paintRebuilt(flag) {
  if (!els.readerRebuilt) return;
  if (!flag) { els.readerRebuilt.hidden = true; return; }
  els.readerRebuilt.hidden = false;
  els.readerRebuiltSaid.textContent = "These marks were drawn on the "
    + (flag.when || "an earlier") + " build; the document has been rebuilt since."
    + (flag.copy ? "" : " " + (flag.detail || "A marked copy of that build cannot be made."));
  els.readerRebuiltKeep.hidden = !flag.copy;
}

/* WHICH PAGE THEY ARE LOOKING AT. A note written while reading page 14 is
   about page 14, and asking for the number is a question whose answer is on the
   screen already -- so it is read off the scroll rather than typed. */
els.readerSay.onclick = function () { say(openDoc, pageInView()); };

function pageInView() { return reader ? reader.pageInView() : 0; }

/* ---------------------------------------------------- saying what is wrong */
/* ONE KIND OF INK, ONE SEND. The marks and the words go to `/library/feedback`
   as one round, and the `[revise]` turn it asks for decides what they are:
   an edit to the document's source, or where the work goes next, which it
   writes in the subject's TUTOR.md. */
function say(doc, page) {
  if (!doc) return;
  noteFor = doc;
  notePage = page || 0;
  els.noteTitle.textContent = doc.title || doc.stem;
  els.noteWhere.textContent = doc.rel;
  /* WHAT WAS BEING TYPED, BACK. Kept on this device per document on every
     keystroke, so a reload, a closed tab or an app evicted overnight costs
     nothing -- and gone only when the note is actually filed. */
  var draft = draftOf(doc.id);
  els.noteText.value = (draft && draft.text) || "";
  els.noteSaid.hidden = true;
  els.notePage.hidden = !notePage;
  if (notePage) els.notePage.textContent = "about page " + notePage;
  els.noteSend.textContent = "send it";
  paintMarksLine();
  paintSend();
  noteMerge = [];
  noteSplit = [];
  askSplit();
  els.note.hidden = false;
  els.noteBody.scrollTop = 0;
  fitNote();
  /* THE KEYBOARD ONLY WHEN THERE IS SOMETHING TO TYPE. On an iPad it takes
     half the glass, and with ink waiting the ink is the whole message -- so
     the box is focused for a note that has nothing else, or a draft to go
     on with, and otherwise "send it" is what is in front of them. */
  if (els.noteText.value.trim() || (!inkWaiting(doc) && !reopenedOn(doc))) {
    focusField(els.noteText);
  }
}

/* THE PANEL IS THE SIZE OF WHAT CAN BE SEEN. A fixed `inset: 0` box on iOS
   is the layout viewport, which the keyboard does not shrink, so with the
   keyboard up its bottom -- the buttons -- was under the keys. While it is
   open the panel follows `visualViewport`, and goes back to `inset: 0` when
   it shuts or where there is none. */
function fitNote() {
  var vv = window.visualViewport;
  var s = els.note.style;
  if (!vv || els.note.hidden) {
    s.top = s.left = s.width = s.height = s.bottom = s.right = "";
    return;
  }
  s.top = vv.offsetTop + "px";
  s.left = vv.offsetLeft + "px";
  s.width = vv.width + "px";
  s.height = vv.height + "px";
  s.bottom = s.right = "auto";
}

var noteFrame = 0;
function fitNoteSoon() {
  if (noteFrame || els.note.hidden) return;
  noteFrame = (window.requestAnimationFrame || function (fn) {
    return setTimeout(fn, 16);
  })(function () { noteFrame = 0; fitNote(); });
}

if (window.visualViewport) {
  ["resize", "scroll"].forEach(function (ev) {
    window.visualViewport.addEventListener(ev, fitNoteSoon);
  });
}
window.addEventListener("orientationchange", fitNoteSoon);

function shutNote() {
  els.note.hidden = true;
  noteFor = null;
  fitNote();
}

/* ------------------------------------------- the split, before it goes */
/* EACH INKED REGION AND EACH PARAGRAPH IS ONE REQUEST, and the panel shows
   the split the server would make -- `POST /library/ledger/preview`, which
   writes nothing -- with a tap to make a page's marks one request. Asked when
   the panel opens and again once the typing pauses. */
var noteMerge = [];
var noteSplit = [];
var splitTimer = null;
var splitAsked = 0;

function askSplit() {
  if (!noteFor) {
    noteSplit = [];
    if (window.Ledger) window.Ledger.preview(els.noteItems, [], noteMerge, toggleMerge);
    return;
  }
  var mine = ++splitAsked;
  var forDoc = noteFor.id;
  libFetch("/library/ledger/preview", {
    method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ document: forDoc, text: els.noteText.value,
                           page: notePage, merge: noteMerge })
  }).then(function (r) { return r.json(); }).then(function (got) {
    if (mine !== splitAsked || !noteFor || noteFor.id !== forDoc) return;
    noteSplit = (got && got.ok && got.items) || [];
    if (window.Ledger) window.Ledger.preview(els.noteItems, noteSplit, noteMerge, toggleMerge);
    paintSend();
  }).catch(function () { /* the split is a courtesy; the send still works */ });
}

function toggleMerge(page) {
  var at = noteMerge.indexOf(page);
  if (at < 0) noteMerge.push(page);
  else noteMerge.splice(at, 1);
  askSplit();
}

function laterSplit() {
  if (splitTimer) clearTimeout(splitTimer);
  splitTimer = setTimeout(askSplit, window.SPLIT_WAIT || 600);
}

/* WHAT GOES WITH IT: every page of ink the note carries. */
function paintMarksLine() {
  var ink = inkWaiting(noteFor);
  els.noteMarks.hidden = !ink;
  if (ink) {
    els.noteMarks.textContent = "Your marks on " + ink
      + (ink === 1 ? " page" : " pages")
      + " go with this. Send it with nothing typed and the ink is the feedback.";
  }
}


/* Live as soon as there is either half of a complaint. The marks are already
   on disk, so nothing has to be collected here -- the server reads them where
   it reads the text. */
function reopenedOn(doc) {
  return (doc && doc.ledger && doc.ledger.reopened) || 0;
}

/* HOW MANY PAGES OF INK A NOTE WOULD CARRY: every marked page. */
function inkWaiting(doc) {
  return ((doc && doc.marks) || {}).pages || 0;
}

function paintSend() {
  /* A REQUEST REOPENED ON AN EARLIER ROUND IS SOMETHING TO SEND, with nothing
     typed and nothing drawn: it rides the next round under its own id. */
  var ink = inkWaiting(noteFor);
  els.noteSend.disabled = !els.noteText.value.trim() && !ink
    && !reopenedOn(noteFor);
}

/* ------------------------------------------------------ drafts, kept */
var DRAFT_KEY = scoped("library.draft:");

function draftKey(id) { return DRAFT_KEY + id; }

function draftOf(id) {
  try {
    var d = JSON.parse(localStorage.getItem(draftKey(id)) || "null");
    return d && typeof d === "object" ? d : null;
  } catch (e) { return null; }
}

function keepDraft() {
  if (!noteFor) return;
  var text = els.noteText.value;
  var key = draftKey(noteFor.id);
  try {
    if (!text.trim()) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(
      { text: text, at: Date.now() }));
  } catch (e) { /* private mode or full: the textarea still holds it */ }
}

function dropDraft(id) {
  try { localStorage.removeItem(draftKey(id)); } catch (e) {}
}

els.noteText.addEventListener("input", paintSend);
els.noteText.addEventListener("input", keepDraft);
els.noteText.addEventListener("input", laterSplit);

els.noteCancel.onclick = shutNote;

/* ------------------------------------------------- reading a round back */
function openRounds(doc) {
  els.roundTitle.textContent = doc.title || doc.stem;
  els.roundList.innerHTML = "";
  els.roundText.textContent = "";
  var rounds = (doc.notes || []).slice().reverse();      /* newest first */
  rounds.forEach(function (note, i) {
    var b = act(note.day + " · v" + note.v, "quiet", function () {
      showRound(doc, note, b);
    });
    els.roundList.appendChild(b);
    if (!i) showRound(doc, note, b);
  });
  els.round.hidden = false;
}

function showRound(doc, note, button) {
  var all = els.roundList.querySelectorAll("button");
  for (var i = 0; i < all.length; i++) all[i].classList.remove("on");
  if (button) button.classList.add("on");
  els.roundText.textContent = "reading…";
  /* THE ID AND THE NAME, both matched on the server against what discovery
     found beside this document. Never a path -- the server holds the only
     mapping from one to the other. */
  libFetch("/library/note/" + encodeURIComponent(doc.id) + "/"
        + encodeURIComponent(note.name), { credentials: "same-origin" })
    .then(function (r) { return r.json(); })
    .then(function (got) {
      els.roundText.textContent = (got && got.ok)
        ? (got.text || "") + (got.truncated ? "\n\n… (longer than this)" : "")
        : "That round could not be read: "
          + ((got && got.error) || "the board refused it") + ".";
    })
    .catch(function () {
      els.roundText.textContent = "The board is not answering.";
    });
}

els.roundClose.onclick = function () { els.round.hidden = true; };

els.noteSend.onclick = function () {
  var said = els.noteText.value.trim();
  /* The same count `paintSend` lit the button on, so a tap on a live button
     is never a tap that does nothing. */
  var ink = inkWaiting(noteFor) + reopenedOn(noteFor);
  if (!noteFor) return;
  if (!said && !ink) return;
  var was = els.noteSend.textContent;
  var forDoc = noteFor.id;
  els.noteSend.disabled = true;
  els.noteSend.textContent = "sending…";
  holdPen();
  /* THE PICTURES GO FIRST. The note tells the turn to open each page's image,
     and an autosave never carries one (`Annotate.payload` makes it only for a
     send). So each page of the open document carrying fix ink is saved once
     more with that ink drawn over the page itself, and only then is the note
     filed. */
  savePen().then(function () { return savePictures(forDoc); },
                 function () { return savePictures(forDoc); })
  .then(function () { return libFetch("/library/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    /* THE ID, and the page if there is one. Never the path -- the server holds
       the only mapping from one to the other. */
    body: JSON.stringify({ document: forDoc, text: said, page: notePage,
                           merge: noteMerge.slice() })
  }); }).then(function (r) {
    /* ONLY THE BOARD'S OWN YES IS A YES. A proxy's error page or a crash's 500
       parses as nothing, and nothing read as "filed" -- the ink still waiting
       and the panel saying it had gone. */
    return r.json().catch(function () { return null; }).then(function (got) {
      if (r.ok === false && !(got && got.ok === false && got.error)) {
        return { ok: false, error: "the board answered " + (r.status || "with an error")
                                   + " and nothing was asked" };
      }
      return got;
    });
  }).then(function (got) {
    freePen();
    els.noteSaid.hidden = false;
    if (!got || got.ok !== true) {
      els.noteSaid.className = "note-said bad";
      /* A REFUSAL NAMES WHAT IS IN THE WAY and nothing was written -- an
         overhaul against an uncommitted source is the one that matters, since
         git is the only undo it has. Said here in the server's own words. */
      els.noteSaid.textContent = ((got && got.error)
        || "the board refused it") + ".";
      els.noteSend.disabled = false;
      els.noteSend.textContent = was;
      return;
    }
    /* FILED IS NOT SENT. The note is on disk but no turn was woken (the inbox
       could not be written, or no session would take it), so the server left
       the ink waiting and counts the round nowhere: this says so in red, keeps
       the words, and leaves the button live for the retry, which files the
       same ink again. */
    if (!got.asked) {
      els.noteSaid.className = "note-said bad";
      els.noteSaid.textContent = "Not sent: "
        + (got.detail || "the tutor could not be asked") + ". Your marks are "
        + "still waiting; send it again.";
      els.noteSend.disabled = false;
      els.noteSend.textContent = was;
      load();
      return;
    }
    els.noteSaid.className = "note-said";
    els.noteSaid.textContent = "Filed at " + got.rel + ". "
      + (got.items ? "It is " + got.items + (got.items === 1 ? " request" : " requests")
         + ", " + (got.ids || []).join(", ") + ", each answered by id. " : "")
      + (got.marks
         ? "Your marks on " + got.marks
           + (got.marks === 1 ? " page went" : " pages went") + " with it. "
         : "")
      + (got.detail || "");
    els.noteSend.textContent = "sent";
    els.noteText.value = "";
    /* FILED, so the draft goes -- here and nowhere earlier. A refusal above
       returned before this line, and its words are still waiting. */
    dropDraft(forDoc);
    /* WHAT IS NOW IN FLIGHT. The reply says a turn was woken, which is not the
       same as the document having changed -- so this is held against the
       document's own stamp and is cleared by its bytes moving, nothing else. */
    if (got.asked) {
      remember({ id: forDoc, ask: "revise", at: Date.now(),
                 stamp: stamps[forDoc] || "" });
      paintFlight();
    }
    /* The list carries how many rounds a document has had, so it is worth
       being right about a second after one lands. */
    load();
  }).catch(function () {
    /* NO ANSWER IS NOT NO. The round may have been filed before the reply was
       lost, so the list is asked again, and the button is live only while the
       reloaded document still has marks waiting or words were typed. */
    freePen();
    els.noteSaid.hidden = false;
    els.noteSaid.className = "note-said bad";
    els.noteSaid.textContent = "The board did not answer; this may or may not "
      + "have been filed.";
    els.noteSend.textContent = was;
    els.noteSend.disabled = true;
    load().then(function () {
      var now = null;
      docs.forEach(function (d) { if (d.id === forDoc) now = d; });
      els.noteSend.disabled = !(said || inkWaiting(now) > 0);
    });
  });
};

document.addEventListener("keydown", function (ev) {
  if (ev.key !== "Escape") return;
  if (ledger && ledger.escape()) return;
  if (!els.round.hidden) els.roundClose.onclick();
  else if (!els.note.hidden) els.noteCancel.onclick();
  else if (!els.reader.hidden) closeReader();
});

paintPen();
paintDrop();
load();
loadBook();
poll();
/* A document is rebuilt by a job, a compile, or the revision this page just
   asked for. While the page is in front of somebody the stamp poll is what
   notices; coming BACK to it after it was backgrounded re-asks both, because
   the poll stops when the tab does. */
document.addEventListener("visibilitychange", function () {
  if (document.hidden) {
    if (stampTimer) clearTimeout(stampTimer);
    stampTimer = null;
    return;
  }
  load();
  loadBook();
  poll();
});
