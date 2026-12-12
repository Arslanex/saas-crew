"""Ayarlar: ortam değişkeni yalnız burada okunur (alan adı = değişkenin küçük harfli hâli; varsayılansız alan zorunlu).
Ayrıntı: docs/backend/core.md "config"."""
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
            if env.get(key, "") != "":   # boş değer yok sayılır: compose ${X} tanımsızsa boş gelir
                values[f.name] = env[key]
            elif f.default is MISSING and f.default_factory is MISSING:
                missing.append(key)
        if missing:
            raise SettingsError("eksik ortam değişkenleri: " + ", ".join(missing))
        return cls(**values)
