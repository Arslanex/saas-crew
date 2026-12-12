"""İstek ve iş bağlamı (contextvars): HTTP istek kimliği ara katmanı yazar (worker işi koşarken bound(...) ile yazmalı);
kayıt filtresi ve olay zarfı (correlation_id, causation_id varsayılanı) okur.
Eşzamanlı istekler birbirinin bağlamını görmez; değer bloğun sonunda geri alınır."""
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Context:
    request_id: str | None = None
    correlation_id: str | None = None     # zincirin ilk isteği
    causation_id: str | None = None       # bu işi doğuran istek ya da olay
    actor_id: str | None = None
    tenant_id: str | None = None


_current: ContextVar[Context] = ContextVar("context", default=Context())


def current() -> Context:
    return _current.get()


@contextmanager
def bound(**values: str | None) -> Iterator[Context]:
    token = _current.set(replace(_current.get(), **values))
    try:
        yield _current.get()
    finally:
        _current.reset(token)
