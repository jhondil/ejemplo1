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

from app.exceptions import (
    ModelThrottledError,
    ModelTimeoutError,
    ModelUnavailableError,
    ProductNotFoundError,
)

logger = logging.getLogger("app")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
IMAGES_DIR = DATA_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")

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
    return _error_response(
        502,
        "model_unavailable",
        "El proveedor de modelo no está disponible en este momento.",
        request_id,
    )


@app.exception_handler(ModelTimeoutError)
async def handle_model_timeout(request: Request, exc: ModelTimeoutError) -> JSONResponse:
    request_id = _request_id(request)
    logger.error("model_timeout request_id=%s", request_id, exc_info=exc)
    return _error_response(
        504, "model_timeout", "El proveedor de modelo tardó demasiado en responder.", request_id
    )


@app.exception_handler(ModelThrottledError)
async def handle_model_throttled(request: Request, exc: ModelThrottledError) -> JSONResponse:
    request_id = _request_id(request)
    logger.warning("model_throttled request_id=%s", request_id)
    return _error_response(
        429,
        "model_throttled",
        "El proveedor de modelo está limitando la tasa de peticiones. Intenta de nuevo en unos segundos.",
        request_id,
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = _request_id(request)
    logger.exception("internal_error request_id=%s", request_id)
    message = f"Ocurrió un error inesperado. Si persiste, repórtalo con este identificador: {request_id}"
    return _error_response(500, "internal_error", message, request_id)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
