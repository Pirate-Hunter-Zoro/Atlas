"""The HTTP handler: headers, bodies, the event stream, and a table of routes.

Routes live in `routes/` by family; this keeps the plumbing they share and
the order they are asked in.
"""

import sys
import gzip
import json
import mimetypes
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler

from .. import blueprint as blueprint_store, media, paths, sessionbranch, sessions, subjects, sync
from ..course import paper
from .. import stamp as code_stamp
from . import routes
from .routes import (blueprint as blueprint_api, library, lesson,        # noqa: F401
                     machines, pages, saving, speaking, story, taking,
                     textbook, writing)

WEB = paths.WEB

# A stream with nothing to say pings this often; a client gone is noticed then.
PING_SECONDS = 15.0

SESSION_PREFIX = re.compile(r"\A/s/([^/]+)(/.*)?\Z")
ICON = re.compile(r"\A/(apple-touch-icon|icon-\d+)\.png\Z")

# Every route served without a `/s/<id>` prefix, and how; anything else
# unprefixed is 404. A trailing `*` is a prefix. `subject`: `?subject=<id>`
# picks the subject (a sessionless Repo); under `/s/<id>/` the session's own.
# `subject?`: no `?subject=` means the Atlas root. `atlas`: cross-subject,
# unprefixed only. Asks of another subject's tutor go through
# `registry.runner_route`.
UNPREFIXED = (
    ("GET", "/", "home"),
    ("GET", "/index.html", "home"),
    ("GET", "/home", "home"),
    ("GET", "/static/*", "pages"),
    ("GET", "/sw.js", "pages"),
    ("GET", "/manifest.webmanifest", "pages"),
    ("GET", "/apple-touch-icon.png", "icon"),
    ("GET", "/icon-*", "icon"),
    ("GET", "/health", "health"),
    # A page's error report, into the log (`machines.client_error`).
    ("POST", "/client-error", "client-error"),
    ("GET", "/sessions.json", "sessions"),
    ("POST", "/sessions/new", "new"),
    ("GET", "/subjects.json", "subjects"),
    ("POST", "/subjects/new", "subject-new"),
    ("GET", "/subject/delete", "subject-delete-check"),
    ("POST", "/subject/delete", "subject-delete"),
    ("POST", "/session/delete", "session-delete"),
    ("POST", "/session/hide", "session-hide"),
    ("GET", "/notices.json", "notices"),
    ("GET", "/library", "page"),
    ("GET", "/library/", "page"),
    # story
    ("GET", "/story", "story"),
    ("GET", "/story/", "story"),
    ("GET", "/story.json", "subject"),
    ("GET", "/stories.json", "atlas"),
    ("GET", "/map.json", "subject"),
    ("GET", "/map/build.json", "subject"),
    ("POST", "/map/build", "subject"),
    ("POST", "/map/ask", "subject"),
    # blueprint
    ("GET", "/blueprint", "blueprint"),
    ("GET", "/blueprint/", "blueprint"),
    ("GET", "/blueprint.json", "subject"),
    ("POST", "/blueprint/enter", "subject"),
    ("POST", "/blueprint/ask", "subject"),
    ("POST", "/blueprint/leave", "subject"),
    ("POST", "/blueprint/start-tutor", "subject"),
    # library
    ("GET", "/library.json", "subject"),
    ("GET", "/library/view/*", "subject"),
    ("GET", "/library/turnin/*", "subject"),
    ("GET", "/library/download/*", "subject"),
    ("POST", "/doc/delete", "subject"),
    ("GET", "/materials.json", "subject"),
    ("GET", "/textbook.json", "subject"),
    ("POST", "/material/delete", "subject"),
    # pages
    ("GET", "/source/*", "subject?"),
    # machines
    ("GET", "/sync.json", "atlas"),
    # Rendered PDF pages: one cache for every session (`course/paper.py`).
    ("GET", "/paper/*", "paper"),
    # writing
    ("POST", "/annotate/save", "subject?"),
    # A synthesised phrase: one cache for every session (`speech/synth.py`).
    ("GET", "/speech/*", "speech"),
)

# An ended session is read-only: anything that would talk to its tutor or
# change it is 409; End (a retried commit), /send (sending a lecture ended
# unbound to its subject, which is filing), /poke, /seen and reads still
# answer. A coding step reopens it (`sessions.reopen`).
ENDED_REFUSES = ("/say", "/slate/save", "/text/save", "/session",
                 "/mode", "/bind", "/problem", "/upload", "/fetch", "/file",
                 "/annotate/save", "/textbook", "/speech/say")

# The route classes UNPREFIXED names. A cross-subject one is 404 under
# `/s/<id>/`.
SUBJECT_CLASSES = ("subject", "subject?")
CROSS = "atlas"
NOT_IN_SESSION = (CROSS,)


