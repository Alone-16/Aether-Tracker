# Progress & Status Log

## Phase 0 — Complete (2026-10-05)
- Skeleton, database schema, plugin loader, security middleware, generic pity engine, job coordinator, and frontend.
- 11/11 Phase 0 tests passing.

---

## Phase 1 — Complete (2026-10-05)

### What's built
- **`games/endfield/get_link.py`**:
  - Python port of `reference/endfield.ps1` (reads `%LOCALAPPDATA%\PlatformProcess\Cache\data_1` via temp copy).
  - Searches for Gryphline webview URL with query tokens first; falls back to the 4 regex patterns from `endfield.ps1`.
  - Emits JSON to stdout with no token leakage; returns non-interactive hints if cache or token is missing.
  - Tested standalone: verified extracting active token and query params on host.
- **Live API Spike (`/api/record/char`, `/api/record/weapon`)**:
  - Confirmed envelope: `{"code": 0, "msg": null, "data": {"list": [...], "hasMore": bool}}`.
  - Confirmed `token` alone does **NOT** work (HTTP 400 requiring `server_id` and `lang`).
  - Confirmed pagination cursor: `seq_id` parameter passing `min(seqId)` seen so far, paging 5 records per batch.
  - Confirmed weapon endpoint takes no `pool_type` or `pool_id` and returns complete weapon history.
- **`games/endfield/fetch.py`**:
  - Fetches character pools (`Special`, `Rerun`, `Standard`, `Beginner`) and weapon endpoint.
  - Uses `seq_id` cursor pagination with rate-limiting delay (`0.4s`) and timeout.
  - Implements incremental refresh stopping at `max_stored_seqId` from DB.
  - Safe error handling: raises `FetchError` with user hints on token expiration without leaking secret URLs.
- **`games/endfield/parser.py`**:
  - Normalizes raw API records and fixture files to canonical `pulls` SQLite schema.
  - Matches 100% of acceptance numbers across all 5 fixture files:
    - Beginner: 40 draws (32 4★, 7 5★, 1 6★)
    - Standard: 147 draws (122 4★, 23 5★, 2 6★)
    - Special: 271 draws + 2 gift_intel_book (232 4★, 35 5★, 4 6★)
    - Rerun: 12 draws (11 4★, 1 5★, 0 6★)
    - Weapon: 140 draws (107 4★, 25 5★, 8 6★)
- **`games/endfield/banners.json`**:
  - Registered featured 6★ items for Special banners (`Liino` for `special_1_4_2`, `Lifeng` for `special_1_5_1`).
- **Pity Engine & Endfield Rule Implementation**:
  - Incorporated user audio clarification: `"until_5050"` carryover rule.
  - Pulls carry over to the next banner *until* a 50/50 is lost.
  - If a 50/50 was lost on a banner, the guarantee carries over to the next banner, but extra pulls made after that 50/50 loss reset to 0 for the new banner.
  - Free pulls (`isFree: true`) and non-draw rows (`gift_intel_book`) strictly excluded from pity counters.
  - Accurately reproduces the Special banner 6★ sequence:
    - Liino: 68th pull (`pity_before=67`, won 50/50)
    - Typhoeus: 72nd pull (`pity_before=71`, 65 + 7 carried over, won 50/50)
    - Ardelia: 71st pull (`pity_before=70`, lost 50/50)
    - Lifeng: 5th pull (`pity_before=4`, guaranteed)
    - Final remaining counter: 35
- **Tests**:
  - 18/18 tests pass across `tests/test_endfield.py` and `tests/test_phase0.py`.
  - Verified fixture parsing, double import deduplication (0 duplicates), pity carryover, API endpoints, failure modes (double click 409 conflict, expired token hints).

### Decisions made
- `counter_carries_across_banners: "until_5050"` locked in `game.json` per user voice confirmation.
- `guarantee.carries_over: true` locked in `game.json`.
- `server_id` and `lang` query parameters preserved from the webview link since Gryphline API rejects requests with token alone.
- Rate limit delay: 0.4s between HTTP calls to remain polite to Gryphline endpoints.

### What to test by hand (Phase 1)
1. Run `start.bat` (or `.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`).
2. Open `http://127.0.0.1:8000`.
3. If Endfield headhunting history was opened in-game, click **Refresh** on the Endfield card:
   - Status changes: `finding_credentials` → `fetching` → `parsing` → `saving` → `done`.
   - Cards update with live pull count and current pity.
4. Click into the Endfield game detail page:
   - Inspect the **Special (Limited)** tab: verify pity numbers and 50/50 badges.
   - Inspect **Standard**, **Beginner**, and **Arsenal Issue (Weapons)** tabs.

---

## Phase 2 — Complete (2026-10-09)

