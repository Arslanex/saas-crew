"""Bileşim kökü: süreç ömürlü istemcileri ve servisleri bir kez kurar."""
import logging
from dataclasses import dataclass

from app.features.identity import IdentityService
from app.infra.store import SessionsRepo, StoreClient, UsersRepo


@dataclass
class Container:
    identity: IdentityService


def start() -> Container:
    """Süreç girişi: kaydı bir kez yapılandırır, kapsayıcıyı kurar (yeni projede infra/telemetry configure_logging)."""
    logging.basicConfig(level=logging.INFO)
    return build()


def build() -> Container:
    store = StoreClient()
    identity = IdentityService(UsersRepo(store), SessionsRepo(store))
    return Container(   # her alan kendi satırında (kayıt dosyası: yalnız satır eklenir)
        identity=identity,
    )
