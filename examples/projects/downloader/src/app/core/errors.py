class AppError(Exception):
    """Bütün iş hatalarının tabanı; code istemciye döner."""

    def __init__(self, code: str):
        super().__init__(str(code))
        self.code = getattr(code, "value", code)


class ProviderError(Exception):
    """Dış sağlayıcı hatalarının tabanı (infra istemcileri bundan türetir); feature bunu kendi AppError'una çevirir."""

    def __init__(self, provider: str, detail: str = ""):
        super().__init__(f"{provider}: {detail}" if detail else provider)
        self.provider = provider


class Unavailable(ProviderError):
    """Sağlayıcıya ulaşılamıyor ya da zaman aşımı: yeniden denenebilir."""
