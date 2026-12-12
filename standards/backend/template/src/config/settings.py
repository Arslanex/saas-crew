"""Ayarlar: ortam değişkeni yalnız burada okunur. bootstrap.start açılışta bir kez yükler; eksik zorunlu değişkenlerin
hepsi tek hatada listelenir. Alan adı ortam değişkeninin küçük harfli hâlidir (database_url <- DATABASE_URL);
varsayılanı olmayan alan zorunludur. Değer metin gelir: sayı ya da liste gerekiyorsa __post_init__'te çevrilir
(frozen: object.__setattr__(self, "rate", float(self.rate)))."""
import os
from collections.abc import Mapping
from dataclasses import MISSING, dataclass, fields


class SettingsError(Exception):
    pass


@dataclass(frozen=True, kw_only=True)   # alan sırası serbest: zorunlu alan varsayılanlıdan sonra gelebilir
class Settings:
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        values, missing = {}, []
        for f in fields(cls):
            key = f.name.upper()
            if key in env:
                values[f.name] = env[key]
            elif f.default is MISSING and f.default_factory is MISSING:
                missing.append(key)
        if missing:
            raise SettingsError("eksik ortam değişkenleri: " + ", ".join(missing))
        return cls(**values)
