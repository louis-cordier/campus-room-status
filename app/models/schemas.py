from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class RoomStatus(str, Enum):
    """Allowed room availability statuses."""

    AVAILABLE = "available"
    OCCUPIED = "occupied"
    UPCOMING = "upcoming"
    MAINTENANCE = "maintenance"


class SortField(str, Enum):
    """Allowed sort fields for GET /rooms."""

    NAME = "name"
    CAPACITY = "capacity"
    STATUS = "status"


class SortOrder(str, Enum):
    """Allowed sort directions for GET /rooms."""

    ASC = "asc"
    DESC = "desc"


class Building(BaseModel):
    """Building metadata returned by GET /buildings."""

    id: str = Field(..., examples=["BAT-A"])
    name: str = Field(..., examples=["Bâtiment A - Informatique"])
    address: str = Field(..., examples=["10 rue de l'Innovation"])
    floors: list[str] = Field(default_factory=list, examples=[["RDC", "1", "2"]])


class BuildingRef(BaseModel):
    """Compact building reference embedded in room summaries."""

    id: str = Field(..., examples=["BAT-A"])
    name: str = Field(..., examples=["Bâtiment A - Informatique"])


class BuildingsResponse(BaseModel):
    """Response model for GET /buildings."""

    timestamp: str = Field(..., examples=["2025-01-23T14:30:00Z"])
    buildings: list[Building] = Field(default_factory=list)


class Event(BaseModel):
    """Calendar event associated with a room."""

    title: str = Field(..., examples=["Cours Architecture Logicielle"])
    start: str = Field(..., examples=["2025-01-23T14:00:00Z"])
    end: str = Field(..., examples=["2025-01-23T16:00:00Z"])
    organizer: str = Field(..., examples=["M. Dupont"])


class RoomSummary(BaseModel):
    """Room entry returned in GET /rooms."""

    code: str = Field(..., examples=["AMPHI-A"])
    name: str = Field(..., examples=["Amphithéâtre A"])
    building: BuildingRef
    floor: str = Field(..., examples=["1"])
    capacity: int = Field(..., ge=0, examples=[150])
    type: str = Field(..., examples=["Cours magistral"])
    status: RoomStatus = Field(..., examples=[RoomStatus.OCCUPIED])
    current_event: Optional[Event] = None
    next_event: Optional[Event] = None


class RoomsResponse(BaseModel):
    """Response model for GET /rooms."""

    timestamp: str = Field(..., examples=["2025-01-23T14:30:00Z"])
    filters: dict[str, str | int] = Field(default_factory=dict)
    count: int = Field(..., ge=0)
    rooms: list[RoomSummary] = Field(default_factory=list)


class RoomDetail(BaseModel):
    """Detailed room representation returned by GET /rooms/{code}."""

    code: str = Field(..., examples=["AMPHI-A"])
    name: str = Field(..., examples=["Amphithéâtre A"])
    capacity: int = Field(..., ge=0, examples=[150])
    type: str = Field(..., examples=["Cours magistral"])
    status: RoomStatus = Field(..., examples=[RoomStatus.OCCUPIED])
    current_event: Optional[Event] = None
    next_event: Optional[Event] = None
    schedule_today: list[Event] = Field(default_factory=list)


class RoomDetailResponse(BaseModel):
    """Response model for GET /rooms/{code}."""

    timestamp: str = Field(..., examples=["2025-01-23T14:30:00Z"])
    room: RoomDetail


class SchedulePeriod(BaseModel):
    """Requested date window for a room schedule."""

    start: str = Field(..., examples=["2025-01-23"])
    end: str = Field(..., examples=["2025-01-24"])


class RoomScheduleResponse(BaseModel):
    """Response model for GET /rooms/{code}/schedule."""

    room_code: str = Field(..., examples=["AMPHI-A"])
    period: SchedulePeriod
    events: list[Event] = Field(default_factory=list)


class HealthResponse(BaseModel):
    """Response model for GET /health."""

    status: str = Field(..., examples=["healthy"])
    version: str = Field(..., examples=["1.0.0"])
    google_admin_api_connected: bool
    google_calendar_api_connected: bool
    last_sync: Optional[str] = Field(None, examples=["2025-01-23T14:29:00Z"])
    response_time_ms: int = Field(..., ge=0, examples=[45])


class ErrorDetail(BaseModel):
    """Standardized error detail object."""

    code: str = Field(..., examples=["ROOM_NOT_FOUND"])
    message: str = Field(..., examples=["Room with code 'XXX' does not exist"])
    timestamp: str = Field(..., examples=["2025-01-23T14:30:00Z"])


class ErrorResponse(BaseModel):
    """Standardized top-level error response envelope."""

    error: ErrorDetail
