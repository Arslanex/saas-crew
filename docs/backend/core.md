# core ve config katmanları

Bu belge backend standardının en alttaki iki katmanını anlatır: her katmanın kullandığı genel teknik tipleri taşıyan `core/` ve ayarları taşıyan `config/`. Bir tipi nereye koyacağından emin olmayan ya da "iki feature bunu kullanıyor, `core`'a mı taşıyayım?" diye soran geliştirici okumalıdır. Genel resim için [overview.md](overview.md), kural kodları için [rules.md](rules.md).

## core: amaç

`core/` projenin **küçük teknik standartlarının** yeridir: hatanın, aktörün, olayın ve istek bağlamının şekli; zamanın nasıl tutulup yazıldığı; kimliğin nasıl üretildiği. İş kavramı değildir. Giriş ölçütü (beş şart), ihtiyaç doğunca eklenen modüller ve core'a girmeyenlerin yeri: [standards/backend/README.md](../../standards/backend/README.md) "core: ne girer, ne girmez". Beş şartı sağlayan bir standart orada listelenmese de core'a girer. `core` hiçbir katmanı import etmez (B1); bütün katmanlar onu import edebilir.

### İçine ne girer, ne girmez

| Girer | Girmez |
|---|---|
| Hata tabanı (`AppError`) | Bir feature'a özgü hata kodu (`OrdersErrorCode`: feature'ın `errors.py`'sinde) |
| Aktör (`Actor`): kim çağırıyor | Kullanıcı kaydı, hesap modeli (kimlik feature'ının işi) |
| Olay zarfı (`Event`) | Belirli bir olayın payload'ı (sahip feature'ın `schema.py`'sinde) |
| Genel teknik tip: kimlik, sayfa (`Page`, `PageRequest`) | Fiyat, iade, plan gibi iş kavramları (`lib`) |
| Zaman standardı (`Clock`, UTC, ISO "Z") | İş saat dilimi, sınırlar (`config`) |
| Kimlik üretimi (`new_id`, UUIDv7) | Gizli değer ve jeton üretimi (feature ya da infra) |
| İstek ve iş bağlamı (`context`) | Kayıt yapılandırması (`infra/telemetry`) |

Bir iş kavramı sırf iki feature kullanıyor diye `core`'a taşınmaz. İki ayrı alanın `lib` paketi aynı kavrama ihtiyaç duyuyorsa her paket kavramı kendi dilinde tanımlar ve feature çevirir; kavram gerçekten tek alanınsa iki paket birleşir. Hangisi olduğu kullanıcının verdiği mimari karardır (`arch/decisions.yaml`). Bu denetimi makine yapmaz; reviewer diff'te arar.

## Dosya düzeni

`core/` için standart dosya kümesi tanımlı değildir (A3 uygulanmaz), ama ad kuralları (A2) geçerlidir. İskeletle gelenler (`standards/backend/template/src/core/`):

```text
core/
├── __init__.py      tek cümlelik amaç
├── errors.py        AppError (iş hatası tabanı, code taşır) + ProviderError ailesi
├── actor.py         Actor(id, tenant_id, roles), Actor.system(): isteği ya da işi başlatan kimlik
├── events.py        Event: feature'lar arası olay zarfı (id: new_id)
├── clock.py         zaman standardı: Clock, SystemClock, to_iso, from_iso
├── ids.py           new_id(): zaman sıralı UUIDv7
├── retry.py         retry_after(): Retry-After başlığından bekleme süresi
└── context.py       Context, current(), bound(...): istek ve iş bağlamı
```

Dosya adı olarak `core.py`, `auth.py`, `security.py` kullanılamaz (A2, "kategori adı"); `utils.py`, `common.py` gibi torba adlar da yasaktır.

## Sözleşmeler

### AppError

```python
class AppError(Exception):
    def __init__(self, code: str):
        super().__init__(str(code))
        self.code = getattr(code, "value", code)
```

Her feature kendi hata sınıfını bundan türetir ve kodu bir `Enum` ile verir: `raise OrdersError(Code.not_found)`. `code` istemciye döner; hata kodunun HTTP durumuna çevrilmesi `interface/http/errors.py` `STATUS` tablosunun işidir (bkz. [interface.md](interface.md)). `AppError` HTTP durumu taşımaz.

### Actor

```python
@dataclass(frozen=True)
class Actor:
    id: str
    tenant_id: str | None = None          # tek kiracılı projede her zaman None
    roles: frozenset[str] = field(default_factory=frozenset)

    def has(self, role: str) -> bool: ...
    @classmethod
    def system(cls, tenant_id: str | None = None) -> "Actor": ...   # id="system", roles={"system"}
```

- Aktör isteği ya da işi başlatan kimliktir. Kimliğin sahibi olan feature'ın `caller` bağımlılığı (yüzeyin `deps.py`'si, ör. `interface/api/deps.py`) aktörü kurar; servisler onu bağlam olarak alır.
- İnsan olmayan başlatıcı (zamanlanmış iş, olay tüketicisi, göç) için `Actor.system(tenant_id)` kullanılır. Kiracılı veriye dokunan iş kiracıyı açıkça verir; kiracısız sistem aktörü kiracı verisi göremez.
- `Actor`'a alan eklemek (örneğin `scopes`) mimari karardır; `arch/decisions.yaml`'a yazılır.
- Kiracının istekten değil aktörden geldiği ve veri katmanında zorlandığı: [tenancy.md](tenancy.md).

