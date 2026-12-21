/* ==========================================================================
   reader.js -- the one reader: every PDF on the glass, and the ink on it.

   ONE READER FOR EVERY PDF VIEW. The library's documents and a document
   opened from a card on the board are the same thing: page pictures drawn by
   the machine holding the PDF (`course/paper.py` says why it is pictures), one
   `figure.lib-page` per page carrying `data-ann="<inkKey>/p<n>"`, the pen out
   of `annotate.js`, the pinch out of `readerzoom.js`, and every save of the
   ink through `inkkeep.js`. A page with `#reader` markup of its own (the library) has it
   adopted; a page without one (the board) gets it built, the same ids, over
   everything else (`reader-over`).

   ONE KIND OF INK. A stroke stored with a retired kind field loads as
   ordinary ink, in place; nothing here reads it.

   `Reader.mount(opts)` once per page, before the first open, takes:
     keeper       an `InkKeep` already made (the board's, which also keeps the
                  cards' ink); otherwise one is made from `keep`
     keep         `InkKeep.make` options: build, paint, saved, url
     committed()  a pinch has landed (`ReaderZoom`'s)
     tools        nodes put on a built bar, before the zoom chip
   and answers the reader: `{els, zoomer, keeper, open, close, redraw,
   pageInView, say, current}`. The page owns `Annotate.onChange` (one
   listener) and the pen button.

   `Reader.open(o)` draws one document and answers its handle. `o`:
     pagesUrl     the pages, as `/library/view` and `/view`
                  answer: {ok, pages, sizes, truncated, ink, ink_sent, ...}
     id, title    the document
     inkKey       the anchor's head, `doc/<id>` unless said
     onClose(h)   after the reader has shut
     place, at    the page to come back to and its offset, for a re-draw
     wait         what the subtitle says while the pages are drawn
     alt          "page" or "slide"
     src(url)     a page picture's URL from the reply's
     caption(n, got), count(got)   a page's caption, the subtitle's count
     page(fig, img, n)            each page box as it is made
     ink(got, h)  puts the reply's ink on the glass (default `Annotate.load`)
     drawing(h, place, at), drawn(got, h), failed(got, h)
   ========================================================================== */
