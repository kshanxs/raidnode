"""Offline tests for hourly loot, scheduler/instances status, the support bundle and the upgraded console."""
from __future__ import annotations

import http.client
import json
import sys
import types
from datetime import datetime

import pytest

from smart import farm, ledger, service, webdash

NOW = datetime(2026, 12, 19, 14, 35, 0)
SECRETS = {
    "SMART_WEB_PASSWORD": "dash-password-123",
    "SMART_TELEGRAM_TOKEN": "777:telegram-token-xyz",
    "SMART_DISCORD_WEBHOOK": "https://discord.example/api/webhooks/42/hook-secret",
    "SMART_NTFY_URL": "https://ntfy.sh/private-topic-abc",
}


def _attack(at, won=(0, 0, 0), stars=0, **extra):
    return {"type": "attack", "at": at, "won": list(won) if won is not None else None, "stars": stars, **extra}


@pytest.fixture
def env(monkeypatch):
    """Fake controller, BotControl, main and scheduler so status() and the dashboard run offline."""
    state = {"running": False, "cfg": {"ATTACK_MIN_GOLD": 250_000, **SECRETS}}

    fake_control = types.ModuleType("control")

    class _BotControl:
        paused = False
        hold_until = 0.0
        worker = None

    fake_control.BotControl = _BotControl
    monkeypatch.setitem(sys.modules, "control", fake_control)
    monkeypatch.setitem(sys.modules, "main", types.ModuleType("main"))
    monkeypatch.setitem(sys.modules, "scheduler", types.ModuleType("scheduler"))
    monkeypatch.setitem(sys.modules, "smart.diagnostics", None)
    monkeypatch.setitem(sys.modules, "diagnostics", None)
    monkeypatch.setattr(service.controller, "get_cfg", lambda: dict(state["cfg"]))
    monkeypatch.setattr(service.controller, "is_running", lambda: state["running"])
    monkeypatch.setattr(service.controller, "get_catalog", None)
    monkeypatch.setattr(ledger, "summary_text", lambda: "Ledger: 3 attack(s) checked.")
    monkeypatch.setattr(ledger, "entries", lambda: [])
    yield state
    webdash.stop()


def _start_dash(password="secret") -> int:
    assert webdash.restart({"SMART_WEB_PORT": 0, "SMART_WEB_PASSWORD": password}, force=True)
    return webdash._server["port"]


