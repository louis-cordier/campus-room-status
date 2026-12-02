from datetime import datetime, time as dt_time, timezone
import logging
import threading
import time
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import Settings
from app.core.exceptions import GoogleServiceUnavailableException, utc_now_iso
from app.models.schemas import Building, Event
from app.services.base_client import RoomDataClient, RoomRecord

logger = logging.getLogger(__name__)


class CacheService:
    """Thread-safe 2-level in-memory cache with background refresh and degraded mode.

    Level 1: Buildings & rooms metadata (long TTL, default 1 hour).
    Level 2: Today's calendar events per room (short TTL, default 1-5 minutes).
    """

    def __init__(self, client: RoomDataClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings
        self._lock = threading.RLock()

        # Level 1 cache
        self._buildings: list[Building] = []
        self._rooms: list[RoomRecord] = []
        self._structures_loaded_at: Optional[float] = None

        # Level 2 cache (today's events keyed by room code)
        self._events_today: dict[str, list[Event]] = {}
        self._events_loaded_at: Optional[float] = None

        # Period schedule cache keyed by (room_code, start_str, end_str) -> (loaded_at, events)
        self._period_cache: dict[tuple[str, str, str], tuple[float, list[Event]]] = {}

        # Upstream connectivity & sync status
        self._google_admin_api_connected: bool = False
        self._google_calendar_api_connected: bool = False
        self._last_sync: Optional[str] = None

        self._scheduler: Optional[BackgroundScheduler] = None

    @property
    def google_admin_api_connected(self) -> bool:
        with self._lock:
            return self._google_admin_api_connected

    @property
    def google_calendar_api_connected(self) -> bool:
        with self._lock:
            return self._google_calendar_api_connected

    @property
    def last_sync(self) -> Optional[str]:
        with self._lock:
            return self._last_sync

    @property
    def has_structures_data(self) -> bool:
        with self._lock:
            return self._structures_loaded_at is not None

    def set_client(self, client: RoomDataClient) -> None:
        """Replace the underlying data client (useful for testing outages/degraded mode)."""
        with self._lock:
            self._client = client

    def refresh_structures(self) -> None:
        """Refresh Level 1 cache (buildings and rooms). Keeps stale data on failure."""
        try:
            buildings = self._client.fetch_buildings()
            rooms = self._client.fetch_rooms()
        except Exception as exc:
            logger.warning("Failed to refresh structures from upstream: %s", exc)
            with self._lock:
                self._google_admin_api_connected = False
            return

        with self._lock:
            self._buildings = buildings
            self._rooms = rooms
            self._structures_loaded_at = time.monotonic()
            self._google_admin_api_connected = True
            self._last_sync = utc_now_iso()

    def refresh_events_today(self) -> None:
        """Refresh Level 2 cache (today's events for all rooms). Keeps stale data on failure."""
        with self._lock:
            rooms_snapshot = list(self._rooms)

        if not rooms_snapshot:
            return

        now_utc = datetime.now(timezone.utc)
        day_start = datetime.combine(now_utc.date(), dt_time.min, tzinfo=timezone.utc)
        day_end = datetime.combine(now_utc.date(), dt_time.max, tzinfo=timezone.utc)

        updated_events: dict[str, list[Event]] = {}
        try:
            for room in rooms_snapshot:
                updated_events[room.code] = self._client.fetch_events_for_period(
                    room, day_start, day_end
                )
        except Exception as exc:
            logger.warning("Failed to refresh today's events from upstream: %s", exc)
            with self._lock:
                self._google_calendar_api_connected = False
            return

        with self._lock:
            self._events_today = updated_events
            self._events_loaded_at = time.monotonic()
            self._google_calendar_api_connected = True
            self._last_sync = utc_now_iso()

    def warmup(self) -> None:
        """Perform initial synchronous cache population on application startup."""
        self.refresh_structures()
        self.refresh_events_today()

    def start_scheduler(self) -> None:
        """Start periodic APScheduler background refresh jobs."""
        with self._lock:
            if self._scheduler is not None and self._scheduler.running:
                return

            scheduler = BackgroundScheduler(timezone="UTC")
            scheduler.add_job(
                self.refresh_structures,
                trigger="interval",
                seconds=self._settings.cache_structures_ttl_seconds,
                id="refresh_structures",
                replace_existing=True,
                max_instances=1,
            )
            scheduler.add_job(
                self.refresh_events_today,
                trigger="interval",
                seconds=self._settings.cache_events_ttl_seconds,
                id="refresh_events_today",
                replace_existing=True,
                max_instances=1,
            )
            scheduler.start()
            self._scheduler = scheduler

    def stop_scheduler(self) -> None:
        """Shut down APScheduler cleanly on application shutdown."""
        with self._lock:
            if self._scheduler is not None and self._scheduler.running:
                self._scheduler.shutdown(wait=False)
            self._scheduler = None

    def get_buildings(self) -> list[Building]:
        """Return cached buildings, raising 503 only if no data was ever loaded."""
        with self._lock:
            if self._structures_loaded_at is None:
                raise GoogleServiceUnavailableException(
                    "Buildings data is unavailable and no cached fallback exists"
                )
            return list(self._buildings)

    def get_rooms_and_events(self) -> tuple[list[Building], list[RoomRecord], dict[str, list[Event]]]:
        """Return a consistent snapshot of cached buildings, rooms, and today's events."""
        with self._lock:
            if self._structures_loaded_at is None:
                raise GoogleServiceUnavailableException(
                    "Room data is unavailable and no cached fallback exists"
                )
            return (
                list(self._buildings),
                list(self._rooms),
                {code: list(events) for code, events in self._events_today.items()},
            )

    def get_schedule_for_period(
        self,
        room: RoomRecord,
        start_str: str,
        end_str: str,
        start_dt: datetime,
        end_dt: datetime,
    ) -> list[Event]:
        """Return events for a custom date range using a short-TTL cache with degraded fallback."""
        cache_key = (room.code, start_str, end_str)
        now_mono = time.monotonic()

        with self._lock:
            cached = self._period_cache.get(cache_key)
            if cached is not None:
                loaded_at, events = cached
                if (now_mono - loaded_at) < self._settings.cache_events_ttl_seconds:
                    return list(events)

        try:
            fresh_events = self._client.fetch_events_for_period(room, start_dt, end_dt)
        except Exception as exc:
            logger.warning(
                "Failed to fetch schedule for room '%s' (%s to %s): %s",
                room.code,
                start_str,
                end_str,
                exc,
            )
            with self._lock:
                self._google_calendar_api_connected = False
                if cached is not None:
                    return list(cached[1])
            raise GoogleServiceUnavailableException(
                "Google Calendar API is unavailable and no cached schedule exists"
            ) from exc

        with self._lock:
            self._period_cache[cache_key] = (now_mono, fresh_events)
            self._google_calendar_api_connected = True
            self._last_sync = utc_now_iso()
            return list(fresh_events)
