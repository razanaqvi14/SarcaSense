import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from .config import get_settings
from .database import Base, engine, upgrade_schema
from .ml.predictor import load_registry
from .ratelimit import limiter
from .routers import auth, history, predict

logger = logging.getLogger("sarcasm")
settings = get_settings()

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    upgrade_schema()
    app.state.models = load_registry(
        settings.model_v2_dir, settings.model_path, settings.vocab_path, settings.default_model
    )
    # Touch every lazily-loaded piece (WordNet, contractions, torch kernels, autograd) now, so the
    # memory they need is allocated before traffic arrives rather than during it.
    for m in app.state.models.models.values():
        # The default method plus one gradient method (autograd) is enough; occlusion = the batch path.
        for method in {m.default_method, "integrated_gradients"}:
            m.analyse("warm up the model before serving traffic", method)
        m.analyse_batch(["warm up the batch path"])
    logger.info("Models loaded and warmed up: %s", ", ".join(app.state.models.models))
    yield


app = FastAPI(
    title="SarcaSense API",
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/api/docs" if settings.enable_docs else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.enable_docs else None,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.middleware("http")
async def csrf_guard(request: Request, call_next):
    """Cookie auth + state-changing request => require a header a cross-site form can't set.

    Setting a custom header forces a CORS preflight, and no cross-origin access is allowed.
    This is on top of SameSite=Strict on the session cookie.
    """
    if (
        request.method in _UNSAFE_METHODS
        and request.headers.get("x-requested-with") != "sarcasense"
    ):
        return JSONResponse({"detail": "Missing CSRF header"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/api/live", tags=["meta"])
def live():
    """Liveness only: no database call. Used by hosts that probe often, so a scale-to-zero
    database is not kept awake by health checks."""
    return {"status": "ok"}


@app.get("/api/health", tags=["meta"])
def health(request: Request):
    """Liveness + readiness: the model is loaded and the database answers."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "model_loaded": hasattr(request.app.state, "models")}


app.include_router(auth.router)
app.include_router(predict.router)
app.include_router(history.router)
