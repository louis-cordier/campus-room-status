from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.services.base_client import RoomDataClient
from app.services.cache_service import CacheService
from app.services.google_client import GoogleWorkspaceClient
from app.services.mock_client import MockRoomClient
from app.services.room_service import RoomService


def _build_data_client(settings: Settings) -> RoomDataClient:
    if settings.use_mock_data:
        return MockRoomClient()
    return GoogleWorkspaceClient(settings)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Warm up the 2-level cache and run APScheduler background refresh jobs."""
    cache_service: CacheService = application.state.cache_service
    cache_service.warmup()
    cache_service.start_scheduler()
    try:
        yield
    finally:
        cache_service.stop_scheduler()


def create_app(
    settings: Optional[Settings] = None,
    data_client: Optional[RoomDataClient] = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app_settings = settings or get_settings()
    client = data_client or _build_data_client(app_settings)

    cache_service = CacheService(client=client, settings=app_settings)
    room_service = RoomService(cache_service=cache_service, settings=app_settings)

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        description="Real-time campus room availability API backed by Google Workspace.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    application.state.settings = app_settings
    application.state.cache_service = cache_service
    application.state.room_service = room_service

    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    application.include_router(api_router, prefix=app_settings.api_v1_prefix)

    return application


app = create_app()
