/* ==========================================================================
   library.js -- every document this workspace has written, on one surface.

   Six rules this page keeps:

     1. AN ID, NEVER A PATH. What goes over the wire is the id `library.py`
        handed out, and the server looks it up in what it discovered. Nothing
        here builds a path, and a miss is a miss.
     2. IT NEVER TOUCHES THE LESSON. No card, no sitting, no `state.json`, so
        somebody mid-proof is never interrupted by a document being read; that
        is why this is a page rather than a panel.
     3. A REDRAW KEEPS THE READER'S PLACE AND THE INK. Marks are kept, and the
        page stays where it was on the screen across anything above it.
     4. THE RING IS DRAWN HERE. Each page carries `data-ann="doc/<id>/p<n>"`,
        `annotate.js`'s anchor, and strokes go to `/annotate/save` as a card's
        do. Never a send: document ink is saved on disk, not sent as a turn.
     5. INK KNOWS ITS BUILD. Marks drawn on a build this document has since
        been rebuilt from sit over text that has moved, and the reader says so.
     6. THE COPY CAN BE TAKEN AWAY. A marked copy is burned into a new file
        beside the document, never over it.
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
  readerClose: document.getElementById("reader-close"),
  readerZoom: document.getElementById("reader-zoom"),
  readerKept: document.getElementById("reader-kept"),
  readerKeep: document.getElementById("reader-keep"),
  readerCopy: document.getElementById("reader-copy"),
  readerCopySaid: document.getElementById("reader-copy-said"),
  readerCopySave: document.getElementById("reader-copy-save"),
  readerRebuilt: document.getElementById("reader-rebuilt"),
  readerRebuiltSaid: document.getElementById("reader-rebuilt-said"),
  readerRebuiltKeep: document.getElementById("reader-rebuilt-keep"),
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
  if (openDoc) {
    docs.forEach(function (d) { if (d.id === openDoc.id) openDoc = d; });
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
      read(d, pageAsked);
      pageAsked = 0;
    }
  });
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
      read(doc, 0, true);
    }));
    acts.appendChild(act("save turn-in", "quiet", function () {
      window.open(libUrl("/library/download/" + encodeURIComponent(doc.id)),
                  "_blank", "noopener");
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
   save of the ink are its. What is this page's own is the place kept across a
   re-draw and the flag for ink drawn on another build. */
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
      return openBuild;
    },
    url: libUrl("/annotate/save"),
    paint: function () { paintKept(); },
    saved: function (done) {
      if (done.some(function (d) { return d.ok; })) load();
    }
  }
}) : null;

/* Whether the copy on offer is the formal turn-in file: it must not linger
   onto the reading copy of the same document, which has no such save. */
var offeredTurnin = false;

function read(doc, page, turnin) {
  openDoc = doc;
  openBuild = null;
  paintRebuilt(null);
  openPages = 0;
  if (!reader) return;
  /* THE TURN-IN COPY IS THE SAME DOCUMENT'S OTHER PDF. Its pages are a
     different route, and the formal file is what gets saved; the reading copy
     is the default. */
  var formal = !!(turnin && doc.turnin_pdf);
  var at = page || 0;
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
    place: at > 1 ? at : 0,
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
  /* Against the SCROLLER'S OWN rectangle: `offsetTop` is measured from
     whichever ancestor happens to be positioned. */
  var top = els.readerPages.getBoundingClientRect().top + placeAt;
  els.readerPages.scrollTop += want.getBoundingClientRect().top - top;
  noteAnchor();
}

/* THE PAGE STAYS UNDER THE PEN. The pen reads a page's rectangle once, when
   the nib lands (`annotate.js`, `follow`), and corrects it only for a scroll --
   so anything that moves the pages by LAYOUT puts the rest of the stroke off by
   exactly that much, and puts the next word somewhere the hand did not aim.
   Here the pages move by layout all the time: the bar re-wraps as *saved · 12
   pages* grows, a line above the pages appears or re-words itself, and a
   picture that decodes above the glass pushes everything under it down. iOS
   Safari has no scroll anchoring, so this is it by hand: the page on the glass
   keeps its place on the screen, whatever above it changed size.
   `overflow-anchor: none` in `library.css` keeps a browser that has its own
   from correcting twice. */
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
[document.getElementById("reader-bar"), els.readerRebuilt,
 els.readerCopy].forEach(watchLayout);

/* The reader's hooks for one drawing of the open document. */
function drawing(h, place, at) {
  openPages = 0;
  placeWanted = place || 0;
  placeAt = at || 0;
  /* Eight seconds is the whole budget for putting somebody back where they
     were. Past that they have scrolled somewhere themselves and a jump is
     the page taking the document off them. */
  placeUntil = Date.now() + 8000;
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
  if (openDoc) takeInk(openDoc, got.ink || {});
}

function drawn(got, h) {
  openPages = h.pages;
  /* THE BUILD ON THE GLASS, handed back with every save of this document's
     ink -- and the flag, when ink on it was drawn on another. */
  openBuild = got.build || null;
  paintRebuilt(got.rebuilt || null);
  keepPlace();
  paintPen();
  paintKept();
}

/* The server's ink for `doc`, put on the glass. A saved page the server
   lacks is dropped. A page the server still has keeps this device's copy,
   since a view can be older than the last save, unless it is still owed a
   save -- then nothing is dropped. */
function takeInk(doc, have) {
  if (!window.Annotate) return;
  var A = window.Annotate;
  if (A.drop) {
    var owed = A.unsaved();
    var mine = "doc/" + doc.id + "/";
    A.marked().forEach(function (id) {
      if (id.indexOf(mine) !== 0) return;
      if (!have || owed.indexOf(id) >= 0) return;
      if (!(id in have)) A.drop(id);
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
  openPages = 0;
  placeWanted = 0;
  offeredTurnin = false;
  paintRebuilt(null);
  paintPen();
  paintKept();
}

/* ------------------------------------------------------------- the pen */
/* ON THE PAGE, NOT ON A SECOND SURFACE. The layer is inert until this is on,
   so scrolling a long document behaves exactly as it did before. */
function paintPen() {
  var on = !!(window.Annotate && window.Annotate.isOn());
  els.readerPen.disabled = !window.Annotate || !openPages;
  els.readerPen.classList.toggle("on", on);
  els.readerPen.textContent = on ? "✎ done marking" : "✎ mark it up";
  if (annBar) annBar.show(on);
  if (window.ViewPin) window.ViewPin.update();
}

els.readerPen.onclick = function () {
  if (!window.Annotate) return;
  setPen(!window.Annotate.isOn());
};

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

/* WHERE THE INK IS, SAID ON THE BAR. The save itself -- kept owed on a
   failure, retried on a timer, on `online` and on the page being looked at
   again, flushed with `keepalive` when the page goes hidden -- is
   `inkkeep.js`, the one path every reader's ink takes, made by `reader.js`.
   What is this page's own is which build a key was drawn on, and the re-load
   after a save lands: the row carries how many pages are marked. */
var openBuild = null;                /* the build on the glass: `got.build` */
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

document.addEventListener("keydown", function (ev) {
  if (ev.key !== "Escape") return;
  if (!els.reader.hidden) closeReader();
});

paintPen();
paintDrop();
load();
loadBook();
/* A document is rebuilt by a job or a compile. Coming back to the page asks
   for the lists again, since they are cached on the server for a moment. */
document.addEventListener("visibilitychange", function () {
  if (document.hidden) return;
  load();
  loadBook();
});
