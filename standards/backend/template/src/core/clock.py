"""Zaman standardı: saat nereden gelir, zaman nasıl tutulur ve nasıl yazılır.
- Servisler ve depolar zamanı Clock'tan alır (bootstrap SystemClock kurar, testler sabit saat verir); datetime.now çağrılmaz.
- Zaman her zaman saat dilimi farkındadır ve UTC tutulur; yerel saat yalnız gösterimde (ayar: iş saat dilimi config'te).
- Dışa ISO 8601, "Z" ile yazılır (2026-01-15T09:30:00Z); okurken farksız zaman reddedilir."""
from datetime import datetime, timezone
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


def to_iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("saat dilimi olmayan zaman yazılmaz")
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def from_iso(text: str) -> datetime:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"saat dilimi olmayan zaman: {text}")
    return moment.astimezone(timezone.utc)