### What's built
- **Comprehensive Multi-Format Export Engine (`backend/export_import.py`)**:
  - **Aether JSON Backup (`aether_json`)**: Full, lossless backup format containing pulls, calculated pity counters at time of draw, 50/50 outcomes, banner names, timestamps, and game metadata.
  - **WuWa Tracker Format (`wuwa_tracker`)**: 100% compatible with `wuwatracker.com` and community tools (`wuwatracker-pulls_*.json` schema with `cardPoolType`, `resourceId`, `qualityLevel`, `resourceType`, `time`, and `pity`).
  - **Excel / Spreadsheet CSV (`csv`)**: Excel-ready formatted CSV with UTF-8 BOM (`\ufeff`), formatted pull order, human-readable date & time, banner, item name, star rating, pity count, and 50/50 result.
  - **Master Tracker Backup (`all_json` / `all_csv`)**: Single-file backup containing history across all configured games (`wuwa`, `endfield`, etc.).
- **Intelligent Pre-Import Analyzer & Preview (`/api/import/preview`, `/api/games/{game_id}/import_preview`)**:
  - Auto-detects format (Aether Backup, WuWa Tracker JSON, Endfield Gacha Exporter, CSV, or raw envelopes).
  - Auto-detects target game based on internal properties.
  - Analyzes files in memory without database mutation: reports total records, new records, duplicates to skip, date span, and top rarity drops before the user confirms.
- **REST Endpoints (`backend/main.py`)**:
  - `GET /api/games/{game_id}/export?format={aether_json|wuwa_tracker|csv}`
  - `GET /api/export/all?format={json|csv}`
  - `POST /api/games/{game_id}/import_preview`
  - `POST /api/import/preview`
  - `POST /api/games/{game_id}/import_json` (multi-format support with deduplication)
  - `POST /api/import/execute`
- **UI Integration (`frontend/index.html`, `frontend/app.js`, `frontend/style.css`)**:
  - **Top Bar**: Instant `Export / Backup` and `Import / Restore` global action buttons.
  - **Game Dashboards**: Dedicated `Export / Backup` and `Import History` buttons on both Wuthering Waves and Arknights: Endfield.
  - **Export Modal**: Interactive format selection cards (Aether JSON, WuWa Tracker, Excel CSV) with scope selection and live pull counts.
  - **Import Modal**: Drag & drop zone supporting `.json` and `.csv`, live analysis preview box (displaying new vs duplicate counts, dates, and highlights), and URL import tab.
- **Testing**:
  - 32/32 tests pass across `test_export_import.py`, `test_wuwa.py`, `test_endfield.py`, and `test_phase0.py`.
  - Visual verification with browser subagent recording.

---

## Phase 3 — Local Domain & Windows Autolaunch (2026-10-16)

### What's built
- **Dual-Port HTTP Server (`backend/server.py`)**:
  - Binds simultaneously to Port 80 (standard HTTP) and Port 8000 (legacy/dev port).
  - Enables direct browser navigation to `http://aethertracker.com` without needing any port suffix `:8000`.
  - Graceful fallback: if Port 80 is unavailable or restricted, continues serving on Port 8000.
- **Trusted Host & Origin Security Config (`backend/config.py`)**:
  - Added `aethertracker.com`, `www.aethertracker.com`, and `*.aethertracker.com` to `ALLOWED_HOSTS`.
  - Added `http://aethertracker.com`, `http://aethertracker.com:8000`, `https://aethertracker.com`, etc., to `ALLOWED_ORIGINS`.
- **Fast Windows Startup Script (`start.bat`)**:
  - Removed browser auto-launch (`start http://127.0.0.1:8000`).
  - Cached dependency check (`.venv\.installed`) to ensure near-instant Windows startup without pip delays.
  - Automatically verifies whether `aethertracker.com` is configured in `hosts`.
- **One-Click Local Domain Configuration (`setup_domain.bat`)**:
  - Self-elevates with Administrator privileges via Windows UAC.
  - Adds `127.0.0.1 aethertracker.com` and `127.0.0.1 www.aethertracker.com` to `C:\Windows\System32\drivers\etc\hosts`.
  - Flushes Windows DNS cache (`ipconfig /flushdns`).
- **Autolaunch Integration Scripts**:
  - `start_background.vbs`: Launches the server in the background completely hidden (no cmd window on boot).
  - `add_to_startup.bat`: Wizard to place shortcut into Windows Startup folder (`shell:startup`) with choice of background silent or visible window.
  - `remove_from_startup.bat`: 1-click script to remove shortcut from Windows Startup.
  - `stop.bat`: 1-click script to terminate running Aether Tracker server processes.
- **Testing**:
  - 66/66 automated pytest tests pass across all test suites, including `tests/test_domain_and_startup.py`.

