"""Browser sign-in through the auth relay: PKCE, loopback listener, state check, token storage."""
import base64
import hashlib
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import freshbooks as fb  # noqa: E402
import login  # noqa: E402
import server as mcp_server  # noqa: E402
import ts_config  # noqa: E402
from test_flow import FlowBase  # noqa: E402
from test_freshbooks import FakeResponse, MemoryStore  # noqa: E402

RELAY = "https://relay.example.workers.dev"
ME = {"identity_id": 222, "first_name": "Ada", "last_name": "Lovelace", "email": "ada@example.com",
      "business_memberships": [{"role": "employee", "business": {"id": 111, "name": "Acme"}}]}
PROJECTS = [{"id": 333, "title": "Platform", "client_id": 44}]
SERVICES = [{"id": 1, "name": "Meeting"}, {"id": 2, "name": "General"}]

DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the "browser" talks to 127.0.0.1


class RelayAPI:
    """Fake relay + FreshBooks API for the client side."""

    def __init__(self):
        self.requests = []
        self.count = 0

    def __call__(self, req, timeout=None):
        body = json.loads(req.data) if req.data else None
        self.requests.append((req.get_method(), req.full_url, body))
        url = req.full_url.split("?")[0]
        if url == f"{RELAY}/token":
            self.count += 1
            return FakeResponse(json.dumps({"access_token": f"acc{self.count}", "refresh_token": f"ref{self.count}",
                                            "expires_in": 43200}).encode())
        if url.endswith("/users/me"):
            return FakeResponse(json.dumps({"response": ME}).encode())
        if url.endswith("/projects"):
            return FakeResponse(json.dumps({"projects": PROJECTS}).encode())
        if url.endswith("/services"):
            return FakeResponse(json.dumps({"services": SERVICES}).encode())
        raise AssertionError(f"unexpected {req.get_method()} {req.full_url}")

    def token_calls(self):
        return [r[2] for r in self.requests if r[1] == f"{RELAY}/token"]


def browser(**override):
    """A browser that follows the sign-in link and lands on the loopback callback, like the relay would."""
    seen = []

    def open_url(url):
        seen.append(url)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        state = query["state"][0]
        params = {"code": "the-code", "state": state}
        params.update(override)
        params = {k: v for k, v in params.items() if v is not None}
        port = state.split(".")[0]

        def land():
            try:
                DIRECT.open(f"http://127.0.0.1:{port}/callback?{urllib.parse.urlencode(params)}", timeout=10).read()
            except urllib.error.HTTPError as err:
                seen.append(err.code)

        threading.Thread(target=land, daemon=True).start()
        return True

    open_url.seen = seen
    return open_url


class LoginTest(FlowBase):
    def setUp(self):
        super().setUp()
        login._current = None
        self.addCleanup(self._reset)
        self.cfg["FB_AUTH_RELAY"] = RELAY + "/"
        self.api = RelayAPI()
        self.store = MemoryStore({})
        self.client = fb.Client(self.cfg, self.store, opener=self.api)

    @staticmethod
    def _reset():
        if login._current is not None:
            login._current.close()
        login._current = None

    def test_pkce_challenge_is_s256_of_the_verifier(self):
        verifier, challenge = login.pkce_pair()
        self.assertTrue(43 <= len(verifier) <= 128)
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, expected)
        self.assertNotEqual(login.pkce_pair()[0], verifier)

    def test_relay_must_be_configured_and_https(self):
        with self.assertRaises(login.LoginError):
            login.relay_url({})
        with self.assertRaises(login.LoginError):
            login.relay_url({"FB_AUTH_RELAY": "http://relay.example.com"})
        self.assertEqual(login.relay_url(self.cfg), RELAY)

    def test_browser_sign_in_stores_tokens_but_no_secret(self):
        open_url = browser()
        result = login.run(self.cfg, self.client, wait_seconds=10, opener=open_url)
        self.assertEqual(result, {"status": "signed_in", "name": "Ada Lovelace", "email": "ada@example.com"})
        url = open_url.seen[0]
        self.assertTrue(url.startswith(f"{RELAY}/login?"))
        challenge = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["code_challenge"][0]
        (call,) = self.api.token_calls()
        self.assertEqual(call["grant_type"], "authorization_code")
        self.assertEqual(call["code"], "the-code")
        self.assertEqual(login.pkce_challenge(call["code_verifier"]), challenge)
        self.assertNotIn("client_secret", call)
        saved = self.store.load()
        self.assertEqual((saved["relay"], saved["refresh_token"], saved["access_token"]), (RELAY, "ref1", "acc1"))
        self.assertNotIn("client_secret", saved)

    def test_callback_with_another_state_is_rejected(self):
        open_url = browser(state="53682.not-the-one-we-started-with")
        result = login.run(self.cfg, self.client, wait_seconds=1, opener=open_url)
        self.assertEqual(result["status"], "waiting")
        self.assertIn(400, open_url.seen)
        self.assertEqual(self.api.token_calls(), [])
        self.assertEqual(self.store.load(), {})

    def test_denied_access_fails_cleanly(self):
        result = login.run(self.cfg, self.client, wait_seconds=10,
                           opener=browser(code=None, error="access_denied", error_description="User denied"))
        self.assertEqual(result["status"], "failed")
        self.assertIn("User denied", result["error"])
        self.assertEqual(self.api.token_calls(), [])

    def test_waiting_sign_in_is_resumed_without_reopening_the_browser(self):
        opened = []
        first = login.run(self.cfg, self.client, wait_seconds=0.1, opener=lambda url: opened.append(url) and False)
        self.assertEqual(first["status"], "waiting")
        self.assertFalse(first["browser_opened"])
        self.assertEqual(first["url"], opened[0])
        state = urllib.parse.parse_qs(urllib.parse.urlparse(first["url"]).query)["state"][0]
        port = state.split(".")[0]
        DIRECT.open(f"http://127.0.0.1:{port}/callback?code=c2&state={state}", timeout=10).read()
        second = login.run(self.cfg, self.client, wait_seconds=5, opener=lambda url: opened.append(url))
        self.assertEqual(second["status"], "signed_in")
        self.assertEqual(len(opened), 1)
        login.run(self.cfg, self.client, wait_seconds=0.1, opener=lambda url: opened.append(url))
        self.assertEqual(len(opened), 2, "a finished sign-in is not reused")

    def test_refresh_goes_through_the_relay(self):
        store = MemoryStore({"relay": RELAY, "refresh_token": "ref0", "access_token": "old", "expires_at": 0})
        client = fb.Client(self.cfg, store, opener=self.api)
        self.assertEqual(client.access_token(), "acc1")
        (call,) = self.api.token_calls()
        self.assertEqual(call, {"grant_type": "refresh_token", "refresh_token": "ref0"})
        self.assertEqual(store.load()["refresh_token"], "ref1")


