# Clash Rekt Bot on HomeLab01 & Fork Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy Clash Rekt Bot headlessly on `HomeLab01` against a GPU-accelerated ReDroid Android container, then harden and modernize the fork (`kshanxs/Clashofclans-REKTBOT`) with an offline test harness, multi-frame OCR consensus, authenticated settings-capable web dashboard, optional `scrcpy` streaming transport, marginal-yield early exit, normalized coordinates, and Compose packaging.

**Architecture:** Phase 1 proves the runtime baseline on `HomeLab01` (Ubuntu 26.04.1, kernel `7.0.0-48-generic`, Intel UHD 620, 11 GiB RAM) before modifying code: load `binder_linux`, run ReDroid with `libhoudini` + GApps at `1600x900` / `300 DPI`, verify non-black `adb exec-out screencap -p` frames with Clash of Clans running, and boot the current bot with `--headless`. Phase 2 lands clean, isolated additions on a feature branch (`homelab-improvements`) behind existing module seams (`source/adb.py`, `source/smart/webdash.py`, `source/smart/service.py`, `source/attack/lootmax.py`, `source/fixed_points.py`) so future `upstream/main` merges stay low-conflict.

**Tech Stack:** Docker 29.1.3 + ReDroid (`libhoudini` + GApps, Intel Mesa `/dev/dri`), Python 3.12 via `uv`, OpenCV, NumPy, `adbutils`, `uiautomator2`, `PySide6-Essentials` (offscreen), `pytest`, `ruff`.

**Spec:** User conversation in this session (forked `PriyanshuGeTRekT/Clashofclans-REKTBOT` v2.1.19 → `kshanxs/Clashofclans-REKTBOT`).

## Global Constraints

- Target host: `HomeLab01` (`x86_64`, Intel i5-8265U, Intel UHD 620 `/dev/dri/renderD128`, 11 GiB RAM with ~7.3 GiB available alongside `akatsuki-proxy`, `zyralum-redis`, `zyralum-db`, `zyralum-pooler`, 132 GB free disk).
- Android display must remain `1600x900` landscape at `300 DPI`, language **English**, ADB bound to `127.0.0.1:5555` (never exposed publicly).
- Never commit secrets, passwords, Telegram tokens, Discord webhooks, or Supercell account data.
- Work on branch `homelab-improvements`; keep changes additive and clean-room (do not copy code from unlicensed OSS repos referenced during research).
- Every bot feature that spends resources stays **off** by default.
- Preserve existing `ConfigManager` / `settings_catalog.py` key names and scopes (`GLOBAL_KEYS` vs profile scope), and keep `adb.py` `screencap -p` / `shell input` working as fallback whenever optional transports fail.
- Notice `source/updates/engine.py` handles self-updates against upstream; disable update checks by default in Docker/fork headless deployments (`CRB_DISABLE_UPDATER=1` or existing update pref `check=False`) so upstream releases do not overwrite fork commits.

## Review Focus

1. **ReDroid produces black or blank `screencap -p` frames on kernel 7.0 / UHD 620** — Phase 1 Task 1 must gate on verifying a non-black PNG of size `1600x900` with Clash of Clans rendered (and document fallback to `budtmo/docker-android` via `/dev/kvm` if Mesa/binder fails).
2. **`scrcpy` stream drops or freezes mid-raid** — Task 5 tests that `ScrcpyTransport.capture()` automatically detects stale/failed frames, tears down the broken stream, and falls back to `AdbTransport` without crashing the bot loop.
3. **Web dashboard password / CSRF / path leaks on LAN** — Task 4 tests that `?t=<password>` query-string auth is disabled in favor of cookie/Bearer auth (`HttpOnly; SameSite=Strict`), `GLOBAL_KEYS` edits reject invalid types/ranges, and `SMART_WEB_LAN=True` refuses to bind `0.0.0.0` without a password.
4. **Single-frame OCR spike triggers false wall-upgrade dump or skips a high-loot base** — Task 3 tests that `ConsensusReader` rejects transient outlier frames and returns `None` instead of guessing when frames disagree beyond tolerance.
5. **Marginal-yield early exit leaves a battle before securing 1 star** — Task 6 tests that `should_exit_early()` never returns `True` when `stars < 1`, even if the remaining loot rate is below threshold, and respects the minimum battle time.

