# infra katmanı: dış sistemler

Bu belge `infra/` katmanını anlatır: veritabanı, nesne deposu, önbellek, e-posta ve SMS sağlayıcısı, LLM ve ödeme sağlayıcısı gibi dışarıya açılan her şeyin yaşadığı yer. Bir dış sisteme bağlanacak, depo (repo) yazacak ya da SDK kullanacak geliştirici okumalıdır. Genel resim için [overview.md](overview.md), kural kodları için [rules.md](rules.md).

## Amaç

**infra, dışarıya açılan her şeyi taşır ve iş kuralı içermez.** Bir infra paketi bir dış sistemin istemcisidir: bağlantıyı kurar, çağrıyı yapar, ham sonucu döner. "Bu sipariş iptal edilebilir mi?" sorusunun cevabı infra'da değil, `lib`'de ya da feature servisindedir.

- Yalnız `core` ve `config` import eder (B1).
- Dış sistem SDK'ları (`httpx`, `requests`, `openai`, `stripe`, `sqlalchemy`, `pymongo`…) yalnız infra'da import edilir (B4).
- Feature, worker ya da başka bir infra paketi onu kullanır; `interface` doğrudan kullanamaz (B1).

### İçine ne girer, ne girmez

| Girer | Girmez |
|---|---|
| Bağlantı, istemci, oturum, havuz | İş kuralı (rol, plan, durum geçişi, yetki) |
| Depo (repo): model alır, model döner | Hangi kayıtların birlikte kaydedileceği kararı (servis verir) |
| Model, belge şeması, göç | Başka feature'ın verisini birleştiren akış |
| Zaman aşımı, yeniden deneme, hız sınırı, token ve maliyet kaydı | Kiracının planı yetiyor mu kararı (feature'ın işi; `infra/llm` plan bilmez) |
| Sağlayıcı hatasını kendi istisnasına çevirmek | Hata kodunu HTTP durumuna çevirmek (`interface/http/errors.py`) |

## Paket türleri

`nightshift layout scaffold infra <ad> --kind ...` ile açılır. Tür verilmezse `store`, `database`, `db` ve `storage` adları profile göre veri iskeletini (SQL'de `database`, NoSQL'de `store`), başka adlar `client` iskeletini alır. `--kind telemetry` kayıt yapılandırması paketidir (yeni projede `infra/telemetry` olarak gelir; bkz. [core.md](core.md) "Kayıt").

| Tür | Ne için | Profil |
|---|---|---|
| `client` | Tek dış sisteme açılan istemci (LLM, e-posta, nesne deposu, önbellek) | her ikisi |
| `database` | İlişkisel veri katmanı: bağlantı, `UnitOfWork`, modeller, depolar, göçler | yalnız `sql` |
| `store` | Belge deposu: istemci, indeks kaydı, kiracı tabanı, belge şemaları, depolar | yalnız `nosql` |

Yanlış profilde `--kind database` ya da `--kind store` reddedilir.

### client

```text
infra/mailer/
├── __init__.py      amaç + __all__ = ["MailerClient"]
├── errors.py        (isteğe bağlı) sağlayıcıya özgü alt hatalar; core.errors ailesinden türer
├── types.py         (isteğe bağlı) dışa dönen tipler (dataclass)
├── parse.py         (isteğe bağlı) yanıttan tipe çevirme; saf fonksiyonlar
├── credentials.py   (isteğe bağlı) kimlik doğrulama: jeton, servis hesabı, imzalı istek
├── verify.py        (isteğe bağlı) gelen webhook imzasını doğrulama
└── client.py        MailerClient: sağlayıcı ucu başına bir metot, SDK kurulumu burada   zorunlu
```

#### İstemci şekli

Veri paketi (profilin `database` ya da `store` paketi; adı ne olursa olsun `repos/`, `migrations/`, `engine.py` ya da `uow.py` taşıyan paket; bunlarda şekil ve boy bakılmaz, CR bakılır) ve süreç kurulumu (`telemetry`) dışındaki her infra paketi istemcidir ve bu şekli taşır (`standards/backend/core.yaml` `client_shape`). Her dosyanın tek rolü vardır; okuyan "hata nerede, kimlik doğrulama nerede" sorusunun cevabını dosyayı açmadan bilir.

- İsteğe bağlı dosyalar `--traits` ile açılır: `nightshift layout scaffold infra mailer --traits parse,credentials`. Dosya rolün açıklamasıyla gelir. Var olan pakete rol dosyası elle eklenir. `storage` gibi veri adı taşıyan istemci `--kind client` ile açılır.
- Paket içinde içe alma tek yöndedir: `errors → types → parse → credentials → verify → client`. Soldaki sağdakini (ve `client`'ı taşıyan paket kökünü) import etmez; `if TYPE_CHECKING:` altındaki import sayılmaz.
- Hatalar core'dadır: istemci sağlayıcı yanıtını `RateLimited`, `Unavailable`, `Rejected`, `Misconfigured`'a çevirir; feature her sağlayıcı için ayrı sınıf yakalamaz. Sağlayıcıya özgü bir ayrım gerekiyorsa `errors.py`'deki sınıf bu ailenin birinden türer.
- `Retry-After` başlığı `core.retry.retry_after(başlık, clock.now())` ile okunur ([core.md](core.md#retry-after-retry)); her istemcide yeniden yazılmaz.
- Ortak teknik parça (hata ailesi, Retry-After) başka bir infra paketinden alınmaz, core'dan gelir.
- `verify.py`'deki imza hatası gelen isteğe aittir; sağlayıcı hatası sayılmaz.
- Eski projede istemci iskeleti `core/retry.py` yoksa onu da yazar; `core/errors.py`'de `ProviderError` yoksa not düşer.

Denetim şimdilik uyarıdır: A4 (şekil ve yön; eşlemeli yerleşimde bakılmaz), SZ (200 kod satırı), CR (sağlayıcı hatası, Retry-After, tekrar eden yardımcı); ayrıntı [rules.md](rules.md).

### database (SQL profili)

```text
infra/database/
├── __init__.py     __all__ = ["UnitOfWork", "make_engine", "rls_problems"]
├── engine.py       bağlantı (URL ortamdan gelir)                       zorunlu
├── uow.py          UnitOfWork: tek işlem sınırı, depolar tipli alanlar zorunlu
├── rls.py          rls_problems(): RLS ön koşulları (rol, FORCE, kiracı sütunu)
├── base.py         tablo tabanı (declarative base), ortak sütunlar
├── notify.py       (isteğe bağlı) pg-notify: canlı bildirim, worker uyandırma
├── models/<ad>.py  tablolar
├── repos/<ad>.py   depolar (outbox.py dahil)
└── migrations/     alembic env.py + versions/<sıra>_<feature>_<ne>.py
```

Bu paket yalnız şu dosyaları taşır (A4): `__init__.py`, `engine.py`, `uow.py`, `rls.py`, `base.py`, `notify.py`, `models/*.py`, `repos/*.py`, `migrations/*.py`, `migrations/versions/*.py`. `engine.py` ya da `uow.py` yoksa "zorunlu dosya yok" (A4) çıkar. Projenin kökündeki `alembic.ini` bu klasöre işaret eder.

### store (NoSQL profili)

```text
infra/store/
├── __init__.py     amaç + __all__
├── client.py       bağlantı                                          zorunlu
├── indexes.py      bütün indeksler tek kayıt (göç yerine)            zorunlu
├── tenant.py       TenantRepo: her sorguya kiracı anahtarını ekler   zorunlu
├── outbox.py       (isteğe bağlı) olay kutusu
├── leases.py       (isteğe bağlı) iş kirası: koşullu güncellemeyle kuyruk
├── collections/<ad>.py   belge şemaları
└── repos/<ad>.py         depolar
```

Bu profilde `migrations/`, `alembic/` ve `infra/**/models/` yasaktır (A4).

## Adlandırma

- Paket adı dış sistemi söyler: `llm`, `objects`, `mail`, `cache`. `helpers`, `utils`, `manager` gibi torba adlar ve `*_service`, `*_helper` gibi kalıplar yasaktır (A2); `check` klasör adında yalnız yasak klasör listesine bakar, `scaffold` ise bu adlardaki paketi baştan reddeder.
- İstemci sınıfı `XClient`, depo sınıfı `XRepo`. C4 yalnız adı `Repo` ile biten sınıflara bakar; `repos/` içindeki başka adlı sınıf denetlenmez (sınır: depo olduğunu adı belirler).
- `__init__.py` ilk satırda tek cümlelik amaç yazar ve `__all__` ile dışa açık yüzeyi listeler; başka paketler yalnız bunları kullanır (D1, D2).
- Her infra paketini bir feature, worker ya da başka bir infra paketi kullanmalıdır (B5).

## SDK hapsi (B4)

Üçüncü taraf paket yalnız izinli yollarda import edilir:

| Paket | Nerede import edilebilir |
|---|---|
| `httpx`, `requests`, `aiohttp`, `openai`, `anthropic`, `stripe`, `sendgrid`, `postmarker`, `resend`, `twilio` | `infra` |
| `redis` | `infra` (her iki profilde) |
| `boto3` | `infra` (NoSQL profili) |
| `sqlalchemy`, `asyncpg`, `psycopg`, `alembic` | yalnız `infra/database` (SQL profili) |
| `pymongo`, `motor`, `beanie` | yalnız `infra/store` (NoSQL profili) |

Projeye özgü ek hapis `architecture.yaml` içinde `confine: {paket: [yol, ...]}` ile yazılır. Kaynak: `standards/backend/core.yaml` `confine` ve profil dosyaları.

✗ Servis içinde SDK:

```python
# features/notifications/service.py
import sendgrid                              # ✗ B4: yalnız infra'da
```

✓ İstemci infra'da, servis onu kurucudan alır:

```python
# infra/mail/client.py
import sendgrid

class MailClient:
    def __init__(self, api_key: str) -> None:
        self._sg = sendgrid.SendGridAPIClient(api_key)

    async def send(self, to: str, subject: str, body: str) -> None: ...

# features/notifications/service.py
from app.infra.mail import MailClient

class NotificationsService:
    def __init__(self, mail: MailClient) -> None:
        self.mail = mail
```

## Nesne ömrü (C6)

`infra` ve `features` içinde modül düzeyinde istemci kurulmaz, `global` durum ve singleton yoktur. Süreç ömürlü nesneyi `bootstrap.py` bir kez kurar; sınıf onu kurucudan alır. Saf fonksiyonda `@cache` serbesttir. Modül düzeyinde `logger = logging.getLogger(__name__)` istemci sayılmaz.

✗

```python
# infra/store/client.py
import pymongo

client = pymongo.MongoClient()               # ✗ C6: modül düzeyinde istemci

def bump():
    global _n                                # ✗ C6: global durum
```

✓

```python
# infra/store/client.py
import pymongo

class StoreClient:
    def __init__(self, url: str) -> None:
        self._client = pymongo.MongoClient(url)

# bootstrap.py
store = StoreClient(settings.database_url)
```

Denetim, SDK'dan import edilen bir adla kurulan ve adı `Client`, `Pool`, `Redis`, `Session`, `Connection`, `Stripe`, `OpenAI`, `Anthropic` ile biten (ya da `create_engine`, `connect`, `from_url`, `sessionmaker` olan) modül düzeyi atamayı yakalar.

## Depo (repo) sözleşmesi (C4)

Depo `infra/<veri>/repos/<ad>.py` içinde yaşar. Sözleşme:

- Sınıf adı `*Repo` ile biter.
- **Model alır, model döner.** `dict`, `Any`, `object`, `Mapping`, `**kwargs`, `*args` yok; açık metotların bütün parametre ve dönüş tipleri yazılıdır.
- `add`, `save`, `insert`, `upsert` (ve `add_…` gibi ön ekli adlar) **tek bir model** alır; modeli servis kurar, depo yalnız kaydeder.
- Kısmi güncelleme adıyla yazılır: `set_status(order_id, status)`. Bu ad yazma listesinde olmadığı için düz değer alabilir.
- Alt çizgiyle başlayan metotlar ve sınıflar denetlenmez.
- NoSQL'de taban depo (`tenant.py`) her sorguya kiracı anahtarını ekler; servis kiracı süzgecini elle yazmaz.

✗

```python
class OrdersRepo:
    async def add(self, total: int, owner: str) -> dict: ...           # ✗ C4: model değil, dict döner
    async def find(self, q: str) -> dict | None: ...                   # ✗ C4
    async def patch(self, order_id: str, **fields) -> None: ...        # ✗ C4: **kwargs
```

✓

```python
class OrdersRepo:
    def __init__(self, session) -> None:
        self.session = session

    def add(self, order: Order) -> Order: ...                          # servis Order'ı kurar
    def get(self, order_id: str) -> Order | None: ...
    def set_status(self, order_id: str, status: str) -> None: ...      # kısmi güncelleme adıyla
```

Model (`infra/database/models/<ad>.py` ya da `infra/store/collections/<ad>.py`) yalnız kalıcılık modelidir; ayrı bir domain modeli katmanı yoktur. Model servisten dışarı çıkmaz ve lib'e girmez; sınırın ayrıntısı [features.md](features.md#model-sınırı)'de.

## UnitOfWork (SQL)

`UnitOfWork` tek işlem sınırıdır: depolar aynı oturumu paylaşır ve commit orada yapılır.

- Depolar `UnitOfWork`'ün **tipli alanlarıdır**: `self.orders: OrdersRepo = OrdersRepo(self.session)`. Tipsiz alan akış analizinde görünmez; `nightshift layout verify` `uow.orders.add(...)` çağrısını bu tiplerden çözer.
- Kullanım: `with UnitOfWork(...) as uow:` → `uow.orders.add(...)` → `uow.commit()`.
- Kiracı her transaction başında `set_config('app.tenant_id', :t, true)` ile kurulur; değer transaction bitince düşer. Oturum düzeyi `SET app.…` ve `set_config(..., false)` yasaktır (C1). Ayrıntı: [tenancy.md](tenancy.md).
- **Yavaş dış çağrı sırasında transaction açık tutulmaz** (öneri, denetlenmez): kilit → yükle (UoW-1) → dış çağrı → kaydet (UoW-2).
- `rls.py` içindeki `rls_problems(conn)` bağlanan rolün RLS'yi aşıp aşmadığını katalogdan denetler; bütünleşik testte boş liste dönmelidir. Ayrıntı: [tenancy.md](tenancy.md).

## Göç (SQL)

- Göçler yalnız `infra/database/migrations/versions/` içindedir; dosya adı `<sıra>_<feature>_<ne>.py` (örneğin `0007_orders_add_status.py`). Göç, modeli değiştiren görevin içinde yazılır.
- Bir göç yalnız tek feature'ın tablolarına dokunur (sahiplik `architecture.yaml` `owns`). İki feature'ı etkileyen değişiklik iki göçtür.
- `downgrade` yazılır; yoksa ya da boşsa MG uyarısı çıkar. Geri alınamayan göç nedenini `raise NotImplementedError("...")` ile yazar. RLS açan göçte her tablo için `FORCE ROW LEVEL SECURITY` de bulunmalıdır, yoksa MG uyarısı çıkar.
- Sütun silmek ya da yeniden adlandırmak iki sürümde yapılır: önce kod eski ve yeni ile çalışır, sonraki sürümde eski kaldırılır.
- Veri göçü (satırları dönüştürmek) şema göçünden ayrıdır; büyük tabloda worker işiyle parça parça yapılır.

## Yüzeyin dış sisteme ihtiyacı

Bir ara katman ya da uç (`interface/*`) dış sisteme gitmek zorunda kalırsa (jeton ya da belge doğrulama, imza kontrolü, hız sınırı sayacı) `infra`'yı doğrudan import edemez (B1). Kalıp hep aynıdır:

```text
infra/<sağlayıcı>          belgeyi doğrular, ham sonucu döner (iş kuralı yok)
features/<ad>/service.py   XService.authenticate(token) -> kimlik (*Out) ya da hata kodu; kural burada (rol, durum)
bootstrap.py               servisi bir kez kurar, yüzeye verir
interface/<yüzey>/deps.py  (api, admin) yalnız servisi çağırır (Depends); hata kodunu tek tablodan HTTP durumuna çevirir
```

Paketi yalnız `bootstrap` kurup yüzeye verirse B5 hatası çıkar: sağlayıcı iş kuralını atlayıp yüzeye sızmıştır. `deps.py` ortak kayıt dosyasıdır; her yüzey görevi kendi bağımlılığını sona ekler, var olan satırı değiştirmez. Hangi feature: kimliğin sahibi olan (kişiler, hesaplar); yoksa küçük bir `features/auth` açılır. Kimlik doğrulamanın dalları (geçersiz, süresi dolmuş, askıda) o servisin akışında yazılır ve testlenir; her uç tekrar yazmaz.

✗ Ara katmanda doğrudan jeton kütüphanesi:

```python
# interface/api/middleware/session.py
from app.infra.jwt import verify              # ✗ B1: interface -> infra
```

✓ Ara katman servisi çağırır:

```python
# interface/api/deps.py (yüzeyin bağımlılığı; çekirdek feature bilmez)
async def caller(request: Request, c: Container = Depends(container)) -> Actor:
    token = bearer(request.headers.get("authorization"))   # interface/http/security/bearer.py
    actor = await c.identity.authenticate(token)         # kural servisin: askıda hesap, süresi dolmuş jeton
    return Actor(id=actor.id, tenant_id=actor.tenant_id, roles=frozenset(actor.roles))
```

## Önemli dış sistemler için tarifler

Bu tarifler standardın önerdiği tek yoldur; sapmak `arch/decisions.yaml`'a yazılan bir karardır.

- **LLM** (`infra/llm`): model seçimi, zaman aşımı, yeniden deneme, hız sınırı ve token/maliyet kaydı (feature, model, token, maliyet, kiracı) istemcinin işidir. Kiracının kullanım hakkı (plan) iş kuralıdır: sahibi feature çağrıdan önce hakkı ayırır, sonra gerçek maliyeti düşer; `infra/llm` plan bilmez. lib motoru LLM'i yalnız kendi portundan görür ve çağrı transaction dışında yapılır.
- **Önbellek** (`infra/cache`): yalnız feature servisi kullanır; lib bilmez. Anahtar sahibin adıyla başlar (`orders:{id}`); her anahtarın süre sınırı (TTL) vardır; önbellek doğruluk kaynağı değildir (yazma önce veritabanına, sonra anahtar silinir).
- **E-posta, SMS, push** (`infra/<sağlayıcı>`): gönderim her zaman worker işidir (outbox'tan); transaction içinde dış çağrı yapılmaz.
- **Dosya yükleme** (`infra/objects`): dosya uygulama sürecinden geçmez; istemci imzalı adres üretir, istemci doğrudan depoya yükler.

LLM kullanımı, önbellek, dosya yükleme ve bildirim kalıplarının tamamı [saas-patterns.md](saas-patterns.md)'de.

## İlgili kural kodları

| Kod | Konu | Tür |
|---|---|---|
| B1 | infra yalnız `core`, `config` import eder; interface infra'yı import edemez | hata |
| B4 | SDK hapsi | hata |
| B5 | Kullanıcısı olmayan infra paketi (uyarı); yalnız `bootstrap` kullanıyorsa hata | uyarı/hata |
| C4 | Depo model alır, model döner | hata |
| C6 | Modül düzeyinde istemci, `global`, singleton yok | hata |
| A4 | Profil şekli: `infra/database` ve `infra/store` kapalı dosya kümesi; istemci şekli (uyarı) | hata/uyarı |
| SZ | İstemci modülü 200 kod satırını aştı | uyarı |
| CR | Sağlayıcı hatası core.errors'tan türemiyor; Retry-After elle ayrıştırılıyor; iki pakette aynı yardımcı | uyarı |
| C1 | SQL'de oturum düzeyi `SET app.…` yok | hata |
| MG | Göçte `downgrade` yok ya da RLS'te `FORCE` yok | uyarı |
| D0–D2 | `__init__.py`: sözdizimi, amaç, `__all__` | hata |

Her birinin ✗/✓ örneği [rules.md](rules.md)'de.
