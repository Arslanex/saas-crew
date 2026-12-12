"""Bileşim kökü: süreç ömürlü istemcileri ve servisleri bir kez kurar; arayüz ve worker yalnız bunu kullanır."""
from dataclasses import dataclass
from typing import ClassVar

from app.config.settings import Settings
from app.infra.telemetry import configure_logging


@dataclass
class Container:
    settings: Settings
    # Yokluğu trafiği durdurmayan bağımlılıklar (ör. "email"): /health/ready raporlar ama 503 vermez; kullanan iş
    # bağımlılık yokken kendi hatasını döner ya da işi kuyrukta bekletir. Veritabanı her zaman kritiktir.
    OPTIONAL: ClassVar[frozenset[str]] = frozenset()

    async def ready(self) -> dict[str, bool]:
        """Hazırlık denetimi (/health/ready): her dış bağımlılık için ad -> ulaşılabilir mi. Kısa zaman aşımıyla;
        ör. "database": await self.db_ping(). İstemci eklendikçe buraya satır eklenir."""
        return {}


def start() -> Container:
    """Süreç girişi (main): ayarları ortamdan bir kez yükler, kaydı yapılandırır, kapsayıcıyı kurar."""
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    return build(settings)


def build(settings: Settings | None = None) -> Container:
    settings = settings or Settings()
    return Container(   # her alan kendi satırında (kayıt dosyası: yalnız satır eklenir)
        settings=settings,
    )
