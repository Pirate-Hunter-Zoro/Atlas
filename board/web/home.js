/* ==========================================================================
   home.js -- the start screen.

   Top to bottom: the open sessions (Continue), New session and New canvas,
   notices, a search, courses, projects and media (most recently used first),
   past sessions (the newest ten), the actions, and settings.

   Everything it reads is unprefixed and one of these: GET /sessions.json,
   /subjects.json, /notices.json, /sync.json (the sync health) and
   /subject/delete?subject=<id> (whether a subject can be deleted, and why
   not). Everything it writes is one of: POST /sessions/new, /subjects/new,
   /subject/delete, /session/delete,
   /client-error (what broke on this page, for the board's log), a past
   session's /s/<id>/send (an unbound one, sent to a course, project or media), and
   for Annotate a PDF the new session's own /s/<id>/bind, /upload (a file from
   the iPad) or /fetch (an address), and /file.
   New canvas opens a new session at /s/<id>/slate, a canvas; a canvas's row
   offers "give to the tutor", its /s/<id>/give.
   A session opens at /s/<id>/board; a subject's page is its library,
   /library?subject=<id>.

   AN ADDRESS IN THE BAR IS FOLLOWED. `#/s/<id>/...` goes to that session's
   board with the address carried whole. Nothing else is an address.

   Nothing in the paint may throw: this page is the way into every lesson.
   What does throw, a script or an image that did not arrive, and a list the
   board did not answer for are told to the board (`beacon`), and a refresh
   that failed is tried again, further apart each time.
   ========================================================================== */

(function () {
"use strict";

function $(id) { return document.getElementById(id); }

/* Every focus this page gives a text field goes through keyguard.js, which
   refuses it after an Apple Pencil touch: on an iPad a keyboard opened from a
   Pencil gesture is Scribble's small one. Where keyguard.js did not load, a
   plain focus. */
function focusField(el) {
  if (window.KeyGuard) return window.KeyGuard.focus(el);
  el.focus();
  return document.activeElement === el;
}

var els = {
  dot: $("dot"),
  said: $("said"),
  openList: $("open-list"),
  openNone: $("open-none"),
  openHidden: $("open-hidden"),
  hiddenList: $("hidden-list"),
  newSession: $("new-session"),
  newSessionSub: $("new-session-sub"),
  notices: $("notices"),
  noticeList: $("notice-list"),
  courseList: $("course-list"),
  courseNone: $("course-none"),
  projectList: $("project-list"),
  projectNone: $("project-none"),
  newCourse: $("new-course"),
  newProject: $("new-project"),
  mediaList: $("media-list"),
  mediaNone: $("media-none"),
  newMedia: $("new-media"),
  mediaHits: $("media-hits"),
  mediaHitsNone: $("media-hits-none"),
  pastList: $("past-list"),
  pastNone: $("past-none"),
  pastMore: $("past-more"),
  find: $("find"),
  panic: $("panic"),
  actNotes: $("act-notes"),
  actNotesSub: $("act-notes-sub"),
  actAnnotate: $("act-annotate"),
  annot: $("annot"),
  annotFile: $("annot-file"),
  annotUrl: $("annot-url"),
  annotSubject: $("annot-subject"),
  annotBar: $("annot-bar"),
  annotSaid: $("annot-said"),
  annotGo: $("annot-go"),
  annotGoSub: $("annot-go-sub"),
  annotClose: $("annot-close"),
  themeBtn: $("btn-theme"),
  themeNow: $("theme-now"),
  reload: $("btn-reload"),
  maker: $("maker"),
  makerKind: $("maker-kind"),
  makerName: $("maker-name"),
  makerMediumWrap: $("maker-medium-wrap"),
  makerMedium: $("maker-medium"),
  makerBook: $("maker-book"),
  makerBookFile: $("maker-book-file"),
  makerBar: $("maker-bar"),
  makerSaid: $("maker-said"),
  makerGo: $("maker-go"),
  makerGoSub: $("maker-go-sub"),
  makerClose: $("maker-close"),
  health: $("health"),
  dropper: $("dropper"),
  dropperKind: $("dropper-kind"),
  dropperTitle: $("dropper-title"),
  dropperWhy: $("dropper-why"),
  dropperAsk: $("dropper-ask"),
  dropperSlug: $("dropper-slug"),
  dropperName: $("dropper-name"),
  dropperSaid: $("dropper-said"),
  dropperGo: $("dropper-go"),
  dropperGoSub: $("dropper-go-sub"),
  dropperClose: $("dropper-close"),
  sender: $("sender"),
  senderTitle: $("sender-title"),
  senderFind: $("sender-find"),
  senderList: $("sender-list"),
  senderNewCourse: $("sender-new-course"),
  senderNewProject: $("sender-new-project"),
  senderNewMedia: $("sender-new-media"),
  senderSaid: $("sender-said"),
  senderClose: $("sender-close")
};

/* Every navigation goes through here, so there is one place it happens. */
function go(url) { window.location.href = url; }

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

/* NO LIST IS WAITED FOR FOR EVER. The iPad's link can hold a request for
   minutes and then deliver it; a GET not answered in WAIT_MS is abandoned
   (aborted, where the browser can) and counts as failed, so the refresh
   takes it up again (`refresh`) instead of the page sitting on a request
   that may never come. `ask` makes the request, handed the signal that
   aborts it; `read` reads the response. */
var WAIT_MS = 10000;

function waited(ask, read) {
  var ctl = typeof AbortController === "function" ? new AbortController() : null;
  return new Promise(function (resolve, reject) {
    var t = setTimeout(function () {
      if (ctl) { try { ctl.abort(); } catch (e) {} }
      var late = new Error("the board did not answer in time");
      late.late = true;
      reject(late);
    }, WAIT_MS);
    ask(ctl ? ctl.signal : undefined).then(read).then(
      function (v) { clearTimeout(t); resolve(v); },
      function (e) { clearTimeout(t); reject(e); });
  });
}

function getJSON(url) {
  return waited(function (signal) {
    return fetch(url, { credentials: "same-origin", cache: "no-store", signal: signal });
  }, function (r) { return r.json(); });
}

/* A POST is never abandoned: one the page gave up on may still land, and
   the page would then disagree with the board. `slow`, if given, is called
   once it has not answered in WAIT_MS, so the page can say it is still
   waiting. */
function postJSON(url, body, slow) {
  var t = slow ? setTimeout(slow, WAIT_MS) : null;
  return fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {})
  }).then(function (r) {
    return r.json().catch(function () { return { ok: false }; });
  }).then(function (got) {
    clearTimeout(t);
    sayWarning(got);
    return got;
  }, function (e) {
    clearTimeout(t);
    throw e;
  });
}

/* A reply may carry `warning`: the board's sentence of what could not be
   done first (main was not brought up to date before a session opened, say)
   while the thing itself still happened. It is said on the start screen and
   kept by `sbwarn.js`, so the session's own page says it once too; nothing
   the board said is swallowed. */
function sayWarning(got) {
  var text = got && got.ok && got.warning ? String(got.warning) : "";
  if (!text) return;
  if (window.BoardWarning) window.BoardWarning.keep(text);
  say(text);
}

/* A page that opened a session says the warning served into it or kept from
   the reply that made the session, once. */
function takeWarning() {
  if (!window.BoardWarning) return "";
  return window.BoardWarning.take();
}

function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