(function () {
"use strict";

var A = function () { return window.Annotate; };

var IDS = ["reader", "reader-bar", "reader-name", "reader-sub", "reader-pen",
           "reader-kept", "reader-zoom", "reader-close", "reader-pages"];

function key(id) {
  if (id === "reader") return "root";
  return id.slice("reader-".length).replace(/-(\w)/g, function (_, c) {
    return c.toUpperCase();
  });
}

/* THE MARKUP, for a page that has none. The same ids the library's own
   markup carries, so one sheet (`reader.css`) and one set of tests read
   both. */
function build() {
  var root = document.createElement("div");
  root.id = "reader";
  root.className = "reader-over";
  root.hidden = true;
  root.innerHTML =
    '<div id="reader-bar">'
    + '<strong id="reader-name"></strong>'
    + '<span id="reader-sub" class="muted"></span>'
    + '<button id="reader-pen" type="button" aria-pressed="false"'
    + ' title="write on this page">✎ mark it up</button>'
    + '<span id="reader-kept" class="reader-kept" role="status"'
    + ' aria-live="polite" hidden></span>'
    + '<button id="reader-zoom" type="button" title="back to the page width"'
    + ' hidden>100%</button>'
    + '<button id="reader-close" type="button" title="close">✕</button>'
    + '</div>'
    + '<div id="reader-pages"></div>';
  document.body.appendChild(root);
  return root;
}

var R = null;

function mount(opts) {
  if (R) return R;
  opts = opts || {};
  var built = !document.getElementById("reader");
  if (built) build();
  var els = {};
  IDS.forEach(function (id) { els[key(id)] = document.getElementById(id); });
  if (built) {
    (opts.tools || []).forEach(function (n) {
      els.bar.insertBefore(n, els.zoom || null);
    });
  }
  R = {
    els: els, built: built, current: null,
    open: open, close: close, redraw: redraw, pageInView: pageInView, say: say,
  };
  R.zoomer = window.ReaderZoom && els.pages ? window.ReaderZoom.make({
    scroller: els.pages, surface: els.root, bar: els.bar, chip: els.zoom,
    page: ".lib-page",
    open: function () { return !!R.current; },
    committed: opts.committed,
  }) : null;
  R.keeper = opts.keeper || (window.InkKeep && A()
    ? window.InkKeep.make(opts.keep || {}) : null);
  if (els.close) els.close.onclick = function () { close(); };
  return R;
}

/* ------------------------------------------------------------ one document */
function open(o) {
  var r = mount();
  o = o || {};
  var h = {
    id: String(o.id || ""), title: o.title || o.id || "",
    inkKey: o.inkKey || ("doc/" + o.id), opts: o,
    got: null, pages: 0, asks: 0, shut: false,
  };
  r.current = h;
  r.els.root.hidden = false;
  /* The page behind the reader does not scroll: a pan already under way would
     stop the page refusing a pinch's second finger. */
  document.body.classList.add("reading");
  if (r.zoomer) { r.zoomer.live(true); r.zoomer.set(1); }
  r.els.pages.scrollTop = 0;
  draw(h, o.place || 0, o.at || 0);
  return h;
}

/* THE SAME DOCUMENT AGAIN, its bytes having moved: the zoom stays, and the
   page somebody was on is put back by the caller's `page` and `drawn`. */
function redraw(place, at) {
  if (!R || !R.current) return;
  draw(R.current, place || 0, at || 0);
}

function draw(h, place, at) {
  var o = h.opts;
  var els = R.els;
  var ask = ++h.asks;
  els.name.textContent = h.title;
  els.sub.textContent = o.wait || (place ? "re-drawing the pages…"
                                         : "drawing the pages…");
  els.pages.innerHTML = "";
  unwatch();
  if (!place) els.pages.scrollTop = 0;
  if (o.drawing) o.drawing(h, place, at);
  fetch(o.pagesUrl, { credentials: "same-origin" })
    .then(function (r) { return r.json(); })
    .then(function (got) {
      if (R.current !== h || h.asks !== ask) return;   /* closed, or another */
      if (!got || !got.ok) {
        els.sub.textContent = (got && got.detail) || "The pages could not be drawn.";
        if (o.failed) o.failed(got || {}, h);
        return;
      }
      h.got = got;
      h.pages = (got.pages || []).length;
      els.sub.textContent = o.count ? o.count(got)
        : h.pages + (h.pages === 1 ? " page" : " pages")
          + (got.truncated ? " (the first of a longer document)" : "");
      els.pages.innerHTML = "";
      (got.pages || []).forEach(function (url, i) {
        var n = i + 1;
        var fig = document.createElement("figure");
        fig.className = "lib-page";
        fig.setAttribute("data-page", String(n));
        /* THE ANCHOR, and it is the tail of a §2.1 address. Ink is stored in
           fractions of this box rather than in page pixels, so it is in the
           same place on the page after a rotation or a zoom. A page, so its
           ink zooms with it (`annotate.js`, `PAGE_REF`); the box is the
           picture alone, the caption hangs below it (`reader.css`). */
        fig.dataset.ann = h.inkKey + "/p" + n;
        fig.setAttribute("data-ann-page", "");
        var img = document.createElement("img");
        /* Lazily past the second: a hundred-page transcript is a hundred
           pictures, and the person is reading page one. BEFORE `src`, because
           WebKit decides lazy or not at the moment `src` is set and never
           looks again: set after, every page is asked for at once, and their
           arrivals stutter the first scroll. Read
           off the main thread (`decoding`), so a page coming into view is not
           a frame spent decoding it. */
        img.setAttribute("loading", i < 2 ? "eager" : "lazy");
        img.setAttribute("decoding", "async");
        /* THE PAGE'S OWN SHAPE BEFORE ITS PICTURE, from the reply's `sizes`
           (`paper.py` reads them off each PNG). A box that changes height when
           its picture lands moves every page under it while somebody is
           scrolling, and iOS has no scroll anchoring to hide it. `reader.css`
           keeps the letter page for a reply without them. */
        var wh = got.sizes && got.sizes[i];
        if (wh && wh[0] > 0 && wh[1] > 0) {
          img.setAttribute("width", String(wh[0]));
          img.setAttribute("height", String(wh[1]));
        }
        img.src = o.src ? o.src(url) : url;
        img.alt = (o.alt || "page") + " " + n;
        fig.appendChild(img);
        var cap = document.createElement("figcaption");
        cap.textContent = o.caption ? o.caption(n, got) : String(n);
        fig.appendChild(cap);
        els.pages.appendChild(fig);
        if (o.page) o.page(fig, img, n);
        if (A()) {
          A().attach(fig);
          /* This page's layer, measured against the picture now it is here,
             and repainted only if that moved it (`relayout`): old ink waits
             on the decoded picture. A real change of height is the layer's
             own resize observer's. */
          img.addEventListener("load", function () { A().relayout(fig); });
        }
        if (i >= 2) ahead(img);
      });
      /* The marks made on it before, put back with the pages: a reader holds
         no other payload to read them out of. */
      if (o.ink) o.ink(got, h);
      else if (A()) {
        A().load(got.ink || {});
        if (got.ink_sent) A().loadSent(got.ink_sent);
      }
      if (o.drawn) o.drawn(got, h);
    })
    .catch(function () {
      if (R.current !== h || h.asks !== ask) return;
      els.sub.textContent = "The board is not answering.";
      if (o.failed) o.failed({ detail: "the board did not answer" }, h);
    });
}

/* THE PAGES AHEAD, ASKED FOR BEFORE THEY ARRIVE. A lazy picture is fetched
   when the browser's own observer sees it near the window, and the window is
   the page's, not `#reader-pages`: inside a scroller of its own the page is
   clipped to the scroller, so WebKit asks for it as it scrolls into view --
   a white page under the finger, fetched and decoded mid-scroll. So this
   watches the scroller itself, `NEAR` beyond each edge, and makes a page
   eager there; a page asked for is unwatched, so it is asked for once. With
   no observer the browser's lazy loading is all there is. */
var NEAR = "200% 0px";
var near = null;

function ahead(img) {
  if (!window.IntersectionObserver || !R) return;
  if (!near) {
    /* The observer handed to the callback, not `near`: entries already
       queued still arrive after `unwatch` has disconnected it and let it go. */
    near = new window.IntersectionObserver(function (entries, seen) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        seen.unobserve(e.target);
        e.target.setAttribute("loading", "eager");
      });
    }, { root: R.els.pages, rootMargin: NEAR, threshold: 0 });
  }
  near.observe(img);
}

