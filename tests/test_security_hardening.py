"""Adversarial self-hosted security & hardening tests for RaidNode web dashboard."""
from __future__ import annotations

import http.client
import json
import sys
import types

import pytest

from smart import service, webdash


@pytest.fixture
def fake_controller(monkeypatch):
    state = {
        "running": False,
        "paused": False,
        "hold_until": 0.0,
        "cfg": {
            "ATTACK_MIN_GOLD": 250000,
            "SMART_WEB_ENABLED": True,
            "SMART_WEB_PORT": 0,
            "SMART_WEB_LAN": False,
            "SMART_WEB_PASSWORD": "test-password",
        },
    }

    fake_control_mod = types.ModuleType("control")

    class _FakeBotControl:
        paused = False
        hold_until = 0.0
        worker = None

    fake_control_mod.BotControl = _FakeBotControl
    monkeypatch.setitem(sys.modules, "control", fake_control_mod)

    monkeypatch.setattr(service.controller, "get_cfg", lambda: dict(state["cfg"]))
    monkeypatch.setattr(service.controller, "is_running", lambda: state["running"])
    monkeypatch.setattr(service.controller, "set_setting", lambda k, v: state["cfg"].__setitem__(k, v) or v)
    monkeypatch.setattr(service.controller, "start", lambda: state.__setitem__("running", True))
    monkeypatch.setattr(service.controller, "stop", lambda: state.__setitem__("running", False))
    monkeypatch.setattr(
        service.controller, "pause", lambda: setattr(_FakeBotControl, "paused", True)
    )
    monkeypatch.setattr(
        service.controller, "resume", lambda: setattr(_FakeBotControl, "paused", False)
    )
    yield state, _FakeBotControl
    webdash.stop()


def _start_dash(cfg: dict) -> int:
    addr = webdash.restart(cfg, force=True)
    assert addr is not None
    return webdash._server["port"]


def _req(port: int, method: str, path: str, body: bytes | str | None = None, headers: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        hdrs = dict(headers or {})
        payload = body.encode("utf-8") if isinstance(body, str) else body
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
    finally:
        conn.close()


def test_cross_site_sec_fetch_site_rejected(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    st, _, _ = _req(
        port,
        "POST",
        "/api/start",
        headers={"Authorization": "Bearer secret", "Sec-Fetch-Site": "cross-site"},
    )
    assert st == 403


def test_foreign_origin_rejected_on_state_change(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    st, _, _ = _req(
        port,
        "PATCH",
        "/api/settings",
        body=json.dumps({"ATTACK_MIN_GOLD": 300000}),
        headers={
            "Authorization": "Bearer secret",
            "Content-Type": "application/json",
            "Origin": "https://evil.example",
        },
    )
    assert st == 403


def test_dns_rebinding_foreign_host_rejected(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    st, _, _ = _req(
        port,
        "GET",
        "/api/status",
        headers={"Host": "attacker.example", "Authorization": "Bearer secret"},
    )
    assert st == 403


def test_non_json_content_type_rejected_on_json_routes(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    st_login, _, _ = _req(
        port,
        "POST",
        "/api/login",
        body='{"password":"secret"}',
        headers={"Content-Type": "text/plain"},
    )
    st_patch, _, _ = _req(
        port,
        "PATCH",
        "/api/settings",
        body="ATTACK_MIN_GOLD=300000",
        headers={"Authorization": "Bearer secret", "Content-Type": "application/x-www-form-urlencoded"},
    )
    assert st_login == 415
    assert st_patch == 415


def test_security_headers_present_on_html_and_api(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    st_html, hdrs_html, _ = _req(port, "GET", "/")
    st_api, hdrs_api, _ = _req(port, "GET", "/api/status", headers={"Authorization": "Bearer secret"})
    assert st_html == 200 and st_api == 200
    assert hdrs_html.get("x-content-type-options") == "nosniff"
    assert hdrs_html.get("x-frame-options") == "DENY"
    assert hdrs_html.get("referrer-policy") == "no-referrer"
    assert "default-src 'self'" in hdrs_html.get("content-security-policy", "")
    assert hdrs_api.get("x-content-type-options") == "nosniff"


def test_nan_and_infinity_json_constants_rejected(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    st_nan, _, _ = _req(
        port,
        "PATCH",
        "/api/settings",
        body='{"ATTACK_MIN_GOLD": NaN}',
        headers={"Authorization": "Bearer secret", "Content-Type": "application/json"},
    )
    st_inf, _, _ = _req(
        port,
        "PATCH",
        "/api/settings",
        body='{"ATTACK_MIN_GOLD": Infinity}',
        headers={"Authorization": "Bearer secret", "Content-Type": "application/json"},
    )
    assert st_nan == 400
    assert st_inf == 400


def test_negative_minutes_rejected_on_backoff_and_pause(fake_controller):
    _, bot_ctrl = fake_controller
    bot_ctrl.hold_until = 9999999999.0
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    st_backoff, _, _ = _req(
        port, "POST", "/api/backoff?minutes=-5", headers={"Authorization": "Bearer secret"}
    )
    st_pause, _, _ = _req(
        port, "POST", "/api/webhook/pause?minutes=-5", headers={"Authorization": "Bearer secret"}
    )
    assert st_backoff == 400
    assert st_pause == 400
    assert bot_ctrl.hold_until == 9999999999.0


def test_login_rate_limited_after_repeated_failures(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    statuses = []
    for _ in range(12):
        st, _, _ = _req(
            port,
            "POST",
            "/api/login",
            body=json.dumps({"password": "wrong"}),
            headers={"Content-Type": "application/json"},
        )
        statuses.append(st)
    assert 429 in statuses


def test_sessions_table_bounded(fake_controller):
    port = _start_dash({"SMART_WEB_ENABLED": True, "SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": "secret"})
    for _ in range(80):
        st, _, _ = _req(
            port,
            "POST",
            "/api/login",
            body=json.dumps({"password": "secret"}),
            headers={"Content-Type": "application/json"},
        )
        assert st == 200
    assert len(webdash._server["sessions"]) <= 64