def _get(port, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
    finally:
        conn.close()


AUTH = {"Authorization": "Bearer secret"}


# ------------------------------------------------------------------ ledger.hourly_summary
def test_hourly_summary_zero_fills_trailing_hours_oldest_first():
    rows = ledger.hourly_summary(hours=24, now=NOW, rows=[])
    assert len(rows) == 24
    assert rows[0] == {"hour": "15:00", "bucket": "2026-12-18 15:00",
                       "attacks": 0, "gold": 0, "elixir": 0, "dark": 0, "stars": 0}
    assert rows[-1]["bucket"] == "2026-12-19 14:00"
    assert rows[-1]["hour"] == "14:00"
    assert [r["bucket"] for r in rows] == sorted(r["bucket"] for r in rows)


def test_hourly_summary_sums_attacks_and_ignores_other_entries():
    rows = [
        _attack("2026-12-19 14:05:00", (100_000, 90_000, 500), stars=3),
        _attack("2026-12-19 14:50:59", (50_000, 10_000, 0), stars=1),
        _attack("2026-12-19 13:10:00", (7, 8, 9), stars=2),
        {"type": "home", "at": "2026-12-19 14:10:00", "won": [999_999, 999_999, 999]},
        {"type": "attack_preview", "at": "2026-12-19 14:10:00", "won": [1, 1, 1]},
    ]
    by_hour = {r["hour"]: r for r in ledger.hourly_summary(hours=3, now=NOW, rows=rows)}
    assert by_hour["14:00"] == {"hour": "14:00", "bucket": "2026-12-19 14:00",
                                "attacks": 2, "gold": 150_000, "elixir": 100_000, "dark": 500, "stars": 4}
    assert by_hour["13:00"]["attacks"] == 1
    assert (by_hour["13:00"]["gold"], by_hour["13:00"]["elixir"], by_hour["13:00"]["dark"]) == (7, 8, 9)
    assert by_hour["12:00"]["attacks"] == 0


def test_hourly_summary_skips_malformed_timestamps_and_tolerates_bad_loot():
    rows = [
        _attack("not a time", (1, 1, 1)),
        _attack(None, (1, 1, 1)),
        _attack(1734612000, (1, 1, 1)),
        _attack("2026-12-19_14-00", (1, 1, 1)),           # the format of attacks imported from old logs
        {"type": "attack", "won": [1, 1, 1]},              # no timestamp at all
        "garbage row",
        _attack("2026-12-19 14:20:00", None, stars="x"),  # counted, with no loot
        _attack("2026-12-19 14:21:00", ("12", "oops")),   # partial and non-numeric loot
    ]
    last = ledger.hourly_summary(hours=1, now=NOW, rows=rows)
    assert last == [{"hour": "14:00", "bucket": "2026-12-19 14:00",
                     "attacks": 2, "gold": 12, "elixir": 0, "dark": 0, "stars": 0}]


def test_hourly_summary_window_cutoff():
    rows = [
        _attack("2026-12-18 14:59:59", (1, 0, 0)),   # one second before the window
        _attack("2026-12-18 15:00:00", (2, 0, 0)),   # first second of the oldest bucket
        _attack("2026-12-19 15:00:00", (4, 0, 0)),   # next hour, in the future
        _attack("2025-12-19 14:00:00", (8, 0, 0)),   # same hour a year ago
    ]
    out = ledger.hourly_summary(hours=24, now=NOW, rows=rows)
    assert sum(r["attacks"] for r in out) == 1
    assert out[0]["gold"] == 2


@pytest.mark.parametrize("hours, expected", [(0, 1), (-5, 1), (1, 1), (168, 168), (169, 168), (10_000, 168)])
def test_hourly_summary_clamps_hours(hours, expected):
    assert len(ledger.hourly_summary(hours=hours, now=NOW, rows=[])) == expected


def test_hourly_summary_reads_the_ledger_by_default(monkeypatch):
    monkeypatch.setattr(ledger, "entries", lambda: [_attack("2026-12-19 14:00:00", (5, 6, 7))])
    assert ledger.hourly_summary(hours=1, now=NOW)[0]["gold"] == 5


# ------------------------------------------------------------------ service.status / support_bundle
def test_status_attaches_schedule_and_farm_instances(env, monkeypatch):
    sched = sys.modules["scheduler"]
    seen = []

    def _status(cfg):
        seen.append(cfg)
        return {"mode": "break", "seconds_left": 120, "until": NOW}

    sched.status = _status

    class _Proc:
        def __init__(self, pid, alive):
            self.pid, self._alive = pid, alive

        def poll(self):
            return None if self._alive else 0

    env["cfg"]["SMART_FARM_INSTANCES"] = "second=5565, third=5575, fourth=5585, not valid"
    monkeypatch.setattr(farm, "_procs", {"second": _Proc(4242, True), "third": _Proc(99, False)})

    out = service.status()
    assert seen and seen[0]["ATTACK_MIN_GOLD"] == 250_000
    assert out["schedule"] == {"mode": "break", "seconds_left": 120, "until": str(NOW)}
    assert out["instances"] == [
        {"name": "second", "port": 5565, "running": True, "pid": 4242},
        {"name": "third", "port": 5575, "running": False, "pid": None},
        {"name": "fourth", "port": 5585, "running": False, "pid": None},
    ]
    json.dumps(out)


def test_status_omits_schedule_when_scheduler_missing_or_failing(env):
    assert "schedule" not in service.status()
    assert service.status()["instances"] == []

    def _boom(_cfg):
        raise RuntimeError("scheduler broke")

    sys.modules["scheduler"].status = _boom
    assert "schedule" not in service.status()


def _assert_no_secret(text: str):
    for value in SECRETS.values():
        assert value not in text


def test_support_bundle_redacts_settings_and_logs_without_diagnostics(env, monkeypatch):
    leaky_log = (f"[WEB] login with {SECRETS['SMART_WEB_PASSWORD']}\n"
                 f"[REMOTE] posting to {SECRETS['SMART_DISCORD_WEBHOOK']}\n[MAIN] attack 3 done\n")
    monkeypatch.setattr(service, "log_tail", lambda lines=60: leaky_log)
    monkeypatch.setattr(ledger, "summary_text", lambda: f"Ledger: token {SECRETS['SMART_TELEGRAM_TOKEN']}")

    bundle = service.support_bundle()
    _assert_no_secret(json.dumps(bundle))
    for key in service.SECRET_KEYS:
        assert bundle["settings"][key] == "<redacted>"
    assert bundle["settings"]["ATTACK_MIN_GOLD"] == 250_000
    assert "<redacted>" in bundle["log_tail"] and "[MAIN] attack 3 done" in bundle["log_tail"]
    assert bundle["ledger_summary"] == "Ledger: token <redacted>"
    assert bundle["status"]["running"] is False


def test_support_bundle_scrubs_a_leaky_diagnostics_builder(env, monkeypatch):
    env["cfg"]["SMART_WEB_PASSWORD"] = "pw"         # too short to scrub from text: redacted by key instead
    monkeypatch.setattr(service, "log_tail", lambda lines=60: f"token={SECRETS['SMART_TELEGRAM_TOKEN']}")
    calls = []

    def _build(**kwargs):
        calls.append(kwargs)
        return {"settings": kwargs["settings"], "logs": kwargs["log_tail"], "nested": [{"url": SECRETS["SMART_NTFY_URL"]}]}

    diag = types.ModuleType("smart.diagnostics")
    diag.build_support_bundle = _build
    monkeypatch.setitem(sys.modules, "smart.diagnostics", diag)

    bundle = service.support_bundle()
    assert calls[0]["secret_keys"] == service.SECRET_KEYS
    _assert_no_secret(json.dumps(bundle))
    assert bundle["settings"]["SMART_WEB_PASSWORD"] == "<redacted>"
    assert bundle["logs"] == "token=<redacted>"
    assert bundle["nested"] == [{"url": "<redacted>"}]


def test_support_bundle_falls_back_when_diagnostics_builder_fails(env, monkeypatch):
    diag = types.ModuleType("diagnostics")
    diag.build_support_bundle = lambda **_kw: (_ for _ in ()).throw(TypeError("unexpected keyword"))
    monkeypatch.setitem(sys.modules, "diagnostics", diag)
    bundle = service.support_bundle()
    assert bundle["settings"]["SMART_TELEGRAM_TOKEN"] == "<redacted>"
    assert {"log_tail", "status", "ledger_summary", "generated_at"} <= bundle.keys()


# ------------------------------------------------------------------ webdash endpoints
def test_hourly_endpoint_requires_auth_and_clamps_hours(env, monkeypatch):
    monkeypatch.setattr(ledger, "entries", lambda: [
        _attack(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), (1_000, 2_000, 30), stars=3),
    ])
    port = _start_dash()

    st, _, _ = _get(port, "/api/hourly")
    assert st == 403

    st, hdrs, raw = _get(port, "/api/hourly", AUTH)
    assert st == 200 and hdrs["content-type"].startswith("application/json")
    rows = json.loads(raw)
    assert len(rows) == 24
    assert sum(r["attacks"] for r in rows) == 1        # summed: the clock may cross an hour mid-test
    assert sum(r["gold"] for r in rows) == 1_000 and sum(r["dark"] for r in rows) == 30

    for query, expected in [("6", 6), ("0", 1), ("-3", 1), ("999", 168), ("abc", 24), ("", 24), ("1.5", 24)]:
        st, _, raw = _get(port, f"/api/hourly?hours={query}", AUTH)
        assert st == 200 and len(json.loads(raw)) == expected, query


