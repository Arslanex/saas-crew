"""İşleyicilere süreç ömürlü container'ı verir (FastAPI Depends). Yalnız teknik: feature bilen koşul (oturum, rol, kota)
yüzeyin kendi deps.py'sindedir; çekirdek feature import etmez (nightshift layout B2)."""
from fastapi import Request

from app.bootstrap import Container


def container(request: Request) -> Container:
    return request.app.state.container