---

### Task 1: Phase 1 — Prove ReDroid + Current Bot Baseline on `HomeLab01`

**Files:**
- Create (outside git or under `deploy/homelab01/`): `deploy/homelab01/redroid-up.sh` (or Compose snippet finalized in Task 8)
- Verify only (no code edits to `source/` yet)

**Interfaces:**
- Produces: Running ReDroid container answering at `127.0.0.1:5555` (`1600x900`, `300 DPI`, Clash of Clans installed & signed in via Supercell ID), plus verified baseline run of `runtime/run_bot.py --headless --web-port 8765`.

- [ ] **Step 1: Load `binder_linux` kernel module (requires `sudo`)**

Run on `HomeLab01`:
```bash
sudo modprobe binder_linux devices="binder,hwbinder,vndbinder"
ls -la /dev/binder /dev/hwbinder /dev/vndbinder
```
Expected: All three `/dev/*binder` char devices appear. Persist across reboots in `/etc/modules-load.d/binder.conf` and `/etc/modprobe.d/binder.conf` once confirmed working.

- [ ] **Step 2: Select and launch a ReDroid x86_64 image with `libhoudini` + GApps**

Confirm exact image tag & license/source before pulling (e.g., `redroid/redroid:13.0.0-latest` or a verified `libhoudini`+GApps build), with:
- `--privileged` (or minimal required caps + binder mounts)
- `-v ./data/redroid:/data`
- `-p 127.0.0.1:5555:5555`
- `--device /dev/dri` (Intel UHD 620 Mesa)
- Boot args: `androidboot.redroid_width=1600 androidboot.redroid_height=900 androidboot.redroid_dpi=300 androidboot.redroid_gpu_mode=host` (test `guest` fallback only if `host` yields black frames)
- Cap memory (e.g. `--memory=4g`) so existing 4 containers keep headroom on 11 GiB RAM.

Expected: `docker ps` shows healthy container and `adb connect 127.0.0.1:5555` returns `connected`.

- [ ] **Step 3: Install Clash of Clans and verify non-black `screencap -p`**

From a desktop/laptop, tunnel ADB (`ssh -L 5555:127.0.0.1:5555 max@homelab01`), open `scrcpy -s 127.0.0.1:5555`, sign into Google Play, install Clash of Clans (English), and log into Supercell ID.
Run on `HomeLab01`:
```bash
adb -s 127.0.0.1:5555 shell wm size
adb -s 127.0.0.1:5555 shell wm density
adb -s 127.0.0.1:5555 exec-out screencap -p > /tmp/coc_check.png
python3 -c "import cv2, numpy as np; im=cv2.imread('/tmp/coc_check.png'); assert im is not None and im.shape==(900,1600,3); assert im.mean()>5, 'black frame'; print('OK', im.shape, round(float(im.mean()),1))"
rm -f /tmp/coc_check.png
```
Expected: `1600x900`, `300`, and `OK (900, 1600, 3) <mean > 5>`.
*(Fallback gate: if kernel 7.0 + `binder_linux` or `libhoudini` prevents CoC from rendering/launching after one targeted debug pass, switch to `budtmo/docker-android` with `--device /dev/kvm` and note RAM tradeoff.)*

- [ ] **Step 4: Install optional system deps and smoke-test current bot headless**

Install `tesseract-ocr` (`sudo apt install -y tesseract-ocr`), run `./launcher/bootstrap.sh --no-launch`, then verify:
```bash
./.crb/venv/bin/python runtime/run_bot.py --headless --web-port 8765
```
Confirm `http://127.0.0.1:8765/api/status` responds and `/api/screenshot.png` returns the live `1600x900` village image. Record baseline `screencap` latency (ms/frame) and container RAM usage (`docker stats --no-stream`) as the before-benchmark for Phase 2.

---

### Task 2: Phase 2 — Branch, `uv`/Tooling & Offline Screenshot Replay Test Harness

