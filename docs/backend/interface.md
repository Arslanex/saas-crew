# interface ve worker: giriş yüzeyleri

Bu belge sistemin dış dünyaya açılan kapılarını anlatır: `interface/` (dışarının başlattığı girişler: HTTP API, webhook, WebSocket, ajan araçları, olay tüketicisi, operatör komutu) ve `worker/` (bizim başlattığımız işler: kuyruk ve zamanlanmış iş). Bir uç, webhook, komut ya da arka plan işi ekleyen geliştirici okumalıdır. Genel resim için [overview.md](overview.md), kural kodları için [rules.md](rules.md).

## Amaç

**Yüzey girdiyi alır, servisi çağırır, sonucu döner. Başka iş yapmaz.** Karar, transaction ve veri erişimi feature'dadır. Bu yüzden bir yüzey dosyası kısa ve okunaklıdır: rota, doğrulama, servis çağrısı.

- `interface` yalnız `core`, `config`, `features`, `bootstrap` import eder (B1). `infra` ve `lib` import edilemez.
- `worker` aynı kümeyi import eder; motoru ve altyapıyı doğrudan çağırmaz.
- Yüzeyler birbirini import etmez; yalnız `interface/http` taşıma çekirdeğini kullanır, çekirdek hiçbir yüzeyi bilmez (B2). Birleştirme `main.py`'de yapılır.

## Kararlar

Aşağıdaki kararlar birbiriyle çelişmez; çelişki gibi görünen sorular burada kapanır.

| Soru | Karar | Neden |
|---|---|---|
| HTTP bir yüzey mi? | Hayır. `interface/http` **taşıma çekirdeğidir**: sunucu, ortak zincir, hata tablosu, `deps.py`, `security/`. Rota ve feature bilmez. | HTTP üstünden giren birden çok yüzey var (api, admin, webhooks, realtime, mcp); ortak olan tek yerde durur |
| Webhook'lar api'nin içinde mi? | Hayır. `interface/webhooks` ayrı yüzey paketidir, api'nin yanında durur ve aynı çekirdeği kullanır | Kimlik doğrulaması (imza, oturum değil), zinciri (replay, dedupe), hata davranışı (hızlı 2xx) ve ölçeklenmesi farklı |
| Ayrı paketse ayrı süreç mi? | Küçükken aynı süreç: `main.py` bütün HTTP yüzeylerini tek uygulamada önekleriyle bağlar. Büyüyünce ayrı süreç: `python -m app.main http webhooks`. Kod değişmez, yalnız dağıtım | Paket sınırı kodun sınırıdır, süreç sınırı dağıtımın; ikisi ayrı karar |
| Yüzeyler birbirini kullanabilir mi? | Hayır (B2) | Bir yüzeyi ayrı sürece taşırken diğerlerini sürüklememek için |
| `events` ile `worker` farkı? | `interface/events` başka bir servisin ya da aracının yayınladığı olayı tüketir (dışarı başlatır). `worker` bizim kuyruğa koyduğumuz işi (`job`) ve zamanlanmış işi (`schedule`) koşar | "Başlatan kim" sorusu yeri belirler |
| `cli` ile `main.py` farkı? | `interface/cli` operatör komutlarıdır (servis çağırır). `main.py` yalnız hangi sürecin kalkacağını seçer, iş mantığı taşımaz | |
| Hatalar nerede HTTP durumuna çevrilir? | Tek yerde: `interface/http/errors.py` `STATUS` tablosu. İşleyici `try` yazmaz. CLI ve events kendi `app.py`'sinde karar verir | Aynı hata her yüzeyde aynı duruma düşer |
| Ajan araçları neden `mcp`? | `tools` yasak torba adıdır (A2); yüzey adı kapalı listededir ve hiçbir ad kuralıyla çakışmaz | |

## Yüzeyler (kapalı liste)

