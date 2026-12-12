class AppError(Exception):
    """Bütün iş hatalarının tabanı. code istemciye döner; feature hataları bundan türer: raise XError(Code.y)."""

    def __init__(self, code: str):
        super().__init__(str(code))
        self.code = getattr(code, "value", code)


class ProviderError(Exception):
    """Dış sağlayıcı hatalarının tabanı (infra istemcileri bundan türetir); feature bunu kendi AppError'una çevirir."""

    def __init__(self, provider: str, detail: str = ""):
        super().__init__(f"{provider}: {detail}" if detail else provider)
        self.provider = provider


class RateLimited(ProviderError):
    """Sağlayıcı hız sınırı; retry_after saniye (bilinmiyorsa None)."""

    def __init__(self, provider: str, retry_after: float | None = None, detail: str = ""):
        super().__init__(provider, detail)
        self.retry_after = retry_after


class Unavailable(ProviderError):
    """Sağlayıcıya ulaşılamıyor ya da zaman aşımı: yeniden denenebilir."""


class Rejected(ProviderError):
    """Sağlayıcı isteği reddetti (geçersiz girdi, yetki): yeniden denemek düzeltmez."""


class Misconfigured(ProviderError):
    """Sağlayıcı yapılandırması eksik ya da yanlış (anahtar yok, adres yanlış): açılışta ya da ilk çağrıda görülür."""
