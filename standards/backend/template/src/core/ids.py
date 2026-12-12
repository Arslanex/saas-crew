"""Kimlik standardı: zaman sıralı UUIDv7 (RFC 9562). Modellerin varsayılanı, depolar ve olaylar kimliği buradan alır;
uuid4 çağrılmaz. Sıralı kimlik indekste yan yana düşer; sıra milisaniye çözünürlüğündedir (aynı milisaniye içinde rastgele)."""
import os
import time
from uuid import UUID


def new_id() -> str:
    ms = time.time_ns() // 1_000_000 & (1 << 48) - 1
    rand = int.from_bytes(os.urandom(10), "big")
    value = ms << 80 | 0x7 << 76 | (rand >> 62 & 0xFFF) << 64 | 0b10 << 62 | rand & (1 << 62) - 1
    return str(UUID(int=value))
