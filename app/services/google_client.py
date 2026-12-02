from datetime import datetime, timezone
import logging
from typing import Any

from dateutil import parser as date_parser
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.core.config import Settings
from app.core.exceptions import RateLimitExceededException
from app.models.schemas import Building, Event
from app.services.base_client import RoomRecord

logger = logging.getLogger(__name__)

ADMIN_DIRECTORY_SCOPES = [
    "https://www.googleapis.com/auth/admin.directory.resource.calendar.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
]


def _normalize_iso_z(raw_dt: str) -> str:
    """Parse an ISO 8601 date or datetime string and normalize it to UTC with Z suffix."""
    parsed = date_parser.isoparse(raw_dt)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_address(building_raw: dict[str, Any]) -> str:
    """Extract a readable street address from a Google Admin SDK Building resource."""
    address = building_raw.get("address") or {}
    lines = address.get("addressLines") or []
    parts = [*lines]
    locality = address.get("locality")
    postal_code = address.get("postalCode")
    if postal_code or locality:
        parts.append(" ".join(p for p in [postal_code, locality] if p))
    return ", ".join(parts) if parts else "Address not specified"


class GoogleWorkspaceClient:
    """Client for Google Workspace Admin SDK Directory API and Google Calendar API."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._admin_service: Any | None = None
        self._calendar_service: Any | None = None

    def _get_credentials(self) -> service_account.Credentials:
        creds = service_account.Credentials.from_service_account_file(
            self._settings.google_service_account_file,
            scopes=ADMIN_DIRECTORY_SCOPES,
        )
        if self._settings.google_delegated_admin_email:
            creds = creds.with_subject(self._settings.google_delegated_admin_email)
        return creds

    def _get_admin_service(self) -> Any:
        if self._admin_service is None:
            self._admin_service = build(
                "admin",
                "directory_v1",
                credentials=self._get_credentials(),
                cache_discovery=False,
            )
        return self._admin_service

    def _get_calendar_service(self) -> Any:
        if self._calendar_service is None:
            self._calendar_service = build(
                "calendar",
                "v3",
                credentials=self._get_credentials(),
                cache_discovery=False,
            )
        return self._calendar_service

    def fetch_buildings(self) -> list[Building]:
        """Fetch all buildings dynamically from Google Admin SDK Directory API."""
        service = self._get_admin_service()
        buildings: list[Building] = []
        page_token: str | None = None

        try:
            while True:
                response = (
                    service.resources()
                    .buildings()
                    .list(
                        customer=self._settings.google_customer_id,
                        pageToken=page_token,
                    )
                    .execute()
                )
                for item in response.get("buildings", []):
                    buildings.append(
                        Building(
                            id=item.get("buildingId", ""),
                            name=item.get("buildingName") or item.get("buildingId", "Unknown"),
                            address=_extract_address(item),
                            floors=item.get("floorNames", []),
                        )
                    )
                page_token = response.get("nextPageToken")
                if not page_token:
                    break
        except HttpError as exc:
            if exc.resp.status == 429:
                raise RateLimitExceededException("Google Admin SDK rate limit exceeded") from exc
            raise

        return buildings

    def fetch_rooms(self) -> list[RoomRecord]:
        """Fetch all calendar room resources dynamically from Google Admin SDK Directory API."""
        service = self._get_admin_service()
        rooms: list[RoomRecord] = []
        page_token: str | None = None

        try:
            while True:
                response = (
                    service.resources()
                    .calendars()
                    .list(
                        customer=self._settings.google_customer_id,
                        pageToken=page_token,
                    )
                    .execute()
                )
                for item in response.get("items", []):
                    resource_id = item.get("resourceId", "")
                    resource_name = item.get("resourceName") or resource_id
                    resource_email = item.get("resourceEmail", "")
                    resource_type = (
                        item.get("resourceType")
                        or item.get("resourceCategory")
                        or "Standard"
                    )
                    description = (item.get("userVisibleDescription") or "").lower()
                    in_maintenance = "maintenance" in description

                    rooms.append(
                        RoomRecord(
                            code=resource_id or resource_name,
                            name=resource_name,
                            calendar_email=resource_email,
                            building_id=item.get("buildingId") or "UNKNOWN",
                            floor=item.get("floorName") or "RDC",
                            capacity=int(item.get("capacity") or 0),
                            type=resource_type,
                            in_maintenance=in_maintenance,
                        )
                    )
                page_token = response.get("nextPageToken")
                if not page_token:
                    break
        except HttpError as exc:
            if exc.resp.status == 429:
                raise RateLimitExceededException("Google Admin SDK rate limit exceeded") from exc
            raise

        return rooms

    def fetch_events_for_period(
        self,
        room: RoomRecord,
        start_dt: datetime,
        end_dt: datetime,
    ) -> list[Event]:
        """Fetch events for a room's calendar over [start_dt, end_dt]."""
        if not room.calendar_email:
            return []

        service = self._get_calendar_service()
        events: list[Event] = []
        page_token: str | None = None

        time_min = start_dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        time_max = end_dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

        try:
            while True:
                response = (
                    service.events()
                    .list(
                        calendarId=room.calendar_email,
                        timeMin=time_min,
                        timeMax=time_max,
                        singleEvents=True,
                        orderBy="startTime",
                        pageToken=page_token,
                    )
                    .execute()
                )
                for item in response.get("items", []):
                    if item.get("status") == "cancelled":
                        continue
                    start_raw = (item.get("start") or {}).get("dateTime") or (
                        item.get("start") or {}
                    ).get("date")
                    end_raw = (item.get("end") or {}).get("dateTime") or (
                        item.get("end") or {}
                    ).get("date")
                    if not start_raw or not end_raw:
                        continue
                    organizer_info = item.get("organizer") or {}
                    organizer = (
                        organizer_info.get("displayName")
                        or organizer_info.get("email")
                        or "Unknown"
                    )
                    events.append(
                        Event(
                            title=item.get("summary") or "Reserved",
                            start=_normalize_iso_z(start_raw),
                            end=_normalize_iso_z(end_raw),
                            organizer=organizer,
                        )
                    )
                page_token = response.get("nextPageToken")
                if not page_token:
                    break
        except HttpError as exc:
            if exc.resp.status == 429:
                raise RateLimitExceededException("Google Calendar API rate limit exceeded") from exc
            raise

        return events
