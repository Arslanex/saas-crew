"""Canlı yüzeyin tek girişi. Her kanal dosyası channels/<feature>.py: CHANNELS = {"kanal": lambda c, params: <async iterator>}.
Çekirdek zinciri websocket'e dokunmaz (scope "http" değil). Kimlik ve Origin denetimi bu yüzeyin ara katmanıdır: scope
"websocket" olanı kendisi ele alır ve yalnız el sıkışmada koşar; mesaj başına doğrulama ve hız sınırı kanalın işidir.
Bağlantı kabulden sonra kapanış koduyla kapanır (errors.close_code: 4000 + HTTP durumu); kabulden önceki kapanışı
Starlette HTTP 403 olarak gönderir. Kimlik ara katmanı aktörü bağlama koyar (core.context.bound(actor_id=..., tenant_id=...));
kanal onu current() ile okur."""
from contextlib import aclosing

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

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
    await ws.accept()   # kapanış kodu istemciye ancak kabulden sonra ulaşır
    if stream is None:
        await ws.close(code=4404)   # bilinmeyen kanal (tabloda kod yok: rota bulunamadı)
        return
    try:
        async with aclosing(stream(ws.app.state.container, dict(ws.query_params))) as messages:   # kopunca abonelik kapanır
            async for message in messages:
                await ws.send_json(message)
    except WebSocketDisconnect:   # istemci ayrıldı
        return
    except AppError as exc:
        await ws.close(code=close_code(exc.code), reason=exc.code[:120])   # neden en çok 123 bayt
        return
    await ws.close()


surface = Surface("realtime", PREFIX, [router], MIDDLEWARE)