### Sağlayıcı hata ailesi

`ProviderError(provider, detail)` dış sağlayıcı hatalarının tabanıdır; infra istemcileri alt sınıfları fırlatır: `RateLimited` (`retry_after` saniye), `Unavailable` (yeniden denenebilir), `Rejected` (yeniden denemek düzeltmez), `Misconfigured` (anahtar ya da adres eksik). Feature bunları kendi `AppError`'una çevirir; `ProviderError` istemciye dönmez.

### Zaman (clock)

Servisler ve depolar zamanı constructor'dan aldıkları `Clock`'tan alır (`self.clock.now()`); `bootstrap` `SystemClock()` kurar, testler sabit saatli bir sınıf verir. Zaman her zaman saat dilimi farkındadır ve UTC tutulur; dışa `to_iso` ile `2026-01-15T09:30:00Z` yazılır, `from_iso` farksız zamanı reddeder. `core/clock.py` varken başka katmanda `datetime.now()` CR uyarısıdır.

### Kimlik (ids)

`new_id()` zaman sıralı UUIDv7 üretir (RFC 9562): indekste yan yana düşer; sıra milisaniye çözünürlüğündedir. Model varsayılanları, depolar ve olay zarfı bunu kullanır; `core/ids.py` varken başka yerde `uuid4()` çağrısı ya da `default_factory=uuid4` gibi model varsayılanı CR uyarısıdır.

### Retry-After (retry)