class DiscoverConfigureTest(FlowBase):
    def setUp(self):
        super().setUp()
        self.api = RelayAPI()
        self.client = fb.Client(self.cfg, MemoryStore({"relay": RELAY, "refresh_token": "r", "access_token": "a",
                                                       "expires_at": 9e12}), opener=self.api)

    def test_discover_lists_projects_and_services(self):
        found = fb.discover(self.client)
        self.assertEqual(found["identity_id"], 222)
        (biz,) = found["businesses"]
        self.assertEqual((biz["id"], biz["name"], biz["role"]), (111, "Acme", "employee"))
        self.assertEqual(biz["projects"], PROJECTS)
        self.assertEqual(biz["services"], SERVICES)

    def test_choose_validates_ids(self):
        found = fb.discover(self.client)
        values = fb.choose(found, "111", "1", "2", "333")
        self.assertEqual(values, {"FB_BUSINESS_ID": "111", "FB_IDENTITY_ID": "222", "FB_PROJECT_ID": "333",
                                  "FB_BILL_CLIENT_ID": "44", "FB_SERVICE_MEETING_ID": "1",
                                  "FB_SERVICE_GENERAL_ID": "2"})
        self.assertEqual(fb.choose(found, 111, 1, 2)["FB_PROJECT_ID"], "")
        for args in (("999", "1", "2"), ("111", "9", "2"), ("111", "1", "2", "8"), ("111", "", "2")):
            with self.assertRaises(fb.FreshBooksError, msg=args):
                fb.choose(found, *args)

    def test_update_config_keeps_other_lines(self):
        path = Path(self.tmp.name) / "config.env"
        path.write_text("# comment\nSTANDUP_NOTE=Old\nFB_BUSINESS_ID=\n#FB_PROJECT_ID=1\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"TIMESHEET_CONFIG": str(path)}):
            ts_config.update_config({"FB_BUSINESS_ID": "111", "STANDUP_NOTE": "Acme Standup", "FB_PROJECT_ID": "3"})
            cfg = ts_config.load_config()
            with self.assertRaises(ValueError):
                ts_config.update_config({"STANDUP_NOTE": 'bad"quote'})
        self.assertEqual(path.read_text(encoding="utf-8"),
                         '# comment\nSTANDUP_NOTE="Acme Standup"\nFB_BUSINESS_ID=111\n#FB_PROJECT_ID=1\nFB_PROJECT_ID=3\n')
        self.assertEqual((cfg["STANDUP_NOTE"], cfg["FB_BUSINESS_ID"], cfg["FB_PROJECT_ID"]), ("Acme Standup", "111", "3"))

    def test_server_tools(self):
        path = Path(self.tmp.name) / "config.env"
        flow = self.flow()
        flow.client = self.client
        with mock.patch.dict(os.environ, {"TIMESHEET_CONFIG": str(path)}):
            srv = mcp_server.Server(dict(self.cfg, FB_AUTH_RELAY=RELAY), flow)
            self.assertIn("Already signed in", srv.tool("timesheet_login", {}))
            self.assertEqual(json.loads(srv.tool("timesheet_discover", {}))["businesses"][0]["name"], "Acme")
            out = srv.tool("timesheet_configure", {"business_id": "111", "project_id": "333",
                                                   "standup_service_id": "1", "general_service_id": "2",
                                                   "standup_note": "Acme Standup"})
            self.assertIn("FB_SERVICE_GENERAL_ID=2", out)
            self.assertEqual((srv.cfg["FB_SERVICE_MEETING_ID"], srv.cfg["STANDUP_NOTE"]), ("1", "Acme Standup"))
            with mock.patch.object(login, "run", return_value={"status": "waiting", "url": f"{RELAY}/login?x",
                                                               "browser_opened": False}):
                self.assertIn(f"{RELAY}/login?x", srv.tool("timesheet_login", {"restart": True}))
            with mock.patch.object(login, "run", return_value={"status": "failed", "error": "nope"}):
                with self.assertRaises(RuntimeError):
                    srv.tool("timesheet_login", {"restart": True})

    def test_status_points_to_browser_sign_in_when_relay_is_set(self):
        flow = self.flow()
        flow.client.store = MemoryStore({})
        steps = mcp_server.Server(dict(self.cfg, FB_AUTH_RELAY=RELAY), flow).status()["next_steps"]
        self.assertTrue(any("timesheet_login" in s for s in steps))
        steps = mcp_server.Server(dict(self.cfg, FB_AUTH_RELAY=""), flow).status()["next_steps"]
        self.assertTrue(any(s.endswith(" auth") for s in steps))


if __name__ == "__main__":
    unittest.main()
