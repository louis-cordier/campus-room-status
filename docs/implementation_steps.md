# Implementation Steps & Progress Log

This document tracks every step implemented for the **Campus Room Status API** (`FastAPI` / Python 3.11+).

---

## Phase 1 — Documentation & Project Foundation (Completed)

- [x] **1.1 Architecture Documentation Translation**
  - Translated `docs/architecture_stack_technique_python_fastapi.md` from French to English.
- [x] **1.2 Dependencies & Environment Configuration**
  - Created `requirements.txt` with FastAPI, Uvicorn, Google Workspace APIs, APScheduler, `pydantic-settings`, `python-dateutil`, `pytest`, and `httpx`.
  - Created `.env.example` documenting all environment variables (app config, `USE_MOCK_DATA`, Google Service Account credentials, 2-level cache TTLs, `UPCOMING_THRESHOLD_MINUTES`).
  - Created `.gitignore` for Python artifacts, virtual environments, and secret credential files.
- [x] **1.3 Core Configuration & Standardized Error Handling**
  - Created `app/core/config.py` using `pydantic-settings` (`Settings` + cached `get_settings()`).
  - Created `app/core/exceptions.py` implementing custom HTTP exceptions (`400`, `404`, `429`, `503`) and global FastAPI handlers returning the mandatory error envelope:
    ```json
    {
      "error": {
        "code": "ERROR_CODE",
        "message": "Human-readable description",
        "timestamp": "2025-01-23T14:30:00Z"
      }
    }
    ```
- [x] **1.4 Strict Pydantic Data Models**
  - Created `app/models/schemas.py` matching the mandatory JSON interface contract for all 5 endpoints (`Building`, `BuildingsResponse`, `Event`, `RoomStatus`, `RoomSummary`, `RoomsResponse`, `RoomDetail`, `RoomDetailResponse`, `RoomScheduleResponse`, `HealthResponse`, `ErrorResponse`).
- [x] **1.5 FastAPI Entrypoint & API v1 Skeleton**
  - Created `app/main.py` with app factory, CORS middleware, exception handlers, `lifespan` hook, and `/api/v1` router mount.
  - Created `app/api/v1/router.py` and `app/api/v1/endpoints.py` defining all 5 required routes.

---

## Phase 2 — Data Clients, Caching & Business Logic (Completed)

- [x] **2.1 Data Source Clients (`base_client.py`, `mock_client.py`, `google_client.py`)**
  - Created `app/services/base_client.py` defining the `RoomRecord` dataclass and `RoomDataClient` protocol.
  - Created `app/services/mock_client.py` providing realistic simulated buildings (`BAT-A`, `BAT-B`), 5 rooms, and time-relative events covering all 4 statuses (`occupied`, `available`, `upcoming`, `maintenance`).
  - Created `app/services/google_client.py` integrating Google Admin SDK Directory API (`resources.buildings`, `resources.calendars`) and Google Calendar API (`events.list`) via Service Account with Domain-Wide Delegation, pagination, and HTTP 429 rate-limit handling.
- [x] **2.2 Two-Level Cache & Degraded Mode (`cache_service.py`)**
  - Created `app/services/cache_service.py` with a thread-safe (`threading.RLock`) 2-level in-memory cache:
    - **Level 1:** Buildings & rooms metadata (1h default TTL).
    - **Level 2:** Today's events per room (3 min default TTL) plus a short-TTL period schedule cache.
  - Implemented fault-tolerant degraded mode: retains the last valid cached data on Google API errors and sets `google_admin_api_connected` / `google_calendar_api_connected` to `false` for `GET /api/v1/health`.
  - Integrated `APScheduler` (`BackgroundScheduler`) for periodic background refresh jobs.
- [x] **2.3 Room Business Logic (`room_service.py`)**
  - Created `app/services/room_service.py` implementing:
    - Real-time status computation (`maintenance`, `occupied`, `upcoming` < 30 min, `available`), `current_event`, `next_event`, and `schedule_today`.
    - Filtering (`building`, `type`, `status`, `capacity_min`, `capacity_max`) and sorting (`name`, `capacity`, `status` with `asc`/`desc`).
    - Date validation (`YYYY-MM-DD`, `start <= end`) and period schedule retrieval for `GET /api/v1/rooms/{code}/schedule`.
- [x] **2.4 Lifespan Scheduler & Endpoint Wiring**
  - Updated `app/main.py` so `lifespan` runs `cache_service.warmup()` and `cache_service.start_scheduler()` on startup, and shuts down cleanly on exit.
  - Wired all 5 endpoints in `app/api/v1/endpoints.py` (`/health`, `/buildings`, `/rooms`, `/rooms/{code}`, `/rooms/{code}/schedule`) to `CacheService` and `RoomService`.

---

## Phase 3 — Automated Testing & Verification (Completed)

- [x] **3.1 Automated Test Suite (`tests/test_api.py` & `pytest.ini`)**
  - Added tests for `/health`, `/buildings`, `/rooms` (all 4 statuses, filters, sorting, invalid capacity range `400`), `/rooms/{code}` (detail + `404 ROOM_NOT_FOUND`), `/rooms/{code}/schedule` (valid range + `400` invalid dates), degraded mode (Google API outage still returns `200 OK` from cache while `/health` reports `degraded` and `false`), and cold-start outage (`503 GOOGLE_SERVICE_UNAVAILABLE`).
  - Added `pytest.ini` (`pythonpath = .`) so `pytest` runs cleanly from the project root.
- [x] **3.2 Local Execution & Verification**
  - Created Python 3.12 virtual environment (`.venv`) and installed all dependencies from `requirements.txt`.
  - Ran `.\.venv\Scripts\pytest.exe -v` — **8/8 tests passed**.
  - Verified live Uvicorn server (`GET /api/v1/health`, `GET /api/v1/rooms`, and Swagger UI at `/docs`).

---

## Phase 4 — Documentation, Postman & Containerization (Completed)

- [x] **4.1 Postman Collection (`docs/postman_collection.json`)**
  - Created Postman Collection v2.1 covering `/health`, `/buildings`, `/rooms` (with filter/sort examples), `/rooms/{code}`, `/rooms/{code}/schedule`, and standardized `400`/`404` error cases.
- [x] **4.2 Project README (`README.md`)**
  - Documented installation, Swagger/OpenAPI URLs, Postman import, 2-level cache & degraded mode, full error code reference, Google Workspace Service Account + Domain-Wide Delegation setup, testing, and Docker usage.
- [x] **4.3 Containerization (Bonus)**
  - Created `Dockerfile` (Python 3.12-slim, non-root user, built-in `/api/v1/health` `HEALTHCHECK`), `.dockerignore`, and `docker-compose.yml` (port `8000`, `.env` support, read-only `./credentials` mount).