**Files:**
- Create: `pyproject.toml`
- Create: `tests/conftest.py`
- Create: `tests/test_redline_offline.py`
- Create: `tools/replay_screenshots.py`
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Produces:
  - `pytest` + `ruff` runnable via `uv run pytest` and `uv run ruff check source tests tools`
  - `tests/conftest.py`: `synthetic_frame(w: int = 1600, h: int = 900, fill: tuple[int, int, int] = (80, 140, 60)) -> np.ndarray`, `fake_adb` fixture patching `adb.screenshot`, `adb.tap`, `adb.swipe`
  - `tools/replay_screenshots.py`: CLI `replay(folder: Path, checks: list[str]) -> dict[str, Any]` that runs saved `1600x900` PNGs through `attack.redline.detect`, `battle_end.read_damage`, `battle_end.count_stars`, and reports pass/fail summary as JSON without touching ADB.

- [ ] **Step 1: Create branch `homelab-improvements` from `main`**

```bash
git checkout -b homelab-improvements
```

- [ ] **Step 2: Write `tests/test_redline_offline.py` with synthetic + degenerate-frame assertions**

Test names and assertions:
- `test_replay_rejects_missing_dir()` → raises `FileNotFoundError`
- `test_replay_handles_uniform_frame_without_crashing()` → calls `replay()` on a temp dir with one `1600x900` solid green PNG, asserts report has `frames == 1` and `errors == 0`
- `test_redline_detect_on_uniform_frame_returns_dict_or_none()` → calls `attack.redline.detect(frame)`, asserts no exception and returns `None` or a `dict` keyed by ints in `0..3`

- [ ] **Step 3: Run `pytest` to verify tests fail before implementation**

Run: `uv run --with pytest pytest tests/test_redline_offline.py -v`
Expected: FAIL (`ModuleNotFoundError: tools.replay_screenshots` / missing config).

- [ ] **Step 4: Add `pyproject.toml`, `tests/conftest.py`, `tools/replay_screenshots.py`, and `.github/workflows/ci.yml`**

- `pyproject.toml`: Python `>=3.12`, `[tool.pytest.ini_options]` adding `source` and `.` to `pythonpath`, `[tool.ruff]` targeting `py312` with non-intrusive rules (`E`, `F`, `W`, ignoring legacy style issues in upstream reconstructed files).
- Do NOT break `requirements.txt` (kept for `launcher/bootstrap.sh` compatibility).
- `.github/workflows/ci.yml`: run `pytest` and `ruff check tests tools` + new modules on push/PR to `homelab-improvements` and `main`.

- [ ] **Step 5: Run tests and lint, then commit**

Run: `uv run --with pytest pytest tests/test_redline_offline.py -v && uv run --with ruff ruff check tests tools`
Expected: PASS.
Commit: `chore: add pytest/ruff harness and offline screenshot replay tool`

---

### Task 3: Multi-Frame OCR Consensus Guard

**Files:**
- Create: `source/smart/consensus.py`
- Modify: `source/walls.py`, `source/upgrades.py` (opt-in guard before spending resources)
- Modify: `source/crb/settings_catalog.py` (add `SMART_OCR_CONSENSUS_FRAMES`, default `3`, range `1..5`, off/noop when `1`)
- Test: `tests/test_consensus.py`

**Interfaces:**
- Consumes: `grab_fn: Callable[[], np.ndarray]`, `reader_fn: Callable[[np.ndarray], T | None]`
- Produces:
  - `read_with_consensus(grab_fn, reader_fn, frames: int = 3, min_agree: int = 2, max_rel_diff: float = 0.0, sleep_s: float = 0.15) -> T | None`
  - `read_resources_consensus(grab_fn, reader_fn, frames: int = 3, min_agree: int = 2, sleep_s: float = 0.15) -> tuple[int, int, int] | None`

- [ ] **Step 1: Write failing tests in `tests/test_consensus.py`**

