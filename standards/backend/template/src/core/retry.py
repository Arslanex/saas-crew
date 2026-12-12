"""Retry-After standardı: sağlayıcının "şu kadar sonra yeniden dene" başlığı tek yerde okunur (RFC 9110 10.2.3).

İstemci hız sınırında RateLimited(provider, retry_after=retry_after(başlık, clock.now())) yükseltir; feature tek kuralla
karar verir. Saf: saat argümanla gelir, ağ yok.
"""
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

LONGEST = 10.0**9   # saniye; daha uzun değer bu sayılır


def retry_after(value: str | None, now: datetime, cap: float | None = None) -> float | None:
    """Başlıktan bekleme süresi (saniye). Değer saniye sayısı ("120") ya da HTTP tarihidir.
    Yoksa, okunamıyorsa ya da negatifse None; geçmiş tarih 0; cap verilirse en çok cap."""
    if now.tzinfo is None:
        raise ValueError("now saat dilimsiz: core.clock UTC verir")
    text = (value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"[0-9]+", text):
        seconds = float(text)   # çok uzun sayı inf olur, aşağıda LONGEST'e iner
    else:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:   # HTTP tarihi GMT'dir; "-0000" saat dilimsiz döner
            when = when.replace(tzinfo=timezone.utc)
        seconds = max((when - now).total_seconds(), 0.0)
    return min(seconds, LONGEST if cap is None else max(float(cap), 0.0))
