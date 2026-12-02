# Campus Room Status API

Real-time campus room availability REST API built with **Python 3.11+ & FastAPI**, backed by **Google Workspace** (Admin SDK Directory API + Google Calendar API) with a **2-level in-memory cache** and **fault-tolerant degraded mode**.

Designed to power live corridor display screens (JVSI) with strict compliance to the mandatory JSON interface contract.

---

## 1. Quick Start & Local Installation

### Prerequisites
- **Python 3.11+** (or **Docker & Docker Compose**)
- Optional: Google Cloud Service Account with Domain-Wide Delegation (not required when `USE_MOCK_DATA=true`)

### Local Setup (Python)
```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create your local environment file
Copy-Item .env.example .env

# 4. Run the API server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

By default, `.env.example` sets `USE_MOCK_DATA=true`, which serves realistic simulated campus data (covering `available`, `occupied`, `upcoming`, and `maintenance` statuses) so you can develop and demo immediately without Google Workspace credentials.

### Interactive API Documentation (Swagger / OpenAPI)
Once the server is running:
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **OpenAPI JSON:** `http://127.0.0.1:8000/openapi.json`

### Postman Collection
Import `docs/postman_collection.json` into Postman. All requests use the `{{base_url}}` variable (default `http://127.0.0.1:8000/api/v1`) and include examples for filters, sorting, and error responses.

---

## 2. API Endpoints (`/api/v1`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Service health, Google API connection status, `last_sync`, and `response_time_ms` |
| `GET` | `/api/v1/buildings` | List all campus buildings with addresses and floors |
| `GET` | `/api/v1/rooms` | List rooms with real-time status (`available`, `occupied`, `upcoming`, `maintenance`), optional filtering (`building`, `type`, `status`, `capacity_min`, `capacity_max`), and sorting (`sort=name\|capacity\|status`, `order=asc\|desc`) |
| `GET` | `/api/v1/rooms/{code}` | Detailed room information including `current_event`, `next_event`, and `schedule_today` |
| `GET` | `/api/v1/rooms/{code}/schedule` | Room calendar events over a date range (`?start=YYYY-MM-DD&end=YYYY-MM-DD`) |

### Room Status Rules
- `maintenance`: Room is flagged for maintenance in resource metadata or has an active event containing `"maintenance"`.
- `occupied`: An event is currently in progress (`start <= now < end`).
- `upcoming`: Room is currently free, but the next event starts within **30 minutes** (`UPCOMING_THRESHOLD_MINUTES`).
- `available`: Room is free with no imminent event.

---

## 3. Two-Level Cache Architecture & Degraded Mode

Google APIs enforce request quotas and add network latency. To protect quotas and ensure fast responses for corridor screens, `app/services/cache_service.py` implements a thread-safe (`threading.RLock`) 2-level in-memory cache refreshed automatically by `APScheduler`:

| Cache Level | Data | Default TTL | Env Variable |
| :--- | :--- | :--- | :--- |
| **Level 1** | Buildings & rooms metadata (Admin SDK Directory) | `3600s` (1 hour) | `CACHE_STRUCTURES_TTL_SECONDS` |
| **Level 2** | Today's room events & period schedules (Calendar API) | `180s` (3 minutes) | `CACHE_EVENTS_TTL_SECONDS` |

### Lifecycle & Fault Tolerance
1. **Startup (`lifespan`):** Performs a full initial sync of Level 1 (structures) and Level 2 (today's events) before serving traffic, then starts periodic `APScheduler` background jobs.
2. **Normal Operation:** Incoming HTTP requests are served directly from memory without hitting Google APIs.
3. **Degraded Mode:** If a background refresh fails (network outage, quota exceeded, Google `HttpError`), the cache **retains the last valid data in memory**, continues returning `200 OK` to display screens, and updates `GET /api/v1/health` (`status: "degraded"`, `google_admin_api_connected: false` or `google_calendar_api_connected: false`).
4. **Cold-Start Outage:** If Google APIs are unreachable on initial startup and no cached data exists yet, endpoints return `503 Service Unavailable`.

---

## 4. Standardized Error Responses

All error responses follow the mandatory JSON envelope:

```json
{
  "error": {
    "code": "ROOM_NOT_FOUND",
    "message": "Room with code 'XXX' does not exist",
    "timestamp": "2025-01-23T14:30:00Z"
  }
}
```

| HTTP Status | Error Code | Meaning |
| :--- | :--- | :--- |
| `400` | `INVALID_PARAMETERS` | Invalid query/path parameters (e.g. `capacity_min > capacity_max`, invalid date format, `start > end`) |
| `404` | `ROOM_NOT_FOUND` | Requested room code does not exist |
| `429` | `RATE_LIMIT_EXCEEDED` | Upstream Google API rate limit reached |
| `500` | `INTERNAL_SERVER_ERROR` | Unexpected internal server error |
| `503` | `GOOGLE_SERVICE_UNAVAILABLE` | Google Workspace API unavailable and no cached fallback exists |

---

## 5. Google Workspace API Configuration

To switch from mock mode to live Google Workspace data:

1. **Google Cloud Console:**
   - Create a project and enable **Admin SDK API** and **Google Calendar API**.
   - Create a **Service Account**, generate a JSON key, and save it to `./credentials/service-account.json` (never commit this file).
2. **Google Workspace Admin Console (Domain-Wide Delegation):**
   - Go to **Security → Access and data control → API controls → Domain-wide delegation**.
   - Authorize the Service Account's **Client ID** with these read-only OAuth scopes:
     - `https://www.googleapis.com/auth/admin.directory.resource.calendar.readonly`
     - `https://www.googleapis.com/auth/calendar.readonly`
3. **Environment Variables (`.env`):**
   ```env
   USE_MOCK_DATA=false
   GOOGLE_SERVICE_ACCOUNT_FILE=./credentials/service-account.json
   GOOGLE_DELEGATED_ADMIN_EMAIL=admin@yourdomain.edu
   GOOGLE_CUSTOMER_ID=my_customer
   ```

---

## 6. Running Automated Tests

```powershell
pytest -v
```

The test suite in `tests/test_api.py` verifies all 5 endpoints, filtering and sorting, status rules (`upcoming < 30 min`), standardized `400`/`404`/`503` errors, and degraded-mode fallback during simulated Google API outages.

---

## 7. Running with Docker

```powershell
docker compose up --build
```

The API will be available at `http://127.0.0.1:8000/api/v1` and Swagger UI at `http://127.0.0.1:8000/docs`.
