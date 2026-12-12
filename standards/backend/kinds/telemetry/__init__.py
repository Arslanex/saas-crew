"""Kayıt yapılandırması: süreç başında bir kez (bootstrap.start). Kayıt yazmak her yerde dilin kendi aracıyla:
log = logging.getLogger(__name__); sarmalayıcı yazılmaz. Hata izleme ve telemetri gönderimi de bu pakete eklenir."""
from .logs import configure_logging

__all__ = ["configure_logging"]
