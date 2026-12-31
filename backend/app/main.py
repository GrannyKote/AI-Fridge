from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from .config import settings
from .admin_access import POLICY
from .database import engine, get_session
from .error_monitor import install_error_monitor
from .routers import (
    admin_support, admin_health, admin_products, admin_dishes, admin_analytics, admin_overview, admin_pilot,
    admin, auth, family, feedback, food_log, insights, list_watch, meals, news, pantry,
    pilot, planning, predictions, push, recognition, shopping, speech,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Прогреваем пул соединений до приёма запросов (после alembic в entrypoint)."""
    with engine.connect() as connection:
        connection.execute(text("select 1"))
    yield


app = FastAPI(title="AI-Fridge API", version="0.1.0", lifespan=lifespan)
app.middleware("http")(list_watch.signal_after_write)
install_error_monitor(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Food-Log-Warning"],
)

app.include_router(auth.router)
app.include_router(family.router)
app.include_router(pilot.router)
app.include_router(push.router)
app.include_router(planning.router)
app.include_router(insights.router)
app.include_router(predictions.router)
app.include_router(recognition.router)
app.include_router(speech.router)
app.include_router(pantry.router)
app.include_router(shopping.router)
app.include_router(list_watch.router)
app.include_router(meals.router)
app.include_router(food_log.router)
app.include_router(feedback.router)
app.include_router(news.router)
app.include_router(admin.router)
ADMIN_MODULES = (admin_support, admin_health, admin_products, admin_dishes, admin_analytics,
                 admin_overview, admin_pilot)
for module in ADMIN_MODULES:
    if set(module.POLICY).intersection(POLICY):
        raise RuntimeError("Повтор имени административного действия")
    POLICY.update(module.POLICY)
    app.include_router(module.router)


@app.exception_handler(OperationalError)
async def database_unavailable(_: Request, exc: OperationalError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "Нет соединения с базой данных"},
    )


@app.get("/api/health/live", tags=["service"])
def health_live() -> dict[str, str]:
    """Liveness: API-процесс поднят (без проверки БД)."""
    return {"status": "ok"}


@app.get("/api/health", tags=["service"])
def health(session: Session = Depends(get_session)) -> dict[str, str]:
    session.execute(text("select 1"))
    return {"status": "ok", "schema": settings.db_schema}
