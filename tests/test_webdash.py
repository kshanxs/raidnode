"""Offline tests for hardened web dashboard auth, settings API, webhooks, and ntfy alerts."""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

import pytest

from control import BotControl
from smart import remote, service, webdash


@pytest.fixture
def fake_controller(monkeypatch):
    """Install a deterministic fake service.controller and clean up webdash/BotControl after each test."""
    monkeypatch.delenv("CRB_WEB_PORT", raising=False)
    state = {
        "running": False,
        "actions": [],
        "cfg": {
            "ATTACK_MIN_GOLD": 250_000,
            "SMART_WEB_ENABLED": True,
            "SMART_WEB_PORT": 0,
            "SMART_WEB_LAN": False,
            "SMART_WEB_PASSWORD": "",
            "SMART_TELEGRAM_TOKEN": "12345:tg-secret",
            "SMART_DISCORD_WEBHOOK": "",
            "SMART_NTFY_URL": "https://ntfy.sh/crb-private-topic",
        },
    }

    orig = {
        "start": service.controller.start,
        "stop": service.controller.stop,
        "pause": service.controller.pause,
        "resume": service.controller.resume,
        "get_cfg": service.controller.get_cfg,
        "is_running": service.controller.is_running,
        "set_setting": service.controller.set_setting,
        "get_catalog": service.controller.get_catalog,
        "paused": BotControl.paused,
        "hold_until": BotControl.hold_until,
    }

    def _start():
        state["actions"].append("start")
        state["running"] = True

    def _stop():
        state["actions"].append("stop")
        state["running"] = False
        BotControl.paused = False

    def _pause():
        state["actions"].append("pause")
        BotControl.paused = True

    def _resume():
        state["actions"].append("resume")
        BotControl.paused = False

    def _set_setting(key, value):
        state["cfg"][key] = value
        return value

    service.controller.start = _start
    service.controller.stop = _stop
    service.controller.pause = _pause
    service.controller.resume = _resume
    service.controller.get_cfg = lambda: dict(state["cfg"])
    service.controller.is_running = lambda: state["running"]
    service.controller.set_setting = _set_setting
    service.controller.get_catalog = None
    BotControl.paused = False
    BotControl.hold_until = 0.0

    try:
        yield state
    finally:
        webdash.stop()
        service.controller.start = orig["start"]
        service.controller.stop = orig["stop"]
        service.controller.pause = orig["pause"]
        service.controller.resume = orig["resume"]
        service.controller.get_cfg = orig["get_cfg"]
        service.controller.is_running = orig["is_running"]
        service.controller.set_setting = orig["set_setting"]
        service.controller.get_catalog = orig["get_catalog"]
        BotControl.paused = orig["paused"]
        BotControl.hold_until = orig["hold_until"]