def unprefixed_route(method, path):
    """How UNPREFIXED answers `method path`, or None."""
    for want, pattern, how in UNPREFIXED:
        if want != method:
            continue
        if pattern.endswith("*"):
            if path.startswith(pattern[:-1]) and len(path) > len(pattern) - 1:
                if how == "icon" and not ICON.match(path):
                    continue
                return how
        elif path == pattern:
            return how
    return None


def _log(line):
    """One timestamped line into board.log, for code with no request."""
    try:
        sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


_WARN_TAG = b'<script src="/static/sbwarn.js" data-warning="%s"></script>'


def _attr(said):
    return (str(said).replace("&", "&amp;").replace('"', "&quot;")
            .replace("<", "&lt;").replace(">", "&gt;"))


def with_warning(html_bytes, warning):
    """The HTML page `html_bytes` with the opening `warning` carried in one
    script tag (`<script src="/static/sbwarn.js" data-warning="...">`):
    `sbwarn.js` reads it once from its own element and shows it on the page,
    because an HTML reply has no JSON to put a `warning` field in. The
    warning is attribute-escaped (`&`, `"`, `<`, `>`), so no text in it can
    become markup or script."""
    said = _attr(str(warning or "")[:400])
    tag = ('<script src="/static/sbwarn.js" data-warning="%s"></script>'
           % said).encode("utf-8")
    lower = html_bytes[-8192:].lower()
    pos = lower.rfind(b"</body>")
    if pos < 0:
        return html_bytes + tag
    idx = len(html_bytes) - 8192 + pos if len(html_bytes) > 8192 else pos
    return html_bytes[:idx] + tag + b"\n" + html_bytes[idx:]


class _Idle(object):
    """The hub of an unprefixed request, which has no session: a dirty mark
    with nobody to tell."""

    class worker(object):
        dirty = threading.Event()


def _media_positions(root):
    """A media subject's recorded positions, or [] when unreadable/invalid."""
    try:
        return media.read_progress(root)
    except (media.Refused, OSError):
        return []


def _session_title(rec, subject, base):
    """The title the home screen shows for `rec`, or "": its own `title`,
    else the problem set it is on (`homework.assigned`, a `docs/` write-up
    excluded, so a project's own write-up titles nothing). `subject` is
    already canonicalised, so a pre-rename write-up pin resolves. Read-only:
    nothing is saved, since a stored title is the session's own."""
    said = str(rec.get("title") or "").strip()
    if said:
        return said
    if not subject:
        return ""
    found = subjects.find(subject, base)
    if not found:
        return ""
    pin = subjects.canonical_path(rec.get("writeup"), base)
    state = {}
    if pin.startswith(subject + "/"):
        # Resolved under the subject's own root, never elsewhere: a write-up
        # pinned outside it names no set of this course.
        rel = pin[len(subject) + 1:]
        state = {"hw": os.path.join(found["root"], *rel.split("/"))}
    try:
        from ..course import homework                         # local: light
        one = homework.assigned(found["root"], state)
    except Exception:                                         # noqa: BLE001
        return ""
    return str((one or {}).get("title") or "").strip()


mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/woff", ".woff")
mimetypes.add_type("application/manifest+json", ".webmanifest")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mathboard"

    def log_message(self, fmt, *args):
        pass

    def handle_one_request(self):
        # One HTTP request: no warning of one request may leak into the next
        # on a kept-alive connection.
        BaseHTTPRequestHandler.handle_one_request(self)

    # A narrow request log: every failure, but not the poll or the stream,
    # which would bury the one line anybody wants.
    QUIET_GET = re.compile(
        r"^/(events|board\.json|courses\.json|health|static/|figure/|"
        r"icon-\d+\.png|apple-touch-icon\.png|manifest\.webmanifest|sw\.js|"
        r"slate/(page-|state)|answers/|uploads/|favicon|"
        r"library/view/)")

    def log_request(self, code="-", size="-"):
        try:
            status = int(code)
        except (TypeError, ValueError):
            status = 0
        path = (self.path or "").split("?", 1)[0]
        inner = SESSION_PREFIX.match(path)
        inner = (inner.group(2) or "/") if inner else path
        if self.command == "GET" and status < 400 and self.QUIET_GET.match(inner):
            return
        # An error report writes its own `client:` line, rate-limited.
        if inner == "/client-error" and status < 400:
            return
        length = ""
        try:
            n = int((self.headers or {}).get("Content-Length") or 0)
            if n:
                length = " %d bytes in" % n
        except (TypeError, ValueError):
            pass
        self.note("%s %s -> %s%s" % (self.command, path, code, length))

    def note(self, line):
        """One timestamped line into board.log, which is this process's stderr."""
        _log(line)

    # -- helpers ---------------------------------------------------------
    # Text assets go gzipped when accepted (board.js is large over Tailscale),
    # compressed once per (path, mtime).
    GZIP_TYPES = ("text/html", "text/css", "text/javascript", "application/javascript",
                  "application/x-javascript")
    _gzipped = {}

    def accepts_gzip(self):
        for part in ((self.headers or {}).get("Accept-Encoding") or "").split(","):
            bits = [b.strip() for b in part.split(";")]
            if bits[0].lower() != "gzip":
                continue
            for b in bits[1:]:
                if b.replace(" ", "").startswith("q="):
                    try:
                        return float(b.split("=", 1)[1]) > 0
                    except ValueError:
                        return False
            return True
        return False

    def gzipped(self, data, gzip_key):
        slot, stamp = gzip_key
        held = self._gzipped.get(slot)
        if held and held[0] == stamp:
            return held[1]
        packed = gzip.compress(data, compresslevel=9, mtime=0)
        self._gzipped[slot] = (stamp, packed)
        return packed

    def send_bytes(self, data, ctype, cache=False, status=200, nosniff=False, extra=None,
                   gzip_key=None):
        """`gzip_key` is (slot, stamp): set, a text asset may go out gzipped."""
        compressible = (gzip_key is not None
                        and ctype.split(";")[0].strip().lower() in self.GZIP_TYPES)
        packed = compressible and self.accepts_gzip()
        if packed:
            data = self.gzipped(data, gzip_key)
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if compressible:
            # Either body can go out at this URL, so a cache keys on what was asked.
            self.send_header("Vary", "Accept-Encoding")
        if packed:
            self.send_header("Content-Encoding", "gzip")
        if nosniff:
            self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for name, val in (extra if isinstance(extra, (list, tuple))
                              and extra and isinstance(extra[0],
                                                       (list, tuple))
                              else [extra]):
                self.send_header(name, val)
        if cache:
            self.send_header("Cache-Control", "public, max-age=86400")
        else:
            # The shell is never held by the browser, so a fix always arrives.
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if getattr(self, "head_only", False):
            return
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_json(self, obj, status=200):
        warn = getattr(self, "_session_warning", None)
        if isinstance(obj, dict) and obj.get("ok") and not obj.get("warning") \
                and warn:
            # A warning rides one `ok` reply and is cleared: the opening page
            # (or a session open) shows it once, never on every later reply.
            obj = dict(obj, warning="; ".join(str(x) for x in warn)[:400])
            self._session_warning = None
        self.send_bytes(json.dumps(obj).encode("utf-8"), "application/json", status=status)

    # Inline-safe types for uploads; anything else downloads, since uploaded
    # .html or .svg would run script on this origin.
    INLINE_OK = {"image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf"}

    def send_file(self, path, cache=False, untrusted=False, download=None):
        """`download` is a filename: save this rather than show it, so an iPad
        gets the share sheet instead of an inline preview. A page (HTML) that
        opens a session carries the opening warning, if any, in its
        `X-Board-Warning` header (`sbwarn.js` shows it once): an HTML reply
        cannot put a `warning` field in its JSON."""
        if not os.path.isfile(path):
            self.send_bytes(b"not found", "text/plain", status=404)
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".svg") and not untrusted:
            ctype = "image/svg+xml"
        extra = None
        if download:
            extra = ("Content-Disposition",
                     'attachment; filename="%s"' % download)
        elif untrusted and ctype not in self.INLINE_OK:
            ctype = "application/octet-stream"
            extra = ("Content-Disposition",
                     'attachment; filename="%s"' % os.path.basename(path))
        warn = getattr(self, "_session_warning", None)
        if warn and ctype == "text/html" and not download and not untrusted:
            self._session_warning = None
            self._board_warning = "; ".join(str(x) for x in warn)[:400]
            extra = list(extra or []) + [
                ("X-Board-Warning", urllib.parse.quote(self._board_warning,
                                                       safe=""))]
        gzip_key = None
        st = os.stat(path)
        if not untrusted and not download:
            gzip_key = (path, (st.st_mtime_ns, st.st_size))
        if st.st_size > self.STREAM_OVER and gzip_key is None:
            return self.stream_file(path, st.st_size, ctype, cache, untrusted, extra)
        with open(path, "rb") as fh:
            data = fh.read()
            if getattr(self, "_board_warning", None) and \
                    ctype.split(";")[0].strip().lower() == "text/html":
                data = with_warning(data, self._board_warning)
                self._board_warning = None
                gzip_key = None
            self.send_bytes(data, ctype, cache=cache, nosniff=untrusted, extra=extra,
                            gzip_key=gzip_key)

    # A file bigger than this (an upload, a material) goes out a chunk at a
    # time rather than read whole into memory.
    STREAM_OVER = 8 * 1024 * 1024

    def stream_file(self, path, size, ctype, cache, nosniff, extra):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        if nosniff:
            self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for name, val in (extra if isinstance(extra, (list, tuple))
                              and extra and isinstance(extra[0],
                                                       (list, tuple))
                              else [extra]):
                self.send_header(name, val)
        self.send_header("Cache-Control", "public, max-age=86400" if cache
                         else "no-store")
        self.end_headers()
        if getattr(self, "head_only", False):
            return
        try:
            with open(path, "rb") as fh:
                while True:
                    chunk = fh.read(1 << 16)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    MAX_BODY = 64 * 1024 * 1024   # a slate page is ~200 KB; this is generous

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > self.MAX_BODY:
            raise ValueError("body too large")
        buf = b""
        while len(buf) < length:
            chunk = self.rfile.read(min(65536, length - len(buf)))
            if not chunk:
                break
            buf += chunk
        if len(buf) == length:
            self._body_read = True
        return buf

    # -- routing ---------------------------------------------------------
    # With a `registry`, `/s/<id>/...` goes to that session's Repo and Hub with
    # the prefix stripped, and unprefixed requests only where UNPREFIXED lists
    # them. A test server with `repo` and `hub` serves one session unprefixed.
    def _scope(self):
        """`(path, query)` of this request, with `self.repo` and `self.hub`
        set to the session it is for. None after a 404 was sent."""
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        registry = getattr(self.server, "registry", None)
        if registry is None:
            self.repo = self.server.repo
            self.hub = self.server.hub
            self.sid = ""
            return path, query
        m = SESSION_PREFIX.match(path)
        if not m:
            self.repo = self.hub = None
            self.sid = ""
            return path, query
        was_open = m.group(1) in getattr(registry, "entries", {})
        entry = registry.get(m.group(1))
        if entry is None:
            self.send_json({"ok": False, "error": "no such session"}, status=404)
            return None
        self.repo, self.hub = entry.repo, entry.hub
        self.sid = m.group(1)
        try:
            # Warnings `open_session` spoke (main not refreshed, branch not
            # made) are surfaced once in the reply to the page that opened
            # the session (home.js says them), and kept for any later page.
            # Read on the very request that made the entry, so no other request
            # between can swallow or lose them; `get` also reports the entry it
            # made in `registry.warnings_of`.
            reg = self.server.registry
            if reg is not None:
                fresh = getattr(reg, "warnings_of", {}).pop(self.sid, None)
                if fresh is None and not was_open:
                    fresh = getattr(reg, "last_warnings", {}).pop(self.sid, None)
                if fresh:
                    self._session_warning = list(fresh)
        except (AttributeError, KeyError):
            pass
        return m.group(2) or "/", query

    def do_GET(self):
        # A warning rides only the reply of the request that opened the
        # session, never a later request on the same kept-alive connection.
        self._session_warning = None
        self._board_warning = None
        scoped = self._scope()
        if scoped is None:
            return None
        path, query = scoped
        if self.repo is None:
            return self.unprefixed("GET", path, query)
        if getattr(self.server, "registry", None):
            if path in ("/", "/board", "/board/"):
                return self.send_file(os.path.join(WEB, "board.html"))
            if unprefixed_route("GET", path) in NOT_IN_SESSION:
                return self.not_in_session(path)
        return self.session_get(self.repo, path)

    def session_get(self, repo, path):
        if path in ("/", "/index.html", "/home"):
            return self.send_file(os.path.join(WEB, "home.html"))
        if path in ("/board", "/board/"):
            return self.send_file(os.path.join(WEB, "board.html"))

        # Installable-app files must sit at the root: the service worker's scope
        # is its own directory, and iOS looks for /apple-touch-icon.png.
        if ICON.match(path):
            return self.send_file(os.path.join(WEB, os.path.basename(path)), cache=True)
        if path in ("/slate", "/slate/"):
            return self.send_file(os.path.join(WEB, "slate.html"))
        # A page of its own, so the library never touches the lesson.
        if path in ("/library", "/library/"):
            return self.send_file(os.path.join(WEB, "library.html"))
        # The Story page for media subjects, its own surface too.
        if path in ("/story", "/story/"):
            return self.send_file(os.path.join(WEB, "story.html"))
        # The Blueprint page for project subjects, its own surface too.
        if path in ("/blueprint", "/blueprint/"):
            return self.send_file(os.path.join(WEB, "blueprint.html"))
        if re.match(r"^/slate/page-\d+\.png$", path):
            return self.send_file(os.path.join(repo.slate, os.path.basename(path)))

        for mod in (routes.pages, routes.taking, routes.library, routes.lesson,
                    routes.writing, routes.textbook, routes.machines,
                    routes.speaking, routes.story, blueprint_api):
            answered = mod.get(self, repo, path)
            if answered is not routes.NOT_MINE:
                return answered
        return self.send_bytes(b"not found", "text/plain", status=404)

    def do_HEAD(self):
        """Same routing as GET, headers only. Health checks and proxies use it."""
        self.head_only = True
        try:
            self.do_GET()
        finally:
            self.head_only = False

    def do_POST(self):
        self._body_read = False
        try:
            return self._handle_post()
        finally:
            # A route that ignored its body leaves those bytes in the keep-alive
            # socket; the next request is parsed into them ("{}GET") and gets a
            # 501. Close instead when this request's body was not consumed.
            try:
                length = int((self.headers or {}).get("Content-Length") or 0)
            except (TypeError, ValueError):
                length = 0
            if length > 0 and not getattr(self, "_body_read", False):
                self.close_connection = True

    def _handle_post(self):
        scoped = self._scope()
        if scoped is None:
            return None
        path, query = scoped
        if self.repo is None:
            return self.unprefixed("POST", path, query)
        if (getattr(self.server, "registry", None)
                and unprefixed_route("POST", path) in NOT_IN_SESSION):
            return self.not_in_session(path)
        return self.session_post(self.repo, path)

    def not_in_session(self, path):
        """A cross-subject route asked for under `/s/<id>/`: it is served
        unprefixed only."""
        return self.send_json({"ok": False, "error": "%s is served outside a "
                               "session, without /s/<id>" % path}, status=404)

    def session_post(self, repo, path):
        if (path in ENDED_REFUSES and getattr(repo, "stored", False)
                and repo.state().get("ended")):
            # The body is unread; this connection carries nothing more.
            self.close_connection = True
            return self.send_json({"ok": False, "error": "this session has ended "
                                   "and is read-only"}, status=409)
        # A pull can remove a directory under a running server
        # (`Repo.ensure_dirs`).
        repo.ensure_dirs()
        return self.post_routes(repo, path)

    def post_routes(self, repo, path):
        # A subject made from a session page: `POST /s/<id>/subjects/new` is
        # the session's own (made in its branch worktree, never on main). The
        # session page's picker posts the unprefixed path too, which has no
        # session and would commit on main, so this stays scoped only.
        if path == "/subjects/new":
            registry = getattr(self.server, "registry", None)
            if registry is not None:
                # A subject made from a session's page: `/s/<id>/subjects/new`
                # (the route's session, set by `_scope`), or the bare path
                # posted from the session page (`_referer_session` reads the
                # session id from the Referer URL only, never the body). The
                # subject is made in the session's branch worktree and
                # committed there, never on main; a post from nowhere is a
                # main checkout subject.
                sid = self._post_session()
                if sid is None:
                    sid = self._referer_session()
                try:
                    body = self.read_body()
                except OSError:
                    body = b""
                return self.new_subject(registry, scoped=True, referer=True,
                                        body=body, sid=sid)
        for mod in (routes.saving, routes.library, routes.lesson, routes.writing,
                    routes.textbook, routes.machines, routes.speaking,
                    routes.story, blueprint_api):
            answered = mod.post(self, repo, path)
            if answered is not routes.NOT_MINE:
                # A filing (`POST /file`) puts files in the session's branch
                # worktree (its subject there): the board's Repo follows the
                # same tree, so the next build shows them and their ink.
                if path == "/file" and getattr(repo, "stored", False):
                    registry = getattr(self.server, "registry", None)
                    if registry is not None:
                        try:
                            registry.get(os.path.basename(repo.live))
                        except (OSError, ValueError):
                            pass
                return answered
        # The body is unread; this connection carries nothing more.
        self.close_connection = True
        return self.send_bytes(b"not found", "text/plain", status=404)

    # -- unprefixed ------------------------------------------------------
    def unprefixed(self, method, path, query):
        """Answer a request outside `/s/<id>/` that UNPREFIXED lists; 404
        for anything else."""
        how = unprefixed_route(method, path)
        if how is None:
            self.close_connection = True
            return self.send_json({"ok": False, "error": "not found"}, status=404)
        registry = self.server.registry
        if how == "home":
            return self.send_file(os.path.join(WEB, "home.html"))
        if how == "page":
            return self.send_file(os.path.join(WEB, "library.html"))
        if how == "story":
            return self.send_file(os.path.join(WEB, "story.html"))
        if how == "blueprint":
            return self.send_file(os.path.join(WEB, "blueprint.html"))
        if how == "icon":
            return self.send_file(os.path.join(WEB, os.path.basename(path)), cache=True)
        if how == "pages":
            return routes.pages.get(self, None, path)
        if how == "speech":
            got = routes.speaking.get(self, None, path)
            if got is routes.NOT_MINE:
                return self.send_json({"ok": False, "error": "not found"}, status=404)
            return got
        if how == "paper":
            target = paper.page_file(os.path.basename(path))
            if not target:
                return self.send_json({"ok": False, "error": "not found"}, status=404)
            return self.send_file(target, cache=True)
        if how == "health":
            out = {"ok": True, "atlas": registry.atlas, "serving": registry.loaded()}
            from .. import sessionbranch
            # Every session whose last End failed (its merge, a conflict it
            # could not resolve safely, or the push): the branch is kept and
            # the next End retries.
            out["session_failures"] = sessionbranch.health_lines(registry.atlas)
            from ..runner import service as runner
            if runner.RUNNER is not None:
                out["turns"] = runner.RUNNER.state()
            if "code" in query:
                out["code"] = {"running": code_stamp.LOADED, "tree": code_stamp.tree()}
            return self.send_json(out)
        if how == "client-error":
            return routes.machines.client_error(self)
        if how == "sessions":
            return self.send_json(self.session_listing(registry))
        if how == "new":
            return self.new_session(registry)
        if how == "subjects":
            # `scratch`: the catch-all every picker offers first
            # (`subjects.SCRATCH`) when this tree has it, else null. A media
            # subject also carries its medium and live progress; a project
            # carries its blueprint's current component and next item. No paths.
            listed = []
            for one in subjects.all(registry.atlas):
                item = {k: one[k] for k in ("id", "kind", "slug", "name")}
                if one["kind"] == "media":
                    positions = _media_positions(one["root"])
                    item["medium"] = one.get("medium") or ""
                    if one.get("medium_problem"):
                        item["medium_problem"] = one["medium_problem"]
                    item["positions"] = positions
                    item["current"] = positions[-1] if positions else ""
                elif one["kind"] == "project":
                    current, nxt = None, None
                    try:
                        store = blueprint_store.read_blueprint(one["root"])
                        current = store.get("current")
                        nxt = store.get("next")
                    except (blueprint_store.Refused, OSError):
                        current, nxt = None, None
                    item["current"] = current
                    item["next"] = nxt
                listed.append(item)
            return self.send_json({
                "ok": True,
                "scratch": subjects.scratch(registry.atlas),
                "subjects": listed})
        if how == "subject-new":
            sid = self._referer_session()
            try:
                body = self.read_body()
            except OSError:
                body = b""
            return self.new_subject(registry, scoped=True, referer=True,
                                    body=body, sid=sid)
        if how == "subject-delete-check":
            return self.delete_check(registry, query)
        if how == "subject-delete":
            return self.delete_subject(registry)
        if how == "session-delete":
            return self.delete_session(registry)
        if how == "session-hide":
            return self.hide_session(registry)
        if how == "notices":
            # Machinery lines no session took (D16), newest first; no turn ran.
            return self.send_json({"ok": True,
                                   "notices": sync.notices(registry.atlas)})
        if how in SUBJECT_CLASSES:
            ident = (query.get("subject") or [""])[0]
            if ident:
                repo = registry.subject(ident)
                if repo is None:
                    return self.send_json({"ok": False, "error": "no such subject"},
                                          status=404)
            elif how == "subject?":
                repo = registry.atlas_repo()
            else:
                return self.send_json({"ok": False,
                                       "error": "name the subject: ?subject=<id>"},
                                      status=400)
        else:
            # how == CROSS
            repo = registry.atlas_repo()
        # A sessionless Repo: nothing here may be made under it, so the
        # directories `session_post` re-asserts are not.
        self.repo, self.hub = repo, _Idle()
        if method == "POST":
            return self.post_routes(repo, path)
        return self.session_get(repo, path)

    def new_session(self, registry):
        """POST /sessions/new {title?, view?}: an unbound session in teach,
        titled by the optional `title`; `view: "slate"` makes a notes canvas.
        Its record and the URL it opens at: its board, or its slate."""
        try:
            body = self.read_body()
            payload = json.loads(body.decode("utf-8")) if body.strip() else {}
        except (ValueError, UnicodeDecodeError):
            return self.send_json({"ok": False, "error": "bad json"}, status=400)
        if not isinstance(payload, dict):
            payload = {}
        title = payload.get("title")
        title = str(title).strip()[:200] if title else None
        said = []
        try:
            rec = sessions.new(title, base=registry.atlas,
                               view=payload.get("view") or "board",
                               say=said.append)
        except sessions.Refused as exc:
            return self.send_json({"ok": False, "error": str(exc)}, status=400)
        self.note("session %s opened" % rec["id"])
        out = {"ok": True, "id": rec["id"], "session": rec,
               "url": sessions.url(rec, registry.atlas)}
        if said:
            # Main was not brought up to date first; the branch was still
            # made from local main.
            out["warning"] = "; ".join(s for s in said if s)[:400]
        return self.send_json(out)

    @staticmethod
    def session_listing(registry):
        """GET /sessions.json: every session, newest first, each with the
        document it resumes (`sessions.resumed`, a backfill saved here), the
        URL it opens at (`sessions.url`), its subject's current id and name,
        and a title: the session's own, else the problem set it is on
        (`_session_title`). A pre-rename subject id and write-up path are
        mapped forward here, so an old session.json renders as its current
        course without a migration; nothing is written to it. An open one
        also with its newest card and the count of cards since `seen`
        (`sessions.summary`); an ended one whose wrap-up is queued or running
        with `wrapping`, since it cannot be sent until that is done. All of
        it in the server's Atlas, never the code's own tree. A session whose
        backfill fails is logged and listed without a document."""
        from ..runner import service as runner
        names = {one["id"]: one["name"] for one in subjects.all(registry.atlas)}
        out = []
        for rec in sessions.all(registry.atlas):
            try:
                rec = sessions.resumed(rec, registry.atlas)
                link = sessions.url(rec, registry.atlas, resume=False)
            except Exception as exc:                         # noqa: BLE001
                _log("session %s: no document resumed: %s: %s"
                     % (rec.get("id"), type(exc).__name__, exc))
                rec = dict(rec, doc=None)
                link = sessions.url(rec, registry.atlas, resume=False)
            subject = subjects.canonical(rec.get("subject"), registry.atlas) \
                if rec.get("subject") else None
            one = dict(rec, url=link, subject=subject,
                       subject_name=names.get(subject) or None)
            if not one.get("title"):
                title = _session_title(rec, subject, registry.atlas)
                if title:
                    one["title"] = title
            if not rec.get("ended"):
                one.update(sessions.summary(rec, registry.atlas))
            elif runner.RUNNER is not None and runner.RUNNER.busy(rec.get("id")):
                one["wrapping"] = True
            out.append(one)
        return {"ok": True, "sessions": out}

    def new_subject(self, registry, scoped=False, referer=False, body=None,
                    sid=None):
        """POST /subjects/new {kind: course|project|media, name, medium?}: make
        the subject and commit it (`subjects.create`); a refusal is 400 in
        `subjects.create`'s own words. A media subject needs a valid medium.

        Asked under a session (`/s/<id>/subjects/new`, or a bare-path post
        whose Referer names the session page): the subject is made in the
        session's branch worktree and committed there, never on main. The
        session comes only from the route or the Referer header, never the
        body."""
        if sid is None:
            sid = self._post_session()
        if sid is None:
            sid = self._referer_session()
        try:
            if body is None:
                body = self.read_body()
            payload = json.loads(body.decode("utf-8")) if body.strip() else {}
        except (ValueError, UnicodeDecodeError):
            return self.send_json({"ok": False, "error": "bad json"}, status=400)
        if not isinstance(payload, dict):
            return self.send_json({"ok": False, "error": "bad json"}, status=400)
        kind = payload.get("kind")
        parent = dict((k, parent) for parent, k in subjects.DIRS).get(kind)
        name = str(payload.get("name") or "").strip()
        if not parent:
            return self.send_json({"ok": False,
                                   "error": "kind is course, project or media"},
                                  status=400)
        if "/" in name or "\\" in name:
            return self.send_json({"ok": False,
                                   "error": "a name has no slash in it"}, status=400)
        medium = None
        if kind == "media":
            medium = subjects.clean_medium(payload.get("medium"))
            if not medium:
                return self.send_json({
                    "ok": False,
                    "error": "a media subject needs a medium from: %s"
                             % ", ".join(subjects.MEDIA_MEDIUMS)}, status=400)
        base = registry.atlas
        if sid is not None:
            try:
                ws = sessionbranch.ensure(sid, registry.atlas, strict=True)
            except sessionbranch.Refused as exc:
                return self.send_json({"ok": False, "error": str(exc)},
                                      status=500)
            if not ws:
                return self.send_json({"ok": False, "error": "session %s has "
                                       "no branch worktree" % sid}, status=500)
            base = ws["root"]
        try:
            made, ok, said = subjects.create("%s/%s" % (parent, name),
                                             base=base,
                                             medium=medium if kind == "media" else None)
        except subjects.Refused as exc:
            return self.send_json({"ok": False, "error": str(exc)}, status=400)
        if not ok:
            return self.send_json({"ok": False,
                                   "error": "not committed, so not made: %s" % said},
                                  status=500)
        self.note("subject %s made" % made["id"])
        out = {k: made[k] for k in ("id", "kind", "slug", "name")}
        if made.get("kind") == "media":
            out["medium"] = made.get("medium") or medium or ""
        reply = {"ok": True, "said": said, "subject": out}
        if "the push did not happen" in (said or ""):
            reply["warning"] = said
        return self.send_json(reply)

    def _payload(self):
        """The JSON object of a small POST body, or None after a 400."""
        try:
            body = self.read_body()
            payload = json.loads(body.decode("utf-8")) if body.strip() else {}
        except (ValueError, UnicodeDecodeError):
            payload = None
        if not isinstance(payload, dict):
            self.send_json({"ok": False, "error": "bad json"}, status=400)
            return None
        return payload

    def delete_check(self, registry, query):
        """GET /subject/delete?subject=<id>: may it be deleted now, read-only
        (`subjects.delete_check`). `{ok, subject, slug, kind, name, why,
        blocker, sessions}`; 404 for an id that is not exactly a subject's."""
        ident = (query.get("subject") or [""])[0].strip()
        found = subjects.deletable(ident, registry.atlas)
        if not found:
            return self.send_json({"ok": False, "error": "no such subject"},
                                  status=404)
        said = subjects.delete_check(found, registry.atlas)
        out = {"ok": True, "subject": found["id"]}
        out.update((k, found[k]) for k in ("slug", "kind", "name"))
        out.update(said)
        return self.send_json(out)

    def _post_session(self):
        """The session id a POST was made under (`/s/<id>/`), or None for the
        unprefixed board. Read from the handler's route (`self.sid`, set by
        `_scope`), never from the request body."""
        return getattr(self, "sid", None) or None

    def _referer_session(self):
        """The session whose page made this POST: the route's own session
        (`/s/<id>/...`, set by `_scope`), and the session id in the Referer's
        `/s/<id>/...` path (the board page posts from its bare routes, with
        its session URL as Referer), when either names an existing session;
        else None. Only the route path and the Referer are read, never a
        title or anything in the body."""
        registry = getattr(self.server, "registry", None)
        if registry is None:
            return None
        cands = []
        sid = self._post_session()
        if sid:
            cands.append(sid)
        try:
            ref = self.headers.get("Referer") or ""
        except AttributeError:
            ref = ""
        try:
            path = urllib.parse.urlparse(ref).path
        except ValueError:
            path = ""
        m = SESSION_PREFIX.match(path)
        if m:
            cands.append(m.group(1))
        for cand in cands:
            if sessions.ID_RE.match(cand) and sessions.path(cand, registry.atlas):
                return cand
        return None

    def delete_subject(self, registry):
        """POST /subject/delete {subject, typed}: `subjects.delete`. 400 for a
        subject that is none or a typed name that is not its slug; 409, with
        every reason, for an open session or a coding session on it. The
        reply names the trash directory it went to. The commit is local, as
        End's is. Asked under a session (`/s/<id>/subject/delete`): the delete
        commits on the session's branch, never on main."""
        payload = self._payload()
        if payload is None:
            return None
        ident = str(payload.get("subject") or "").strip()
        base = registry.atlas
        sid = self._post_session()
        if sid is not None:
            try:
                ws = sessionbranch.ensure(sid, registry.atlas, strict=True)
            except sessionbranch.Refused as exc:
                return self.send_json({"ok": False, "error": str(exc)},
                                      status=500)
            if ws:
                base = ws["root"]
        try:
            # The subject must be found in the tree the delete commits to:
            # a session branch's subject commits there, not on main.
            where, said = subjects.delete(ident, payload.get("typed"),
                                          base=base)
        except subjects.Busy as exc:
            return self.send_json({"ok": False, "error": str(exc)}, status=409)
        except subjects.Refused as exc:
            return self.send_json({"ok": False, "error": str(exc)}, status=400)
        self.note("subject %s deleted" % ident)
        return self.send_json({"ok": True, "subject": ident, "said": said,
                               "trash": where})

    def delete_session(self, registry):
        """POST /session/delete {id}: the session to the trash
        (`sessions.delete`), and out of the registry. 409 while a turn of it
        runs or waits."""
        payload = self._payload()
        if payload is None:
            return None
        sid = str(payload.get("id") or "").strip()
        if not sessions.path(sid, registry.atlas):
            return self.send_json({"ok": False, "error": "no such session"},
                                  status=404)
        from ..runner import service as runner
        if runner.RUNNER is not None and runner.RUNNER.busy(sid):
            return self.send_json({"ok": False, "error": "a turn of this "
                                   "session is running or waiting; delete it "
                                   "once that is done"}, status=409)
        sessions.delete(sid, base=registry.atlas)
        registry.get(sid)            # drops its entry, the session being gone
        self.note("session %s deleted" % sid)
        return self.send_json({"ok": True, "id": sid})

    def hide_session(self, registry):
        """POST /session/hide {id, hidden?}: keep the session and take it out
        of Continue, or put it back. `hidden` defaults to true and must be a
        boolean. Nothing is moved or ended; the session still opens by URL."""
        payload = self._payload()
        if payload is None:
            return None
        sid = str(payload.get("id") or "").strip()
        if not sessions.path(sid, registry.atlas):
            return self.send_json({"ok": False, "error": "no such session"},
                                  status=404)
        hidden = payload.get("hidden", True)
        if not isinstance(hidden, bool):
            return self.send_json({"ok": False,
                                   "error": "hidden is true or false"},
                                  status=400)
        sessions.set_hidden(sid, hidden, base=registry.atlas)
        self.note("session %s %s" % (sid, "hidden" if hidden else "shown"))
        return self.send_json({"ok": True, "id": sid, "hidden": hidden})

    # -- server sent events ---------------------------------------------
    def sse(self, hub):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        # Subscribed before the whole payload is read, so no delta falls
        # between the two; one that is already in it applies again unchanged.
        q, cv = hub.subscribe()
        try:
            self.wfile.write(b"retry: 1000\n\n")
            self.wfile.write(("data: " + hub.payload + "\n\n").encode("utf-8"))
            self.wfile.flush()
            while not hub.stopped.is_set():
                with cv:
                    if not q:
                        cv.wait(PING_SECONDS)
                    pending = q[:]
                    del q[:]
                if pending:
                    # Every one, in order: each is a delta on the one before.
                    for payload in pending:
                        self.wfile.write(("data: " + payload + "\n\n").encode("utf-8"))
                else:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except Exception:
            pass
        finally:
            hub.unsubscribe((q, cv))
            # A stream ends only when it broke or its hub was dropped; either
            # way the socket carries nothing more.
            self.close_connection = True