/* `YYYY-MM-DD HH:MM:SS`, as session.json writes it, as a short date. */
function day(when) {
  var s = String(when || "");
  return s.length >= 10 ? s.slice(0, 10) : s;
}

function enc(s) { return encodeURIComponent(s); }

/* ------------------------------------------------------------- the beacon */
/* WHAT BROKE ON THIS PAGE, told to the board: POST /client-error, which puts
   one line in its log. A script or an image that did not arrive, an error
   nothing caught, a rejected promise, a list the board did not answer for.
   The iPad has no console anybody reads, and a request the proxy dropped
   never reached the board, so this is the only way it hears. `keepalive`
   lets it outlive a reload. Rate-limited -- the same line once per page, and
   at most BEACON_BURST a minute -- and it never throws. */
var BEACON_BURST = 6;
var beaconSent = {};
var beaconMinute = { at: 0, n: 0 };

function cut(s, n) { return String(s === undefined || s === null ? "" : s).slice(0, n); }

function beacon(what, src, msg, stack) {
  try {
    var key = what + "|" + src + "|" + msg;
    if (beaconSent[key]) return;
    var now = Date.now();
    if (now - beaconMinute.at > 60000) beaconMinute = { at: now, n: 0 };
    if (beaconMinute.n >= BEACON_BURST) return;
    beaconMinute.n += 1;
    beaconSent[key] = true;
    var p = fetch("/client-error", {
      method: "POST",
      keepalive: true,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page: "home", what: cut(what, 40), src: cut(src, 300),
                             msg: cut(msg, 500), stack: cut(stack, 2000),
                             ua: cut(navigator.userAgent, 200) })
    });
    if (p && p.catch) p.catch(function () { /* the board is down: nothing to tell */ });
  } catch (e) { /* telling must never be what breaks the page */ }
}

/* Capture phase, because a script, a stylesheet or an image that failed to
   load fires its error on the element and it does not bubble. */
window.addEventListener("error", function (ev) {
  var t = ev && ev.target;
  if (t && t !== window && (t.src || t.href)) {
    beacon("load", t.src || t.href, "did not load (" + cut(t.tagName, 20).toLowerCase() + ")");
    return;
  }
  beacon("error", ev && ev.filename ? ev.filename + ":" + (ev.lineno || 0) : "",
         ev && ev.message, ev && ev.error && ev.error.stack);
}, true);

window.addEventListener("unhandledrejection", function (ev) {
  var r = ev && ev.reason;
  beacon("rejection", "", r && r.message ? r.message : r, r && r.stack);
});

/* ---------------------------------------------------------------- sessions */
var sessionsData = null;      /* the last /sessions.json */

function sessionTitle(rec) {
  /* The server titles a session by its problem set; with none, the course or
     project it is bound to names it. "Untitled" is only for a session bound to
     nothing, whose subject the server has already mapped forward. */
  return rec.title || rec.subject_name || rec.subject || "Untitled session";
}

function openRow(rec) {
  var a = el("a", "row");
  a.href = rec.url || "/s/" + enc(rec.id) + "/board";
  a.setAttribute("data-session", rec.id);
  var top = el("span", "row-top");
  top.appendChild(el("span", "row-name", sessionTitle(rec)));
  if (rec.new_cards) {
    top.appendChild(el("span", "badge", rec.new_cards + " new"));
  }
  a.appendChild(top);
  var bits = [rec.subject_name || rec.subject || "unbound"];
  if (rec.mode === "do") bits.push("do");
  a.appendChild(el("span", "row-sub", bits.join("  ·  ")));
  var last = rec.last_card;
  a.appendChild(el("span", "row-last", last
    ? "last: " + (last.title || "card " + last.id)
    : "nothing on the board yet"));
  return a;
}

/* A past session opens its board to read; nothing on this row changes it. */
function pastRow(rec) {
  var a = el("a", "row past");
  a.href = rec.url || "/s/" + enc(rec.id) + "/board";
  a.title = "read only";
  a.setAttribute("data-session", rec.id);
  a.appendChild(el("span", "row-name", sessionTitle(rec)));
  a.appendChild(el("span", "row-sub",
    (rec.subject_name || rec.subject || "unbound") + "  ·  "
    + day(rec.opened) + (rec.ended ? " to " + day(rec.ended) : "")));
  return a;
}

/* A session row with its delete beside it: the first tap arms it for 4 s,
   the second posts /session/delete and the session goes to the trash. A past
   session bound to nothing also has "send to…", the sheet that gives it a
   course, project or media subject, disabled while its wrap-up is running (`wrapping`):
   that wrap-up may be choosing a subject itself. */