def _request(port: int, method: str, path: str, body: dict | str | None = None,
             headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    req_headers = dict(headers or {})
    payload: bytes | None = None
    if isinstance(body, dict):
        payload = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif isinstance(body, str):
        payload = body.encode("utf-8")
    try:
        conn.request(method, path, body=payload, headers=req_headers)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, data
    finally:
        conn.close()


def _start_dash(cfg: dict) -> int:
    address = webdash.restart(cfg)
    assert address is not None
    parsed = urlparse(address)
    assert parsed.port is not None
    return parsed.port


def test_lan_refuses_to_bind_without_password(fake_controller):
    cfg = {
        "SMART_WEB_ENABLED": True,
        "SMART_WEB_PORT": 0,
        "SMART_WEB_LAN": True,
        "SMART_WEB_PASSWORD": "",
    }
    address = webdash.restart(cfg)
    assert address is not None
    assert webdash._server["obj"] is not None
    assert webdash._server["obj"].server_address[0] == "127.0.0.1"
    assert webdash._server["host"] == "127.0.0.1"


def test_query_token_rejected_when_password_set(fake_controller):
    cfg = {
        "SMART_WEB_ENABLED": True,
        "SMART_WEB_PORT": 0,
        "SMART_WEB_PASSWORD": "my-secret-password",
    }
    address = webdash.restart(cfg)
    assert address is not None
    assert "my-secret-password" not in address
    port = urlparse(address).port
    assert port is not None

    status, _hdrs, body = _request(port, "GET", "/api/status?t=my-secret-password")
    assert status == 403
    assert b"my-secret-password" not in body

    status_root, _hdrs, body_root = _request(port, "GET", "/?t=my-secret-password")
    assert status_root == 403
    assert b"my-secret-password" not in body_root


def test_login_cookie_and_bearer_auth_work(fake_controller):
    port = _start_dash({
        "SMART_WEB_ENABLED": True,
        "SMART_WEB_PORT": 0,
        "SMART_WEB_PASSWORD": "correct-horse-battery",
    })

    # Unauthenticated GET / serves login form (200), while /api/status is blocked (403)
    st, hdrs, body = _request(port, "GET", "/")
    assert st == 200
    assert b"/api/login" in body
    assert hdrs.get("server", "").startswith("BotWebDash")

    st, _hdrs, _body = _request(port, "GET", "/api/status")
    assert st == 403

    # Wrong password rejected
    st, _hdrs, _body = _request(port, "POST", "/api/login", {"password": "wrong"})
    assert st == 403

    # Correct password sets HttpOnly; SameSite=Strict cookie
    st, hdrs, _body = _request(port, "POST", "/api/login", {"password": "correct-horse-battery"})
    assert st == 200
    set_cookie = hdrs.get("set-cookie", "")
    assert "crb_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=Strict" in set_cookie
    cookie_pair = set_cookie.split(";", 1)[0]

    # Cookie works for protected routes and authenticated GET /
    st, _hdrs, data = _request(port, "GET", "/api/status", headers={"Cookie": cookie_pair})
    assert st == 200
    assert json.loads(data)["running"] is False

    st, _hdrs, page_body = _request(port, "GET", "/", headers={"Cookie": cookie_pair})
    assert st == 200
    assert b"tab-settings" in page_body

    # Bearer token works without cookie
    st, _hdrs, data = _request(
        port, "GET", "/api/status",
        headers={"Authorization": "Bearer correct-horse-battery"},
    )
    assert st == 200
    assert json.loads(data)["paused"] is False

    # Logout invalidates session cookie
    st, hdrs, _body = _request(port, "POST", "/api/logout", headers={"Cookie": cookie_pair})
    assert st == 200
    assert "Max-Age=0" in hdrs.get("set-cookie", "")

    st, _hdrs, _body = _request(port, "GET", "/api/status", headers={"Cookie": cookie_pair})
    assert st == 403


def test_settings_get_masks_secret_keys(fake_controller):
    fake_controller["cfg"].update({
        "SMART_WEB_PASSWORD": "super-secret-password",
        "SMART_TELEGRAM_TOKEN": "999:secret-token",
        "SMART_DISCORD_WEBHOOK": "",
        "SMART_NTFY_URL": "https://ntfy.sh/secret-topic",
    })
    port = _start_dash({
        "SMART_WEB_ENABLED": True,
        "SMART_WEB_PORT": 0,
        "SMART_WEB_PASSWORD": "super-secret-password",
    })
    headers = {"Authorization": "Bearer super-secret-password"}

    st, _hdrs, raw = _request(port, "GET", "/api/settings", headers=headers)
    assert st == 200
    text = raw.decode("utf-8")
    assert "super-secret-password" not in text
    assert "999:secret-token" not in text
    assert "https://ntfy.sh/secret-topic" not in text

    data = json.loads(text)
    assert data["SMART_WEB_PASSWORD"] == {"set": True}
    assert data["SMART_TELEGRAM_TOKEN"] == {"set": True}
    assert data["SMART_DISCORD_WEBHOOK"] == {"set": False}
    assert data["SMART_NTFY_URL"] == {"set": True}
    assert data["ATTACK_MIN_GOLD"] == 250_000

    # Catalog is grouped and JSON-safe without secret defaults
    st, _hdrs, cat_raw = _request(port, "GET", "/api/catalog", headers=headers)
    assert st == 200
    catalog = json.loads(cat_raw)
    assert isinstance(catalog, dict) and len(catalog) > 0
    flat = {item["key"]: item for items in catalog.values() for item in items}
    assert "ATTACK_MIN_GOLD" in flat
    assert flat["SMART_WEB_PASSWORD"]["secret"] is True


def test_settings_patch_validates_key_and_range(fake_controller):
    port = _start_dash({
        "SMART_WEB_ENABLED": True,
        "SMART_WEB_PORT": 0,
        "SMART_WEB_PASSWORD": "pw",
    })
    headers = {"Authorization": "Bearer pw"}

    # Unknown key -> 400
    st, _hdrs, _body = _request(port, "PATCH", "/api/settings", {"NOT_A_REAL_SETTING": 1}, headers=headers)
    assert st == 400

    # Invalid type -> 400
    st, _hdrs, _body = _request(port, "PATCH", "/api/settings", {"ATTACK_MIN_GOLD": "lots"}, headers=headers)
    assert st == 400

    st, _hdrs, _body = _request(port, "PATCH", "/api/settings", {"LOOTMAX_ENABLED": "yes"}, headers=headers)
    assert st == 400

    # Out of range -> 400
    st, _hdrs, _body = _request(port, "PATCH", "/api/settings", {"SMART_WEB_PORT": 80}, headers=headers)
    assert st == 400

    # Running bot -> 409 Conflict
    fake_controller["running"] = True
    st, _hdrs, _body = _request(port, "PATCH", "/api/settings", {"ATTACK_MIN_GOLD": 500_000}, headers=headers)
    assert st == 409
    assert fake_controller["cfg"]["ATTACK_MIN_GOLD"] == 250_000

    # Stopped bot + valid value -> 200
    fake_controller["running"] = False
    st, _hdrs, raw = _request(port, "PATCH", "/api/settings", {"ATTACK_MIN_GOLD": 500_000}, headers=headers)
    assert st == 200
    assert fake_controller["cfg"]["ATTACK_MIN_GOLD"] == 500_000
    assert json.loads(raw)["ATTACK_MIN_GOLD"] == 500_000


def test_pause_and_resume_webhooks(fake_controller):
    fake_controller["running"] = True
    port = _start_dash({
        "SMART_WEB_ENABLED": True,
        "SMART_WEB_PORT": 0,
        "SMART_WEB_PASSWORD": "hook-password",
    })
    headers = {"Authorization": "Bearer hook-password"}

    st, _hdrs, raw = _request(port, "POST", "/api/webhook/pause?minutes=15", headers=headers)
    assert st == 200
    payload = json.loads(raw)
    assert payload["minutes"] == 15.0
    assert payload["paused"] is True
    assert BotControl.hold_until > time.time() + 14 * 60
    assert "pause" in fake_controller["actions"]

    st, _hdrs, raw = _request(port, "POST", "/api/webhook/resume", headers=headers)
    assert st == 200
    payload = json.loads(raw)
    assert BotControl.hold_until == 0.0
    assert payload["backing_off_seconds"] == 0
    assert payload["paused"] is False
    assert "resume" in fake_controller["actions"]


def test_send_ntfy_disabled_or_missing_url(monkeypatch):
    called = []

    def _fail_urlopen(*_args, **_kwargs):
        called.append(True)
        raise AssertionError("urlopen must not be called when disabled or invalid")

    monkeypatch.setattr(urllib.request, "urlopen", _fail_urlopen)

    assert remote.send_ntfy({}, "Title", "Body") is False
    assert remote.send_ntfy({"SMART_NTFY_ENABLED": False, "SMART_NTFY_URL": "https://ntfy.sh/test"}, "T", "B") is False
    assert remote.send_ntfy({"SMART_NTFY_ENABLED": True, "SMART_NTFY_URL": ""}, "T", "B") is False
    assert remote.send_ntfy({"SMART_NTFY_ENABLED": True, "SMART_NTFY_URL": "ftp://ntfy.sh/bad"}, "T", "B") is False
    assert called == []


def test_send_ntfy_posts_text_and_png_and_swallows_network_errors(monkeypatch):
    calls = []

    class _Resp:
        def __init__(self, code=200):
            self.status = code

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    def _ok_urlopen(req, timeout=None):
        calls.append((req.full_url, req.data, {k.lower(): v for k, v in req.header_items()}, timeout))
        return _Resp(200)

    monkeypatch.setattr(urllib.request, "urlopen", _ok_urlopen)
    cfg = {"SMART_NTFY_ENABLED": True, "SMART_NTFY_URL": "https://ntfy.sh/crb-alerts"}

    assert remote.send_ntfy(cfg, "Alert\nTitle", "Village attacked") is True
    assert len(calls) == 1
    assert calls[0][0] == "https://ntfy.sh/crb-alerts"
    assert calls[0][1] == b"Village attacked"
    assert calls[0][2]["title"] == "Alert Title"

    assert remote.send_ntfy(cfg, "Snapshot", "Screen", png_bytes=b"\x89PNG\r\n\x1a\n") is True
    assert len(calls) == 2
    assert calls[1][1] == b"\x89PNG\r\n\x1a\n"
    assert calls[1][2]["content-type"] == "image/png"
    assert calls[1][2]["filename"] == "screen.png"

    def _err_urlopen(*_args, **_kwargs):
        raise urllib.error.URLError("network down")

    monkeypatch.setattr(urllib.request, "urlopen", _err_urlopen)
    assert remote.send_ntfy(cfg, "Alert", "Body") is False
