"""İsteği ya da işi başlatan kimlik: yüzeyin deps.py'sindeki caller bağımlılığı (kimlik feature'ının servisiyle) kurar, servisler bağlam olarak alır."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Actor:
    id: str
    tenant_id: str | None = None          # tek kiracılı projede her zaman None (karar: arch/decisions.yaml)
    roles: frozenset[str] = field(default_factory=frozenset)

    def has(self, role: str) -> bool:
        return role in self.roles

    @classmethod
    def system(cls, tenant_id: str | None = None) -> "Actor":
        """İnsan olmayan başlatıcı (zamanlanmış iş, olay tüketicisi, göç). Kiracılı iş kiracıyı açıkça verir;
        kiracısız sistem aktörü kiracı verisine dokunamaz (RLS boş kiracıyı hiçbir satırla eşlemez)."""
        return cls(id="system", tenant_id=tenant_id, roles=frozenset({"system"}))
