"""Browser sign-in to FreshBooks through the plugin's auth relay (OAuth 2 + PKCE).

The plugin cannot keep a client secret, so a small relay (worker/ in this repo)
holds it. The flow:

1. Listen on 127.0.0.1:<random port>.
2. Open <relay>/login?state=<port>.<nonce>&code_challenge=<S256(verifier)>.
   The relay sends the browser on to FreshBooks' sign-in page.
3. FreshBooks redirects to <relay>/callback, which redirects to our listener.
4. Check the nonce, then exchange the code and the PKCE verifier at <relay>/token.
5. Store the tokens in the OS keychain (via freshbooks.Client). They never reach
   the chat: the MCP tool only reports who signed in.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import secrets
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import freshbooks as fb

SESSION_TTL = 600  # seconds a sign-in link stays valid


class LoginError(fb.FreshBooksError):
    pass


def pkce_pair() -> tuple:
    verifier = secrets.token_urlsafe(64)
    return verifier, pkce_challenge(verifier)


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def relay_url(cfg: dict) -> str:
    relay = (cfg.get("FB_AUTH_RELAY") or "").strip().rstrip("/")
    if not relay:
        raise LoginError("browser sign-in is not available in this version (no FB_AUTH_RELAY); "
                         "use `freshbooks.py auth` with your own FreshBooks app")
    if not relay.startswith("https://"):
        raise LoginError(f"FB_AUTH_RELAY must be an https:// URL, got {relay!r}")
    return relay


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;color:#1f2937}}
h1{{font-size:1.25rem;color:{color}}}</style>
<h1>{title}</h1><p>{body}</p></html>"""


def page(ok: bool, body: str) -> bytes:
    title = "Signed in to FreshBooks" if ok else "FreshBooks sign-in failed"
    return PAGE.format(title=title, body=html.escape(body), color="#0d9488" if ok else "#b91c1c").encode("utf-8")


class LoginSession:
    """One pending sign-in: a loopback listener, its state nonce and PKCE verifier."""

    def __init__(self, cfg: dict, client: fb.Client, ttl: int = SESSION_TTL):
        self.cfg = cfg
        self.client = client
        self.relay = relay_url(cfg)
        self.verifier, self.challenge = pkce_pair()
        self.deadline = time.time() + ttl
        self.done = threading.Event()
        self.error: str | None = None
        self.who: dict = {}
        self.browser_opened = False
        self.reported = False  # the caller has seen the outcome
        session = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 (http.server API)
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != "/callback":
                    self.send_error(404)
                    return
                ok, body = session.handle_callback(urllib.parse.parse_qs(parsed.query))
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(page(ok, body))

            def log_message(self, *_args):  # keep stderr quiet; the MCP client shows it
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.state = f"{self.port}.{secrets.token_urlsafe(24)}"
        self._lock = threading.Lock()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        timer = threading.Timer(max(ttl, 1), self.close)
        timer.daemon = True
        timer.start()

    @property
    def url(self) -> str:
        query = urllib.parse.urlencode({"state": self.state, "code_challenge": self.challenge})
        return f"{self.relay}/login?{query}"

    @property
    def expired(self) -> bool:
        return time.time() > self.deadline

    def open_browser(self, opener=webbrowser.open) -> bool:
        try:
            self.browser_opened = bool(opener(self.url))
        except Exception:
            self.browser_opened = False
        return self.browser_opened

    def handle_callback(self, params: dict) -> tuple:
        state = (params.get("state") or [""])[0]
        if not hmac.compare_digest(state, self.state):
            return False, "This sign-in link does not match the one Claude Code started. Start it again."
        with self._lock:
            if self.done.is_set():
                return (self.error is None), ("Already signed in. You can close this tab."
                                              if self.error is None else self.error)
            error = (params.get("error") or [""])[0]
            code = (params.get("code") or [""])[0]
            try:
                if error:
                    detail = (params.get("error_description") or [error])[0]
                    raise LoginError(f"FreshBooks did not grant access: {detail}")
                if not code:
                    raise LoginError("FreshBooks returned no authorization code")
                self.client.exchange_relay_code(self.relay, code, self.verifier)
                me = self.client.me()
                self.who = {"name": f"{me.get('first_name', '')} {me.get('last_name', '')}".strip(),
                            "email": me.get("email", "")}
            except fb.FreshBooksError as err:
                self.error = str(err)
            finally:
                self.done.set()
            threading.Thread(target=self.close, daemon=True).start()
        if self.error:
            return False, f"{self.error}. Go back to Claude Code and try again."
        return True, "You can close this tab and go back to Claude Code."

    def wait(self, seconds: float) -> bool:
        return self.done.wait(max(0.0, min(seconds, self.deadline - time.time())))

    def close(self) -> None:
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass


_current: LoginSession | None = None
_current_lock = threading.Lock()


def start(cfg: dict, client: fb.Client, restart: bool = False, opener=webbrowser.open) -> LoginSession:
    """Reuse the pending sign-in if there is one; otherwise listen and open the browser."""
    global _current
    with _current_lock:
        session = _current
        stale = session is None or session.reported or (session.expired and not session.done.is_set())
        if restart or stale:
            if session is not None:
                session.close()
            session = _current = LoginSession(cfg, client)
            session.open_browser(opener)
        return session


def run(cfg: dict, client: fb.Client, wait_seconds: float = 120, restart: bool = False,
        opener=webbrowser.open) -> dict:
    """Start or resume the sign-in and wait for it. Returns a status dict for the caller."""
    session = start(cfg, client, restart=restart, opener=opener)
    if not session.wait(wait_seconds):
        if session.expired:
            session.reported = True
            return {"status": "expired"}
        return {"status": "waiting", "url": session.url, "browser_opened": session.browser_opened}
    session.reported = True
    if session.error:
        return {"status": "failed", "error": session.error}
    return {"status": "signed_in", **session.who}
