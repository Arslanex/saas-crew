"""Canlı yüzeyin tek girişi. Her kanal dosyası channels/<feature>.py: CHANNELS = {"kanal": lambda c, params: <async iterator>}.
HTTP ara katmanı (çekirdek ve bu yüzeyin zinciri) yalnız el sıkışmada koşar; mesaj başına doğrulama ve hız sınırı kanalın
işidir. İş hatası (AppError) bağlantıyı hata tablosundaki koda göre kapatır (errors.close_code: 4000 + HTTP durumu)."""
from fastapi import APIRouter, WebSocket

from app.core.errors import AppError
from app.interface.http import Surface
from app.interface.http.errors import close_code

PREFIX = "/realtime"
# ör. handshake_auth, conn_limit: middleware/<ad>.py
MIDDLEWARE: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]
# channels/<feature>.py modülleri
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]

router = APIRouter()


@router.websocket("/{channel}")
async def subscribe(ws: WebSocket, channel: str):
    stream = next((h.CHANNELS[channel] for h in HANDLERS if channel in h.CHANNELS), None)
    if stream is None:
        await ws.close(code=4404)
        return
    await ws.accept()
    try:
        async for message in stream(ws.app.state.container, dict(ws.query_params)):
            await ws.send_json(message)
    except AppError as exc:
        await ws.close(code=close_code(exc.code), reason=exc.code)
        return
    await ws.close()


surface = Surface("realtime", PREFIX, [router], MIDDLEWARE)