- `test_consensus_returns_majority_value()` — sequence `[100, 100000, 100]` → returns `100`
- `test_consensus_rejects_all_disagreeing_frames()` — sequence `[100, 200, 300]` → returns `None`
- `test_consensus_ignores_none_frames_when_enough_agree()` — sequence `[None, 500, 500]` → returns `500`
- `test_consensus_single_frame_passthrough()` — `frames=1, min_agree=1` → calls `grab_fn` exactly once and returns its value
- `test_resources_consensus_filters_single_spike()` — `[(1000, 2000, 50), (100000, 2000, 50), (1000, 2000, 50)]` → returns `(1000, 2000, 50)`

- [ ] **Step 2: Run pytest to verify failure**

Run: `uv run --with pytest pytest tests/test_consensus.py -v`
Expected: FAIL (`ModuleNotFoundError: smart.consensus`).

- [ ] **Step 3: Implement `source/smart/consensus.py` and wire into `walls.py` / `upgrades.py`**

- Keep behavior identical when `SMART_OCR_CONSENSUS_FRAMES <= 1`.
- For numeric tuples, require per-component agreement (`min_agree` frames match within `max_rel_diff`).
- In `walls.py` and `upgrades.py`, only apply the guard where resource/cost readings trigger a spend click; log disagreement without tapping.

- [ ] **Step 4: Run tests and commit**

Run: `uv run --with pytest pytest tests/test_consensus.py -v`
Expected: PASS.
Commit: `feat: add multi-frame OCR consensus guard for resource spends`

---

### Task 4: Upgraded Headless Web Dashboard (Session Auth, Settings API, Pause Webhook, `ntfy.sh`)

**Files:**
- Modify: `source/smart/webdash.py`
- Modify: `source/smart/service.py` (add `get_settings()`, `set_setting(key, value)`, `pause_for_user(minutes)`, `list_catalog()`)
- Modify: `source/smart/remote.py` (optional `ntfy.sh` push with screenshot attachment)
- Modify: `source/crb/settings_catalog.py` (add `SMART_NTFY_URL`, `SMART_NTFY_ENABLED`)
- Modify: `source/crb/window.py` (register `store.set` / `store.load` callbacks onto `service.controller`)
- Test: `tests/test_webdash.py`

**Interfaces:**
- Consumes: `source/crb/store.py:SettingsStore`, `source/crb/settings_catalog.py:SETTINGS`, `source/crb/schema.py:GLOBAL_KEYS`
- Produces:
  - Auth: `POST /api/login` (`{"password": "..."}`) sets `HttpOnly; SameSite=Strict` session cookie (`crb_session`, random `secrets.token_urlsafe(32)`); also accepts `Authorization: Bearer <password>` for webhooks/scripts. Reject `?t=<password>` query auth (or gate behind explicit deprecated flag defaulting to `False`).
  - `GET /api/catalog` → grouped settings schema from `settings_catalog.py`
  - `GET /api/settings` → current config (masking `SMART_WEB_PASSWORD`, `SMART_TELEGRAM_TOKEN`, `SMART_DISCORD_WEBHOOK`, `SMART_NTFY_URL` as `{"set": bool}`)
  - `PATCH /api/settings` → validates key exists in catalog, enforces type/`min`/`max`, refuses unknown keys, calls `service.set_setting(key, value)` (which triggers `SettingsStore.set` and `apply_emulator()` when `key.startswith('EMULATOR_')`)
  - `POST /api/webhook/pause?minutes=20` → pauses/backs off when user opens CoC on phone (accepts Bearer token)
  - `POST /api/webhook/resume` → clears hold and resumes
  - `send_ntfy(cfg, title, body, png_bytes=None) -> bool` in `source/smart/remote.py`

- [ ] **Step 1: Write failing tests in `tests/test_webdash.py`**

- `test_lan_refuses_to_bind_without_password()` — `SMART_WEB_LAN=True, SMART_WEB_PASSWORD=""` binds `127.0.0.1`, never `0.0.0.0`
- `test_query_token_rejected_when_password_set()` — `GET /api/status?t=secret` returns `403`
- `test_login_cookie_and_bearer_auth_work()` — `POST /api/login` sets cookie with `HttpOnly` and `SameSite=Strict`; subsequent `GET /api/status` returns `200`; `Authorization: Bearer secret` returns `200`
- `test_settings_get_masks_secret_keys()` — password/token/webhook values are not leaked in `GET /api/settings`
- `test_settings_patch_validates_key_and_range()` — unknown key returns `400`; out-of-range int clamped/rejected cleanly per catalog; valid key updates fake controller
- `test_pause_and_resume_webhooks()` — `POST /api/webhook/pause` sets `hold_until` / pause; `POST /api/webhook/resume` clears it

