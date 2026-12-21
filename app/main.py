from contextlib import asynccontextmanager
from urllib.parse import urlparse
from a2wsgi import WSGIMiddleware
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text

from app.api import router as api_router
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.services import ensure_bootstrap_admin
from app.web import flask_app


def ensure_schema_columns() -> None:
    inspector = inspect(engine)
    if "bill_items" in inspector.get_table_names():
        existing_cols = {col["name"] for col in inspector.get_columns("bill_items")}
        with engine.begin() as conn:
            if "lens_model_no" not in existing_cols:
                conn.execute(text("ALTER TABLE bill_items ADD COLUMN lens_model_no VARCHAR(80)"))
            if "frame_model_no" not in existing_cols:
                conn.execute(text("ALTER TABLE bill_items ADD COLUMN frame_model_no VARCHAR(80)"))
    if "bills" in inspector.get_table_names():
        existing_bill_cols = {col["name"] for col in inspector.get_columns("bills")}
        with engine.begin() as conn:
            if "frame_discount_value" not in existing_bill_cols:
                conn.execute(text("ALTER TABLE bills ADD COLUMN frame_discount_value FLOAT NOT NULL DEFAULT 0.0"))
            if "frame_discount_type" not in existing_bill_cols:
                conn.execute(text("ALTER TABLE bills ADD COLUMN frame_discount_type VARCHAR(16) NOT NULL DEFAULT 'percent'"))
            if "frame_discount_amount" not in existing_bill_cols:
                conn.execute(text("ALTER TABLE bills ADD COLUMN frame_discount_amount FLOAT NOT NULL DEFAULT 0.0"))
            if "lens_discount_value" not in existing_bill_cols:
                conn.execute(text("ALTER TABLE bills ADD COLUMN lens_discount_value FLOAT NOT NULL DEFAULT 0.0"))
            if "lens_discount_type" not in existing_bill_cols:
                conn.execute(text("ALTER TABLE bills ADD COLUMN lens_discount_type VARCHAR(16) NOT NULL DEFAULT 'percent'"))
            if "lens_discount_amount" not in existing_bill_cols:
                conn.execute(text("ALTER TABLE bills ADD COLUMN lens_discount_amount FLOAT NOT NULL DEFAULT 0.0"))


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns()
    db = SessionLocal()
    try:
        ensure_bootstrap_admin(db)
    finally:
        db.close()
    yield


_is_prod = settings.COOKIE_SECURE or settings.ENVIRONMENT.lower() == "production"

app = FastAPI(
    title=settings.APP_TITLE,
    docs_url=None if _is_prod else "/api/docs",
    redoc_url=None if _is_prod else "/api/redoc",
    openapi_url=None if _is_prod else "/api/openapi.json",
    lifespan=lifespan,
)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/"):
        origin = request.headers.get("origin")
        host = request.headers.get("host")
        if origin and host:
            parsed_origin = urlparse(origin)
            if parsed_origin.netloc and parsed_origin.netloc.lower() != host.lower():
                return JSONResponse(status_code=403, content={"detail": "Cross-origin request blocked."})

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(api_router)
app.mount("/", WSGIMiddleware(flask_app))
