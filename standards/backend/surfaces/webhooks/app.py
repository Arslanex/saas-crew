"""Webhook yüzeyinin tek girişi. Her sağlayıcı providers/<sağlayıcı>.py: verify(gövde, başlıklar) -> bool
(imza karşılaştırması interface/http/security/signature.valid_hmac),
event_type(yük) -> str, EVENTS = {"olay": lambda c, yük: c.<feature>.<metot>(yük)}. Ağır iş kuyruğa bırakılır."""
from fastapi import APIRouter, Depends, HTTPException, Request

from app.bootstrap import Container
from app.interface.http import Surface
from app.interface.http.deps import container

PREFIX = "/webhooks"
# ör. replay (zaman damgası penceresi), dedupe (olay kimliği): middleware/<ad>.py
MIDDLEWARE: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]
# providers/<sağlayıcı>.py modülleri
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]

router = APIRouter()


@router.post("/{provider}")
async def receive(provider: str, request: Request, c: Container = Depends(container)):
    mod = next((h for h in HANDLERS if h.__name__.rsplit(".", 1)[-1] == provider), None)
    if mod is None:
        raise HTTPException(404)
    body = await request.body()
    if not mod.verify(body, request.headers):
        raise HTTPException(401)
    payload = await request.json()
    handler = mod.EVENTS.get(mod.event_type(payload))
    if handler is not None:  # bilinmeyen olay türü sessizce kabul edilir: sağlayıcı yeniden denemesin
        await handler(c, payload)
    return {"ok": True}


surface = Surface("webhooks", PREFIX, [router], MIDDLEWARE)