function withDelete(row, rec) {
  var wrap = el("div", "row-wrap");
  wrap.appendChild(row);
  if (rec.view === "slate") wrap.appendChild(giveButton(rec));
  if (rec.ended && !rec.subject) {
    var send = el("button", "row-make", "send to…");
    send.type = "button";
    send.title = "send this session to a course, project or media";
    send.setAttribute("data-send-for", rec.id);
    send.onclick = function () { openSender(rec); };
    if (rec.wrapping) {
      send.disabled = true;
      send.title = "its wrap-up is running; send it once that is done";
    }
    wrap.appendChild(send);
  }
  var b = el("button", "row-delete", "delete");
  b.type = "button";
  b.title = "delete this session";
  b.setAttribute("data-delete", rec.id);
  var armed = null;
  b.onclick = function () {
    if (!armed) {
      b.textContent = "tap again";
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
    postJSON("/session/delete", { id: rec.id }).then(function (got) {
      if (got && got.ok) { wrap.remove(); refresh(); return; }
      b.disabled = false;
      b.classList.remove("armed");
      b.textContent = "delete";
      say((got && got.error) || "the session was not deleted");
    }).catch(function () {
      b.disabled = false;
      b.classList.remove("armed");
      b.textContent = "delete";
      say("the board did not answer; nothing was deleted");
    });
  };
  wrap.appendChild(b);
  return wrap;
}

/* A session is taken out of Continue, not out of the store: one tap posts
   /session/hide and the row leaves the list. A hidden one says "show" and
   puts it back. Nothing is deleted, moved or ended. */
function hideButton(rec, hidden) {
  var b = el("button", "row-make row-hide", hidden ? "show" : "hide");
  b.type = "button";
  b.title = hidden ? "put this session back in Continue"
    : "keep this session, off Continue";
  b.setAttribute("data-hide", hidden ? "show" : "hide");
  b.setAttribute("data-session", rec.id);
  b.onclick = function () {
    b.disabled = true;
    b.textContent = hidden ? "showing" : "hiding";
    postJSON("/session/hide", { id: rec.id, hidden: !hidden }).then(function (got) {
      if (got && got.ok) { refresh(); return; }
      b.disabled = false;
      b.textContent = hidden ? "show" : "hide";
      say((got && got.error) || "the session was not hidden");
    }).catch(function () {
      b.disabled = false;
      b.textContent = hidden ? "show" : "hide";
      say("the board did not answer; nothing was hidden");
    });
  };
  return b;
}

/* GIVE TO THE TUTOR, on a canvas's row, open or past: a second tap within
   four seconds posts /s/<id>/give, which reopens an ended canvas and wakes
   one turn on all its pages, then opens its board. */
function giveButton(rec) {
  var b = el("button", "row-make", "give to the tutor");
  b.type = "button";
  b.title = "one turn reads every page of this canvas";
  b.setAttribute("data-give-for", rec.id);
  var armed = null;
  b.onclick = function () {
    if (!armed) {
      b.textContent = "tap again";
      b.classList.add("armed");
      armed = setTimeout(function () {
        armed = null;
        b.textContent = "give to the tutor";
        b.classList.remove("armed");
      }, 4000);
      return;
    }
    clearTimeout(armed);
    armed = null;
    b.disabled = true;
    b.textContent = "giving";
    postJSON("/s/" + enc(rec.id) + "/give", {}).then(function (got) {
      if (got && got.ok) { go(got.url || "/s/" + enc(rec.id) + "/board"); return; }
      b.disabled = false;
      b.classList.remove("armed");
      b.textContent = "give to the tutor";
      say((got && got.error) || "the canvas was not given");
    }).catch(function () {
      b.disabled = false;
      b.classList.remove("armed");
      b.textContent = "give to the tutor";
      say("the board did not answer; nothing was given");
    });
  };
  return b;
}

/* PAST SESSIONS, the newest PAST_SHOWN of them, narrowed by the search; the
   rest are one tap away ("show all"), until the page is loaded again. */
var PAST_SHOWN = 10;
var pastAll = false;
var showHidden = false;

function sessionFound(rec, q) {
  return !q || [sessionTitle(rec), rec.subject_name, rec.subject, rec.id]
    .some(function (v) { return v && String(v).toLowerCase().indexOf(q) >= 0; });
}

function paintSessions(data) {
  var list = (data && data.sessions) || [];
  var q = query();
  var open = list.filter(function (r) { return !r.ended && !r.hidden; });
  var hidden = list.filter(function (r) { return !r.ended && r.hidden; });
  var past = list.filter(function (r) { return !!r.ended && sessionFound(r, q); });
  els.openList.innerHTML = "";
  open.forEach(function (r) {
    var wrap = withDelete(openRow(r), r);
    wrap.insertBefore(hideButton(r, false), wrap.querySelector(".row-delete"));
    els.openList.appendChild(wrap);
  });
  els.openNone.hidden = open.length > 0 || hidden.length > 0;
  els.openHidden.hidden = hidden.length === 0;
  els.openHidden.textContent = (showHidden ? "hide hidden" : "show hidden")
    + " (" + hidden.length + ")";
  els.hiddenList.hidden = !showHidden || hidden.length === 0;
  els.hiddenList.innerHTML = "";
  if (showHidden) {
    hidden.forEach(function (r) {
      var wrap = withDelete(openRow(r), r);
      wrap.insertBefore(hideButton(r, true), wrap.querySelector(".row-delete"));
      els.hiddenList.appendChild(wrap);
    });
  }
  els.pastList.innerHTML = "";
  var shown = pastAll ? past : past.slice(0, PAST_SHOWN);
  shown.forEach(function (r) { els.pastList.appendChild(withDelete(pastRow(r), r)); });
  els.pastNone.textContent = q ? "No past session matches." : "No session has ended yet.";
  els.pastNone.hidden = past.length > 0;
  els.pastMore.hidden = shown.length >= past.length;
  els.pastMore.textContent = "show all (" + past.length + ")";
}

/* The search, as the lists compare it. */
function query() { return String(els.find.value || "").trim().toLowerCase(); }

var starting = false;

function newSession() {
  if (starting) return;
  starting = true;
  els.newSession.disabled = true;
  els.newSessionSub.textContent = "opening…";
  postJSON("/sessions/new", {}).then(function (got) {
    if (got && got.ok && got.url) { go(got.url); return; }
    throw new Error((got && got.error) || "the session was not made");
  }).catch(function (e) {
    starting = false;
    els.newSession.disabled = false;
    els.newSessionSub.textContent = e.message || "the board did not answer";
  });
}

/* ------------------------------------------------------------------ canvas */
/* A CANVAS is a session in full-slate view (`view: slate`), titled by the
   day: written on with no tutor, filed or handed to one later. */
function today() {
  var d = new Date();
  function two(n) { return (n < 10 ? "0" : "") + n; }
  return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate());
}

function newNotes() {
  if (starting) return;
  starting = true;
  els.actNotes.disabled = true;
  els.actNotesSub.textContent = "opening…";
  postJSON("/sessions/new", { view: "slate", title: "Canvas " + today() })
    .then(function (got) {
      if (got && got.ok && got.url) { go(got.url); return; }
      throw new Error((got && got.error) || "the canvas was not made");
    }).catch(function (e) {
      starting = false;
      els.actNotes.disabled = false;
      els.actNotesSub.textContent = e.message || "the board did not answer";
    });
}

/* ---------------------------------------------------------- annotate a PDF */
/* ONE PDF, INTO A NEW SESSION. It lands in the session's uploads/ with a line
   that wakes nothing (D21); with a subject picked the session is bound to it
   and the upload filed straight into its materials/, its ink id following.
   The session's board then opens it in the reader, by its `doc` address. */
var annotBusy = false;

function annotSay(text, bad) {
  els.annotSaid.hidden = !text;
  els.annotSaid.className = "sheet-line" + (bad ? " bad" : "");
  els.annotSaid.textContent = text || "";
}

/* The address typed into `#annot-url`, when it is one; a file chosen wins. */
function annotAddress() {
  var said = String(els.annotUrl.value || "").trim();
  return /^https?:\/\/[^\s]+$/i.test(said) ? said : "";
}

function paintAnnot() {
  var f = els.annotFile.files && els.annotFile.files[0];
  var u = !f && annotAddress();
  els.annotGo.disabled = annotBusy || !(f || u);
  els.annotGoSub.textContent = annotBusy ? (u ? "fetching…" : "uploading…")
    : f || u ? (els.annotSubject.value ? "into " + els.annotSubject.value
                                       : "into a new session")
    : "choose a PDF, or give its address";
}

/* The subjects in the one picker order (`pickGroups`), Random lessons
   preselected, and "not yet: it stays in the session" last. */
function openAnnot() {
  annotBusy = false;
  annotSay("");
  els.annotBar.hidden = true;
  els.annotFile.value = "";
  els.annotUrl.value = "";
  fillAnnotSubjects();
  paintAnnot();
  els.annot.hidden = false;
  if (subjectsMissed) refresh();
}

/* With no list yet, a line that says so where the subjects will be, and the
   choice filled in again, Random lessons preselected, once the list comes
   (`paintPickers`). */
function fillAnnotSubjects() {
  els.annotSubject.innerHTML = "";
  els.annotSubject.dataset.waiting = subjectsData ? "" : "1";
  if (!subjectsData) {
    var wait = el("option", "", listWaiting());
    wait.disabled = true;
    wait.value = "-";
    els.annotSubject.appendChild(wait);
  }
  pickGroups((subjectsData && subjectsData.subjects) || []).forEach(function (g) {
    var host = els.annotSubject;
    if (g[0]) {
      host = el("optgroup");
      host.label = g[0];
      els.annotSubject.appendChild(host);
    }
    g[1].forEach(function (s) {
      var o = el("option", "", subjectLabel(s));
      o.value = s.id;
      host.appendChild(o);
    });
  });
  var none = el("option", "", "not yet: it stays in the session");
  none.value = "";
  els.annotSubject.appendChild(none);
  els.annotSubject.value = scratchId() || "";
  if (els.annotSubject.value !== (scratchId() || "")) els.annotSubject.value = "";
}

function closeAnnot() {
  if (annotBusy) return;
  els.annot.hidden = true;
}

/* One XHR, because fetch says nothing about progress. `bar` is the
   <progress> it fills: the annotate sheet's unless another is given. */
