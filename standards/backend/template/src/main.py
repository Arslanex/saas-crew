"""Süreç girişleri: hangi yüzeyler hangi süreçte. Küçükken tek HTTP süreci + worker; büyüyünce yüzey başına süreç.

    python -m app.main http            bütün HTTP yüzeyleri
    python -m app.main http api        yalnız api
Worker kuyruğa bağlanınca buraya "worker" girişi eklenir: app.worker.app.handler_for(kind) ile işi koşar.
"""
import sys

from app.bootstrap import start
from app.interface import api
from app.interface.http import build as build_http

SURFACES = {   # yüzey eklenince buraya, her biri kendi satırında (kayıt dosyası: yalnız satır eklenir)
    "api": api.surface,
}


def http_app(names: list[str] | None = None):
    return build_http(start(), [SURFACES[n] for n in (names or list(SURFACES))])


def main(argv: list[str]) -> int:
    if argv[:1] == ["http"]:
        import uvicorn
        uvicorn.run(http_app(argv[1:] or None), host="127.0.0.1", port=8000, log_config=None)   # kayıt bootstrap'ta: JSON
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
