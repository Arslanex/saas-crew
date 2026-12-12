# Backend standardı: genel bakış

Bu belge nightshift'in backend standardının ne olduğunu, kodun hangi katmanlara bölündüğünü, katmanların birbirini nasıl import ettiğini, SQL ve NoSQL profillerini ve `arch/architecture.yaml` ile `nightshift layout check`'in bu düzeni nasıl zorladığını anlatır. nightshift ile ilk kez backend yazacak ya da var olan bir projeyi bu düzene getirecek geliştirici okumalıdır. Katman ayrıntıları için sonraki belgelere geçin: [core](core.md), [lib](lib.md), [infra](infra.md), [features](features.md), [interface](interface.md); her kural kodu için [rules](rules.md).

## Standart nedir

Backend standardı, her backend projesinin (sohbet botu, indirici, mesajlaşma, SaaS API'si…) aynı iskeleti kullanmasını sağlayan kapalı bir yerleşim kuralıdır. "Kapalı" şu demektir: listede olmayan klasör ya da dosya açılamaz, listede olmayan import yapılamaz. Böylece bir dosyanın nerede duracağı ve neyi import edebileceği tartışma konusu olmaz; bir insan da, bir ajan da aynı yere bakar.

Standart üç parçadan oluşur:

| Parça | Dosya | Kim değiştirir |
|---|---|---|
| Evrensel çekirdek | `standards/backend/core.yaml` | Hiçbir proje; yalnız nightshift paketi |
| Profil | `standards/backend/profiles/sql.yaml` ya da `nosql.yaml` | Proje seçer (`nightshift layout init backend --profile sql`) |
| Proje envanteri | projenin `arch/architecture.yaml` dosyası | Yalnız insan onayıyla |

Çekirdek katmanları, import yönlerini, yasak adları, dosya kümelerini ve feature sözleşmesini tanımlar. Profil veri katmanının şeklini belirler (`infra/database` ya da `infra/store`). Envanter ise projenin hangi paketlere sahip olduğunu söyler. Her proje için değişen tek şey envanterdir; iskelet aynı kalır.

## Katmanlar

`src/app/` (kaynak kökü; `architecture.yaml` içindeki `root`) altında sekiz katman vardır:

| Katman | Ne içerir | Ayrıntı |
|---|---|---|
| `core/` | Her katmanın kullandığı genel teknik tipler: hata tabanı, aktör, olay zarfı | [core.md](core.md) |
| `config/` | Ayarlar (`Settings`) | [core.md](core.md) |
| `lib/<ad>/` | Saf iş kararları: hiçbir somut I/O yapmaz | [lib.md](lib.md) |
| `infra/<ad>/` | Dış sistemlere açılan her şey: veritabanı, LLM, e-posta, nesne deposu | [infra.md](infra.md) |
| `features/<ad>/` | İş akışı: transaction, kilit, yetki, kaydetme | [features.md](features.md) |
| `interface/<yüzey>/` | Dışarının başlattığı girişler: api, admin, webhooks, realtime, mcp, events, cli (ve `http` taşıma çekirdeği) | [interface.md](interface.md) |
| `worker/` | Bizim başlattığımız işler: kuyruk (`job`) ve zamanlanmış iş (`schedule`) | [interface.md](interface.md) |
| `bootstrap.py`, `main.py` | Bileşim kökü ve süreç girişi | aşağıda |

Kökte yalnız `__init__.py`, `bootstrap.py` ve `main.py` durur. `infra`, `lib`, `features` ve `interface` katmanlarında her şey pakettir (klasör); katman kökünde `.py` dosyası olmaz.

## Import yönleri

Ok "import edebilir" demektir. Ters yön yasaktır (B1).

```
main.py   ─▶ interface/*, worker, bootstrap   süreç seçimi; yüzeyleri burada birleştirir, iş mantığı yok
interface ─▶ features ─▶ lib ─▶ core          interface yalnız features, core, config, bootstrap
            (yüzey ─▶ interface/http)         yüzeyler birbirini bilmez; yalnız http çekirdeğini kullanır
worker    ─▶ features                         worker motoru ve altyapıyı doğrudan çağırmaz
features  ─▶ infra, lib, core, config
infra     ─▶ core, config                     iş kuralı yok
lib       ─▶ core                             saf karar; paketler birbirini import etmez
bootstrap ─▶ infra, features                  süreç ömürlü nesneleri bir kez kurar
```

Aynı bilgi matris olarak (`standards/backend/core.yaml` `layers`):

| Katman | Import edebilir |
|---|---|
| core | hiçbirini |
| config | core |
| lib | core |
| infra | core, config |
| features | core, config, infra, lib |
| bootstrap | core, config, infra, features |
| interface | core, config, features, bootstrap |
| worker | core, config, features, bootstrap |

Katman içinde ek kurallar vardır:

- **lib paketleri birbirini import etmez**, **interface yüzeyleri birbirini import etmez** (B2). Yüzeyler yalnız `interface/http` taşıma çekirdeğini kullanabilir; çekirdek hiçbir yüzeyi bilmez.
- **Feature'lar sıralıdır** (B3): envanterde soldaki feature yalnız sağındakileri, yalnız paket kökünden (`from app.features.billing import BillingService`) import eder.
- **Üçüncü taraf paketler hapsedilir** (B4): `httpx`, `requests`, `openai`, `stripe`… yalnız `infra`'da; `sqlalchemy` yalnız `infra/database`'te (SQL), `pymongo` yalnız `infra/store`'da (NoSQL).
- **Her infra paketinin kullanıcısı olmalı** (B5): bir feature, worker ya da başka infra paketi kullanır; yalnız `bootstrap` kullanıyorsa hata. `nightshift layout init` iskeleti `worker/`'ı hep açar; yeni projede ilk `check` kullanıcısız `infra/database` için B5 uyarısı verir (beklenen). Worker `infra`'yı yalnız `exceptions` satırıyla import edebilir (B1).

## Bu kod nereye?

| Soru | Cevap |
|---|---|
| Dış sisteme (DB, ağ, LLM, depo) açılıyor mu? | `infra/<ad>` |
| Girdi alıp karar veriyor, I/O yok mu? | `lib/<ad>` |
| Transaction, kilit, hak, kaydetme akışı mı? | `features/<ad>` servisi |
| Dışarıdan biri mi başlatıyor (istemci, sağlayıcı, ajan, operatör, başka servis)? | `interface/<yüzey>` |
| Biz mi başlatıyoruz (kuyruktaki iş, zamanlı iş)? | `worker` |
| Kimin çağırdığı belirsiz mi? | Çağıran katman belirler. Yalnız `interface` kullanıyorsa `infra`'da olamaz; bir feature servisi onu sarar |

## Profiller: SQL ve NoSQL

`nightshift layout init backend --profile sql|nosql` komutuyla seçilir. Profil bir kez seçilir ve bir mimari karardır; varsayılanı yoktur. Fark yalnız veri katmanındadır:

| | `sql` | `nosql` |
|---|---|---|
| Veri paketi (zorunlu) | `infra/database` | `infra/store` |
| Zorunlu dosyalar | `engine.py`, `uow.py` | `client.py`, `indexes.py`, `tenant.py` |
| Şekil modeli | `models/` (tablolar) | `collections/` (belge şemaları) |
| Şema değişikliği | göç: `migrations/versions/` (alembic) | yok; indeksler tek `indexes.py` kaydında |
| İşlem sınırı | `UnitOfWork` (tek transaction, commit burada) | çoklu belge transaction'ı yok: tekrar anahtarı + `outbox.py` |
| Kiracı yalıtımı | RLS (Postgres satır güvenliği) + `UnitOfWork` her transaction başında kiracıyı kurar | `tenant.py` taban deposu her sorguya kiracı anahtarını ekler |
| Kuyruk | `SKIP LOCKED` tablo | iş = belge, `leases.py` ile koşullu güncelleme (kira) |
| SDK hapsi | `sqlalchemy`, `asyncpg`, `psycopg`, `alembic` yalnız `infra/database` | `pymongo`, `motor`, `beanie` yalnız `infra/store` |
| Yasak yollar | – | `**/migrations/**`, `**/alembic/**`, `infra/**/models/**` (A4) |
| Ek içerik kuralı | feature `session.add/execute/commit…` çağırmaz; oturum düzeyi `SET app.…` yok (C1) | – |

Kiracı yalıtımı, RLS ön koşulları ve olaylar [tenancy.md](tenancy.md) ve [events.md](events.md) belgelerindedir. Veri katmanının dosya düzeni [infra.md](infra.md)'dedir.

## architecture.yaml ile ilişkisi

`arch/architecture.yaml` projenin mimari bildirimidir. Standardın çekirdeği "hangi katman neyi import eder" sorusunu cevaplar; envanter "bu projede hangi paketler var" sorusunu cevaplar. İkisi birlikte `nightshift layout check`'in tam kural kümesini oluşturur. Başlıca alanlar:

```yaml
version: 1
standard: backend
profile: sql                 # sql | nosql
root: src/app                # kaynak kökü; son klasör adı paket adıdır
inventory:                   # katman → paket listesi (kapalı: listede olmayan paket açılamaz)
  infra: [database, llm]
  lib: [refunds, pricing]
  features: [orders, billing]    # soldaki feature yalnız sağındakileri import edebilir (B3)
  interface: [http, api, webhooks]
owns:                        # veri sahipliği: her tablo/koleksiyon tek feature'ındır (O1)
  orders: [orders, order_items]
  billing: [invoices]
tests:
  root: tests
  groups: [unit, integration]
  run: "python3 -m pytest -q {ids}"
exceptions: []               # gerekçeli istisna: {from, to, why}
allow_files: []              # kapalı yerleşimde adı geçen özel dosya desenleri
confine: {}                  # SDK hapsi: paket → yollar (çekirdeğin hapsini ezebilir)
```

Öbür alanlar: `allow_files` (yerleşim denetiminden muaf dosya desenleri; kaynak köküne göre), `owns` (veri sahipliği, O1), `planned` (tasarımda öngörülen, kodu henüz açılmamış paketler), `context: [Tip]` (servisin parametre olarak alabileceği ek bağlam tipleri), `lib.external` (lib'in kullanabileceği ek dış paketler, `module` ve `why` ile), `deploy` (dağıtım senaryosu) ve eşlemeli yerleşim için `layout: mapped` + `map`. Alanların tam anlatımı için [arch-files.md](../arch-files.md)'ye bakın.

Üç kural önemlidir:

1. **Envanteri yalnız `nightshift layout scaffold` değiştirir.** Yeni paket elle açılmaz: `nightshift layout scaffold features orders`. Scaffold paketi doğru yerde, doğru dosyalarla açar ve envantere yazar. Envanter değişikliği yapısal değişikliktir ve `nightshift close` sırasında insan onayı ister.
2. **İstisna gerekçesiz olmaz.** `exceptions` ve `lib.external` satırları `why` taşımazsa `architecture.yaml` okunamaz ve `nightshift layout` hata verir.
3. **Standardın çekirdeğini proje çoğunlukla değiştirmez.** Proje envanter, istisna, ek hapis, ek bağlam tipi, lib dış paketi, `allow_files`, `owns` ve `planned` ekler. Projenin `confine` satırı çekirdeğin hapsini gevşetebilir; bu bir mimari karardır ve `arch/decisions.yaml`'a yazılır.

## `nightshift layout check` ne zaman koşar

Kuralları aynı motor (`scripts/layout.py`) şu noktalarda zorlar:

| Nerede | Ne zaman | Neyi denetler |
|---|---|---|
| Yazma anında (`guard_scope` kancası) | `nightshift:writer` bir dosya yazarken | Yalnız o dosyanın yerleşimi ve adı: A1–A4, yasak yol, ad kuralları. Yer yanlışsa yazma reddedilir ve `nightshift layout scaffold` önerilir |
| Tester kapısı | İş kaydında kapı olarak tanımlıysa tester onu bir kez koşar (çok hata varsa `--since <base>` ile işin payını ayırır) | Bütün kurallar (hata ve uyarı) |
| `nightshift close` | İş kapanırken | Bütün hatalar (ilk on tanesi ayrıntılı gösterilir); `arch/architecture.yaml` ya da `arch/decisions.yaml` değiştiyse ayrıca insan onayı |
| Reviewer | Her inceleme | `nightshift layout check` ve akışlar için `nightshift layout verify` |
| CI ve el ile | `nightshift layout check` | Hata varsa çıkış kodu 1 |

Bash ile dosya yazan bir ajanı kanca görmez; `nightshift close` ve CI bunu yakalar. Kanca yalnız yerleşimi sınar, import ve içerik kuralları kapanışta ve CI'da çalışır. "Mantık doğru katmanda mı" sorusunu makine yalnız kısmen yakalar (B5, L1 gibi); kalanı reviewer'ın işidir.

Çıktı tek akışta (stdout) gelir: önce hatalar, sonra uyarılar, en sonda özet. Gerçek bir koşudan kısaltılmış örnek:

```text
HATA   [A1] src/app/api/routes.py: 'api' bir katman değil (katmanlar: core, config, infra, lib, features, interface, worker, bootstrap)
HATA   [A2] src/app/features/identity/utils.py: yasak dosya adı 'utils': torba ad
HATA   [B1] src/app/interface/api/routes/identity.py: interface -> infra import edemez: infra/store
HATA   [C2] src/app/features/identity/service.py: IdentityService.peek:34 User dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)
HATA   [L1] src/app/lib/passwords/clock.py: datetime.datetime.now:5 (saat): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
uyarı  [AR] arch/entries.yaml: kodla uyuşmuyor (4 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
layout: 12 hata, 6 uyarı
```

Çıkış kodu hata varsa 1, yoksa 0'dır (uyarılar çıkış kodunu değiştirmez). Eski ve bilinen hataları taban listesi gizler (bkz. [rules.md](rules.md#taban-listesi)). Komutun bütün seçenekleri (`--json`, `--since`) [commands/layout.md](../commands/layout.md)'de anlatılır.

## Örnek klasör ağacı

`nightshift layout init backend --profile sql` ve ardından birkaç `scaffold` sonrası gerçek bir iskelet (kısaltılmıştır; `__init__.py` dosyaları yalnız ilk geçtiği yerde gösterilir):

```text
arch/
├── architecture.yaml          envanter, sahiplik, test ayarı, istisnalar
├── decisions.yaml             insan kararları
├── flows/<feature>/<kavram>.yaml   akış dosyaları (niyet)
└── packages/…, entries.yaml, auth.yaml, tests.yaml, runtime.yaml   koddan türetilir
src/app/
├── __init__.py
├── bootstrap.py               bileşim kökü: Container
├── main.py                    süreç girişi
├── core/                      errors.py, actor.py, events.py
├── config/                    settings.py
├── infra/
│   ├── database/              engine.py, uow.py, rls.py, base.py, models/, repos/, migrations/
│   └── llm/                   client.py
├── lib/
│   ├── refunds/               types.py (+ konu modülleri)       saf kural paketi
│   └── pricing/               engine.py, config.py, ports.py, types.py, testing.py   motor
├── features/
│   ├── orders/                schema.py, service.py, errors.py   düz feature
│   └── billing/               wiring.py, adapters.py, errors.py, billing/service.py   motor kullanan feature
├── interface/
│   ├── http/                  server.py, errors.py, deps.py, middleware/, security/   taşıma çekirdeği
│   ├── api/                   app.py, deps.py, routes/
│   └── webhooks/              app.py, providers/
└── worker/                    app.py, kinds.py, schedules.py, runtime/
tests/
├── conftest.py
└── unit/features/orders/      kaynak ağacının aynası: tests/<grup>/<katman>/<paket>/
```

## Kök dosyalar: bootstrap.py ve main.py

**`bootstrap.py`** bileşim köküdür; süreç ömürlü nesneleri bir kez kurar.

- `Container` dataclass'ı: süreç ömürlü istemciler ve servisler, her alan kendi satırında.
- `build(settings)`: istemcileri kurar, servislere kurucudan verir. Motor kullanan feature için o feature'ın `wiring.py`'sini çağırır; lib'i doğrudan import etmez.
- İzinli importlar: `core`, `config`, `infra`, `features` (B1). Ortak kayıt dosyasıdır: görevler yalnız satır ekler, var olanı değiştirmez; birleşmede satırlar toplanır.
- `Container.ready()` her dış bağımlılığın ulaşılabilir olup olmadığını söyler; `/health/ready` ucu bunu kullanır. `Container.OPTIONAL` içindekiler (örneğin e-posta) raporlanır ama trafiği durdurmaz. Ayrıntı: [health-and-ops.md](health-and-ops.md).

**`main.py`** süreç girişidir.

- `SURFACES = {"api": api.surface, ...}` tablosu hangi yüzeylerin hangi süreçte kalkacağını seçer. `python -m app.main http` bütün HTTP yüzeylerini, `python -m app.main http api` yalnız api'yi kaldırır. İskelet yalnız `http` girişini taşır; worker kuyruğa bağlanınca `worker` (ve gerekirse `cli`) girişi eklenir.
- Küçükken bütün HTTP yüzeyleri tek süreçte çalışır; büyüyünce yüzey başına süreç açılır. Kod değişmez, yalnız dağıtım.
- İş mantığı taşımaz. Ortak kayıt dosyasıdır.

## Testler

Testler kaynak ağacının aynasıdır: `tests/<grup>/<katman>/<paket>/` (grup: `unit`, `integration`, `e2e`, `smoke`). Aynı adlı test dosyaları (`test_service.py`) pytest'te çakışmasın diye her klasörde `__init__.py` bulunur; yoksa `nightshift layout check` T1 uyarısı verir. Her akış dalının testi akış dosyasında adıyla yazılır ve `nightshift layout verify --run` onları koşar. lib port test çiftleri `lib/<ad>/testing.py`'den alınır (bkz. [lib.md](lib.md)).

## Sonraki adımlar

- Katmanları sırayla okumak için: [core.md](core.md) → [lib.md](lib.md) → [infra.md](infra.md) → [features.md](features.md) → [interface.md](interface.md).
- Bir hata koduyla karşılaştıysanız: [rules.md](rules.md).
- Kiracı, olay, sağlık ve SaaS kalıpları: [tenancy.md](tenancy.md), [events.md](events.md), [health-and-ops.md](health-and-ops.md), [saas-patterns.md](saas-patterns.md); sözleşme ve sürümleme: [contracts.md](contracts.md); baştan sona bir örnek: [walkthrough.md](walkthrough.md).
- Kavramlar sözlüğü: [../concepts.md](../concepts.md).