function uploadTo(base, file, bar) {
  bar = bar || els.annotBar;
  return new Promise(function (resolve, reject) {
    var form = new FormData();
    form.append("f0", file, file.name);
    var xhr = new XMLHttpRequest();
    xhr.open("POST", base + "/upload");
    xhr.upload.onprogress = function (e) {
      if (!e.lengthComputable || !e.total) return;
      bar.value = Math.floor(100 * e.loaded / e.total);
    };
    xhr.onload = function () {
      var got = {};
      try { got = JSON.parse(xhr.responseText || "{}"); } catch (e) { got = {}; }
      if (xhr.status === 200 && got.ok && (got.files || []).length) {
        resolve(got.files[0]);
        return;
      }
      reject(new Error("the upload failed (" + xhr.status + "): "
                       + (got.error || "the board refused it")));
    };
    xhr.onerror = function () {
      reject(new Error("the upload failed: the board did not answer"));
    };
    xhr.send(form);
  });
}

/* The name a PDF fetched from `url` is shown under before it lands: the
   address's last part, else its host. */
function urlName(url) {
  var m = /^https?:\/\/([^\/?#]+)([^?#]*)/i.exec(url);
  if (!m) return url;
  var last = m[2].split("/").filter(Boolean).pop();
  try { last = last ? decodeURIComponent(last) : ""; } catch (e) { /* as it is */ }
  return last || m[1];
}

/* A file from the iPad goes up with /upload; an address is fetched by the
   board, with /fetch, and answers the same. */
function annotate() {
  var file = els.annotFile.files && els.annotFile.files[0];
  var url = file ? "" : annotAddress();
  var subject = els.annotSubject.value;
  if ((!file && !url) || annotBusy) return;
  if (file && !/\.pdf$/i.test(file.name || "")) {
    annotSay("That is not a PDF.", true);
    return;
  }
  annotBusy = true;
  annotSay("");
  els.annotBar.value = 0;
  els.annotBar.hidden = !!url;
  paintAnnot();
  var sid = "", base = "";
  postJSON("/sessions/new", { title: "Annotate " + (file ? file.name : urlName(url)) })
    .then(function (got) {
      if (!got || !got.ok) throw new Error((got && got.error) || "the session was not made");
      sid = got.id;
      base = "/s/" + enc(sid);
      if (!subject) return null;
      return postJSON(base + "/bind", { subject: subject }).then(function (b) {
        if (!b || !b.ok) throw new Error((b && b.error) || "the session was not bound");
      });
    }).then(function () {
      if (file) return uploadTo(base, file);
      return postJSON(base + "/fetch", { url: url }).then(function (got) {
        if (got && got.ok && (got.files || []).length) return got.files[0];
        throw new Error("it was not fetched: " + ((got && got.error) || "the board refused it"));
      });
    }).then(function (up) {
      if (!subject) return up.doc;
      return postJSON(base + "/file", { upload: up.name }).then(function (f) {
        if (!f || !f.ok) throw new Error((f && f.error) || "it was not filed");
        return f.doc;
      });
    }).then(function (doc) {
      if (!doc) throw new Error("the board cannot read that PDF");
      go(base + "/board" + window.Address.format(
        { session: sid, surface: "doc", doc: doc }));
    }).catch(function (e) {
      annotBusy = false;
      els.annotBar.hidden = true;
      annotSay((e && e.message) || "the board did not answer", true);
      paintAnnot();
    });
}

/* ---------------------------------------------------------------- subjects */
/* THE LAST LIST THAT CAME IS KEPT on this device (`board.subjects`, which
   the canvas's picker reads and keeps too), so a picker opened before this
   page's first refresh lands, or while the link holds it, offers the
   subjects it offered last time rather than nothing. With nothing kept a
   picker says it is asking, or that the list did not come and is asked for
   again (`refresh`), with "try again". */
var SUBJECTS_KEY = "board.subjects";
var subjectsData = keptSubjects();   /* the last /subjects.json, or the kept one */
var subjectsMissed = false;          /* the last refresh failed */
var storiesData = null;              /* the last /stories.json, for the search */

function keptSubjects() {
  try {
    var got = JSON.parse(localStorage.getItem(SUBJECTS_KEY) || "null");
    return got && Array.isArray(got.subjects) ? got : null;
  } catch (e) {
    return null;
  }
}

function keepSubjects(got) {
  if (!got || !Array.isArray(got.subjects)) return;
  try {
    localStorage.setItem(SUBJECTS_KEY, JSON.stringify({ scratch: got.scratch || null,
                                                       subjects: got.subjects }));
  } catch (e) { /* this page's copy, then */ }
}

function listWaiting() {
  return subjectsMissed ? "The courses, projects and media did not come; asking again…"
                        : "Getting the courses, projects and media…";
}

/* The open pickers again, once a refresh lands or fails. The annotate
   sheet's choice is filled in again only while it was waiting, so nothing
   chosen there is undone. */
function paintPickers() {
  if (!els.sender.hidden && !sending) paintSender();
  if (!els.annot.hidden && !annotBusy && els.annotSubject.dataset.waiting === "1") {
    fillAnnotSubjects();
    paintAnnot();
  }
}

function subjectRow(s, last) {
  var box = el("div", "subj");
  box.appendChild(subjectLink(s, last));
  var drop = el("button", "row-delete", "delete");
  drop.type = "button";
  drop.title = "delete " + (s.name || s.id);
  drop.setAttribute("data-drop-for", s.id);
  drop.onclick = function () { openDropper(s); };
  box.appendChild(drop);
  return box;
}

/* A media subject's current position: `current`, else the last recorded one,
   else "". */
function mediaCurrent(s) {
  if (s && typeof s.current === "string" && s.current) return s.current;
  var pos = (s && Array.isArray(s.positions)) ? s.positions : [];
  return pos.length ? String(pos[pos.length - 1]) : "";
}

function subjectLink(s, last) {
  var a = el("a", "row");
  var open = ((sessionsData && sessionsData.sessions) || []).filter(function (r) {
    return !r.ended && r.subject === s.id;
  }).length;
  if (s.kind === "media") {
    a.href = "/story?subject=" + enc(s.id);
    a.setAttribute("data-subject", s.id);
    a.setAttribute("data-kind", "media");
    var top = el("span", "row-top");
    top.appendChild(el("span", "row-name", subjectName(s)));
    if (s.medium) top.appendChild(el("span", "medium-badge", s.medium));
    a.appendChild(top);
    var mbits = [];
    if (open) mbits.push(plural(open, "open session", "open sessions"));
    if (last) mbits.push("last: " + day(last));
    a.appendChild(el("span", "row-sub", mbits.length ? mbits.join("  ·  ")
      : (s.medium || s.id)));
    var at = mediaCurrent(s);
    a.appendChild(el("span", "row-last", at ? "at: " + at : "no position yet"));
    return a;
  }
  if (s.kind === "project") {
    a.href = "/blueprint?subject=" + enc(s.id);
    a.setAttribute("data-subject", s.id);
    a.setAttribute("data-kind", "project");
    var ptop = el("span", "row-top");
    ptop.appendChild(el("span", "row-name", subjectName(s)));
    a.appendChild(ptop);
    var pbits = [];
    if (open) pbits.push(plural(open, "open session", "open sessions"));
    if (last) pbits.push("last: " + day(last));
    var step = projectStep(s);
    if (step) pbits.push(step);
    a.appendChild(el("span", "row-sub", pbits.length ? pbits.join("  ·  ") : s.id));
    return a;
  }
  a.href = "/library?subject=" + enc(s.id) + "&from=home";
  a.setAttribute("data-subject", s.id);
  a.appendChild(el("span", "row-name", subjectName(s)));
  var bits = [];
  if (open) bits.push(plural(open, "open session", "open sessions"));
  if (last) bits.push("last: " + day(last));
  a.appendChild(el("span", "row-sub", bits.length ? bits.join("  ·  ") : s.id));
  return a;
}

/* A project's blueprints step: its next line when one is set, else its current
   component when one is named, else "". */
function projectStep(s) {
  if (s && s.next && typeof s.next === "object"
      && typeof s.next.text === "string" && s.next.text.trim()) {
    return "next: " + s.next.text.trim();
  }
  if (s && typeof s.current === "string" && s.current.trim()) {
    return "current: " + s.current.trim();
  }
  return "";
}

function subjectName(s) { return s.name || s.slug || s.id; }

/* What a picker or list row calls a subject: its name, with a media
   subject's medium shown beside it ("Dorohedoro — manga"). */
function subjectLabel(s) {
  return subjectName(s) + (s && s.medium ? " — " + s.medium : "");
}

/* Story guide entries matching the search, across every media subject:
   titles and aliases, case-insensitive. Each row opens that entry in its
   Story page. Nothing is drawn when the search is empty. */
function paintStoryHits(q) {
  if (!els.mediaHits) return 0;
  els.mediaHits.textContent = "";
  var all = (storiesData && Array.isArray(storiesData.entries)) ? storiesData.entries : [];
  var hits = !q ? [] : all.filter(function (e) {
    if (!e || !e.id || !e.subject) return false;
    var names = [e.title].concat(Array.isArray(e.aliases) ? e.aliases : []);
    return names.some(function (v) {
      return v && String(v).toLowerCase().indexOf(q) >= 0;
    });
  });
  hits.forEach(function (e) {
    var a = el("a", "row story-hit");
    a.href = "/story?subject=" + enc(e.subject) + "&entry=" + enc(e.id);
    a.setAttribute("data-subject", e.subject);
    a.setAttribute("data-entry", e.id);
    var top = el("span", "row-top");
    top.appendChild(el("span", "row-name", e.title || e.id));
    if (e.section) top.appendChild(el("span", "entry-section", e.section));
    a.appendChild(top);
    var bits = [];
    if (e.subject_name) bits.push(e.subject_name);
    if (e.medium) bits.push(e.medium);
    if (bits.length) a.appendChild(el("span", "row-sub", bits.join("  ·  ")));
    if (Array.isArray(e.aliases) && e.aliases.length) {
      a.appendChild(el("span", "row-last", "also: " + e.aliases.join(", ")));
    }
    els.mediaHits.appendChild(a);
  });
  els.mediaHits.hidden = hits.length === 0;
  if (els.mediaHitsNone) {
    els.mediaHitsNone.textContent = "No story entry matches.";
    els.mediaHitsNone.hidden = !q || hits.length > 0;
  }
  return hits.length;
}

/* THE ONE ORDER every picker offers subjects in, here and on the board and
   the canvas: Random lessons, the catch-all (/subjects.json `scratch`), first
   and under no heading; then Recent, the RECENT most recently used; then
   every other course, then every other project, each most recently used
   first. `[[heading, [subject...]]]`, empty groups left out. */
var RECENT = 4;

function scratchId() { return (subjectsData && subjectsData.scratch) || null; }

function pickGroups(list) {
  var last = activity();
  var sorted = byUse(list);
  var top = sorted.filter(function (s) { return s.id === scratchId(); });
  var rest = sorted.filter(function (s) { return s.id !== scratchId(); });
  var recent = rest.filter(function (s) { return !!last[s.id]; }).slice(0, RECENT);
  rest = rest.filter(function (s) { return recent.indexOf(s) < 0; });
  return [["", top], ["Recent", recent],
          ["Courses", rest.filter(function (s) { return s.kind === "course"; })],
          ["Projects", rest.filter(function (s) { return s.kind === "project"; })],
          ["Media", rest.filter(function (s) { return s.kind === "media"; })]]
    .filter(function (g) { return g[1].length; });
}

/* THE MOST RECENT SESSION ON EACH SUBJECT, by subject id: the later of when
   it opened and when it ended, as session.json writes them, which compare as
   text. A subject no session has touched is not in it. */
function activity() {
  var out = {};
  ((sessionsData && sessionsData.sessions) || []).forEach(function (r) {
    if (!r.subject) return;
    var at = [r.opened, r.ended].filter(Boolean).sort().pop();
    if (at && (!out[r.subject] || at > out[r.subject])) out[r.subject] = at;
  });
  return out;
}

/* Every subject, the most recently used first, then the untouched ones by
   name. Shared by the lists and the send sheet. */
function byUse(list) {
  var last = activity();
  return list.slice().sort(function (a, b) {
    var x = last[a.id] || "", y = last[b.id] || "";
    if (x !== y) return x > y ? -1 : 1;
    var m = subjectName(a).toLowerCase(), n = subjectName(b).toLowerCase();
    return m < n ? -1 : m > n ? 1 : 0;
  });
}

function subjectFound(s, q) {
  return !q || [s.name, s.slug, s.id, s.medium]
    .some(function (v) { return v && String(v).toLowerCase().indexOf(q) >= 0; });
}

function paintSubjects(data) {
  var q = query();
  var last = activity();
  var list = byUse((data && data.subjects) || []).filter(function (s) {
    return subjectFound(s, q);
  });
  var courses = list.filter(function (s) { return s.kind === "course"; });
  var projects = list.filter(function (s) { return s.kind === "project"; });
  var media = list.filter(function (s) { return s.kind === "media"; });
  els.courseList.innerHTML = "";
  courses.forEach(function (s) { els.courseList.appendChild(subjectRow(s, last[s.id])); });
  els.courseNone.textContent = q ? "No course matches." : "No course yet.";
  els.courseNone.hidden = courses.length > 0;
  els.projectList.innerHTML = "";
  projects.forEach(function (s) { els.projectList.appendChild(subjectRow(s, last[s.id])); });
  els.projectNone.textContent = q ? "No project matches." : "No project yet.";
  els.projectNone.hidden = projects.length > 0;
  if (els.mediaList) {
    els.mediaList.textContent = "";
    media.forEach(function (s) { els.mediaList.appendChild(subjectRow(s, last[s.id])); });
    els.mediaNone.textContent = q ? "No media matches." : "No media yet.";
    els.mediaNone.hidden = media.length > 0;
  }
  var hitCount = paintStoryHits(q);
  if (els.mediaList && q && hitCount) els.mediaNone.hidden = true;
}

/* --------------------------------------------- deleting a subject, the sheet */
/* `GET /subject/delete?subject=` first, which is read-only: everything in
   the way, all of it in `blocker`. Only when nothing is in the way is the slug asked for, and
   Go wakes only on it typed exactly. The server decides again on the POST. */
var dropFor = null;
var dropOpen = false;         /* the check said nothing is in the way */
var dropping = false;

function openDropper(s) {
  dropFor = s;
  dropOpen = false;
  dropping = false;
  els.dropperKind.textContent = "delete " + (s.kind === "project" ? "project"
    : s.kind === "media" ? "media" : "course");
  els.dropperTitle.textContent = subjectName(s);
  els.dropperSlug.textContent = s.slug || "";
  els.dropperName.value = "";
  els.dropperAsk.hidden = true;
  els.dropperWhy.textContent = "Asking the board whether it can go…";
  dropSay("");
  paintDropper();
  els.dropper.hidden = false;
  getJSON("/subject/delete?subject=" + enc(s.id)).then(function (got) {
    if (dropFor === s) paintDropCheck(got || {});
  }).catch(function () {
    if (dropFor !== s) return;
    els.dropperWhy.textContent = "The board did not say whether it can go, so "
      + "nothing can be deleted yet.";
  });
}

function paintDropCheck(got) {
  var why = got.why || "";
  var blocker = got.blocker || "";
  var held = got.sessions || [];
  els.dropperWhy.innerHTML = "";
  if (got.ok === false && !why) {
    els.dropperWhy.textContent = got.error || "The board would not say whether it can go.";
  } else if (why === "open-session" && held.length) {
    els.dropperWhy.appendChild(document.createTextNode("Open on it: "));
    held.forEach(function (sid, i) {
      if (i) els.dropperWhy.appendChild(document.createTextNode(", "));
      var a = el("a", "", sessionLabel(sid));
      a.href = "/s/" + enc(sid) + "/board";
      els.dropperWhy.appendChild(a);
    });
    els.dropperWhy.appendChild(document.createTextNode(
      ". End or delete " + (held.length === 1 ? "it" : "them") + " first."));
    /* An open session is only the first thing in the way; the board's
       sentence names every one, so it follows the links. */
    if (blocker) {
      els.dropperWhy.appendChild(el("br", ""));
      els.dropperWhy.appendChild(document.createTextNode(blocker));
    }
  } else if (why || blocker) {
    els.dropperWhy.textContent = blocker || why;
  } else {
    dropOpen = true;
    if (got.slug) els.dropperSlug.textContent = got.slug;
    els.dropperWhy.textContent = "Nothing is open on it.";
    els.dropperAsk.hidden = false;
    try { focusField(els.dropperName); } catch (e) { /* a page without focus */ }
  }
  paintDropper();
}

/* A session as the sheet names it: its title too, when this page has it. */
function sessionLabel(sid) {
  var rec = ((sessionsData && sessionsData.sessions) || []).filter(function (r) {
    return r.id === sid;
  })[0];
  return rec ? sessionTitle(rec) + " (" + sid + ")" : sid;
}

function closeDropper() {
  if (dropping) return;
  dropFor = null;
  els.dropper.hidden = true;
}

function dropSay(text, bad) {
  els.dropperSaid.hidden = !text;
  els.dropperSaid.className = "sheet-line" + (bad ? " bad" : "");
  els.dropperSaid.textContent = text || "";
}

function dropTyped() {
  var slug = els.dropperSlug.textContent || "";
  return !!slug && els.dropperName.value === slug;
}

function paintDropper() {
  els.dropperGo.hidden = !dropOpen;
  els.dropperGo.disabled = dropping || !dropOpen || !dropTyped();
  els.dropperGoSub.textContent = dropping ? "deleting…"
    : dropTyped() ? "to the trash, in one commit" : "type its name first";
}

function dropSubject() {
  var s = dropFor;
  if (!s || dropping || !dropOpen || !dropTyped()) return;
  dropping = true;
  dropSay("");
  paintDropper();
  postJSON("/subject/delete", { subject: s.id, typed: els.dropperName.value })
    .then(function (got) {
      dropping = false;
      if (!got || !got.ok) {
        paintDropper();
        dropSay((got && got.error) || "it was not deleted", true);
        return;
      }
      closeDropper();
      say(subjectName(s) + " is in the trash" + (got.trash ? " (" + got.trash + ")" : "") + ".");
      return refresh();
    }).catch(function () {
      dropping = false;
      paintDropper();
      dropSay("the board did not answer; nothing was deleted", true);
    });
}

/* --------------------------------------- sending a past session, the sheet */
/* An unbound session that has ended goes to a course, project or media with POST
   /s/<id>/send: bound, its uploads filed into that subject's materials/, and
   its wrap-up (write-ups from the recap, TUTOR.md) written there. Every
   subject is offered, the most recently used first, narrowed by the sheet's
   own search; + new makes one through the maker sheet and sends it there. */
var sendFor = null;
var sending = false;

function openSender(rec) {
  sendFor = rec;
  sending = false;
  els.senderTitle.textContent = sessionTitle(rec);
  els.senderFind.value = "";
  senderSay("");
  paintSender();
  els.sender.hidden = false;
  if (subjectsMissed) refresh();
}

function closeSender() {
  if (sending) return;
  els.sender.hidden = true;
}

function senderSay(text, bad) {
  els.senderSaid.hidden = !text;
  els.senderSaid.className = "sheet-line" + (bad ? " bad" : "");
  els.senderSaid.textContent = text || "";
}

function paintSender() {
  var q = String(els.senderFind.value || "").trim().toLowerCase();
  els.senderList.innerHTML = "";
  var found = ((subjectsData && subjectsData.subjects) || []).filter(function (s) {
    return subjectFound(s, q);
  });
  pickGroups(found).forEach(function (g) {
    if (g[0]) els.senderList.appendChild(el("p", "sender-group", g[0]));
    g[1].forEach(function (s) {
      var b = el("button");
      b.type = "button";
      b.disabled = sending;
      b.setAttribute("data-id", s.id);
      b.appendChild(el("span", "sender-kind", s.kind === "project" ? "project"
        : s.kind === "media" ? "media" : "course"));
      b.appendChild(el("span", "", subjectLabel(s)));
      b.onclick = function () { sendTo(s.id, subjectLabel(s)); };
      els.senderList.appendChild(b);
    });
  });
  if (!els.senderList.children.length) {
    els.senderList.appendChild(el("p", "hint", q ? "None matches."
      : subjectsData ? "No course, project or media yet." : listWaiting()));
  }
  els.senderNewCourse.disabled = sending;
  els.senderNewProject.disabled = sending;
  if (els.senderNewMedia) els.senderNewMedia.disabled = sending;
}

function sendTo(subject, name) {
  var rec = sendFor;
  if (!rec || sending) return;
  sending = true;
  els.sender.hidden = false;
  senderSay("sending it to " + name + "…");
  paintSender();
  /* Held until it answers, rows and all: a send the page gave up on may
     land and queue the wrap-up, and a tap again would then be refused as
     "wrap-up is running", which reads as not sent. */
  postJSON("/s/" + enc(rec.id) + "/send", { subject: subject }, function () {
    if (sending && sendFor === rec) {
      senderSay("sending it to " + name + "… The board has not answered yet; it goes on when it does.");
    }
  }).then(function (got) {
    sending = false;
    if (!got || !got.ok) {
      paintSender();
      senderSay((got && (got.error || got.detail)) || "it was not sent", true);
      return;
    }
    closeSender();
    var filed = got.filed && typeof got.filed === "object" ? got.filed.length : got.filed;
    var left = (got.refused || []).map(function (r) { return r.upload; });
    say(sessionTitle(rec) + " went to " + ((got.sent && got.sent.name) || name)
        + (filed ? ", with " + plural(filed, "upload", "uploads") + " filed" : "") + "."
        + (left.length ? " " + left.join(", ") + " stayed in the session: a file of "
           + "that name is already in its materials." : ""));
    return refresh();
  }).catch(function () {
    sending = false;
    paintSender();
    senderSay("the board did not answer; it was not sent", true);
  });
}

/* + new from the send sheet: the maker sheet, then the session sent to what
   it made. Closing the maker instead leaves the session where it was. */
function senderNew(kind) {
  var rec = sendFor;
  if (!rec || sending) return;
  els.sender.hidden = true;
  openMaker(kind, function (made) {
    if (!made || !made.id) return;
    sendFor = rec;
    sendTo(made.id, made.name || made.id);
  });
}

/* ------------------------------------------------------- + new, the sheet */
var makerKind = "course";
var making = false;
var makerThen = null;         /* what is done with the subject once made */

/* `then(subject)` runs once the subject is made: the send sheet's + new,
   which sends its session there. */
function openMaker(kind, then) {
  makerKind = kind === "project" ? "project" : kind === "media" ? "media" : "course";
  making = false;
  makerThen = then || null;
  els.makerKind.textContent = "new " + makerKind
    + (makerThen ? ", and the session sent to it" : "");
  els.makerName.value = "";
  els.makerName.placeholder = makerKind === "course" ? "Linear Algebra"
    : makerKind === "media" ? "Dorohedoro-Manga" : "Diarization";
  if (els.makerMediumWrap) els.makerMediumWrap.hidden = makerKind !== "media";
  if (els.makerMedium && makerKind === "media") els.makerMedium.value = "manga";
  /* A textbook only for a course made from + new: the send sheet's maker
     sends an existing session there instead. */
  els.makerBook.hidden = makerKind !== "course" || !!makerThen;
  els.makerBookFile.value = "";
  els.makerBar.hidden = true;
  els.makerSaid.hidden = true;
  paintMaker();
  els.maker.hidden = false;
  try { focusField(els.makerName); } catch (e) { /* a page without focus */ }
}

function closeMaker() { makerThen = null; els.maker.hidden = true; }

function makerSay(text, bad) {
  els.makerSaid.hidden = !text;
  els.makerSaid.className = "sheet-line" + (bad ? " bad" : "");
  els.makerSaid.textContent = text || "";
}

function paintMaker() {
  var name = els.makerName.value.trim();
  var want = !name ? "name it first" : "";
  var book = makerBook();
  els.makerGo.disabled = making || !!want;
  els.makerGoSub.textContent = making ? (book ? "uploading the textbook…" : "making it…")
    : want || (book ? "then its textbook is indexed" : "")
    || "one commit: tutorboard.json and TUTOR.md";
}

/* The textbook PDF chosen on the sheet, or null. */
function makerBook() {
  if (els.makerBook.hidden) return null;
  var f = els.makerBookFile.files && els.makerBookFile.files[0];
  return f || null;
}

/* A NEW COURSE WITH ITS BOOK: annotate()'s chain -- a session, bound to the
   course, the PDF uploaded into it -- then `/textbook`, which files it into
   textbook/ and indexes it; the session's board opens, and a `[textbook]`
   card arrives there when the index is done. */
function bookInto(subject, file) {
  var base = "";
  els.makerBar.value = 0;
  els.makerBar.hidden = false;
  return postJSON("/sessions/new", { title: "Textbook " + (subject.name || subject.id) })
    .then(function (got) {
      if (!got || !got.ok) throw new Error((got && got.error) || "the session was not made");
      base = "/s/" + enc(got.id);
      return postJSON(base + "/bind", { subject: subject.id });
    }).then(function (b) {
      if (!b || !b.ok) throw new Error((b && b.error) || "the session was not bound");
      return uploadTo(base, file, els.makerBar);
    }).then(function (up) {
      return postJSON(base + "/textbook", { upload: up.name });
    }).then(function (t) {
      if (!t || !t.ok) throw new Error((t && t.error) || "the textbook was not taken");
      go(base + "/board");
    });
}

function makeSubject() {
  var name = els.makerName.value.trim();
  if (!name || making) return;
  var book = makerBook();
  if (book && !/\.pdf$/i.test(book.name || "")) {
    makerSay("The textbook is not a PDF.", true);
    return;
  }
  making = true;
  paintMaker();
  var body = { kind: makerKind, name: name };
  if (makerKind === "media") {
    body.medium = (els.makerMedium && els.makerMedium.value) || "manga";
  }
  postJSON("/subjects/new", body).then(function (got) {
    making = false;
    if (!got || !got.ok) {
      paintMaker();
      makerSay((got && got.error) || "it was not made", true);
      return;
    }
    if (book) {
      making = true;
      paintMaker();
      return bookInto(got.subject, book).catch(function (e) {
        making = false;
        els.makerBar.hidden = true;
        paintMaker();
        makerSay((e && e.message || "the board did not answer")
                 + ". The course is made; add the textbook from its library.", true);
        refresh();
      });
    }
    var then = makerThen;
    closeMaker();
    if (then) then(got.subject);
    return refresh();
  }).catch(function () {
    making = false;
    paintMaker();
    makerSay("the board did not answer", true);
  });
}

/* ---------------------------------------------------------------- notices */
/* A machinery line with no session to wake (D16). Dismissing one is this
   device's own record, kept in localStorage by the notice's key. */
var DISMISSED = "board.notices.dismissed";

function noticeKey(n) {
  return String(n.id || ((n.t || n.at || "") + "|" + noticeText(n)));
}

function noticeText(n) {
  return String(n.text || n.line || n.title || n.what || "");
}

function dismissed() {
  try {
    var got = JSON.parse(localStorage.getItem(DISMISSED) || "[]");
    return Array.isArray(got) ? got : [];
  } catch (e) { return []; }
}

function dismiss(key) {
  var keep = dismissed().filter(function (k) { return k !== key; });
  keep.push(key);
  try { localStorage.setItem(DISMISSED, JSON.stringify(keep.slice(-200))); }
  catch (e) { /* private browsing: it comes back on the next load */ }
}

var lastNotices = [];

function paintNotices(data) {
  if (data) lastNotices = (data.notices || []).filter(function (n) { return n; });
  var gone = dismissed();
  var show = lastNotices.filter(function (n) {
    return gone.indexOf(noticeKey(n)) < 0;
  });
  els.noticeList.innerHTML = "";
  show.forEach(function (n) {
    var row = el("div", "row notice");
    var body = el("span", "row-main");
    body.appendChild(el("span", "row-name", noticeText(n) || "a report came back"));
    var where = [n.subject, n.iso || n.when].filter(Boolean).join("  ·  ");
    if (where) body.appendChild(el("span", "row-sub", where));
    row.appendChild(body);
    var x = el("button", "dismiss", "✕");
    x.type = "button";
    x.title = "dismiss";
    x.onclick = function () { dismiss(noticeKey(n)); paintNotices(null); };
    row.appendChild(x);
    els.noticeList.appendChild(row);
  });
  els.notices.hidden = show.length === 0;
}

/* ------------------------------------------------------- the sync health */
/* GET /sync.json: `lines` are the sentences, worst first (`sync.health`):
   not synced, then the machine's brew and tools lines. */
function paintHealth(data) {
  var lines = (data && data.lines) || [];
  els.health.innerHTML = "";
  lines.forEach(function (l) { els.health.appendChild(el("div", "health-line", l)); });
  els.health.hidden = lines.length === 0;
}

function loadHealth() {
  return getJSON("/sync.json").then(function (got) {
    paintHealth(got || null);
  }).catch(function () { /* the next refresh asks again */ });
}

/* -------------------------------------------------------------- addresses */
var routed = "";              /* the address text this page last followed */

function say(text) {
  els.said.hidden = !text;
  els.said.textContent = text || "";
}

function route() {
  if (!window.Address) return;
  var a = null;
  try { a = window.Address.parse(window.location.hash || ""); } catch (e) { a = null; }
  if (!a || a.text === routed) return;
  routed = a.text;
  go("/s/" + enc(a.session) + "/board" + a.text);
}

window.addEventListener("hashchange", route);

/* ------------------------------------------------------------------- theme */
/* The theme is `typeface.js`'s (`Typeface.theme`); this only says which. */
function paintTheme() {
  els.themeNow.textContent = document.body.dataset.mode || "auto";
}

/* -------------------------------------------------------------------- load */
/* A list the page cannot do without: a proxy's 502 (an empty body) or an
   answer that is not JSON is a failure, told to the board by its URL. */
function needed(url) {
  return waited(function (signal) {
    return fetch(url, { credentials: "same-origin", cache: "no-store", signal: signal });
  }, function (r) {
    if (r.status && r.status >= 400) throw new Error(url + " answered " + r.status);
    return r.json().catch(function () { throw new Error(url + " was not JSON"); });
  }).catch(function (e) {
    var told = new Error((e && e.message) || url + " failed");
    told.told = true;
    beacon("fetch", url, told.message);
    throw told;
  });
}

/* A refresh that failed is tried again RETRY_FIRST later, then twice as long
   each time up to RETRY_MOST, the dot dead meanwhile; one that lands puts the
   wait back. The 20 s poll goes on beside it. */
var RETRY_FIRST = 2000;
var RETRY_MOST = 60000;
var retryWait = RETRY_FIRST;
var retryTimer = null;

function refresh() {
  return Promise.all([
    needed("/sessions.json"),
    needed("/subjects.json"),
    needed("/stories.json").catch(function () { return null; }),
    getJSON("/notices.json").catch(function () { return null; })
  ]).then(function (all) {
    els.dot.className = "dot live";
    retryWait = RETRY_FIRST;
    sessionsData = all[0] || { sessions: [] };
    subjectsData = all[1] || { subjects: [] };
    storiesData = all[2] || storiesData || { entries: [] };
    subjectsMissed = false;
    keepSubjects(subjectsData);
    paintSessions(sessionsData);
    paintSubjects(subjectsData);
    paintPickers();
    if (all[3]) paintNotices(all[3]);
    route();
    loadHealth();
  }).catch(function (e) {
    /* A paint that threw is this page's bug, and the board hears it too. */
    if (!e || !e.told) beacon("paint", "refresh", e && e.message, e && e.stack);
    els.dot.className = "dot dead";
    subjectsMissed = true;
    paintPickers();
    if (retryTimer) return;
    retryTimer = setTimeout(function () {
      retryTimer = null;
      refresh();
    }, retryWait);
    retryWait = Math.min(retryWait * 2, RETRY_MOST);
  });
}

/* The lists again, as they were last read, with the search applied. */
function repaint() {
  if (sessionsData) paintSessions(sessionsData);
  if (subjectsData) paintSubjects(subjectsData);
}

els.newSession.onclick = newSession;
els.newCourse.onclick = function () { openMaker("course"); };
els.newProject.onclick = function () { openMaker("project"); };
if (els.newMedia) els.newMedia.onclick = function () { openMaker("media"); };
els.makerName.addEventListener("input", function () { makerSay(""); paintMaker(); });
els.makerName.addEventListener("keydown", function (ev) {
  if (ev.key === "Enter") makeSubject();
});
els.makerGo.onclick = makeSubject;
els.makerBookFile.onchange = paintMaker;
els.makerClose.onclick = closeMaker;
els.maker.addEventListener("click", function (ev) {
  if (ev.target === els.maker) closeMaker();
});
els.actNotes.onclick = newNotes;
els.actAnnotate.onclick = openAnnot;
els.annotFile.addEventListener("change", function () { annotSay(""); paintAnnot(); });
els.annotUrl.addEventListener("input", function () { annotSay(""); paintAnnot(); });
els.annotSubject.addEventListener("change", paintAnnot);
els.annotGo.onclick = annotate;
els.annotClose.onclick = closeAnnot;
els.annot.addEventListener("click", function (ev) {
  if (ev.target === els.annot) closeAnnot();
});
els.themeBtn.onclick = function () {
  if (window.Typeface) window.Typeface.theme("next");
  paintTheme();
};
els.reload.onclick = function () { window.location.reload(); };
els.find.addEventListener("input", repaint);
els.pastMore.onclick = function () { pastAll = true; repaint(); };
els.openHidden.onclick = function () { showHidden = !showHidden; repaint(); };
els.dropperName.addEventListener("input", function () { dropSay(""); paintDropper(); });
els.dropperName.addEventListener("keydown", function (ev) {
  if (ev.key === "Enter") dropSubject();
});
els.dropperGo.onclick = dropSubject;
els.dropperClose.onclick = closeDropper;
els.dropper.addEventListener("click", function (ev) {
  if (ev.target === els.dropper) closeDropper();
});
els.senderFind.addEventListener("input", paintSender);
els.senderNewCourse.onclick = function () { senderNew("course"); };
els.senderNewProject.onclick = function () { senderNew("project"); };
if (els.senderNewMedia) els.senderNewMedia.onclick = function () { senderNew("media"); };
els.senderClose.onclick = closeSender;
els.sender.addEventListener("click", function (ev) {
  if (ev.target === els.sender) closeSender();
});
document.addEventListener("keydown", function (ev) {
  if (ev.key !== "Escape") return;
  if (!els.maker.hidden) closeMaker();
  if (!els.annot.hidden) closeAnnot();
  if (!els.dropper.hidden) closeDropper();
  if (!els.sender.hidden) closeSender();
});
paintTheme();
document.addEventListener("DOMContentLoaded", paintTheme);

/* THE WAY BACK from a pinched page, placed by `recentre.js` as on the board,
   under its own key so where it is put is kept; it starts down the right
   edge, below the bar, so the dot and the wordmark are never under it.
   Shown only here: unplaced, it would sit at the bar's top-left. */
if (els.panic && window.Recentre) {
  els.panic.hidden = false;
  window.Recentre.mount({ key: "home.panic", at: { x: .975, y: .16 },
                          buttons: [{ el: els.panic }] });
}

var bootWarning = takeWarning();
if (bootWarning) say(bootWarning);
refresh();
/* The boot check at the end of home.html reads this: the lists were asked
   for, so the page is running. */
window.HomeBooted = true;
setInterval(function () { if (!document.hidden) refresh(); }, 20000);
document.addEventListener("visibilitychange", function () {
  if (!document.hidden) refresh();
});
window.addEventListener("pageshow", function (ev) { if (ev && ev.persisted) refresh(); });

/* --------------------------------------------------------------------- PWA */
if ("serviceWorker" in navigator && window.isSecureContext) {
  var hadController = !!navigator.serviceWorker.controller;
  var reloading = false;
  navigator.serviceWorker.addEventListener("controllerchange", function () {
    if (!hadController || reloading) return;
    reloading = true;
    window.location.reload();
  });
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(function (reg) {
      function check() { if (!document.hidden) { try { reg.update(); } catch (e) {} } }
      document.addEventListener("visibilitychange", check);
      window.addEventListener("focus", check);
    }).catch(function () {});
  });
}
})();