- [ ] **Step 2: Run pytest to verify failure**

Run: `uv run --with pytest pytest tests/test_webdash.py -v`
Expected: FAIL on missing endpoints and query-token acceptance.

- [ ] **Step 3: Implement auth, settings/webhook endpoints, HTML UI tabs (Control / Settings / Logs), and `ntfy.sh` sender**

Keep the frontend dependency-free (single-page HTML/JS served inline, mobile-friendly) so no Node build step is required. Disable settings edits while `service.status()['running']` is `True` (return `409 Conflict`) to match Qt quirk Q5.

- [ ] **Step 4: Run tests and commit**

Run: `uv run --with pytest pytest tests/test_webdash.py -v`
Expected: PASS.
Commit: `feat: harden web dashboard auth and add settings/webhook/ntfy APIs`

---

### Task 5: Headless `scrcpy` Capture & Input Transport (with ADB Fallback)

**Files:**
- Create: `source/transport/__init__.py`
- Create: `source/transport/base.py`
- Create: `source/transport/adb_transport.py`
- Create: `source/transport/scrcpy_transport.py`
- Modify: `source/adb.py` (delegate `screenshot()`, `tap*()`, `swipe()` through active transport; preserve module globals and public function signatures)
- Modify: `source/crb/settings_catalog.py` (add `EMULATOR_TRANSPORT`: `'adb'` default or `'scrcpy'`)
- Test: `tests/test_transport.py`

**Interfaces:**
- Produces:
  - `Transport` protocol: `capture() -> np.ndarray | None`, `tap(x: int, y: int) -> bool`, `swipe(x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> bool`, `close() -> None`, `name: str`
  - `AdbTransport(capture_fn, input_fn)` wrapping existing `adb.py` calls
  - `ScrcpyTransport(serial: str, adb_path: str, max_size: int = 1600, max_fps: int = 15, bit_rate: int = 2_000_000)` streaming frames in a background thread and falling back cleanly on stale/error frames
  - `get_transport(cfg: dict | None = None) -> Transport`

- [ ] **Step 1: Write failing tests in `tests/test_transport.py`**

- `test_factory_defaults_to_adb_transport()` — empty config selects `AdbTransport`
- `test_scrcpy_falls_back_to_adb_when_binary_missing()` — `ScrcpyTransport` unavailable → `capture()` and `tap()` delegate to `AdbTransport` and log fallback once
- `test_scrcpy_stale_frame_triggers_reconnect_and_fallback()` — last frame older than `stale_after_s=3.0` → tears down stream and falls back to `AdbTransport.capture()` without raising
- `test_scrcpy_frame_shape_normalized_or_rejected()` — corrupt/empty decode returns `None` and triggers fallback

- [ ] **Step 2: Run pytest to verify failure**

Run: `uv run --with pytest pytest tests/test_transport.py -v`
Expected: FAIL (`ModuleNotFoundError: transport`).

- [ ] **Step 3: Implement `source/transport/` and hook into `source/adb.py`**

Keep `EMULATOR_TRANSPORT` defaulting to `'adb'` so existing users are unaffected; enable `'scrcpy'` on `HomeLab01` and verify frame latency improvement against the Task 1 baseline (`adb exec-out screencap -p` vs `scrcpy`).

- [ ] **Step 4: Run tests and commit**

Run: `uv run --with pytest pytest tests/test_transport.py -v`
Expected: PASS.
Commit: `feat: add optional headless scrcpy transport with automatic ADB fallback`

---

### Task 6: Marginal-Yield Early Exit in `lootmax.py`

**Files:**
- Modify: `source/attack/lootmax.py` (`_finish()` and pure helper `should_exit_early()`)
- Modify: `source/crb/settings_catalog.py` (add `LOOTMAX_DYNAMIC_EXIT` bool default `False`, `LOOTMAX_MIN_BATTLE_SECONDS` int default `10`)
- Test: `tests/test_lootmax_exit.py`

