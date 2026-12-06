import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy import text

from .config import get_settings
from .database import Base, SessionLocal, engine
from .ratelimit import RateLimitMiddleware
from .routers import auth, projects

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("taskflow")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)  # use Alembic migrations for real deployments
    yield


settings = get_settings()
app = FastAPI(title="TaskFlow API", version="1.0.0", lifespan=lifespan,
              description="Team task management REST API with JWT auth, RBAC and rate limiting.")
app.add_middleware(RateLimitMiddleware, per_minute=settings.rate_limit_per_minute,
                   login_per_minute=settings.login_rate_limit_per_minute)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex[:12])
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    log.info("%s %s %s %.1fms id=%s", request.method, request.url.path, response.status_code, ms, request_id)
    return response


app.include_router(auth.router)
app.include_router(projects.router)


@app.get("/health", tags=["ops"])
def health() -> dict:
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok"}
