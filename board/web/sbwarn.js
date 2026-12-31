/* ==========================================================================
   sbwarn.js -- the board's opening warning, said once on the page that shows
   the session.

   Opening a session from the app is an HTML page load, not a JSON reply, so
   the warning cannot ride a `warning` field. The board instead serves the
   page with its own element next to a script that loads this file:

       <script src="/static/sbwarn.js" data-warning="..."></script>

   `sbwarn.js` reads that attribute from its own element when it loads, and a
   JSON reply that carried a `warning` (POST /sessions/new) hands its text to
   `BoardWarning.keep` before the page moves on. Either way the next page's
   notice line (`BoardWarning.take`) says it once.
   ========================================================================== */

(function () {
"use strict";

var KEY = "board.pageWarning";

function currentScript() {
  try {
    if (document.currentScript) return document.currentScript;
  } catch (e) { /* very old browser */ }
  var all = document.getElementsByTagName ? document.getElementsByTagName("script") : [];
  for (var i = all.length - 1; i >= 0; i--) {
    var s = all[i];
    if (s.src && String(s.src).indexOf("sbwarn.js") >= 0) return s;
  }
  return null;
}

function attr(name) {
  var s = currentScript();
  if (!s || !s.getAttribute) return "";
  return s.getAttribute(name) || "";
}

/* Keep a warning for the next page (a JSON reply's `warning`). */
function keep(text) {
  if (!text) return;
  try { window.sessionStorage.setItem(KEY, String(text)); } catch (e) { /* private */ }
}

/* The attached warning, or the kept one; said once. */
function take() {
  var text = attr("data-warning");
  try {
    var kept = window.sessionStorage.getItem(KEY) || "";
    if (kept) window.sessionStorage.removeItem(KEY);
    if (!text) text = kept;
  } catch (e) { /* private */ }
  return text;
}

window.BoardWarning = { keep: keep, take: take };
})();
