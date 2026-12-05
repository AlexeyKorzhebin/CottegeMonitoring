"""FastAPI application with async lifespan: DB, Redis, MQTT subscriber."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from cottage_monitoring.config import settings
from cottage_monitoring.db.session import engine
from cottage_monitoring.deps import mqtt_client, redis_cache
from cottage_monitoring.logging_config import setup_logging

logger = structlog.get_logger(__name__)


async def _device_liveness_loop() -> None:
    """Drop devices that stopped sending. LWT is the fast path; this covers a lost will."""
    from cottage_monitoring.services.house_service import mark_stale_devices_offline

    while True:
        try:
            await mark_stale_devices_offline()
        except Exception:
            logger.exception("device_liveness_error")
        await asyncio.sleep(30)


async def _command_retry_loop() -> None:
    """Periodically check for timed-out commands and retry."""
    from cottage_monitoring.services.command_service import retry_pending_commands

    while True:
        try:
            await retry_pending_commands()
        except Exception:
            logger.exception("command_retry_error")
        await asyncio.sleep(10)


async def _mqtt_loop() -> None:
    from cottage_monitoring.services.ingestor import handle_message

    mqtt_client.subscribe(settings.mqtt_subscription_topics)
    async for message in mqtt_client.messages():
        try:
            await handle_message(message)
        except Exception:
            logger.exception("unhandled_ingestor_error", topic=str(message.topic))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    logger.info("starting", env=settings.env, mqtt_topics=settings.mqtt_subscription_topics)

    # Ops registry feeds both faces; register before serving either of them.
    from cottage_monitoring.ops.catalog import load_catalog

    load_catalog()

    # FastMCP Streamable HTTP requires session_manager.run() in the parent lifespan
    # when the MCP Starlette app is mounted (child lifespan is not started).
    from cottage_monitoring.mcp.server import mcp as mcp_server

    async with mcp_server.session_manager.run():
        await redis_cache.connect()
        await mqtt_client.start_publisher()

        mqtt_task = asyncio.create_task(_mqtt_loop())
        retry_task = asyncio.create_task(_command_retry_loop())
        liveness_task = asyncio.create_task(_device_liveness_loop())

        yield

        logger.info("shutting_down")
        await mqtt_client.disconnect()
        for task in (mqtt_task, retry_task, liveness_task):
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await redis_cache.disconnect()
        await engine.dispose()


_is_prod = settings.env in ("production", "prod")
app = FastAPI(
    title="CottageMonitoring",
    version="0.3.12",
    lifespan=lifespan,
    # Disable interactive docs / schema in production (info-disclosure hardening).
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    openapi_url=None if _is_prod else "/openapi.json",
)

from cottage_monitoring.auth.middleware import ApiKeyAuthMiddleware  # noqa: E402

app.add_middleware(ApiKeyAuthMiddleware)

from cottage_monitoring.api.diagnostics import diagnostics_router  # noqa: E402
from cottage_monitoring.api.router import api_router  # noqa: E402
from cottage_monitoring.mcp.server import create_mcp_app  # noqa: E402

app.include_router(api_router, prefix="/api/v1")
app.include_router(diagnostics_router)
# Create MCP ASGI app eagerly so session_manager exists before lifespan.run()
app.mount("/mcp", create_mcp_app())
