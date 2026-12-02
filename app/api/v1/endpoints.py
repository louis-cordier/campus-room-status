import time
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request

from app.core.config import Settings
from app.models.schemas import (
    BuildingsResponse,
    ErrorResponse,
    HealthResponse,
    RoomDetailResponse,
    RoomScheduleResponse,
    RoomStatus,
    RoomsResponse,
    SortField,
    SortOrder,
)
from app.services.cache_service import CacheService
from app.services.room_service import RoomService

router = APIRouter()


def _get_cache_service(request: Request) -> CacheService:
    return request.app.state.cache_service


def _get_room_service(request: Request) -> RoomService:
    return request.app.state.room_service


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Monitoring"],
    summary="API health check",
)
async def get_health(
    cache_service: CacheService = Depends(_get_cache_service),
    settings: Settings = Depends(_get_settings),
) -> HealthResponse:
    """Return service health and upstream Google Workspace connection status."""
    start = time.perf_counter()
    admin_ok = cache_service.google_admin_api_connected
    calendar_ok = cache_service.google_calendar_api_connected

    if admin_ok and calendar_ok:
        health_status = "healthy"
    elif cache_service.has_structures_data:
        health_status = "degraded"
    else:
        health_status = "unhealthy"

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    return HealthResponse(
        status=health_status,
        version=settings.app_version,
        google_admin_api_connected=admin_ok,
        google_calendar_api_connected=calendar_ok,
        last_sync=cache_service.last_sync,
        response_time_ms=elapsed_ms,
    )


@router.get(
    "/buildings",
    response_model=BuildingsResponse,
    responses={503: {"model": ErrorResponse}},
    tags=["Buildings"],
    summary="List all campus buildings",
)
async def list_buildings(
    room_service: RoomService = Depends(_get_room_service),
) -> BuildingsResponse:
    """List all campus buildings from the Level 1 cache."""
    return room_service.get_buildings()


@router.get(
    "/rooms",
    response_model=RoomsResponse,
    responses={400: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    tags=["Rooms"],
    summary="List rooms with current availability status",
)
async def list_rooms(
    building: Optional[str] = Query(default=None, description="Filter by building ID"),
    type: Optional[str] = Query(default=None, description="Filter by room type"),
    status: Optional[RoomStatus] = Query(default=None, description="Filter by room status"),
    capacity_min: Optional[int] = Query(default=None, ge=0, description="Minimum capacity"),
    capacity_max: Optional[int] = Query(default=None, ge=0, description="Maximum capacity"),
    sort: Optional[SortField] = Query(
        default=None, description="Sort field (name, capacity, status)"
    ),
    order: SortOrder = Query(default=SortOrder.ASC, description="Sort order (asc, desc)"),
    room_service: RoomService = Depends(_get_room_service),
) -> RoomsResponse:
    """List rooms with real-time status, optional filtering, and sorting."""
    return room_service.list_rooms(
        building=building,
        room_type=type,
        status=status,
        capacity_min=capacity_min,
        capacity_max=capacity_max,
        sort=sort,
        order=order,
    )


@router.get(
    "/rooms/{code}",
    response_model=RoomDetailResponse,
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    tags=["Rooms"],
    summary="Get detailed information for a specific room",
)
async def get_room_detail(
    code: str,
    room_service: RoomService = Depends(_get_room_service),
) -> RoomDetailResponse:
    """Get room metadata, current/next event, and today's full schedule."""
    return room_service.get_room_detail(code)


@router.get(
    "/rooms/{code}/schedule",
    response_model=RoomScheduleResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    tags=["Rooms"],
    summary="Get a room's schedule over a date range",
)
async def get_room_schedule(
    code: str,
    start: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end: str = Query(..., description="End date (YYYY-MM-DD)"),
    room_service: RoomService = Depends(_get_room_service),
) -> RoomScheduleResponse:
    """Get a room's calendar events over the requested date range."""
    return room_service.get_room_schedule(code=code, start=start, end=end)
