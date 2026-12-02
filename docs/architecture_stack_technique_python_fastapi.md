# Architecture & Technical Stack — Python (FastAPI)

## 1. Technical Stack Choice
To meet the one-week development constraint while guaranteeing strict compliance with the JSON interface contract and an up-to-date Swagger documentation, the chosen stack is **Python 3.11+ with FastAPI**.

### Key Libraries (`requirements.txt`)
* **Web Framework & Native Swagger:** `fastapi` + `uvicorn[standard]` (automatic OpenAPI/Swagger generation on `/docs` and strict schema validation via `pydantic`).
* **Google Workspace Integration:** `google-api-python-client`, `google-auth`, `google-auth-httplib2` (for Admin SDK Directory API and Google Calendar API via Service Account).
* **Caching & Background Tasks:** `apscheduler` (periodic asynchronous background refresh) paired with a thread-safe in-memory cache manager (`asyncio.Lock` or `threading.RLock`).
* **Configuration & Dates:** `pydantic-settings` (clean `.env` file management) and `python-dateutil` (reliable ISO 8601 date parsing).
* **Testing (Bonus):** `pytest` + `httpx` (to test endpoints and simulate Google API outages).

---

## 2. Recommended Project Structure

```text
campus-room-status/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI entrypoint, lifespan (cache/scheduler startup), HTTP error handlers
│   ├── core/
│   │   ├── config.py            # Environment variable loading (.env)
│   │   └── exceptions.py        # Custom exceptions & standardized JSON error format
│   ├── models/
│   │   └── schemas.py           # Strict Pydantic models (Building, Room, Event, Health, ErrorResponse)
│   ├── services/
│   │   ├── google_client.py     # Raw calls to Google Admin SDK & Google Calendar API
│   │   ├── mock_client.py       # Realistic simulated data (when Google credentials are unavailable in dev)
│   │   ├── cache_service.py     # 2-level in-memory cache (1h TTL structures / 1-5m TTL events) + degraded mode
│   │   └── room_service.py      # Business logic: status calculation (upcoming < 30m), filtering, and sorting
│   └── api/
│       └── v1/
│           ├── router.py        # Route aggregation under /api/v1
│           └── endpoints.py     # Routes: /buildings, /rooms, /rooms/{code}, /rooms/{code}/schedule, /health
├── tests/
│   └── test_api.py              # Automated tests for endpoints, filters, and degraded mode
├── docs/                        # Technical documentation and Postman collection
├── .env.example                 # Environment variables template
├── requirements.txt             # Python dependencies
├── Dockerfile                   # Containerization (Bonus)
├── docker-compose.yml           # Local orchestration (Bonus)
└── README.md                    # Installation guide, cache architecture, and Google configuration
```

---

## 3. Caching & Resilience Mechanism in Python
* **On Startup (FastAPI `lifespan`):** The application triggers an initial full synchronization of buildings/rooms (Level 1) and today's events (Level 2) before accepting HTTP requests.
* **Background Jobs (`APScheduler`):**
  * A job runs every **1 to 5 minutes** to update events and recalculate room statuses (`available`, `occupied`, `upcoming`).
  * A job runs every **60 minutes** to refresh the list of buildings and rooms.
* **Degraded Mode (Fault Tolerance):** If a Google API call raises an `HttpError` or a network exception, `cache_service` retains the last valid data in memory, sets `google_admin_api_connected` or `google_calendar_api_connected` to `false` (exposed on `GET /health`), and continues returning `200 OK` to the JVSI display screens.
