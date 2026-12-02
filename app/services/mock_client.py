from datetime import datetime, timedelta, timezone

from app.models.schemas import Building, Event
from app.services.base_client import RoomRecord


def _to_iso_z(dt: datetime) -> str:
    """Format a datetime as UTC ISO 8601 with trailing Z."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class MockRoomClient:
    """Realistic simulated Google Workspace data source for local development and testing."""

    def __init__(self) -> None:
        self._buildings: list[Building] = [
            Building(
                id="BAT-A",
                name="Bâtiment A - Informatique",
                address="10 rue de l'Innovation",
                floors=["RDC", "1", "2"],
            ),
            Building(
                id="BAT-B",
                name="Bâtiment B - Général",
                address="12 rue de l'Innovation",
                floors=["RDC", "1"],
            ),
        ]

        self._rooms: list[RoomRecord] = [
            RoomRecord(
                code="AMPHI-A",
                name="Amphithéâtre A",
                calendar_email="amphi-a@campus.example.edu",
                building_id="BAT-A",
                floor="1",
                capacity=150,
                type="Cours magistral",
            ),
            RoomRecord(
                code="LAB-INFO-1",
                name="Laboratoire Informatique 1",
                calendar_email="lab-info-1@campus.example.edu",
                building_id="BAT-A",
                floor="2",
                capacity=30,
                type="TP",
            ),
            RoomRecord(
                code="SALLE-A002",
                name="Salle Réunion A002",
                calendar_email="salle-a002@campus.example.edu",
                building_id="BAT-A",
                floor="RDC",
                capacity=25,
                type="Réunion",
                in_maintenance=True,
            ),
            RoomRecord(
                code="SALLE-B101",
                name="Salle TD B101",
                calendar_email="salle-b101@campus.example.edu",
                building_id="BAT-B",
                floor="1",
                capacity=40,
                type="TD",
            ),
            RoomRecord(
                code="SALLE-B001",
                name="Salle TP B001",
                calendar_email="salle-b001@campus.example.edu",
                building_id="BAT-B",
                floor="RDC",
                capacity=60,
                type="TP",
            ),
        ]

    def fetch_buildings(self) -> list[Building]:
        return list(self._buildings)

    def fetch_rooms(self) -> list[RoomRecord]:
        return list(self._rooms)

    def fetch_events_for_period(
        self,
        room: RoomRecord,
        start_dt: datetime,
        end_dt: datetime,
    ) -> list[Event]:
        """Generate deterministic relative events around current UTC time and filter by period."""
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        candidates: list[tuple[datetime, datetime, str, str]] = []

        if room.code == "AMPHI-A":
            candidates = [
                (
                    now - timedelta(minutes=30),
                    now + timedelta(minutes=90),
                    "Cours Architecture Logicielle",
                    "M. Dupont",
                ),
                (
                    now + timedelta(minutes=120),
                    now + timedelta(minutes=240),
                    "Cours Base de données",
                    "Mme Martin",
                ),
                (
                    now + timedelta(days=1, hours=1),
                    now + timedelta(days=1, hours=3),
                    "Conférence Cybersécurité",
                    "M. Laurent",
                ),
            ]
        elif room.code == "LAB-INFO-1":
            candidates = [
                (
                    now + timedelta(hours=2),
                    now + timedelta(hours=4),
                    "TP DevOps",
                    "M. Bernard",
                ),
                (
                    now + timedelta(days=1, hours=2),
                    now + timedelta(days=1, hours=4),
                    "TP FastAPI & Cloud",
                    "Mme Moreau",
                ),
            ]
        elif room.code == "SALLE-B101":
            # Starts in 15 minutes -> triggers "upcoming" (< 30 min)
            candidates = [
                (
                    now + timedelta(minutes=15),
                    now + timedelta(minutes=105),
                    "TD Algorithmique",
                    "M. Petit",
                ),
                (
                    now + timedelta(hours=3),
                    now + timedelta(hours=5),
                    "TD Réseaux",
                    "Mme Durand",
                ),
            ]
        elif room.code == "SALLE-B001":
            candidates = [
                (
                    now + timedelta(days=1, hours=3),
                    now + timedelta(days=1, hours=5),
                    "TP Systèmes Embarqués",
                    "M. Girard",
                ),
            ]

        events: list[Event] = []
        for ev_start, ev_end, title, organizer in candidates:
            if ev_end >= start_dt and ev_start <= end_dt:
                events.append(
                    Event(
                        title=title,
                        start=_to_iso_z(ev_start),
                        end=_to_iso_z(ev_end),
                        organizer=organizer,
                    )
                )

        events.sort(key=lambda e: e.start)
        return events
