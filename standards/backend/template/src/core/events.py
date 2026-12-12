"""Feature'lar arası olay zarfı: yayımlayan servis aynı transaction'da outbox'a yazar, worker okur, dinleyenin runner'ına verir."""
from dataclasses import dataclass, field
from datetime import datetime

from app.core.context import current
from app.core.ids import new_id

Scalar = str | int | float | bool | None


@dataclass(frozen=True)
class Event:
    type: str                                   # "<sahip feature>.<geçmiş zaman>": payments.paid
    occurred_at: datetime                       # yayımlayanın saati (servis verir; lib değil)
    payload: dict[str, Scalar] = field(default_factory=dict)   # yalnız kimlik ve düz değer; model değil
    tenant_id: str | None = None                # kiracılı olayda zorunlu: tüketici aynı kiracıyla koşar
    version: int = 1                            # payload'dan alan çıkınca ya da anlamı değişince artar
    correlation_id: str | None = field(default_factory=lambda: current().correlation_id)   # zincirin ilk isteği
    causation_id: str | None = field(default_factory=lambda: current().causation_id or current().request_id)  # doğuran olay ya da istek
    id: str = field(default_factory=new_id)    # tüketici bununla tekrarı tanır (UUIDv7)
