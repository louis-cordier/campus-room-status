from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.models.schemas import Building, Event


@dataclass(frozen=True)
class RoomRecord:
    """Internal representation of a room resource retrieved from Google Workspace or mock data."""

    code: str
    name: str
    calendar_email: str
    building_id: str
    floor: str
    capacity: int
    type: str
    in_maintenance: bool = False


class RoomDataClient(Protocol):
    """Protocol implemented by both GoogleWorkspaceClient and MockRoomClient."""

    def fetch_buildings(self) -> list[Building]:
        """Fetch all campus buildings."""
        ...

    def fetch_rooms(self) -> list[RoomRecord]:
        """Fetch all campus room resources."""
        ...

    def fetch_events_for_period(
        self,
        room: RoomRecord,
        start_dt: datetime,
        end_dt: datetime,
    ) -> list[Event]:
        """Fetch calendar events for a room within [start_dt, end_dt]."""
        ...