| Yüzey | Kim başlatır | Giriş | İşleyici klasörü | Dosya adı | Kayıt | Akış girişi örneği |
|---|---|---|---|---|---|---|
| `http` | – (çekirdek) | `server.py`, `errors.py`, `deps.py`, `security/` | – | – | `STATUS` | – |
| `api` | tarayıcı, mobil, frontend | `app.py` (`PREFIX = "/v1"`) | `routes/` | feature | `router` + `HANDLERS` | `POST /v1/orders` |
| `admin` | iç ekip paneli | `app.py` (`PREFIX = "/admin"`) | `routes/` | feature | `router` + `HANDLERS` | `GET /admin/users` |
| `webhooks` | ödeme, git, e-posta sağlayıcısı | `app.py` (`POST /webhooks/{provider}`) | `providers/` | sağlayıcı | `EVENTS` | `webhook stripe paid` |
| `realtime` | açık bağlantılı istemci | `app.py` (WebSocket `/realtime/{channel}`) | `channels/` | feature | `CHANNELS` | `ws progress` |
| `mcp` | yapay zekâ ajanı | `app.py` (`GET /mcp`, `POST /mcp/{tool}`) | `handlers/` | feature | `TOOLS` | `tool fetch` |
| `events` | başka servis, mesaj aracı | `app.py` (`dispatch`) | `topics/` | feature | `TOPICS` | `event media.removed` |
| `cli` | operatör | `app.py` (`run`) | `commands/` | feature | `COMMANDS` | `cli orders.resend` |
| `worker` | biz (kuyruk, saat) | `app.py` (`RUNTIME`) | – | – | `kinds.py` `KINDS`, `schedules.py` `SCHEDULES` | `job download`, `schedule sweep` |

Akış girişi örnekleri `arch/flows/<feature>/<kavram>.yaml` içindeki `entry:` değerleridir. Başka bir giriş türü de vardır: `call` (başka feature'ın çağırdığı servis; sınıf `__all__`'da olmalı).

### Her yüzey aynı şekildedir (A4)

Başka dosya ya da klasör açılamaz:

```text
interface/<yüzey>/
├── __init__.py             amaç; dışa yalnız surface (events: dispatch, cli: run)
├── app.py                  PREFIX, MIDDLEWARE = [...], HANDLERS = [...]; tek giriş
├── deps.py                 (api, admin) yüzeye özel Depends: caller, rol; feature servisini çağırır
├── middleware/<ad>.py      yalnız bu yüzeyin zinciri (cli'de yok)
└── <işleyiciler>/<ad>.py   ince: girdi al, servisi çağır, dön
```

`nightshift layout scaffold interface <yüzey>` yüzeyi `standards/backend/surfaces/<yüzey>/` şablonundan açar ve envantere yazar; yüzey adı kapalı listededir (`api`, `admin`, `webhooks`, `realtime`, `mcp`, `events`, `cli`, `http`). İlk kurulumda (`nightshift layout init`) yalnız `http` ve `api` açılır.

```bash
nightshift layout scaffold interface webhooks
```

## http: taşıma çekirdeği

```text
interface/http/
├── __init__.py             Surface, build
├── server.py               build(): yüzeyleri önekleriyle bağlar; MIDDLEWARE (her istek); /health/live, /health/ready
├── errors.py               STATUS: hata kodu → HTTP durumu; tek gövde {"error": kod}     zorunlu
├── deps.py                 Depends: container; yalnız teknik
├── security/<ad>.py        yüzeylerin paylaştığı teknik doğrulama: bearer (jeton okuma), signature (HMAC); feature bilmez
└── middleware/<ad>.py      çekirdek zinciri (request_id, erişim kaydı, gövde sınırı)
```

- `build(container, surfaces)` kök uygulamayı kurar, çekirdek zincirini uygular, her yüzey için bir alt uygulama oluşturup `PREFIX` altına bağlar.
- `/health/live` süreç ayakta mı; `/health/ready` trafik alabilir mi (bkz. [health-and-ops.md](health-and-ops.md)).
- `request_id` ara katmanı her isteğe kimlik verir: gelen `X-Request-ID` korunur, yoksa üretilir, yanıta yazılır.

### Çekirdek ve yüzeyler: tek uygulama

Klasörde kardeş dururlar ama çalışırken tek HTTP uygulamasıdır: çekirdek kök uygulamayı kurar, her yüzeyi alt uygulama olarak kendi önekine bağlar. `main.py` hangi süreçte hangi yüzeylerin açılacağını seçer.