**Interfaces:**
- Consumes: `source/smart/economy.py` (optional session loot/hour pace), `battle_end.read_damage`, `battle_end.count_stars`, `battle_end.read_available_loot` (or existing loot reader helper — confirm exact name before coding)
- Produces:
  - `should_exit_early(elapsed_s: float, stars: int, damage: int | None, target_damage: int, remaining_loot: int | None, baseline_loot_per_s: float | None, min_battle_s: float = 10.0, loot_rate_per_s: float | None = None) -> tuple[bool, str]`

- [ ] **Step 1: Write failing tests in `tests/test_lootmax_exit.py`**

- `test_never_exits_without_star()` — `stars=0, damage=55, loot_rate_per_s=0` → `(False, ...)`
- `test_exits_when_target_damage_and_star_reached()` — `stars=1, damage=55, target_damage=52` → `(True, ...)`
- `test_dynamic_exit_respects_min_battle_time()` — `stars=1, damage=42, elapsed_s=5.0, min_battle_s=10.0, loot_rate_per_s=100, baseline_loot_per_s=5000` → `(False, ...)`
- `test_dynamic_exit_triggers_when_yield_below_pace()` — `stars=1, damage=42, elapsed_s=14.0, loot_rate_per_s=500, baseline_loot_per_s=5000` → `(True, ...)`
- `test_dynamic_exit_disabled_when_baseline_missing()` — `baseline_loot_per_s=None` → falls back strictly to `damage >= target_damage and stars >= 1`

- [ ] **Step 2: Run pytest to verify failure**

Run: `uv run --with pytest pytest tests/test_lootmax_exit.py -v`
Expected: FAIL (`ImportError: cannot import name 'should_exit_early'`).

- [ ] **Step 3: Implement `should_exit_early()` and wire into `lootmax._finish()` behind `LOOTMAX_DYNAMIC_EXIT`**

Leave default `False` so behavior matches upstream until opted in.

- [ ] **Step 4: Run tests and commit**

Run: `uv run --with pytest pytest tests/test_lootmax_exit.py -v`
Expected: PASS.
Commit: `feat: add opt-in marginal-yield early exit for 50% Loot Maxxing`

---

### Task 7: Normalized Coordinate Helper & Red-Line Sanity Validation

**Files:**
- Create: `source/coords.py`
- Modify: `source/fixed_points.py` (keep all existing `1600x900` constants intact; add opt-in `scale_point` / `scale_box` helpers so callers migrate gradually)
- Modify: `source/attack/redline.py` (add `validate_depths(depths, th_pos, min_plausible_px=140) -> bool` + diagnostic PNG save on failure)
- Test: `tests/test_coords_and_redline.py`

**Interfaces:**
- Produces:
  - `scale_point(pt: tuple[int, int], target_size: tuple[int, int], ref_size: tuple[int, int] = (1600, 900)) -> tuple[int, int]`
  - `scale_box(box: tuple[int, int, int, int], target_size: tuple[int, int], ref_size: tuple[int, int] = (1600, 900)) -> tuple[int, int, int, int]`
  - `validate_depths(depths: dict[int, list[float]] | None, th_pos: tuple[int, int] | None, min_plausible_px: int = 140) -> bool`

- [ ] **Step 1: Write failing tests in `tests/test_coords_and_redline.py`**

- `test_scale_point_identity_at_1600x900()` → `(104, 791)` stays `(104, 791)`
- `test_scale_point_to_1920x1080()` → `(800, 450)` maps to `(960, 540)`
- `test_scale_box_to_1280x720()` → `(0, 0, 1600, 900)` maps to `(0, 0, 1280, 720)`
- `test_validate_depths_rejects_implausibly_close_line()` — line 24 px from `th_pos=(800, 450)` returns `False`
- `test_validate_depths_rejects_none_or_empty()` → `False`

- [ ] **Step 2: Run pytest to verify failure**

Run: `uv run --with pytest pytest tests/test_coords_and_redline.py -v`
Expected: FAIL (`ModuleNotFoundError: coords`).

