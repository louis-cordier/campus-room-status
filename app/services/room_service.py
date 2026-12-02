from datetime import date, datetime, time as dt_time, timedelta, timezone
from typing import Optional

from dateutil import parser as date_parser

from app.core.config import Settings
from app.core.exceptions import (
    InvalidParameterException,
    RoomNotFoundException,
    utc_now_iso,
)
from app.models.schemas import (
    BuildingRef,
    BuildingsResponse,
    Event,
    RoomDetail,
    RoomDetailResponse,
    RoomScheduleResponse,
    RoomStatus,
    RoomSummary,
    RoomsResponse,
    SchedulePeriod,
    SortField,
    SortOrder,
)
from app.services.base_client import RoomRecord
from app.services.cache_service import CacheService

_STATUS_SORT_ORDER: dict[RoomStatus, int] = {
    RoomStatus.AVAILABLE: 0,
    RoomStatus.UPCOMING: 1,
    RoomStatus.OCCUPIED: 2,
    RoomStatus.MAINTENANCE: 3,
}


def _parse_utc(iso_str: str) -> datetime:
    parsed = date_parser.isoparse(iso_str)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_iso_date(raw_date: str, param_name: str) -> date:
    try:
        return date.fromisoformat(raw_date)
    except ValueError as exc:
        raise InvalidParameterException(
            f"Parameter '{param_name}' must be a valid date in YYYY-MM-DD format"
        ) from exc