`retry_after(değer, now, cap=None)` sağlayıcının `Retry-After` başlığını saniyeye çevirir (RFC 9110): sayı (`"120"`) ya da HTTP tarihi. Boş, okunamayan, negatif ya da ondalıklı değer `None`, geçmiş tarih `0` döner; `cap` üst sınırdır (yoksa 10⁹ saniye). `now` saat dilimsizse `ValueError`. Saf fonksiyondur, saat argümanla gelir. Bir infra istemcisi hız sınırında `RateLimited(provider, retry_after=retry_after(başlık, clock.now()))` yükseltir; ayrıştırıcı her istemcide yeniden yazılmaz ([infra.md](infra.md#client) "İstemci şekli"). Eski projede ilk istemci iskeleti (`layout scaffold infra <ad>`) dosyayı `core/`'a kopyalar.

### Bağlam (context)

`bound(request_id=..., actor_id=...)` bloğu boyunca bağlamı kurar ve sonunda geri alır; `current()` okur. HTTP `request_id` ara katmanı istek kimliğini ve correlation'ı yazar ve çöken isteği bağlam kapanmadan kaydeder. Worker işi koşarken aynısını `bound(...)` ile yapmalıdır (iskelet şimdilik yalnız HTTP'de yazar). Kayıt filtresi (`infra/telemetry`) her satıra bunları ekler; `Event` `correlation_id` ve `causation_id` varsayılanını bağlamdan alır. Eşzamanlı istekler birbirinin bağlamını görmez (contextvars).

### Event

`core/events.py` feature'lar arası olay zarfıdır: `type`, `occurred_at`, `payload`, `tenant_id`, `version`, `correlation_id`, `causation_id`, `id`. `payload` yalnız kimlik ve düz değer taşır; model taşımaz. Olay adı `<sahip feature>.<geçmiş zaman>` biçimindedir (`payments.paid`). Yayımlama, teslim ve yeniden deneme kuralları [events.md](events.md)'de.

## config

`config/` ayarları taşır; iskelette `config/settings.py` içinde `Settings` ve `Settings.from_env()` bulunur. Alan adı ortam değişkeninin küçük harfli hâlidir (`database_url` ← `DATABASE_URL`); varsayılanı olmayan alan zorunludur. `bootstrap.start()` açılışta bir kez yükler: eksik zorunlu değişkenlerin hepsi tek `SettingsError`'da listelenir, süreç yarım açılmaz. Değer metin gelir; sayı ya da liste gerekiyorsa `__post_init__`'te çevrilir.

```text
config/
├── __init__.py      "Ayarlar: ortamdan okunan değerler; yalnız core import eder."
└── settings.py      Settings
```

Kurallar:

- `config` yalnız `core` import eder (B1).
- Ortamdan okuma burada yapılır. Başka katman `os.environ` okumaz: `lib`'de bu L1 hatasıdır; feature, infra, interface ve worker'da CR uyarısıdır (`bootstrap.py` ve `main.py` hariç).
- Değerler `.env`'den gelir; gizli değer koda yazılmaz (reviewer denetler).
- Bağlantı havuzu boyutu, sorgu zaman aşımı, `WORKER_CONCURRENCY`, model adları ve fiyatlar gibi çalışma ayarları buradadır; `infra` ve `worker` bunları okur.
- `Settings` nesnesini `bootstrap.start()` ortamdan bir kez yükler ve `build(settings)`'e verir; katmanlar onu kurucudan alır. Testler `build(Settings(...))` ile ortamsız kurar.

## Kayıt (infra/telemetry)

Yeni backend projesi `infra/telemetry` paketiyle gelir: `configure_logging(level)` her satırı tek JSON olarak yazar (zaman UTC "Z", düzey, kaydedici, ileti, bağlamdaki istek ve correlation kimliği, istisnada iz). `bootstrap.start()` onu süreç başında bir kez çağırır; paketi yalnız bootstrap kullanır, bu yüzden B5 onu hata saymaz (`core.yaml` `process_setup`). Kayıt yazmak her yerde `logging.getLogger(__name__)` ile yapılır. `main.py` uvicorn'u `log_config=None` ile başlatır: uvicorn'un kendi satırları da JSON'a akar.

Var olan projeye geçiş:
1. `nightshift layout scaffold infra telemetry --kind telemetry` (yoksa `core/context.py`'yi de yazar).
2. `bootstrap`'ta süreç başında bir kez `configure_logging(settings.log_level)`; uvicorn'a `log_config=None`.
3. Saat ve kimlik standardı için `standards/backend/template/src/core/clock.py` ve `ids.py` `core/`'a kopyalanır; o andan sonra doğrudan `datetime.now` ve `uuid4` CR uyarısı verir, taşıma görev olarak planlanır.

## Örnekler

✗ `core`'a iş kavramı taşımak ve bir katmanı import etmek:

```python
# core/pricing.py
from app.features.billing import BillingService      # ✗ B1: core hiçbir katmanı import etmez

class Price: ...                                      # ✗ fiyat iş kavramıdır: lib'de durur (inceleme)
```

✓ Genel teknik tip `core`'da, iş kavramı `lib`'de:

```python
# core/errors.py
class AppError(Exception): ...

# lib/pricing/types.py  — fiyat bir iş kavramıdır
class Price(BaseModel): ...
```

✗ Ortamı doğrudan okumak:

```python
# lib/pricing/engine.py
import os
RATE = float(os.environ["RATE"])        # ✗ L1 (ortam)
```

✓ Ayarı `config`'ten alıp argümanla vermek:

```python
# config/settings.py
@dataclass(frozen=True, kw_only=True)
class Settings:
    rate: float = 1.0        # RATE (from_env metin verir)

    def __post_init__(self):
        object.__setattr__(self, "rate", float(self.rate))

# features/billing/service.py
price = quote(items, rate=self.settings.rate)    # lib'e değer argümanla gider
```

## İlgili kural kodları

| Kod | Konu |
|---|---|
| B1 | `core` hiçbir katmanı, `config` yalnız `core`'u import eder |
| A1 | Kökte yalnız `__init__.py`, `bootstrap.py`, `main.py` durur |
| A2 | Yasak ad ve kategori adı |
| L1 | `lib`'de ortam okunmaz |
| CR | config dışında ortam okuma, core varken doğrudan saat ve `uuid4`, kayıt yapılandırması yok (uyarı) |

Hepsinin ayrıntısı [rules.md](rules.md)'de.
