"""Hata kodu -> HTTP durumu: tek tablo. Gövde her yüzeyde {"error": "<kod>"}; websocket kapanış kodu da bu tablodan.
HTTP'den giren her akışın hata kodu burada olmalı (nightshift layout F8)."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.errors import AppError

STATUS: dict[str, int] = {
    # "invalid_url": 422,
}


def close_code(code: str) -> int:
    """Websocket kapanış kodu: 4000 + HTTP durumu (4404, 4403, 4409); tabloda yoksa ya da 5xx ise 1011 (iç hata)."""
    status = STATUS.get(code, 500)
    return 1011 if status >= 500 else 4000 + status


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"error": exc.code}, status_code=STATUS.get(exc.code, 500))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Çatının {"detail": [...]} biçimi yerine aynı gövde; gelen değer gövdeye konmaz (kişisel veri sızmasın).
        fields = sorted({".".join(str(x) for x in e.get("loc", ())[1:]) or str(e.get("loc", ("",))[0]) for e in exc.errors()})
        return JSONResponse({"error": "validation", "fields": fields}, status_code=422)