- [ ] **Step 3: Implement `source/coords.py` and `validate_depths()` in `source/attack/redline.py`**

Also reuse `validate_depths()` from `source/smart/basereader.py` so the `"top right 24 px"` failure mode is caught centrally and optionally saves a redacted sample PNG to `runtime/logs/redline_bad/` (rate-limited to 1 per 10 minutes, matching `th_unknown/`) for future dataset/segmentation evaluation.

- [ ] **Step 4: Run tests and commit**

Run: `uv run --with pytest pytest tests/test_coords_and_redline.py -v`
Expected: PASS.
Commit: `feat: add resolution scaling helpers and red-line sanity validation`

---

### Task 8: Homelab Docker Compose Packaging & Docs

**Files:**
- Modify: `runtime/run_bot.py` (apply `CRB_EMULATOR_HOST` / `CRB_EMULATOR_PORT` before startup)
- Modify: `source/updates/client.py` (respect `CRB_DISABLE_UPDATER=1`)
- Create: `docker/Dockerfile.bot`
- Create: `docker/docker-compose.homelab.yml`
- Create: `docker/.env.example`
- Create: `docs/HOMELAB.md`

**Interfaces:**
- Consumes: Tasks 1, 4, 5 (headless `--headless --web-port 8765`, `CRB_DISABLE_UPDATER`, `EMULATOR_TRANSPORT`)
- Produces: One-command stack (`docker compose -f docker/docker-compose.homelab.yml up -d`) running ReDroid + Clash Rekt Bot on an internal bridge network with only `127.0.0.1:5555` (ADB) and `127.0.0.1:8765` (web dashboard) published, plus explicit env-override handling (`CRB_DISABLE_UPDATER`, `CRB_EMULATOR_HOST`, `CRB_EMULATOR_PORT`) in `runtime/run_bot.py` and `source/updates/client.py` (since `adb.py` currently reads host/port only from `config.json` via `SettingsStore.apply_emulator()`).

- [ ] **Step 1: Author `docker/Dockerfile.bot`, `docker/docker-compose.homelab.yml`, `docker/.env.example`, and `docs/HOMELAB.md`**

Include:
- `python:3.12-slim` base with `tesseract-ocr`, `adb`, `scrcpy` (optional), `libgl1`, `libglib2.0-0` (no full Qt X11 deps needed when running `QT_QPA_PLATFORM=offscreen`).
- Memory limits (`redroid`: `4g`, `bot`: `1g`) tuned for `HomeLab01` (11 GiB RAM total alongside 4 existing containers).
- Named/bind volumes for ReDroid `/data` and bot `profiles/` + `logs/`.
- `docs/HOMELAB.md`: `binder_linux` setup + persistence, `scrcpy` one-time CoC login tunnel, SSH port forward for web dashboard, backup/rollback notes, and `docker-android` KVM fallback steps.

- [ ] **Step 2: Validate Compose syntax and build bot image**

Run:
```bash
docker compose -f docker/docker-compose.homelab.yml config --quiet
docker build -f docker/Dockerfile.bot -t clash-rekt-bot:homelab .
```
Expected: Both exit `0`.

- [ ] **Step 3: Commit**

Commit: `feat: add ReDroid + headless bot Docker Compose stack for homelab`

---

## Execution Order & Checkpoints

1. **Gate after Task 1 (Phase 1):** Confirm Clash of Clans renders cleanly via ReDroid + `adb exec-out screencap -p` on `HomeLab01` and record baseline latency & RAM. Do not skip straight to optimizing `scrcpy` before confirming Android actually runs CoC reliably.
2. **Tasks 2 → 3 → 4 → 5 → 6 → 7 → 8:** Each task has its own failing-then-passing tests and isolated commit on `homelab-improvements`.
3. **Final verification:** Run full `uv run --with pytest pytest -v` and `uv run --with ruff ruff check tests tools source/coords.py source/transport source/smart/consensus.py`, verify live bot session on `HomeLab01`, compare `scrcpy` vs `adb` latency & RAM, then push `homelab-improvements` to `origin`.