function unwatch() {
  if (near) near.disconnect();
  near = null;
}

/* Shut. Whatever is owed goes first: a page closed with ink that never
   reached disk is ink somebody drew and the board silently dropped. */
function close() {
  if (!R || !R.current) return;
  var h = R.current;
  if (R.keeper) R.keeper.save();
  R.current = null;
  h.shut = true;
  R.els.root.hidden = true;
  document.body.classList.remove("reading");
  if (R.zoomer) R.zoomer.live(false);
  /* The pictures go with it. A hundred decoded pages held behind a closed
     reader is memory the page wants for everything else. */
  R.els.pages.innerHTML = "";
  unwatch();
  if (h.opts.onClose) h.opts.onClose(h);
}

/* A SENTENCE IN THE PAGES' PLACE, for a document that could not be drawn:
   `html` is the page's own (escaped by it), and the box is answered so the
   page can put what can still be done under it. */
function say(html) {
  if (!R) return null;
  R.els.pages.innerHTML = '<div class="reader-say">' + html + "</div>";
  return R.els.pages.querySelector(".reader-say");
}

/* WHICH PAGE IS BEING READ: the last whose top edge has passed the top of the
   window, against the SCROLLER'S OWN rectangle rather than `offsetTop`, which
   is measured from whichever ancestor happens to be positioned. */
function pageInView() {
  if (!R) return 0;
  var pages = R.els.pages.querySelectorAll(".lib-page");
  if (!pages.length) return 0;
  var top = R.els.pages.getBoundingClientRect().top + 80;
  var best = 1;
  for (var i = 0; i < pages.length; i++) {
    if (pages[i].getBoundingClientRect().top <= top) best = i + 1;
  }
  return best;
}

window.Reader = {
  mount: mount,
  open: function (o) { return mount().open(o); },
  close: close,
  current: function () { return R ? R.current : null; },
  els: function () { return R ? R.els : null; },
};
})();