```text
istek ─► interface/http (kök uygulama: çekirdek zinciri, /health, hata tablosu)
            ├─ /v1        ─► interface/api       (yüzey zinciri ─► routes/)
            ├─ /webhooks  ─► interface/webhooks  (yüzey zinciri ─► providers/)
            ├─ /realtime  ─► interface/realtime  (el sıkışmada yüzey zinciri ─► channels/)
            ├─ /mcp       ─► interface/mcp       (yüzey zinciri ─► handlers/)
            └─ /admin     ─► interface/admin     (yüzey zinciri ─► routes/)
```

- Yüzey yalnız çekirdeği (ve onun `security/` yapı taşlarını) kullanır; kardeş yüzeyi import etmez (B2).
- Çekirdek yüzey de feature de bilmez. Kimlik doğrulamanın teknik parçası (`security/bearer.py` jeton okuma, `security/signature.py` HMAC doğrulama) `http/security/`'dedir ve çözdüğü değeri döner. "Oturum geçerli mi, hesap askıda mı" gibi feature kuralı yüzeyin `deps.py`'sinde (api, admin) servisi çağırarak uygulanır. Çekirdekten feature import'u B2 uyarısıdır.
- İki yüzey aynı `caller`'ı paylaşamaz (yüzeyler birbirini import etmez): teknik kısım `security/`'de, kural kimlik servisinde olduğu için her yüzeyde yinelenen yalnız birkaç satırlık ince sarmalayıcıdır. `bearer` jeton yoksa `None` döner; kimlik servisi bunu "kimliksiz" hata koduna (401) çevirir.
- `cli` ve `events` HTTP değildir: aynı düzeyde dururlar ama çekirdeğe bağlanmazlar.

## İşleyici sözleşmesi: ince

İşleyici klasöründeki (`routes/`, `providers/`, `channels/`, `handlers/`, `topics/`, `commands/`) dosya:

1. **Girdiyi alır** (gövde, parametre, kimlik).
2. **Servisi çağırır** (`c.orders.create(data, actor)`).
3. **Sonucu döner.**

Kurallar:

- Dosya adı feature adıdır (webhooks'ta sağlayıcı adı) (S1).
- Dosya yüzeyin `app.py`'sindeki `HANDLERS` listesinde kayıtlıdır (S3); ara katman dosyası `MIDDLEWARE` listesinde kayıtlıdır (S2; `http` çekirdeğinde bu liste `server.py`'dedir). Kayıtsız dosya ölü koddur.
- İşleyici klasöründe `try` yoktur (C1); hata `AppError` olarak yukarı çıkar ve çekirdeğin hata işleyicisi onu çevirir.
- Kiracı istemcinin başlığından okunmaz (`"x-tenant…"` dizgesi ya da `x_tenant…: … Header()` parametresi C1 hatasıdır); `caller` kimliği doğrularken kiracıyı aktörden çözer.

```python
# interface/api/routes/orders.py
from fastapi import APIRouter, Depends

from app.bootstrap import Container
from app.core.actor import Actor
from app.features.orders import OrderIn, OrderOut
from app.interface.api.deps import caller
from app.interface.http.deps import container

router = APIRouter(prefix="/orders")


@router.post("", operation_id="create_order")
async def create(data: OrderIn, actor: Actor = Depends(caller), c: Container = Depends(container)) -> OrderOut:
    return await c.orders.create(data, actor)
```

```python
# interface/api/app.py
from app.interface.http import Surface

from .routes import orders

PREFIX = "/v1"
MIDDLEWARE: list = [
]
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
    orders,
]

surface = Surface("api", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
```

✗ İşleyicide hata yakalamak ve altyapıya inmek:

```python
# interface/api/routes/orders.py
from app.infra.database import UnitOfWork        # ✗ B1: interface -> infra

@router.post("")
async def create(data: OrderIn, c: Container = Depends(container)):
    try:                                          # ✗ C1: işleyici incedir
        return await c.orders.create(data)
    except Exception:
        return None
```

✓ Servisi çağırıp hatayı yukarı bırakmak (yukarıdaki `create` örneği). Kayıtsız `routes/billing.py` dosyası S3, feature adı olmayan dosya S1 üretir.

