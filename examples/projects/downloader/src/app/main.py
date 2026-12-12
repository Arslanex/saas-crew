"""Süreç girişleri: hangi yüzeyler hangi süreçte. Küçükken tek HTTP süreci + worker; büyüyünce yüzey başına süreç.

    python -m app.main http            bütün HTTP yüzeyleri (api ...)
    python -m app.main http api        yalnız api
    python -m app.main worker          kuyruk boşalana kadar iş koşar
"""
import asyncio
import sys

from app.bootstrap import start
from app.interface import api
from app.interface.http import build as build_http

SURFACES = {   # her yüzey kendi satırında (kayıt dosyası: yalnız satır eklenir)
    "api": api.surface,
}


def http_app(names: list[str] | None = None):
    return build_http(start(), [SURFACES[n] for n in (names or list(SURFACES))])


def main(argv: list[str]) -> int:
    if argv[:1] == ["worker"]:
        from app.worker.app import drain
        print(asyncio.run(drain(start())), "iş koşuldu")
        return 0
    if argv[:1] == ["http"]:
        import uvicorn
        uvicorn.run(http_app(argv[1:] or None), host="127.0.0.1", port=8000)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