class RoomService:
    """Business logic for building/room queries, status computation, filtering, and sorting."""

    def __init__(self, cache_service: CacheService, settings: Settings) -> None:
        self._cache = cache_service
        self._settings = settings

    def compute_room_state(
        self,
        room: RoomRecord,
        events: list[Event],
        now: Optional[datetime] = None,
    ) -> tuple[RoomStatus, Optional[Event], Optional[Event]]:
        """Compute (status, current_event, next_event) for a room at the given UTC time."""
        current_time = now or datetime.now(timezone.utc)
        sorted_events = sorted(events, key=lambda e: _parse_utc(e.start))

        current_event: Optional[Event] = None
        next_event: Optional[Event] = None

        for event in sorted_events:
            ev_start = _parse_utc(event.start)
            ev_end = _parse_utc(event.end)
            if ev_start <= current_time < ev_end:
                if current_event is None:
                    current_event = event
            elif ev_start > current_time:
                if next_event is None:
                    next_event = event

        if room.in_maintenance or (
            current_event is not None and "maintenance" in current_event.title.lower()
        ):
            status = RoomStatus.MAINTENANCE
        elif current_event is not None:
            status = RoomStatus.OCCUPIED
        elif next_event is not None:
            delta = _parse_utc(next_event.start) - current_time
            if delta < timedelta(minutes=self._settings.upcoming_threshold_minutes):
                status = RoomStatus.UPCOMING
            else:
                status = RoomStatus.AVAILABLE
        else:
            status = RoomStatus.AVAILABLE

        return status, current_event, next_event

    def get_buildings(self) -> BuildingsResponse:
        buildings = self._cache.get_buildings()
        return BuildingsResponse(timestamp=utc_now_iso(), buildings=buildings)

    def list_rooms(
        self,
        building: Optional[str] = None,
        room_type: Optional[str] = None,
        status: Optional[RoomStatus] = None,
        capacity_min: Optional[int] = None,
        capacity_max: Optional[int] = None,
        sort: Optional[SortField] = None,
        order: SortOrder = SortOrder.ASC,
    ) -> RoomsResponse:
        if (
            capacity_min is not None
            and capacity_max is not None
            and capacity_min > capacity_max
        ):
            raise InvalidParameterException(
                "Parameter 'capacity_min' cannot be greater than 'capacity_max'"
            )

        buildings, rooms, events_by_room = self._cache.get_rooms_and_events()
        buildings_map = {b.id: b.name for b in buildings}
        now = datetime.now(timezone.utc)

        summaries: list[RoomSummary] = []
        for room in rooms:
            room_events = events_by_room.get(room.code, [])
            room_status, current_event, next_event = self.compute_room_state(
                room, room_events, now=now
            )

            # Apply filters
            if building is not None and room.building_id.lower() != building.lower():
                continue
            if room_type is not None and room.type.lower() != room_type.lower():
                continue
            if status is not None and room_status != status:
                continue
            if capacity_min is not None and room.capacity < capacity_min:
                continue
            if capacity_max is not None and room.capacity > capacity_max:
                continue

            summaries.append(
                RoomSummary(
                    code=room.code,
                    name=room.name,
                    building=BuildingRef(
                        id=room.building_id,
                        name=buildings_map.get(room.building_id, room.building_id),
                    ),
                    floor=room.floor,
                    capacity=room.capacity,
                    type=room.type,
                    status=room_status,
                    current_event=current_event,
                    next_event=next_event,
                )
            )

        # Apply sorting
        if sort is not None:
            reverse = order == SortOrder.DESC
            if sort == SortField.NAME:
                summaries.sort(key=lambda r: r.name.lower(), reverse=reverse)
            elif sort == SortField.CAPACITY:
                summaries.sort(key=lambda r: r.capacity, reverse=reverse)
            elif sort == SortField.STATUS:
                summaries.sort(
                    key=lambda r: (_STATUS_SORT_ORDER.get(r.status, 99), r.name.lower()),
                    reverse=reverse,
                )

        applied_filters: dict[str, str | int] = {}
        if building is not None:
            applied_filters["building"] = building
        if room_type is not None:
            applied_filters["type"] = room_type
        if status is not None:
            applied_filters["status"] = status.value
        if capacity_min is not None:
            applied_filters["capacity_min"] = capacity_min
        if capacity_max is not None:
            applied_filters["capacity_max"] = capacity_max

        return RoomsResponse(
            timestamp=utc_now_iso(),
            filters=applied_filters,
            count=len(summaries),
            rooms=summaries,
        )

    def _find_room(self, code: str) -> tuple[RoomRecord, list[Event]]:
        _, rooms, events_by_room = self._cache.get_rooms_and_events()
        for room in rooms:
            if room.code.lower() == code.lower():
                return room, events_by_room.get(room.code, [])
        raise RoomNotFoundException(code)

    def get_room_detail(self, code: str) -> RoomDetailResponse:
        room, events_today = self._find_room(code)
        sorted_events = sorted(events_today, key=lambda e: _parse_utc(e.start))
        room_status, current_event, next_event = self.compute_room_state(room, sorted_events)

        return RoomDetailResponse(
            timestamp=utc_now_iso(),
            room=RoomDetail(
                code=room.code,
                name=room.name,
                capacity=room.capacity,
                type=room.type,
                status=room_status,
                current_event=current_event,
                next_event=next_event,
                schedule_today=sorted_events,
            ),
        )

    def get_room_schedule(
        self,
        code: str,
        start: str,
        end: str,
    ) -> RoomScheduleResponse:
        start_date = _parse_iso_date(start, "start")
        end_date = _parse_iso_date(end, "end")
        if start_date > end_date:
            raise InvalidParameterException(
                "Parameter 'start' must be on or before parameter 'end'"
            )

        room, _ = self._find_room(code)
        start_dt = datetime.combine(start_date, dt_time.min, tzinfo=timezone.utc)
        end_dt = datetime.combine(end_date, dt_time.max, tzinfo=timezone.utc)

        events = self._cache.get_schedule_for_period(
            room=room,
            start_str=start,
            end_str=end,
            start_dt=start_dt,
            end_dt=end_dt,
        )
        sorted_events = sorted(events, key=lambda e: _parse_utc(e.start))

        return RoomScheduleResponse(
            room_code=room.code,
            period=SchedulePeriod(start=start, end=end),
            events=sorted_events,
        )
