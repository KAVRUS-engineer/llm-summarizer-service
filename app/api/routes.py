"""HTTP-слой: только приём запросов, валидация и коды ответов."""
import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.rate_limit import limiter
from app.services.pipeline import InvalidInputError
from app.services.schemas import SummarizeRequest, SummarizeResponse

logger = logging.getLogger("api")
router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.post("/api/v1/summarize", response_model=SummarizeResponse)
@limiter.limit("5/minute")
def summarize(request: Request, payload: SummarizeRequest):
    service = request.app.state.service
    try:
        return service.summarize(payload.text, payload.max_sentences)
    except InvalidInputError as exc:
        logger.info("validation_failed", extra={"error": str(exc)})
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    except Exception:
        logger.exception("unhandled_error")
        return JSONResponse(status_code=500, content={"detail": "internal error"})
