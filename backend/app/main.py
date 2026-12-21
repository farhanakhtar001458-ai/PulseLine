from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from app.api.v1 import (
    admin,
    appointments,
    assistant,
    auth,
    comparison,
    cost_intelligence,
    costs,
    emergency,
    family,
    health,
    hospitals,
    plans,
    predictions,
    reports,
    users,
    voice,
)
from app.config import get_settings
from app.core.database import SessionLocal, init_db
from app.core.errors import AppError, app_error_handler
from app.core.rate_limit import RateLimitMiddleware

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
)
logger = logging.getLogger("pulseline")

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Healthcare navigation, attributable medical cost estimation and provider discovery for "
        "Bhopal, Madhya Pradesh. Prices are never invented: every figure is traceable to a source URL "
        "with a verification status. Medical content is navigation guidance, not diagnosis."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)
app.add_middleware(RateLimitMiddleware)

app.add_exception_handler(AppError, app_error_handler)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):  # pragma: no cover
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={
        "error": {"code": "internal_error",
                  "message": "Something went wrong on our side. No health data was exposed.",
                  "details": {}}
    })


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-XSS-Protection"] = "0"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


for router in (auth.router, users.router, hospitals.router, costs.router,
               cost_intelligence.router, predictions.router,
               comparison.router, assistant.router, voice.router, reports.router, plans.router,
               plans.expense_router, appointments.router, appointments.notifications_router,
               emergency.router, family.router, admin.router):
    app.include_router(router, prefix=settings.api_v1_prefix)

app.include_router(health.router)


@app.on_event("startup")
def startup() -> None:
    init_db()
    from app.models import Provider

    with SessionLocal() as db:
        if not db.scalar(select(func.count()).select_from(Provider)):
            if settings.environment != "production":
                from app.scripts.seed import seed_all

                result = seed_all(verbose=False)
                logger.info("seeded development dataset: %s", result)
            else:
                logger.warning("Production database has no providers. Run the seed/import job manually.")
    from app.services import sarvam_service

    voice = sarvam_service.health()
    if voice["configured"]:
        logger.info(
            "Sarvam voice ready (stt=%s, tts=%s, speaker=%s)",
            voice["stt_model"], voice["tts_model"], voice["tts_speaker"],
        )
    else:
        logger.warning(
            "Sarvam voice disabled: missing environment variable(s) %s. "
            "Voice endpoints return 503 with provider_unavailable until SARVAM_API_KEY is set.",
            ", ".join(voice["missing_env"]),
        )
    logger.info("PulseLine API ready (environment=%s, ai=%s)", settings.environment, settings.ai_status())


@app.on_event("shutdown")
def shutdown() -> None:
    from app.services import sarvam_service

    sarvam_service.close()


@app.get("/", include_in_schema=False)
def root():
    return {
        "service": "PulseLine API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/v1/health",
        "city": "Bhopal, Madhya Pradesh",
        "note": "Every price is attributed to a published source. Medical content is navigation guidance only.",
    }
