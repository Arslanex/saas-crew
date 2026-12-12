"""Her isteğe kimlik: gelen X-Request-ID korunur, yoksa üretilir; yanıta yazılır ve istek boyunca bağlama konur
(kayıt satırları ve olaylar bununla izlenir)."""
import logging

from app.core.context import bound
from app.core.ids import new_id

log = logging.getLogger(__name__)


class Middleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        given = dict(scope.get("headers") or []).get(b"x-request-id") or b""
        rid = given if 0 < len(given) <= 128 else new_id().encode()   # istemcinin değeri kayda girer: boyu sınırlı

        async def stamped(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"x-request-id", rid)]
            await send(message)

        text = rid.decode("latin-1")
        with bound(request_id=text, correlation_id=text):
            try:
                await self.app(scope, receive, stamped)
            except Exception:   # çöken istek bağlam kapanmadan kayda düşer: satır istek kimliğini taşır
                log.exception("istek hatası: %s %s", scope.get("method"), scope.get("path"))
                raise
