from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.schemas import Building, Event
from app.services.base_client import RoomRecord
from app.services.mock_client import MockRoomClient


class FailingRoomClient:
    """Simulated Google Workspace outage client that always raises a connection error."""

    def fetch_buildings(self) -> list[Building]:
        raise RuntimeError("Simulated Google Admin SDK outage")

    def fetch_rooms(self) -> list[RoomRecord]:
        raise RuntimeError("Simulated Google Admin SDK outage")

    def fetch_events_for_period(
        self,
        room: RoomRecord,
        start_dt: datetime,
        end_dt: datetime,
    ) -> list[Event]:
        raise RuntimeError("Simulated Google Calendar API outage")


def _make_test_client(data_client=None) -> TestClient:
    settings = Settings(
        use_mock_data=True,
        cache_structures_ttl_seconds=3600,
        cache_events_ttl_seconds=180,
        upcoming_threshold_minutes=30,
    )
    app = create_app(settings=settings, data_client=data_client or MockRoomClient())
    return TestClient(app)


def test_health_endpoint():
    with _make_test_client() as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "healthy"
        assert body["version"] == "1.0.0"
        assert body["google_admin_api_connected"] is True
        assert body["google_calendar_api_connected"] is True
        assert body["last_sync"] is not None
        assert isinstance(body["response_time_ms"], int)


def test_list_buildings():
    with _make_test_client() as client:
        response = client.get("/api/v1/buildings")
        assert response.status_code == 200
        body = response.json()
        assert "timestamp" in body
        assert len(body["buildings"]) == 2
        ids = {b["id"] for b in body["buildings"]}
        assert ids == {"BAT-A", "BAT-B"}


def test_list_rooms_statuses_and_filters():
    with _make_test_client() as client:
        # Unfiltered: verify all 4 statuses exist in mock data
        all_resp = client.get("/api/v1/rooms")
        assert all_resp.status_code == 200
        all_body = all_resp.json()
        assert all_body["count"] == 5
        statuses = {r["code"]: r["status"] for r in all_body["rooms"]}
        assert statuses["AMPHI-A"] == "occupied"
        assert statuses["LAB-INFO-1"] == "available"
        assert statuses["SALLE-B101"] == "upcoming"
        assert statuses["SALLE-A002"] == "maintenance"

        # Filtered by building & status
        filtered = client.get("/api/v1/rooms?building=BAT-A&status=available")
        assert filtered.status_code == 200
        f_body = filtered.json()
        assert f_body["filters"] == {"building": "BAT-A", "status": "available"}
        assert f_body["count"] == 1
        assert f_body["rooms"][0]["code"] == "LAB-INFO-1"

        # Filtered by type + capacity_min + sort
        sorted_resp = client.get("/api/v1/rooms?type=TP&capacity_min=20&sort=capacity&order=desc")
        assert sorted_resp.status_code == 200
        s_body = sorted_resp.json()
        assert s_body["count"] == 2
        capacities = [r["capacity"] for r in s_body["rooms"]]
        assert capacities == sorted(capacities, reverse=True)


def test_list_rooms_invalid_capacity_range_returns_400():
    with _make_test_client() as client:
        response = client.get("/api/v1/rooms?capacity_min=100&capacity_max=20")
        assert response.status_code == 400
        body = response.json()
        assert body["error"]["code"] == "INVALID_PARAMETERS"
        assert "timestamp" in body["error"]


def test_get_room_detail_and_not_found():
    with _make_test_client() as client:
        ok_resp = client.get("/api/v1/rooms/AMPHI-A")
        assert ok_resp.status_code == 200
        room = ok_resp.json()["room"]
        assert room["code"] == "AMPHI-A"
        assert room["status"] == "occupied"
        assert room["current_event"] is not None
        assert len(room["schedule_today"]) >= 1

        not_found = client.get("/api/v1/rooms/DOES-NOT-EXIST")
        assert not_found.status_code == 404
        err = not_found.json()["error"]
        assert err["code"] == "ROOM_NOT_FOUND"
        assert "DOES-NOT-EXIST" in err["message"]


def test_get_room_schedule_valid_and_invalid_dates():
    today = date.today()
    tomorrow = today + timedelta(days=1)

    with _make_test_client() as client:
        ok_resp = client.get(
            f"/api/v1/rooms/AMPHI-A/schedule?start={today.isoformat()}&end={tomorrow.isoformat()}"
        )
        assert ok_resp.status_code == 200
        body = ok_resp.json()
        assert body["room_code"] == "AMPHI-A"
        assert body["period"] == {"start": today.isoformat(), "end": tomorrow.isoformat()}
        assert len(body["events"]) >= 1

        bad_range = client.get(
            f"/api/v1/rooms/AMPHI-A/schedule?start={tomorrow.isoformat()}&end={today.isoformat()}"
        )
        assert bad_range.status_code == 400
        assert bad_range.json()["error"]["code"] == "INVALID_PARAMETERS"

        bad_format = client.get("/api/v1/rooms/AMPHI-A/schedule?start=23-01-2025&end=24-01-2025")
        assert bad_format.status_code == 400
        assert bad_format.json()["error"]["code"] == "INVALID_PARAMETERS"


def test_degraded_mode_serves_cached_data_on_google_outage():
    with _make_test_client() as client:
        # Simulate Google API outage after initial warmup
        cache_service = client.app.state.cache_service
        cache_service.set_client(FailingRoomClient())
        cache_service.refresh_structures()
        cache_service.refresh_events_today()

        # Endpoints must keep serving 200 OK from cache
        rooms_resp = client.get("/api/v1/rooms")
        assert rooms_resp.status_code == 200
        assert rooms_resp.json()["count"] == 5

        buildings_resp = client.get("/api/v1/buildings")
        assert buildings_resp.status_code == 200
        assert len(buildings_resp.json()["buildings"]) == 2

        # /health must reflect disconnected upstream APIs
        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code == 200
        health = health_resp.json()
        assert health["status"] == "degraded"
        assert health["google_admin_api_connected"] is False
        assert health["google_calendar_api_connected"] is False


def test_cold_start_outage_returns_503():
    with _make_test_client(data_client=FailingRoomClient()) as client:
        response = client.get("/api/v1/buildings")
        assert response.status_code == 503
        body = response.json()
        assert body["error"]["code"] == "GOOGLE_SERVICE_UNAVAILABLE"

        health = client.get("/api/v1/health").json()
        assert health["status"] == "unhealthy"
        assert health["google_admin_api_connected"] is False