### Yüzeye özgü şekiller

Her yüzey şablonu tek bir sözleşme tanımlar. Handler dosyası şu adları taşır:

| Yüzey | Handler dosyasının içeriği |
|---|---|
| api, admin | `router = APIRouter(prefix=...)` ve uçlar |
| webhooks | `verify(body, headers) -> bool`, `event_type(payload) -> str`, `EVENTS = {"olay": lambda c, payload: c.<feature>.<metot>(payload)}`; ağır iş kuyruğa bırakılır. Bilinmeyen olay türü sessizce kabul edilir (sağlayıcı yeniden denemesin) |
| realtime | `CHANNELS = {"kanal": lambda c, params: <async iterator>}`; kimlik el sıkışmada bir kez, mesaj başına ağır zincir yok |
| mcp | `TOOLS = {"araç": lambda c, args: c.<feature>.<metot>(...)}`; yazma yapan aracın akışı `writes:` ile işaretlidir |
| events | `TOPICS = {"konu": lambda c, payload: c.<feature>.<metot>(payload)}`; bir olay N dinleyiciye gider; zincir dosyaları `wrap(işleyici) -> işleyici` |
| cli | `COMMANDS = {"feature.komut": lambda c, args: c.<feature>.<metot>(...)}`; çalıştırma: `python -m app.main cli <komut> '{"json": "argüman"}'` |

```python
# interface/webhooks/providers/stripe.py
def verify(body: bytes, headers) -> bool: ...
def event_type(payload: dict) -> str:
    return payload["type"]

EVENTS = {
    "payment.paid": lambda c, payload: c.payments.on_paid(payload),
}
```

## Hata çevrimi

HTTP'den giren (api, admin, webhooks, realtime, mcp) her akışın hata kodu `interface/http/errors.py` içindeki `STATUS` tablosunda bir HTTP durumuna eşlenmelidir; yoksa F8 hatası çıkar.

```python
# interface/http/errors.py
STATUS: dict[str, int] = {
    "orders_not_found": 404,
    "orders_invalid_quantity": 422,
}
```

Gövde her yüzeyde aynıdır: `{"error": "<kod>"}`. Websocket bağlantısı da aynı tablodan kapanır: kabulden sonra iş hatası `close_code(kod)` = 4000 + HTTP durumu (`4404`, `4403`) ile, tabloda olmayan ya da 5xx kod `1011` ile; neden alanı hata kodudur. Kabulden önce kapatılan bağlantıyı Starlette HTTP 403 olarak gönderir, kod istemciye ulaşmaz. İstek doğrulama hatası da aynı gövdeyi kullanır: `{"error": "validation", "fields": [...]}` (422); gelen değer gövdeye konmaz, kişisel veri sızmasın. Tabloda olmayan kod 500 döner.