def test_support_endpoint_is_an_authenticated_sanitized_attachment(env, monkeypatch):
    env["cfg"]["SMART_WEB_PASSWORD"] = "secret"
    monkeypatch.setattr(service, "log_tail", lambda lines=60: f"[REMOTE] {SECRETS['SMART_NTFY_URL']} secret")
    port = _start_dash()

    st, _, body = _get(port, "/api/support.json")
    assert st == 403 and b"settings" not in body

    st, _, _ = _get(port, "/api/support.json", {"Host": "attacker.example", **AUTH})
    assert st == 403

    st, hdrs, body = _get(port, "/api/support.json", AUTH)
    assert st == 200
    assert hdrs["content-disposition"] == 'attachment; filename="raidnode-support.json"'
    assert hdrs["content-type"].startswith("application/json")
    assert hdrs["x-content-type-options"] == "nosniff"
    assert hdrs["x-frame-options"] == "DENY"
    assert hdrs["referrer-policy"] == "no-referrer"
    assert hdrs["cache-control"] == "no-store"
    text = body.decode("utf-8")
    _assert_no_secret(text)
    assert '"secret"' not in text and " secret" not in text
    assert json.loads(text)["settings"]["SMART_WEB_PASSWORD"] == "<redacted>"


def test_console_page_has_new_controls_and_keeps_old_ones(env):
    port = _start_dash()
    st, hdrs, body = _get(port, "/", AUTH)
    assert st == 200
    assert "default-src 'self'" in hdrs["content-security-policy"]
    page = body.decode("utf-8")
    for element_id in ("stateDot", "stateLabel", "status", "stAttacks", "stElapsed", "stGold", "stElixir",
                       "stDark", "shot", "feedTs", "lockBanner", "filter", "saveBtn", "saveMsg",
                       "settingsWrap", "log", "tab-control", "tab-settings", "tab-logs", "logoutBtn",
                       "schedInfo", "hourlyCard", "hourlySvg", "instancesCard",
                       "logSearch", "logLevel", "logFollow"):
        assert f'id="{element_id}"' in page, element_id
    for token in ("/api/hourly", "/api/support.json", "rn_follow_logs", "rawLogText", "createElementNS",
                  "Follow logs", "Export support bundle", ">Gold<", ">Elixir<", ">Dark<",
                  ">All<", ">Info<", ">Warn<", ">Error<"):
        assert token in page, token
    for var in ("--bg:#141415", "--surface:#19191b", "--raised:#232325", "--accent:#ff3b5c",
                "--ok:#4cc38a", "--warn:#e5a93c", "--err:#e5484d"):
        assert var in page
    # XSS-safe log rendering, and nothing loaded from outside the node
    assert "getElementById('log').innerHTML" not in page and "pre.textContent=" in page
    assert "gradient" not in page
    assert [u for u in ("http://", "https://") if page.replace("http://www.w3.org/2000/svg", "").count(u)] == []
