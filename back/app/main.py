import logging
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import load_config
from app.db import get_connection
from app.exceptions import (
    ModelThrottledError,
    ModelTimeoutError,
    ModelUnavailableError,
    ProductNotFoundError,
)
from app.services.metering.response import exception_to_error

logger = logging.getLogger("app")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
IMAGES_DIR = DATA_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")

# Conexión y configuración compartidas por los manejadores de excepción
# globales (T021 conecta aquí la reconstrucción real de `cost`). Los routers
# de bloques posteriores reciben esta misma conexión y config — no abren la
# suya propia — para que `pricing_version` y el estado de `phase_events`
# sean siempre los mismos que ve el manejador de errores de una petición.
db_conn = get_connection()
app_config = load_config(db_conn)
db_conn.commit()

app = FastAPI(title="Copiloto de Búsqueda Semántica de Ropa")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


@app.middleware("http")
async def assign_request_id(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    return await call_next(request)


class Error(BaseModel):
    error: str
    message: str
    cost: dict | None = None
    request_id: str


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid.uuid4())


def _error_response(status_code: int, error: str, message: str, request_id: str) -> JSONResponse:
    body = Error(error=error, message=message, cost=None, request_id=request_id)
    return JSONResponse(status_code=status_code, content=body.model_dump())


def _error_response_for_exception(request: Request, exc: Exception, request_id: str) -> JSONResponse:
    """Delegan aquí `model_unavailable`/`model_timeout`/`model_throttled`/
    `internal_error`: los cuatro casos donde `cost` debe reconstruirse desde
    `phase_events` en vez de ir siempre `null` (contracts/api.md §Contrato
    de error único). `request.state.query_id` todavía no lo puebla ningún
    router de este bloque — los routers de streaming (Bloques 8-9) lo hacen
    como su primera acción (T064); hasta entonces esto se resuelve a `None`
    y `cost` sale `null`, igual que hoy."""
    query_id = getattr(request.state, "query_id", None)
    status_code, error_body = exception_to_error(
        exc, conn=db_conn, query_id=query_id, request_id=request_id, pricing=app_config.pricing
    )
    return JSONResponse(status_code=status_code, content=error_body)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    request_id = _request_id(request)
    logger.warning("malformed_request request_id=%s detail=%s", request_id, exc.errors())
    return _error_response(
        422, "malformed_request", "La petición no tiene el formato esperado.", request_id
    )


@app.exception_handler(ProductNotFoundError)
async def handle_product_not_found(request: Request, exc: ProductNotFoundError) -> JSONResponse:
    request_id = _request_id(request)
    logger.info("product_not_found request_id=%s product_id=%s", request_id, exc.product_id)
    return _error_response(404, "product_not_found", "El producto solicitado no existe.", request_id)


@app.exception_handler(ModelUnavailableError)
async def handle_model_unavailable(request: Request, exc: ModelUnavailableError) -> JSONResponse:
    request_id = _request_id(request)
    logger.error("model_unavailable request_id=%s", request_id, exc_info=exc)
    return _error_response_for_exception(request, exc, request_id)


@app.exception_handler(ModelTimeoutError)
async def handle_model_timeout(request: Request, exc: ModelTimeoutError) -> JSONResponse:
    request_id = _request_id(request)
    logger.error("model_timeout request_id=%s", request_id, exc_info=exc)
    return _error_response_for_exception(request, exc, request_id)


@app.exception_handler(ModelThrottledError)
async def handle_model_throttled(request: Request, exc: ModelThrottledError) -> JSONResponse:
    request_id = _request_id(request)
    logger.warning("model_throttled request_id=%s", request_id)
    return _error_response_for_exception(request, exc, request_id)


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = _request_id(request)
    logger.exception("internal_error request_id=%s", request_id)
    return _error_response_for_exception(request, exc, request_id)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