| Yüzey | Hata kodu nereye çevrilir |
|---|---|
| api, admin, webhooks, realtime, mcp | `interface/http/errors.py` `STATUS` (HTTP durumu; realtime kapanış kodu `close_code`, mcp gövdesinde `{"error": kod}`) |
| cli | `interface/cli/app.py`: kod → çıkış kodu eşlemesini şablon vermez; proje yazar (standart README'sindeki reçete). Şablon bilinmeyen komutta `SystemExit` fırlatır |
| events, worker | kendi `app.py`/`RUNTIME`'ı: geçici hata yeniden denenir, kalıcı iş hatası denenmez ve işaretlenir |

`STATUS` ortak kayıt dosyasıdır: her görev satır ekler, var olanı değiştirmez.

## Ara katman (middleware) üç seviyededir

| Seviye | Yeri | Ne için | Örnek |
|---|---|---|---|
| Çekirdek | `http/server.py` `MIDDLEWARE` + `http/middleware/` | Her HTTP isteği, yüzeyden bağımsız | request_id, erişim kaydı, gövde boyu sınırı |
| Yüzey | `<yüzey>/app.py` `MIDDLEWARE` + `<yüzey>/middleware/` | O yüzeyin kimliği ve korumaları | api: cors, oturum, kiracı, hız sınırı; webhooks: replay, dedupe; mcp: ajan anahtarı, bütçe; admin: sso, rol, denetim |
| Uç | `<yüzey>/deps.py` (`Depends`) | Tek uca özel koşul; feature servisini çağırır | caller, rol, kota, sahiplik |

Sıra listede yazandır, dıştan içe; çekirdek önce, yüzey sonra. Websocket'e yalnız `scope["type"] == "websocket"`'i kendisi ele alan ara katman dokunur, o da yalnız el sıkışmada: şablondaki çekirdek zinciri (`request_id`) websocket'i geçirir. realtime'ın kimliği ve Origin denetimi (siteler arası websocket ele geçirmeye karşı) yüzeyin kendi ara katmanıdır; mesaj başına doğrulama ve hız sınırı kanalın işidir. HTTP ara katman dosyası bir `Middleware` sınıfı taşır. HTTP dışı zincirler (`worker` `RUNTIME`, `events` `MIDDLEWARE`) `wrap(işleyici) -> işleyici` biçimindedir (yeniden deneme, zaman aşımı, kiracı bağlamı). `nightshift layout anchor` her yüzeyin zincirini ve oradan giren akışları tek ekranda gösterir.

### Kimlik zinciri

Kimlik doğrulama dış sisteme gidiyorsa (jeton ya da belge doğrulama) `infra` yüzeyden doğrudan import edilemez. Kalıp: `infra/<sağlayıcı>` jetonu doğrular → kimlik feature'ının servisi kuralı koyar (`authenticate(token) -> ActorOut`) → `deps.py` `caller` yalnız servisi çağırır → rota `Depends(caller)` ile `Actor` alır. Ayrıntı ve örnek: [infra.md](infra.md#yüzeyin-dış-sisteme-ihtiyacı). Uç gövdesi servis çağırmıyorsa giriş denetimi `Depends` fonksiyonunu izler.

## Yol tek kaynaktan kurulur

Yüzey `PREFIX` + router `prefix` + uç yolu. Akış dosyası tam yolu yazar:

```text
/v1 + /orders + "" = POST /v1/orders
```

Öneki değiştirmek akışları kırar ve `nightshift layout verify` bunu gösterir.

## Yüzey seçimi

| Giriş | Yüzey |
|---|---|
| Stripe HTTP ile ödeme olayı gönderiyor | `webhooks` (`providers/stripe.py`) |
| İç servis Kafka/SQS'e olay bırakıyor | `events` (`topics/<feature>.py`) |
| Kendi feature'ımızın olayı | `worker` (outbox → `kinds.py`), yüzey değil |
| Her gece rapor | `worker` (`schedules.py`) |
| Operatör elle yeniden gönderim | `cli` (`commands/<feature>.py`) |
| Yapay zekâ ajanı veri istiyor | `mcp` (`handlers/<feature>.py`) |
| Tarayıcı ya da mobil uygulama | `api` |
| İç ekip paneli | `admin` |
| Canlı ilerleme ya da bildirim | `realtime` (`channels/<feature>.py`) |

## Küçük ve büyük dağıtım

| | Küçük (tek ekip, erken ürün) | Büyük (SaaS, ayrı ölçeklenen trafik) |
|---|---|---|
| Süreçler | `app.main http` (bütün HTTP yüzeyleri) + `app.main worker` | yüzey başına süreç: `http api`, `http webhooks`, `http mcp`; ayrı worker havuzları |
| Kod | aynı | aynı; `main.py` `SURFACES` listesinden seçer |
| Ne değişir | – | dağıtım, ölçek, ağ kuralları (örneğin webhooks yalnız sağlayıcı IP'lerine açık) |
| Ne zaman ayır | – | trafik profili ya da güvenlik sınırı farklılaşınca; önce ölçüm |

## Ortak kayıt dosyaları

Birçok görevin satır eklediği dosyalar: `interface/*/app.py`, `interface/http/errors.py`, `interface/*/deps.py`, `worker/kinds.py`, `worker/schedules.py`, `bootstrap.py`, `main.py`. Her görev yalnız satır ekler, var olanı değiştirmez; birleşmede satırlar toplanır. Bu yüzden listelerdeki her girdi kendi satırındadır.

## Sözleşme sürümü

Dış sözleşme feature'ın `*In`/`*Out` sınıflarıdır. `*Out`'tan alan çıkarmak ya da tip değiştirmek, `*In`'e varsayılansız alan eklemek ya da `*In`'den alan çıkarmak kırıcıdır: `nightshift close` insan onayı ister. Kalıcı çözüm eski ucu bırakıp yeni bir yüzey önekidir (`PREFIX = "/v2"`, ayrı `routes/`). Ayrıntı: [contracts.md](contracts.md).

## worker: bizim başlattığımız işler

**Amaç:** kuyruktaki işi (`job`) ve zamanlanmış işi (`schedule`) koşmak. Yalnız feature servisini ya da runner'ını çağırır.

```text
worker/
├── __init__.py
├── app.py                 RUNTIME = [...]; handler_for(kind): KINDS'tan bulur, zincirle sarar
├── kinds.py               KINDS = {"tür": lambda c, ref: c.<feature>.<metot>(ref)}          zorunlu
├── schedules.py           SCHEDULES = {"ad": ("cron", lambda c: c.<feature>.<metot>())}
└── runtime/<ad>.py        zincir: wrap(işleyici) -> işleyici (yeniden deneme, zaman aşımı, kiracı bağlamı)
```

```python
# worker/kinds.py
KINDS: dict = {
    "download": lambda c, ref: c.downloads.run(ref),
}

# worker/schedules.py
SCHEDULES: dict = {
    "cleanup": ("0 3 * * *", lambda c: c.downloads.cleanup()),
}
```

Kurallar:

- Import: `core`, `config`, `features`, `bootstrap` (B1); motoru ve altyapıyı doğrudan çağırmaz.
- Şekil yalnız yukarıdaki dosyalardır (A4); zincir dosyası `RUNTIME` listesinde kayıtlı olmalıdır (S2).
- Akış girişleri: `job <tür>` `KINDS`'ta, `schedule <ad>` `SCHEDULES`'ta bulunmalı ve servisi çağırmalıdır (`nightshift layout verify`).
- `kinds.py` ve `schedules.py` ortak kayıt dosyalarıdır (yalnız satır eklenir).
- Kuyruk arka ucu proje kararıdır (SQL: `SKIP LOCKED` tablo; NoSQL: `leases.py` ile kira; ya da redis/kütüphane). `nightshift layout facts` bunu `arch/runtime.yaml`'a kanıtıyla yazar.
- Her iş kiracıyı ve istek kimliğini taşır; zincir işi koşmadan önce bağlamı kurar.
- Geçici hata yeniden denenir, kalıcı iş hatası denenmez ve işaretlenir.
- SIGTERM'de yeni iş almayı bırakır, elindeki işi bitirir; aynı anda en çok `WORKER_CONCURRENCY` iş koşar; her iş yeniden koşulabilir olmalıdır (kira bitince tekrar alınır).
- Uzun iş: uç `202` + iş kimliği döner, sonuç sahibi feature'ın tablosuna yazılır; canlı itme `notify.py` ile yapılır.
- E-posta, SMS ve push her zaman worker işidir (outbox'tan); transaction içinde dış çağrı yapılmaz.

Olay teslimi, yeniden deneme ve ölü mektup: [events.md](events.md). Süreç yönetimi ve kapanma: [health-and-ops.md](health-and-ops.md).

## İlgili kural kodları

| Kod | Konu | Tür |
|---|---|---|
| B1 | interface ve worker `infra`, `lib` import edemez | hata |
| B2 | Yüzeyler birbirini import etmez; çekirdek yüzeyi bilmez | hata |
| A4 | Yüzey ve worker şekli kapalı | hata |
| S1 | İşleyici dosyası feature adını taşır | hata |
| S2 | Zincir dosyası `MIDDLEWARE`/`RUNTIME`'da kayıtlı | hata |
| S3 | İşleyici dosyası `HANDLERS`'ta kayıtlı | hata |
| C1 | İşleyicide `try` yok; kiracı başlığı okunmaz | hata |
| F8 | HTTP'den giren akışın hata kodu `STATUS`'ta | hata |

Her birinin ✗/✓ örneği [rules.md](rules.md)'de.
