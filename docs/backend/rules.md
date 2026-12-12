# Kural ve uyarı kodları (başvuru)

Bu belge `nightshift layout check`'in ürettiği her kural ve uyarı kodunu anlatır: ne denetler, neden vardır, kötü ve iyi örnek, nasıl düzeltilir, varsa istisna. Bir hata satırı gördüğünüzde kodundan buraya gelin. Kodlar `standards/backend/core.yaml`, profil dosyaları (`profiles/sql.yaml`, `profiles/nosql.yaml`), `scripts/layout.py`, `scripts/archmap.py`, `scripts/libmap.py` ve `scripts/archfacts.py` kaynaklarından çıkarılmıştır. Katmanların kendisini anlatan belgeler için [overview.md](overview.md) ile başlayın.

## Özet tablo

**Hata** olan kod çıkış kodunu 1 yapar ve `nightshift close` ile CI'ı durdurur; **uyarı** yalnız bildirir. Taban listesindeki eski hatalar sayılmaz (bkz. [Taban listesi](#taban-listesi)).

| Kod | Ad | Tür | Kısaca |
|---|---|---|---|
| [A1](#a1-kapalı-yerleşim) | kapalı yerleşim | hata (bir ileti uyarı) | Kökte, katmanda ya da envanterde olmayan yer |
| [A2](#a2-yasak-adlar) | yasak adlar | hata | Torba ve kategori adları |
| [A3](#a3-paket-dosya-kümeleri) | paket dosya kümeleri | hata | Paket kökünde ve alt pakette izinli dosyalar; zorunlu `__init__.py` |
| [A4](#a4-profil-ve-birim-şekli) | profil ve birim şekli | hata | `infra/database`, `infra/store`, yüzeyler, worker kapalı şekli; infra istemci şekli (uyarı) |
| [B0](#b0-ayrıştırılamayan-dosya) | ayrıştırılamayan dosya | hata | Sözdizimi hatası yüzünden import okunamadı |
| [B1](#b1-katman-matrisi) | katman matrisi | hata | Yasak yönde katman importu |
| [B2](#b2-yalıtım) | yalıtım | hata | lib paketleri ve yüzeyler birbirini import etmez |
| [B3](#b3-feature-sırası) | feature sırası | hata | Envanter sırası ve yalnız paket kökü |
| [B4](#b4-sdk-hapsi) | SDK hapsi | hata | Üçüncü taraf paket izinli yol dışında |
| [B5](#b5-infra-kullanımı) | infra kullanımı | uyarı / hata | Kullanıcısız infra paketi; yalnız `bootstrap` kullanıyorsa hata |
| [C1](#c1-içerik-kuralları) | içerik kuralları | hata | İşleyicide `try`, oturum çağrısı, oturum düzeyi `SET`, kiracı başlığı |
| [C2](#c2-servis-girdi-ve-çıktı) | servis girdi ve çıktı | hata | Servis `*In` alır, `*Out` döner |
| [C3](#c3-şema-adları) | şema adları | hata | `schema.py` yalnız `*In`/`*Out` |
| [C4](#c4-depo-sözleşmesi) | depo sözleşmesi | hata | Depo model alır, model döner |
| [C5](#c5-feature-içinde-port-yok) | feature içinde port yok | hata | Feature'da `Protocol` yok |
| [C6](#c6-modül-düzeyinde-istemci-yok) | modül düzeyinde istemci yok | hata | İstemci, `global`, singleton |
| [CR](#cr-core-standartları) | core standartları | uyarı | config dışında ortam okuma, doğrudan saat ve `uuid4`, kayıt yapılandırması yok |
| [D0](#d0-d1-d2-paket-amacı-ve-yüzeyi) | paket sözdizimi | hata | Paket `__init__.py` ayrıştırılamıyor |
| [D1](#d0-d1-d2-paket-amacı-ve-yüzeyi) | paket amacı | hata | `__init__.py`'de amaç docstring'i yok |
| [D2](#d0-d1-d2-paket-amacı-ve-yüzeyi) | paket yüzeyi | hata | `__init__.py`'de `__all__` yok |
| [L1](#l1-lib-saflığı) | lib saflığı | hata | lib'de somut I/O |
| [L2](#l2-lib-dış-paket-izin-listesi) | lib dış paket | hata | İzin listesinde olmayan dış paket |
| [L3](#l3-lib-paket-kökü) | lib paket kökü | hata | lib'e yalnız paket kökünden girilir |
| [L4](#l4-motor-katmanı) | motor katmanı | hata | Aşama kapısı, yukarıyı bilmeme |
| [LK](#lk-test-çifti-üretimde-yok) | test çifti üretimde yok | hata | `testing.py` üretimde import edilmez |
| [S1](#s1-işleyici-dosya-adı) | işleyici dosya adı | hata | Dosya adı feature adı olmalı |
| [S2](#s2-zincir-kaydı) | zincir kaydı | hata | Ara katman dosyası listede kayıtlı olmalı |
| [S3](#s3-işleyici-kaydı) | işleyici kaydı | hata | İşleyici dosyası `HANDLERS`'ta kayıtlı olmalı |
| [F8](#f8-http-durum-tablosu) | HTTP durum tablosu | hata | Hata kodu `STATUS`'ta yok |
| [O1](#o1-veri-sahipliği) | veri sahipliği | hata | Başka feature'ın verisine erişim |
| [F0, F2, F4, F7, FS, FP](#akış-dosyası-kodları) | akış denetimleri | hata / uyarı | Akış dosyası şeması ve kodla çelişki |
| [HP](#hp-tek-kullanıcılı-yardımcı) | tek kullanıcılı yardımcı | uyarı | `helpers.py` fonksiyonu tek yerde kullanılıyor |
| [SZ](#sz-büyüyen-dosya) | büyüyen dosya | uyarı | Servis ya da lib modülü 400, infra istemci modülü 200 kod satırını aştı |
| [CY](#cy-servis-döngüsü) | servis döngüsü | uyarı | Feature içinde servisler döngü kuruyor |
| [LY](#ly-lib-döngüsü) | lib döngüsü | uyarı | lib içinde aşama ya da modül döngüsü |
| [LT](#lt-tip-yolu) | tip yolu | uyarı | lib tipi kanonik yol dışında ya da interface'te |
| [C2L](#c2l-lib-açık-imzası) | lib açık imzası | uyarı | lib açık imzasında ham ya da tipsiz tip |
| [T1](#t1-test-paketi-eksik) | test paketi eksik | uyarı | Test klasöründe `__init__.py` yok |
| [AR](#ar-türetilmiş-dosya-bayat) | türetilmiş dosya bayat | uyarı | `arch/*.yaml` türevi kodla uyuşmuyor |
| [PK](#pk-paket-kartı-bayat) | paket kartı bayat | uyarı | Onaylanmış kart, onaydan sonra değişen kod |
| [RS](#rs-dış-kaynak-kaydı) | dış kaynak kaydı | uyarı | `arch/resources.yaml` kodla, örnek ortam dosyasıyla ya da karar kaydıyla uyuşmuyor |
| [BL](#bl-düzelmiş-taban-kaydı) | düzelmiş taban kaydı | uyarı | Tabandaki eski hata artık yok |
| [MG](#mg-göç) | göç | uyarı (politikasız RLS + iki rol + kiracı kararı: hata) | `downgrade` yok; politikalı RLS'te `FORCE` yok (çok kiracılı); politikasız RLS; kiracı modeli kararı yok |
| [DB](#db-veritabanı-motoru) | veritabanı motoru | uyarı | Motor `hide_parameters=True` olmadan kuruluyor |
| [UY](#uy-eşlemeli-yerleşim) | eşlemeli yerleşim | uyarı | `layout: mapped` projede uyum sayısı |
| [P0–P11](#p0p11-dağıtım) | dağıtım | hata / uyarı | `deploy/` kapalı yerleşimi |

Kuralların bir kısmı makine tarafından yakalanmaz; "inceleme" etiketli kuralları reviewer diff'te arar. Bu belgede yalnız `nightshift layout check`'in ürettiği kodlar vardır; inceleme kuralları katman belgelerinde anlatılır.

## Çıktıyı okumak

```text
HATA   [A2] src/app/features/identity/utils.py: yasak dosya adı 'utils': torba ad
uyarı  [HP] src/app/features/orders/helpers.py: lonely: 1 kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)
layout: 12 hata, 6 uyarı · tabanda 3 eski hata (nightshift layout baseline --list)
```

Satır biçimi `HATA|uyarı  [KOD] <depo-göreli yol>: <ileti>`'dir. Hatalar önce, uyarılar sonra, en sonda özet satırı gelir. Hata varsa çıkış kodu 1'dir. `--json` aynı bilgiyi `{"root", "errors", "warnings", "baseline"}` olarak verir; `--since <ref>` işin payını ayırır. Komut ayrıntıları: [../commands/layout.md](../commands/layout.md).

Bazı iletiler `dosya:satır` ya da `Sınıf.metot:satır` taşır. Satır numaraları (`:31`, `satır 7`, `(satır 1)`) taban listesi anahtarına girmez; satır kayınca eski hata "yeni" sayılmaz.

---

## A: yerleşim ve adlar

### A1: kapalı yerleşim

**Ne denetler.** Dosyanın bulunduğu yer standartta tanımlıdır: kökte yalnız `__init__.py`, `bootstrap.py`, `main.py`; ilk klasör bir katman adıdır; `infra`, `lib`, `features`, `interface` paketi envanterde yazılıdır; yüzey adı izinli listededir. Ayrıca profilin istediği paket envanterde olmalıdır (SQL: `database`, NoSQL: `store`).

**Neden.** Dosyanın nerede duracağı tartışma konusu olmasın; yeni bir paket (yapısal değişiklik) insan onayından geçsin.

✗

```text
HATA   [A1] src/app/stray.py: kökte yalnız __init__.py, bootstrap.py, main.py olabilir
HATA   [A1] src/app/api/routes.py: 'api' bir katman değil (katmanlar: core, config, infra, lib, features, interface, worker, bootstrap)
HATA   [A1] src/app/infra/access/__init__.py: 'infra/access' envanterde yok: önce nightshift layout scaffold infra access, yapısal değişiklik insan onayı ister
```

✓ Paketi `scaffold` ile aç; envanter güncellenir ve değişiklik `nightshift close`'ta insan onayına gider:

```bash
nightshift layout scaffold infra access --purpose "Erişim sağlayıcısı istemcisi."
```

Diğer iletiler: `'<katman>/<paket>' planlı paket, kodu henüz açılmadı` (`planned` listesindeki paket; `scaffold` onu envantere taşır), `'<katman>/<paket>' izinli değil` (yüzey adı kapalı listede yok), `inventory.infra içinde 'database' olmalı (profil sql ister)`. Envanterde olup klasörü olmayan paket için **uyarı** çıkar: `envanterde var ama klasör yok (uyarı)`.

**Düzeltme.** Dosyayı doğru katmana taşıyın ya da paketi `scaffold` ile açın; kök dizine dosya koymayın. **İstisna:** `architecture.yaml` `allow_files` (desenler kaynak köküne göredir, örneğin `infra/store/extra.py`; `src/app/…` yazılmaz) eşleşen dosyayı yerleşim denetiminden (A1, A3 yerleşimi, profil şekli A4) muaf tutar. Muaf tutmadıkları: ad kuralları (A2), profilin yasak yolları (NoSQL'de `migrations/`) ve paketin zorunlu `__init__.py` dosyası (A3 `zorunlu dosya yok`).

### A2: yasak adlar

**Ne denetler.** İşini söylemeyen torba adlar:

| Tür | Yasak |
|---|---|
| Klasör | `helpers`, `utils`, `util`, `common`, `misc`, `tools`, `managers`, `mappers`, `dto`, `dtos` |
| Dosya | `utils`, `util`, `common`, `misc`, `tools`, `manager`, `mapper`, `mappers`, `dto`; features'ta ayrıca `base` |
| Kalıp | `*_service`, `*_services`, `*_manager`, `*_helper`, `*_helpers`, `*_utils`, `*_mapper`, `*_dto` |
| Kategori adı (dosya) | `auth`, `core`, `security` (paket adı olabilir; işleyici klasörleri `routes/`, `channels/`, `handlers/`, `topics/`, `commands/` hariç) |

**Neden.** `utils.py` her şeyi çeker ve kimse sahibi olmaz; `ticket_service.py` büyüyen servisin yanına kardeş dosya açma kaçışıdır. Tek kavram, tek ad.

✗

```text
HATA   [A2] src/app/features/identity/utils.py: yasak dosya adı 'utils': torba ad
HATA   [A2] src/app/lib/pricing/core.py: dosya kategori adı taşıyamaz 'core': paket adı olabilir, dosya adı olamaz
HATA   [A2] src/app/features/orders/base.py: yasak dosya adı 'base': torba ad
```

✓ İşin adını söyleyin: `lib/pricing/discounts.py`, `features/identity/schema.py`; kategori adı gerekiyorsa paket yapın: `infra/auth/` (ya da `interface/api/routes/auth.py`).

**Düzeltme.** Dosyayı adlandırın ya da büyüyen servisi bölmek için `loading.py`/`saving.py`'ye ya da kavram alt paketine geçin ([features.md](features.md#servicepy-büyüdü-çare-sırası-sz-uyarısı)). **İstisna yok** (yasak adlar `allow_files` ile açılmaz).

### A3: paket dosya kümeleri

**Ne denetler.** `infra`, `lib`, `features`, `interface` katman kökünde `.py` olmaz (paket olmalı); feature kökünde yalnız `__init__.py, errors.py, wiring.py, adapters.py, helpers.py, service.py, schema.py, runner.py` durur; alt pakette `__init__.py, service.py, schema.py, errors.py, helpers.py, runner.py, loading.py, saving.py`; her paketin `__init__.py`'si zorunludur.

**Neden.** Bir feature'ı açan herkes aynı dosyaları aynı yerde bulur; `loading`/`saving` gibi geçiş dosyaları kökte dağılmaz.

✗

```text
HATA   [A3] src/app/features/orders/loading.py: features/orders kökünde bu dosya olmaz (izinliler: __init__.py, errors.py, wiring.py, adapters.py, helpers.py, service.py, schema.py, runner.py)
HATA   [A3] src/app/features/orders/support/misc.py: alt pakette bu dosya olmaz (izinliler: __init__.py, service.py, schema.py, errors.py, helpers.py, runner.py, loading.py, saving.py)
HATA   [A3] src/app/infra/cache.py: infra altında tek dosya olmaz, 'cache' bir paket (klasör) olmalı
HATA   [A3] src/app/features/orders: zorunlu dosya yok: __init__.py
```

✓ `loading.py` yalnız alt pakette (`features/orders/support/loading.py`); `infra/cache/` paket olarak `scaffold` ile.

**Düzeltme.** Dosyayı izinli bir ada taşıyın ya da alt paket açın. **İstisna:** `allow_files` dosyayı kümeden muaf tutar; zorunlu `__init__.py` eksikliğini muaf tutmaz.

### A4: profil ve birim şekli

**Ne denetler.** (1) Profilin veri paketi kapalı bir dosya kümesi taşır: SQL `infra/database` (`__init__.py, engine.py, uow.py, rls.py, base.py, notify.py, models/*.py, repos/*.py, migrations/*.py, migrations/versions/*.py`; `engine.py` ve `uow.py` zorunlu), NoSQL `infra/store` (`__init__.py, client.py, indexes.py, tenant.py, outbox.py, leases.py, collections/*.py, repos/*.py`; `client.py`, `indexes.py`, `tenant.py` zorunlu). (2) Her yüzey ve `worker` tek giriş dosyası, sabit klasörler ve tek seviye taşır. (3) NoSQL'de `**/migrations/**`, `**/alembic/**`, `infra/**/models/**` yasak yoldur. (4) Uyarı: veri paketi ve `telemetry` dışındaki infra paketi istemci şeklini taşır: rol dosyaları, zorunlu `client.py`, paket içi tek yön ([infra.md](infra.md#client)). Eşlemeli yerleşimde (4) bakılmaz.

**Neden.** Profilin yapısı bütün projelerde aynı kalsın; yüzeyin açtığı her şey `app.py`'de görünsün.

✗

```text
HATA   [A4] src/app/infra/database/cache.py: infra/database yalnız şunları taşır: __init__.py, engine.py, uow.py, rls.py, base.py, notify.py, models/*.py, repos/*.py, migrations/*.py, migrations/versions/*.py
HATA   [A4] src/app/interface/api/middleware.py: interface/api yalnız şunları taşır: __init__.py, app.py, middleware/*.py, routes/*.py
HATA   [A4] src/app/infra/database: zorunlu dosya yok: uow.py
uyarı  [A4] src/app/infra/mailer: istemci paketinde şekil dışı dosya: helpers.py; izinliler: __init__.py, errors.py, types.py, parse.py, credentials.py, verify.py, client.py (docs/backend/infra.md "İstemci şekli") (uyarı)
```

✓ Önbellek ayrı infra paketidir (`infra/cache/`); ara katman `middleware/cors.py` içindedir ve `app.py`'de listelenir.

**Düzeltme.** Dosyayı doğru klasöre taşıyın ya da ayrı paket açın. **İstisna:** `allow_files` profil şeklini (dosya kümesi) aşar ama önerilmez; bu bir mimari karardır. NoSQL'in yasak yolları (`migrations/` vb.) ve A2 `allow_files` ile açılmaz.

---

## B: import kuralları

### B0: ayrıştırılamayan dosya

**Ne denetler.** Import okunamadığında (sözdizimi hatası) bildirilir; dosya için başka import kuralı çalışamaz.

```text
HATA   [B0] src/app/features/chat/service.py: ayrıştırılamadı: invalid syntax (satır 1)
```

Bozuk bir paket `__init__.py` (`infra`, `lib`, `features` altında) hem B0 hem [D0](#d0-d1-d2-paket-amacı-ve-yüzeyi) üretir; tek düzeltme sözdizimini onarmaktır.

**Düzeltme.** Sözdizimi hatasını giderin. **İstisna yok.**

### B1: katman matrisi

**Ne denetler.** Bir katmanın yalnız izinli katmanları import etmesini ([overview.md](overview.md#import-yönleri) matrisi).

**Neden.** Bağımlılık tek yönde akar; alt katman üst katmanı bilmez. Aksi hâlde `lib` veritabanına, `interface` altyapıya bağlanır ve katmanlar anlamını yitirir.

✗

```text
HATA   [B1] src/app/interface/api/routes/identity.py: interface -> infra import edemez: infra/store
```

```python
# interface/api/routes/identity.py
from app.infra.store import StoreClient       # ✗
```

✓ Çağrıyı feature servisine verin; yüzey yalnız servisi çağırır:

```python
from app.bootstrap import Container
# ... c.identity.login(data)
```

**Düzeltme.** Importu doğru katmandaki bir arayüze çevirin: yüzey ihtiyacı için bir feature servisi sarmalar ([infra.md](infra.md#yüzeyin-dış-sisteme-ihtiyacı)). **İstisna:** `architecture.yaml`:

```yaml
exceptions:
  - {from: worker, to: infra/store/leases, why: "iş kirası worker'ın kendi tablosudur"}
```

`from` ve `to` yol önekidir (dosya, klasör ya da `lib` için noktalı modül); `why` zorunludur. İstisna insan onayı ister.

### B2: yalıtım

**Ne denetler.** `lib` paketleri birbirini, `interface` yüzeyleri birbirini import etmez. Çekirdek `interface/http` hiçbir yüzeyi import etmez. Yüzeyler yalnız `interface/http`'yi kullanabilir. Uyarı: çekirdek (`deps.py`, `security/`, `middleware/` dahil) feature import ederse; feature kuralı yüzeyin `deps.py`'sine gider.

**Neden.** Bir yüzeyi ayrı sürece taşırken diğerlerini sürüklememek; bir lib kararını başka bir lib'e gömüp saf paketleri birbirine bağlamamak.

✗

```text
HATA   [B2] src/app/lib/pricing/engine.py: lib paketleri birbirini import etmez: pricing -> refunds
HATA   [B2] src/app/interface/webhooks/providers/stripe.py: interface paketleri birbirini import etmez: webhooks -> admin
uyarı  [B2] src/app/interface/http/deps.py: çekirdek interface/http feature bilmez: features/identity. Feature'a bağlı bağımlılığı (caller gibi) yüzeyin deps.py'sine taşı (ör. interface/api/deps.py); teknik parça interface/http/security/'de (uyarı)
```

✓ Ortak kavramı her lib paketi kendi dilinde tanımlar, feature çevirir; kavram tek alanınsa iki paket birleşir (karar `arch/decisions.yaml`). Yüzeyler arası ortaklık `interface/http` çekirdeğine ya da servise iner.

**Düzeltme.** Bağımlılığı feature'a taşıyın. **İstisna:** `exceptions` (B1 ile aynı biçim).

### B3: feature sırası

**Ne denetler.** `inventory.features` sıralıdır: soldaki feature yalnız sağındakileri, yalnız paket kökünden import eder.

**Neden.** Feature'lar arası döngüyü yapısal olarak imkânsız kılmak.

✗

```text
HATA   [B3] src/app/features/billing/billing/service.py: billing solundaki orders'i import edemez (envanter sırası)
```

```python
from app.features.conversations.schema import ConversationOut     # ✗ B3: yalnız paket kökünden
```

✓

```python
from app.features.conversations import ConversationOut
```

**Düzeltme.** Bağımlılığı tersine çevirin: ters yönlü tepki olayla kurulur ([events.md](events.md)); sıra yanlışsa `scaffold --position` ile yeni feature'ı doğru yere koyun (envanter değişikliği insan onayı ister). **İstisna:** `exceptions`.

### B4: SDK hapsi

**Ne denetler.** Üçüncü taraf paketlerin yalnız izinli yollarda import edilmesi: `httpx, requests, aiohttp, openai, anthropic, stripe, sendgrid, postmarker, resend, twilio` yalnız `infra`; SQL'de `sqlalchemy, asyncpg, psycopg, alembic` yalnız `infra/database`; NoSQL'de `pymongo, motor, beanie` yalnız `infra/store`; `redis` her iki profilde `infra`; `boto3` NoSQL profilinde `infra`. Tam liste: [infra.md](infra.md#sdk-hapsi-b4).

**Neden.** Dış sistemin değişimi tek pakete sığsın; feature ya da lib bir SDK'ya bağlanmasın.

✗

```text
HATA   [B4] src/app/features/orders/service.py: 'httpx' yalnız infra içinde import edilir
HATA   [B4] src/app/lib/refunds/http.py: 'requests' yalnız infra içinde import edilir
```

✓ İstemci `infra/<ad>/client.py`'de, servis onu kurucudan alır.

**Düzeltme.** Kullanımı `infra`'ya taşıyın. **İstisna:** projeye özgü ek hapis için `architecture.yaml` `confine: {paket: [yol, ...]}`; hapis kuralını gevşetmek mimari karardır.

### B5: infra kullanımı

**Ne denetler.** Her infra paketini bir feature, worker ya da başka bir infra paketi kullanmalıdır (`needs_user`). Kullanıcısı yoksa **uyarı**; yalnız `bootstrap` kullanıyorsa **hata**: sağlayıcı iş kuralını atlayıp yüzeye sızmış demektir. Kullanıcı katmanları (feature, worker) henüz yoksa kural erkendir ve çalışmaz. `nightshift layout init` iskeleti `worker/` klasörünü her zaman açar; bu yüzden yeni projede ilk `check` (henüz kullanan feature yokken) `B5 infra/database: kullanıcısı yok` uyarısı verir, bu beklenen durumdur. Worker `infra`'yı yalnız `exceptions` satırıyla import edebilir (B1).

**Neden.** Yalnız `bootstrap` kurup yüzeye verdiği bir paket iş kuralı olmadan çalışır: yüzey doğrudan sağlayıcıyı çağırır.

✗

```text
uyarı  [B5] src/app/infra/llm: kullanıcısı yok (silinebilir mi?)
HATA   [B5] src/app/infra/llm: yalnız bootstrap kullanıyor; yeri o katman olmalı ya da features/worker/infra kullanmalı (yüzeyin ihtiyacıysa, ör. belge/jeton doğrulama: bir features servisi bu paketi sarar, bootstrap o servisi kurar, ara katman yalnız servisi çağırır; standards/backend/README.md "Yüzeyin dış sisteme ihtiyacı")
```

✓ Bir feature servisi paketi sarar (`XService.authenticate(token)`), `bootstrap` servisi kurar, yüzey yalnız servisi çağırır.

**Düzeltme.** Uyarı: paketi silin ya da kullanan feature'ı yazın. Hata: bir feature servisi paketi kullansın. **İstisna yok.**

---

## C: içerik ve sözleşme

### C1: içerik kuralları

**Ne denetler.** Dosya metninde yasak kalıplar. Yorumlar ve docstring'ler sayılmaz (kural, kuralı anlatan yorumu değil kodu yakalar). Dört kural:

| Nerede | Yasak | Neden |
|---|---|---|
| İşleyici klasörü (`routes/`, `providers/`, `channels/`, `handlers/`, `topics/`, `commands/`) | `try:` | İşleyici incedir: girdi → servis → çıktı; hata eşlemesi çekirdekte (`interface/http/errors.py`) |
| `interface/**` | kiracı başlığı: `"x-tenant…"` dizgesi ya da `x_tenant…: … Header()` parametresi | Kiracı istemcinin başlığından alınmaz; `caller` kimliği doğrularken aktörden çözer |
| `features/**` (SQL profili) | `session.add/add_all/delete/execute/merge/flush/commit(` | Feature veritabanına yalnız depo üzerinden gider; oturum çağrısı `infra/database` içinde kalır |
| Her yer (SQL profili) | `SET [SESSION] app.…` ya da `set_config(..., false)` | Kiracı ve istek ayarı transaction'la sınırlıdır: `SET LOCAL` ya da `set_config(..., true)`; oturum düzeyi ayar havuzdaki bağlantıyla sonraki isteğe sızar |

✗

```text
HATA   [C1] src/app/interface/api/routes/identity.py: işleyici incedir: girdi -> servis -> çıktı; hata eşlemesi çekirdekte (interface/http/errors.py)
HATA   [C1] src/app/interface/api/deps.py: kiracı istemcinin başlığından alınmaz; caller kimliği doğrularken aktörden çözer (README: Çok kiracılık)
HATA   [C1] src/app/features/orders/service.py: feature veritabanına yalnız depo (repo) üzerinden okur ve yazar; oturum çağrısı infra/database içinde kalır
```

```python
@router.post("/login")
async def login(data: CredentialsIn, c: Container = Depends(container)):
    try:                                              # ✗
        return await c.identity.login(data)
    except Exception:
        return None

def tenant(x_tenant_id: str = Header()): ...          # ✗
conn.execute(text("select set_config('app.tenant_id', :t, false)"))   # ✗ oturum düzeyi
```

✓

```python
@router.post("/login")
async def login(data: CredentialsIn, c: Container = Depends(container)):
    return await c.identity.login(data)               # hata AppError olarak yukarı çıkar

conn.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": tenant_id})
```

**Düzeltme.** `try`'ı kaldırın, hatayı `AppError` yapıp `STATUS`'a ekleyin; kiracıyı aktörden alın; veritabanı çağrısını depoya taşıyın; `SET LOCAL` ya da `set_config(..., true)` kullanın. **Sınır:** değişkenle verilen `false` yakalanmaz; inceleyici bakar. **İstisna yok.** Ayrıntı: [tenancy.md](tenancy.md).

### C2: servis girdi ve çıktı

**Ne denetler.** `features/**/service.py` içindeki açık (alt çizgisiz) sınıf metotları ve modül fonksiyonları: parametre ve dönüş tipleri yazılı olmalı; girdi `*In`, düz değer, kap ya da bağlam tipi (`*Actor`, `*Context`, `*Page`, `PageRequest`, SQL'de `UnitOfWork`, `architecture.yaml` `context:`); en çok 3 düz değer; `*args`/`**kwargs` yok; dönüş `*Out`, düz değer, `None` ya da bunların kabı (`list[...]`, `Page[...]`, `Optional`, `dict[str, int]`).

**Neden.** Dış sözleşme `*In`/`*Out`'tur; modeller ve sözlükler yüzeye sızarsa sütun eklemek API'yi kendiliğinden değiştirir.

✗

```text
HATA   [C2] src/app/features/identity/service.py: IdentityService.raw:31 dict dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)
HATA   [C2] src/app/features/identity/service.py: IdentityService.peek:34 User dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)
HATA   [C2] src/app/features/orders/service.py: OrdersService.create:15 5 düz değer alıyor (en çok 3): bunları bir *In nesnesinde topla
```

Diğer iletiler: `dönüş tipi yazılmamış`, `'<ad>' parametresinin tipi yazılmamış`, `'<ad>': X alıyor: servis girdisi *In nesnesidir (ya da düz kimlik, bağlam)`, `*args/**kwargs alıyor`.

✓

```python
async def create(self, data: OrderIn, actor: Actor) -> OrderOut: ...
```

**Düzeltme.** Girdiyi `*In`'de toplayın, modeli `*Out`'a elle çevirin (`_out(model)`). Projeye özgü bağlam tipi için `architecture.yaml` `context: [Tenant]`. **İstisna yok.** Ayrıntı: [features.md](features.md#servicepy-in-alır-out-döner-c2).

### C3: şema adları

**Ne denetler.** `features/**/schema.py` içindeki her sınıf `*In` ya da `*Out` ile biter. `Enum` alt sınıfları ve alt çizgiyle başlayan taban sınıflar serbesttir.

**Neden.** Dış sözleşmenin dışında ara nesne, DTO ve eşleyici açılmasın.

✗

```text
HATA   [C3] src/app/features/identity/schema.py: UserDTO:20 şema sınıfı *In ya da *Out olmalı (girdi ya da çıktı; ara nesne yok)
```

✓ `class UserOut(BaseModel): ...`

**Düzeltme.** Sınıfı `*In`/`*Out` olarak adlandırın ya da kaldırın (çeviri servis metodundaki `_özel` fonksiyonda). **İstisna yok.**

### C4: depo sözleşmesi

**Ne denetler.** `infra/*/repos/*.py` içindeki `*Repo` sınıflarının açık metotları: tipler yazılı; `dict`, `Dict`, `Any`, `object`, `Mapping`, `**kwargs`, `*args` yok; `add`/`save`/`insert`/`upsert` (ve ön ekli adlar) tek bir model alır.

**Neden.** Depo kalıcılığın sınırıdır; sözlük taşıyan depo şemayı gizler ve servis modeli kuramaz.

✗

```text
HATA   [C4] src/app/infra/database/repos/orders.py: OrdersRepo.add:8 dict kullanıyor: depo dict değil model alır ve model döner
HATA   [C4] src/app/infra/database/repos/orders.py: OrdersRepo.patch:14 **kwargs kullanıyor: depo dict değil model alır ve model döner
```

✓

```python
def add(self, order: Order) -> Order: ...
def set_status(self, order_id: str, status: str) -> None: ...      # kısmi güncelleme adıyla
```

**Düzeltme.** Modeli servis kursun; kısmi güncellemeyi `set_<alan>` gibi adlandırın. Diğer iletiler: `tipleri eksik`, `yazma metodu tek bir model alır`. **İstisna yok.**

### C5: feature içinde port yok

**Ne denetler.** `features/**` içinde `Protocol` alt sınıfı tanımlanmaz.

**Neden.** Port (dış işe soyutlama) lib motorunundur (`lib/<ad>/ports.py`); feature onu `adapters.py`'de uygular. Feature içinde soyutlama açmak katmanı bulanıklaştırır.

✗

```text
HATA   [C5] src/app/features/orders/service.py: Sink:10 feature içinde port (Protocol) tanımlanmaz: port motorundur (lib/<ad>/ports.py), feature onu adapters.py'de uygular; feature içinde soyutlama açılmaz
```

✓ `Protocol` `lib/<ad>/ports.py`'ye; uygulama feature'ın `adapters.py`'sine.

**İstisna yok.**

### C6: modül düzeyinde istemci yok

**Ne denetler.** `infra` ve `features` içinde modül düzeyinde SDK istemcisi kurulmaz (adı `Client`, `Pool`, `Redis`, `Session`, `Connection`, `Stripe`, `OpenAI`, `Anthropic` ile biten ya da `create_engine`, `connect`, `from_url`, `sessionmaker` çağrısı); `global` ifadesi, `SingletonMeta` ile tekil sınıf yoktur.

**Neden.** Süreç ömürlü nesneyi `bootstrap` bir kez kurar; modül düzeyinde nesne testi ve kapanmayı zorlaştırır. Saf fonksiyonda `@cache` serbesttir; `logger = logging.getLogger(__name__)` istemci sayılmaz.

✗

```text
HATA   [C6] src/app/features/orders/service.py: satır 7: modül düzeyinde istemci kuruluyor; süreç ömürlü nesneyi bootstrap kurar, sınıf constructor'dan alır
HATA   [C6] src/app/features/orders/service.py: satır 16: global durum; nesneyi bootstrap kurar, constructor'dan verilir
```

✓ İstemci sınıfın kurucusundan gelir ([infra.md](infra.md#nesne-ömrü-c6)). **İstisna yok.**

### CR: core standartları

**Ne denetler.** Altı uyarı:
- Ortam değişkeni `config` dışında okunuyor (`os.environ`, `os.getenv`); `bootstrap.py` ve `main.py` sayılmaz, `lib` L1'dir. core da sayılır (giriş ölçütü: core ortam okumaz).
- `core/clock.py` varken başka bir dosyada (`core/clock.py` dışında) `datetime.now()`, `datetime.utcnow()` ya da `date.today()`; `core/ids.py` varken `uuid4()` ya da `uuid1()`. Model varsayılanı olarak verilmesi de sayılır (`default_factory=uuid4`, `default=datetime.utcnow`). `time.time()` sayılmaz (süre ölçümünde meşru). Dosya başına ilk satır bildirilir.
- `bootstrap.py` ya da `main.py` var ama hiçbir yerde kayıt yapılandırma **çağrısı** yok (`basicConfig`, `dictConfig`, `fileConfig`, `configure_logging`, `structlog.configure`; tanım ve import sayılmaz).
- İstemci paketinde `Exception`, `RuntimeError`, `ConnectionError` gibi yerleşik hatadan doğrudan türeyen açık sınıf (`verify.py` hariç: imza hatası gelen isteğindir): sağlayıcı hatası `core.errors` ailesinden türer.
- infra dosyasında `"Retry-After"` dizgesi geçiyor ama paketin hiçbir dosyası `core.retry` import etmiyor: başlık elle ayrıştırılıyor.
- İki ya da daha çok infra paketinde aynı gövdeli (en az üç deyim) özel yardımcı (`_ad`, modül fonksiyonu ya da metot). Parametre ve yerel değişken adları farklı olsa da aynı sayılır; `self` alanı kullanan metot (ağ yapar, core'a taşınamaz) ve yapısı farklı bağımsız yazım sayılmaz.

**Neden.** Ayar tek yerde ve açılışta doğrulanmazsa eksik değişken ya beklenmedik yerde çöker ya hiç görünmez. Saat ve kimlik tek yerden gelmezse zaman testte sabitlenemez, kimlikler sırasız kalır. Kayıt yapılandırılmazsa satırlar WARNING düzeyinde düz metindir ve istek kimliği taşımaz. Her istemci kendi hata ağacını ve yardımcısını yazarsa feature her sağlayıcıyı ayrı yakalar, bir kopyada düzeltilen hata ötekilerde kalır. Var olan projeleri kırmamak için uyarıdır.

```text
uyarı  [CR] src/app/features/orders/service.py: ortam değişkeni config dışında okunuyor; Settings'e alan ekle, bootstrap değeri verir (uyarı)
uyarı  [CR] src/app/infra/store/repo.py: satır 12: doğrudan sistem saati; zamanı core.clock Clock'tan al (bootstrap verir) (uyarı)
```

✓ Ayar `Settings` alanı olur, zaman ve kimlik `core`'dan gelir, kayıt `infra/telemetry` ile süreç başında yapılandırılır ([core.md](core.md)). Testler (`tests/`) denetlenmez.

---

## D: paket `__init__.py`

### D0, D1, D2: paket amacı ve yüzeyi

**Ne denetler.** `infra/<ad>/`, `lib/<ad>/`, `features/<ad>/` paketlerinin `__init__.py`'si: ayrıştırılabilir olmalı (D0); ilk satır tek cümlelik amaç docstring'i olmalı, scaffold'un yer tutucusu (`<amaç...`) kalmamalı (D1); `__all__` ile dışa açık yüzeyi listelemeli (D2). `interface` paketleri bu denetimin dışındadır.

**Neden.** Paketin ne yaptığı ilk satırdan okunur; başka paketler yalnız `__all__`'daki adları kullanır; çapa (`nightshift layout anchor`) bu bilgiden üretilir.

✗

```text
HATA   [D1] src/app/infra/llm/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
HATA   [D2] src/app/infra/llm/__init__.py: dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)
```

```python
from .client import LlmClient            # ✗ amaç ve __all__ yok
```

✓

```python
"""LLM istemcisi."""
from .client import LlmClient

__all__ = ["LlmClient"]
```

**Düzeltme.** Docstring ve `__all__` ekleyin; `scaffold --purpose "<cümle>"` amacı baştan yazar. **İstisna yok.**

---

## L: lib

### L1: lib saflığı

**Ne denetler.** lib'de somut I/O yoktur: saat, rastgelelik, ortam, dosya, süreç, ağ, veritabanı ve log; takma adlar çözülerek aranır, `if TYPE_CHECKING:` bloğu sayılmaz. Yasak adların tam listesi [lib.md](lib.md#somut-io-yok-l1)'de.

**Neden.** Karar kodu girdiyle deterministik olsun; testi veritabanı, ağ ve saat olmadan yazılabilsin.

✗

```text
HATA   [L1] src/app/lib/refunds/windows.py: random:1 (rastgelelik): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
HATA   [L1] src/app/lib/refunds/windows.py: datetime.datetime.now:12 (saat): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
HATA   [L1] src/app/lib/refunds/windows.py: pathlib.read_text:16 (dosya): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
HATA   [L1] src/app/lib/refunds/windows.py: uuid.uuid4:20 (rastgelelik): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
```

✓ Değer argümanla gelir, saat bir porttur:

```python
def refundable(paid_at: datetime, now: datetime, days: int) -> bool:
    return now - paid_at <= timedelta(days=days)
```

**Düzeltme.** Değeri argümanla alın; çalışmanın ortasında gerekirse `ports.py`'de bir port açın. **İstisna:** insan onayıyla `architecture.yaml`:

```yaml
exceptions:
  - {from: lib/recovery/codes.py, to: secrets, why: "kurtarma kodu: kriptografik rastgelelik"}
```

### L2: lib dış paket izin listesi

**Ne denetler.** lib yalnız standart kütüphaneyi, çekirdeğin listesini (`pydantic`, `pydantic_core`, `annotated_types`, `typing_extensions`, `regex`) ve projenin eklediği modülleri import eder.

**Neden.** Veritabanı, HTTP ve kuyruk istemcileri listede olmadığı için yakalanır; L1'in tamamlayıcısıdır (izinli paketin içine gizlenmiş I/O'yu statik analiz göremez).

✗

```text
HATA   [L2] src/app/lib/refunds/http.py: requests:1: lib'in izin listesinde değil; saf bir paketse architecture.yaml lib.external'a gerekçesiyle ekle, değilse kullanımı feature ya da infra'ya taşı
```

✓ Saf bir hesaplama paketi (örneğin parola özeti) gerekçeyle eklenir:

```yaml
lib:
  external:
    - {module: argon2, why: "parola özeti: deterministik hesaplama"}
```

**Düzeltme.** Paket saf değilse kullanımı feature ya da infra'ya taşıyın. **İstisna:** `lib.external` (insan onayı; `module` ve `why` zorunlu, yoksa `architecture.yaml` okunamaz).

### L3: lib paket kökü

**Ne denetler.** lib dışındaki katmanlar lib'i yalnız paket kökünden import eder: `from app.lib.pricing import PricingEngine`. Paket kökünün `__all__`'ında alt modül olarak dışa açılan ad (`from app.lib.pricing import evals`) serbesttir.

**Neden.** Paketin iç yapısı (aşamalar, modüller) değişebilsin; dışarıya yalnız kapı görünsün.

✗

```text
HATA   [L3] src/app/features/orders/schema.py: lib/pricing yalnız paket kökünden import edilir: lib/pricing/engine
```

✓ `from app.lib.pricing import PricingEngine` ve adı `__all__`'a eklemek. **İstisna yok:** `exceptions` L3'ü susturmaz. Testler kaynak ağacının dışındadır; L3 onlara uygulanmaz.

### L4: motor katmanı

**Ne denetler.** Aşaması (alt paketi) olan lib paketinde: aşamaya yalnız kapısından girilir (`from .scoring import score`); aşama paket kökünü ve `engine.py`'yi import etmez; başka bir aşamaya yalnız kapısından girer; kök yardımcısı aşama import etmez; cephe kendi paket kökünü import etmez. `if TYPE_CHECKING:` içindeki importlar sayılmaz.

**Neden.** Cephe aşamaları sırayla çağırır; alttaki katman yukarıyı bilirse motor döngüsel ve okunmaz olur.

✗

```text
HATA   [L4] src/app/lib/pricing/engine.py: rules/discounts: aşamaya yalnız kapısından girilir (doğrusu: from .rules import ...)
HATA   [L4] src/app/lib/pricing/rules/discounts.py: scoring/rank: başka aşamaya yalnız kapısından girilir (doğrusu: from ..scoring import ...)
HATA   [L4] src/app/lib/pricing/scoring/extra.py: (paket kökü): aşama paket kökünü import etmez (yukarıyı bilmez)
HATA   [L4] src/app/lib/pricing/text.py: rules: kök yardımcısı aşama import etmez (ortak kod aşamaların altında durur)
```

✓

```python
# engine.py
from .rules import apply            # kapıdan

# rules/discounts.py: başka aşamaya kapıdan
from ..scoring import score

# scoring/extra.py: paket kökü yerine kök yardımcısı
from ..types import Score
```

**Düzeltme.** Ortak kodu köke (kök yardımcısı) indirin. **İstisna yok.** (Ayrıca: `cephe kendi paket kökünü import etmez` iletisi `engine.py` içindeki `from . import ...` için çıkar.)

### LK: test çifti üretimde yok

**Ne denetler.** `lib/<ad>/testing.py` üretim kodunda (feature, `engine.py` dahil) import edilmez.

**Neden.** Test çiftleri yalnız testlerindir; üretimde `FixedClock` gibi sahte nesne çalışmasın.

✗

```text
HATA   [LK] src/app/features/orders/schema.py: testing.py yalnız testlerindir; üretim kodu import etmez: lib/pricing/testing
```

✓ Gerçek uygulamayı feature `adapters.py`'de yazın; test çifti yalnız `tests/` içinde import edilir. **İstisna yok:** `exceptions` LK'yi susturmaz. Denetim yalnız importa bakar; adların `__all__`'da yer almaması inceleme kuralıdır.

---

## S: yüzey kaydı

### S1: işleyici dosya adı

**Ne denetler.** `routes/`, `channels/`, `handlers/`, `topics/`, `commands/` altındaki dosyanın adı envanterdeki bir feature adıdır (`__init__.py` hariç). `webhooks/providers/` altında dosya adı sağlayıcı adıdır; S1 uygulanmaz.

**Neden.** Bir yüzey dosyası hangi feature'ı çağırdığını adıyla söylesin.

✗

```text
HATA   [S1] src/app/interface/api/routes/billing.py: işleyici dosyası bir feature adı taşımalı (envanter: identity)
```

✓ Dosyayı feature adıyla adlandırın (`routes/identity.py`) ya da önce feature'ı `scaffold` ile açın. **İstisna yok.**

### S2: zincir kaydı

**Ne denetler.** `<yüzey>/middleware/<ad>.py` (worker'da `runtime/<ad>.py`) dosyası yüzeyin `app.py`'sindeki `MIDDLEWARE` (worker: `RUNTIME`) listesinde geçmelidir. `interface/http` çekirdeğinde giriş dosyası `server.py`'dir: `http/middleware/<ad>.py` dosyaları `server.py` içindeki `MIDDLEWARE` listesinde aranır.

**Neden.** Sıra listede görünür; kayıtsız dosya ölü koddur.

✗

```text
HATA   [S2] src/app/interface/api/middleware/cors.py: interface/api/app.py içindeki MIDDLEWARE listesinde kayıtlı değil (sıra orada görünür; kayıtsız dosya ölü koddur)
```

✓

```python
from .middleware import cors

MIDDLEWARE: list = [
    cors,
]
```

**İstisna yok.**

### S3: işleyici kaydı

**Ne denetler.** İşleyici dosyası `app.py`'deki `HANDLERS` listesinde geçmelidir.

**Neden.** Yüzeyin açtığı her şey tek yerde listelenir.

✗

```text
HATA   [S3] src/app/interface/webhooks/providers/stripe.py: interface/webhooks/app.py içindeki HANDLERS listesinde kayıtlı değil (yüzeyin açtığı her şey orada listelenir)
```

✓ `from .providers import stripe` ve `HANDLERS = [stripe]`. `app.py` ortak kayıt dosyasıdır: her görev satır ekler, var olanı değiştirmez. **İstisna yok.**

---

## F8, O1 ve akış kodları

### F8: HTTP durum tablosu

**Ne denetler.** HTTP çekirdeğinden geçen girişlerin (`http`, `webhook`, `ws`, `tool`) akış dosyalarındaki her hata kodu `interface/http/errors.py` `STATUS` tablosunda bir HTTP durumuna eşlenmelidir. Hata kodu henüz kodda yazılmadıysa niyet çelişki sayılmaz.

**Neden.** İstemci hangi durumu alacağını bilsin; aynı hata her yüzeyde aynı duruma düşsün.

✗

```text
HATA   [F8] arch/flows/identity/identity.yaml#logout: 'no_session' hata kodu interface/http/errors.py STATUS'ta yok: istemci hangi HTTP durumunu alacak?
```

✓

```python
STATUS: dict[str, int] = {
    "email_taken": 409,
    "bad_credentials": 401,
    "no_session": 404,
}
```

Tablo yoksa ileti: `HTTP girişli akış var ama interface/http/errors.py STATUS tablosu yok (<kod>)`. **Düzeltme.** `STATUS`'a satır ekleyin (ortak kayıt dosyası: yalnız satır eklenir). **İstisna:** yalnız bir plan görevinin sonraki halkası bu satırı yazacaksa `nightshift close` erteler.

### O1: veri sahipliği

**Ne denetler.** `architecture.yaml` `owns` varsa, bir feature başka feature'ın tablosuna ya da deposuna doğrudan erişemez; hiçbir feature'a ait olmayan tablo da hatadır. `owns` yoksa denetim çalışmaz.

**Neden.** Verinin tek sahibi olsun; başkası yalnız sahibin servisinden ulaşsın.

✗

```text
HATA   [O1] src/app/features/identity/service.py: 'sessions' hiçbir feature'a ait değil (architecture.yaml owns)
```

(Başka feature'ın verisinde ileti: `'<tablo>' <sahip> feature'ının verisi; <feature> doğrudan kullanamaz (<ad>)`.)

✓

```yaml
owns:
  identity: [users, sessions]
```

ya da sahibin servisini çağırın. `shared` anahtarı herkesin olan veriyi listeler. **İstisna yok.**

### Akış dosyası kodları

`nightshift layout check` akış dosyalarını (`arch/flows/<feature>/<kavram>.yaml`) da denetler. Bu kodlar akış belgesinde ([arch-files.md](../arch-files.md)) ve `nightshift layout verify` çıktısında ayrıntılanır; burada özetlenir.

| Kod | Tür | Anlamı |
|---|---|---|
| F0 | hata | Akış dosyası şeması bozuk: yanlış yer, ad kalıbı, okunamayan YAML, tekil olmayan kimlik, doldurulmamış `TODO`, bilinmeyen alan, `owns` dışı veri (`'sessions' bu feature'ın verisi değil (owns)`) |
| F2 | hata | Gizli bağımlılık: kod bir paketi kullanıyor, akış adımlarında yok |
| F4 | hata | Akışa bağlanmamış HTTP ucu: uç feature servisini çağırıyor ama akışı yok |
| F7 | hata | Tanımsız dal: kod bir hata kodu atıyor, `outcomes`'ta yok |
| FS | uyarı | Bir akış dosyasında 12'den fazla akış var: kavramı alt paketlere böl |
| FP | uyarı | Akış dosyasının yolu, servis metodunun koddaki alt paketini izlemiyor |

Kodu henüz yazılmamış akış hata vermez; eksikler `nightshift plan` ve `nightshift layout verify`'da görünür. `verify` ayrıca kendi kodlarını üretir; bkz. [../commands/layout.md](../commands/layout.md).

---

## Uyarılar

Uyarılar çıkış kodunu değiştirmez; yine de düzeltilmelidir.

### HP: tek kullanıcılı yardımcı

**Ne denetler.** `features/**/helpers.py` içindeki açık fonksiyonun aynı paketteki başka dosyalardan en az iki kullanıcısı olmalıdır.

**Neden.** `helpers.py` her şeyin çöplüğü olmasın; yalnız gerçekten ortak kod orada kalsın.

✗

```text
uyarı  [HP] src/app/features/orders/helpers.py: shared: 0 kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)
uyarı  [HP] src/app/features/orders/helpers.py: lonely: 1 kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)
```

✓ `lonely`'yi kullanıldığı dosyaya `_lonely()` olarak taşıyın.

**Düzeltme.** Kullanıcı sayısı 2'ye çıkarsa kalır. **İstisna yok.**

### SZ: büyüyen dosya

**Ne denetler.** `features/**/service.py` ve her lib modülü 400, infra istemci modülü 200 **kod satırını** geçerse (boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz).

**Neden.** 400 bir inceleme eşiğidir: dosya birden çok kavramı taşıyor olabilir.

✗

```text
uyarı  [SZ] src/app/lib/refunds/big.py: 410 kod satırı (sınır 400): konu modülüne ya da aşamaya böl (uyarı)
```

(Servis için: `… (sınır 400): saf kararı lib'e taşı, dış çağrılı uzun metodu loading.py/saving.py'ye böl ya da kavrama göre alt paket aç; kardeş dosya açma (uyarı)`.)

**Düzeltme.** Servis: önce saf kararı `lib`'e taşıyın, sonra `loading.py`/`saving.py`, sonra kavram alt paketi ([features.md](features.md#servicepy-büyüdü-çare-sırası-sz-uyarısı)). lib: konu modülüne ya da aşamaya bölün. infra istemcisi: rol dosyalarına bölün (hatalar `errors.py`, yanıt çevirme `parse.py`, kimlik doğrulama `credentials.py`; [infra.md](infra.md#client)). Kardeş `ticket_service.py` açmayın (A2).

### CY: servis döngüsü

**Ne denetler.** Bir feature içindeki `service.py` dosyaları doğrudan (A ↔ B) ya da dolaylı (A → B → C → A) döngü kurmaz.

✗

```text
uyarı  [CY] src/app/features/billing/invoices/service.py: servis döngüsü: invoices/service.py → ledger/service.py → invoices/service.py; bağımlılık tek yönde olmalı (uyarı)
```

✓ Genel olan (çok kavramın kullandığı) aşağıda, özel olan yukarıda durur: ortak kısmı üstteki `schema.py`/`helpers.py`'ye ya da `lib`'e taşıyın.

### LY: lib döngüsü

**Ne denetler.** lib içinde aşamalar arası ya da aynı klasördeki modüller arası döngü. `if TYPE_CHECKING:` içindeki importlar sayılmaz.

✗

```text
uyarı  [LY] src/app/lib/pricing/engine.py: döngü (lib/pricing): engine → rules → scoring → engine; ortak kısım alta (köke) iner, bağımlılık tek yönde olmalı (uyarı)
```

✓ İki aşama birbirine ihtiyaç duyuyorsa ortak kısım köke (kök yardımcısı) iner.

### LT: tip yolu

**Ne denetler.** lib'de tanımlı bir tipin (1) `interface`'e ulaşması, (2) lib dışından paket kökü dışındaki yoldan alınması ya da (3) feature `__init__.py`'sinden yeniden dışa açılması.

**Neden.** Kanonik yol lib'in paket köküdür; dış sözleşme feature'ın `*Out`'udur.

✗

```text
uyarı  [LT] src/app/features/orders/__init__.py: lib/pricing tiplerini yeniden dışa açıyor (parse): kanonik yol lib'in paket köküdür; kullananlar oradan alır (uyarı)
```

Diğer iletiler: `<lib> tipi interface'e ulaşıyor (<adlar>, <yol> üzerinden): dış sözleşme feature'ın *Out'udur (uyarı)`; `<lib> tipleri <yol> üzerinden alınıyor (<adlar>): kanonik yol from app.<lib> import ... (uyarı)`.

✓ Tipi `from app.lib.pricing import Quote` ile alın; yüzeye feature `*Out`'u döndürün.

### C2L: lib açık imzası

**Ne denetler.** Lib paket kökünün `__all__`'ındaki fonksiyon ve metotların parametre ve dönüş tipleri yazılı ve ham (`dict`, `Dict`, `Any`, `object`, `Mapping`) olmayan tiplerdir. Parametreli kap (`dict[str, Rights]`) ham sayılmaz. Hata ve enum sınıfları denetlenmez.

✗

```text
uyarı  [C2L] src/app/lib/pricing/__init__.py: parse:6 açık imza tipli olmalı (data: Any): lib tipi kullan (uyarı)
```

✓ `def parse(data: QuoteRequest) -> Quote: ...`; ham tipler yalnız `_özel` fonksiyonlarda kalır.

### T1: test paketi eksik

**Ne denetler.** `test_*.py` dosyası olan her test klasöründe ve `tests/` köküne kadar üst klasörlerinde `__init__.py` vardır.

**Neden.** Aynalı ağaçta aynı adlı dosyalar (`test_service.py`) olur; pytest ancak her klasörde `__init__.py` varsa toplar.

✗

```text
uyarı  [T1] tests/unit: __init__.py yok: aynı adlı test dosyaları pytest'te çakışır (uyarı)
uyarı  [T1] tests/unit/features/orders: __init__.py yok: aynı adlı test dosyaları pytest'te çakışır (uyarı)
```

✓ Her klasöre boş `__init__.py` ekleyin.

### AR: türetilmiş dosya bayat

**Ne denetler.** `arch/entries.yaml`, `arch/auth.yaml`, `arch/tests.yaml`, `arch/runtime.yaml` ve `arch/packages/*.yaml` koddan türetilir ve elle yazılmaz. Bu dosyalar varsa her `check` onları yeniden türetip karşılaştırır; farklıysa ya da yoksa uyarı çıkar. (Dosyadaki `verified` bloğu karşılaştırmaya girmez.)

✗

```text
uyarı  [AR] arch/entries.yaml: kodla uyuşmuyor (4 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
uyarı  [AR] arch/packages/infra.llm.yaml: türetilmiş dosya yok: nightshift layout facts ile üret (uyarı)
```

✓ Ana dalda `nightshift layout facts` çalıştırıp çıkan dosyaları commit'leyin. Türetilmiş dosyalar görev dallarında yazılmaz (birleşmede çakışırlar); `nightshift close` birleşmeden sonra onları yeniler.

### PK: paket kartı bayat

**Ne denetler.** `nightshift layout review <paket>` ile onaylanmış bir paket kartı, onaydan sonra paketin kodu değişirse bayat sayılır.

```text
uyarı  [PK] arch/packages/lib.passwords.yaml: lib/passwords gözden geçirildikten sonra değişti (bayat): yeniden oku, nightshift layout review lib/passwords (uyarı)
```

✓ Paketi yeniden okuyup `nightshift layout review <paket>` ile tekrar onaylayın (insan kararı).

### BL: düzelmiş taban kaydı

**Ne denetler.** `arch/baseline.json`'daki bir eski hata artık oluşmuyor. Bkz. [Taban listesi](#taban-listesi).

```text
uyarı  [BL] arch/baseline.json: 2 eski ihlal düzelmiş: nightshift layout baseline ile listeyi küçült (uyarı)
```

✓ `nightshift layout baseline` listeyi küçültür.

### MG: göç

**Ne denetler.** `infra/*/migrations/versions/*.py` dosyalarında (göç kökü paket dışındaysa kökteki `alembic.ini` `script_location`'ının gösterdiği klasörün `versions/*.py` dosyalarında da) (1) `downgrade` yok ya da gövdesi boş (yalnız `pass`/docstring); (2) RLS açılan tablo, göçler `downgrade()` gövdesi olmadan birlikte okunarak (modül sabitleri ve yardımcılar dahil; bir göçte `DISABLE` edilen tablo sayılmaz; yorumlar okunmaz; `ENABLE …, FORCE …` tek deyimde yazılabilir): politikası (`CREATE POLICY … ON <tablo>`) olan tabloda `FORCE ROW LEVEL SECURITY` yok; (3) politikası hiç olmayan tabloda RLS açılıyor. Tablo adı koddan geliyorsa (`f"ALTER TABLE {t} …"`) ad bilinmez: politika denetlenmez, FORCE sayıyla denetlenir.

Kiracı modeli `arch/decisions.yaml`'daki `{subject: tenancy, choice: single|multi}` satırından okunur. Tek kiracılıda FORCE istenmez. Karar yazılıysa ve dağıtım iki rolü kuruyorsa (`deploy/data/` altında `CREATE ROLE` taşıyan betik) politikasız RLS tablosu **hatadır**: "uygulama bu tabloları okuyamaz". İki rol, `deploy/data` altındaki bir `.sh`/`.sql` betiğinde (1 MB'a kadar) ya da göçte superuser olmayan bir giriş rolü kuran deyimden anlaşılır: `CREATE USER` ya da `LOGIN`'li `CREATE ROLE` (çok satırlı olabilir, `SUPERUSER` yazılmamış; deploy-init'in `01-roles.sh`'ı gibi). Bilerek yalnız sahibin kullandığı politikasız tablo için göçe aynı satırda gerekçeli bir yorum yazılır: `# rls-owner-only: <tablo> <gerekçe>`; aynı tablo iskeletin RLS testindeki `IGNORE` listesine de yazılır (biri göç denetimi, öteki canlı katalog denetimi içindir). Karar yoksa ve göçler RLS açıyorsa "kiracı modeli kararı yok" uyarısı çıkar; hata, karar yazılınca etkinleşir. Kayıt okunamıyorsa ya da iki etkin `tenancy` satırı çelişiyorsa uyarı çıkar ve kurallar kararsız denetlenir.

**Neden.** Göç geri alınabilmelidir. FORCE olmadan tablo sahibi RLS'yi aşar. Politikasız RLS tablosunu sahibi olmayan uygulama rolü hiç göremez: sorgu hata vermez, boş döner. Bu durumda FORCE önerilmez (sahibi de kilitler): ya uygulama rolüne politika yazılır ya da RLS açılmaz. Tek kiracılı projede koruma rol yetkileriyledir (bkz. [tenancy.md](tenancy.md)).

✗

```text
uyarı  [MG] src/app/infra/database/migrations/versions/0001_orders_add.py: RLS politikalı tabloda FORCE ROW LEVEL SECURITY yok: orders. FORCE olmadan tablo sahibi RLS'yi aşar (uyarı)
uyarı  [MG] src/app/infra/database/migrations/versions/0001_orders_add.py: downgrade yok ya da boş: göç geri alınabilmeli; geri alınamıyorsa nedenini raise NotImplementedError("...") ile yaz (uyarı)
```

✓

```python
def upgrade():
    op.execute("ALTER TABLE orders ENABLE ROW LEVEL SECURITY; ALTER TABLE orders FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY orders_tenant ON orders USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)")

def downgrade():
    op.execute("DROP POLICY orders_tenant ON orders")
    op.execute("ALTER TABLE orders NO FORCE ROW LEVEL SECURITY; ALTER TABLE orders DISABLE ROW LEVEL SECURITY")
```

Geri alınamayan göç nedenini yazar: `raise NotImplementedError("veri silinir")` boş sayılmaz.

### DB: veritabanı motoru

**Ne denetler.** `infra/` altında `create_engine`, `create_async_engine`, `engine_from_config` ya da `async_engine_from_config` çağrısı sabit `hide_parameters=True` olmadan yapılıyor (`hide_parameters=False` ya da bir değişken de uyarılır; açık anahtar olmadan `**seçenekler` ile verilen çağrı denetlenmez).

**Neden.** SQLAlchemy hata metnine ve INFO kaydına SQL parametrelerini yazar. Tekil anahtar çakışması gibi sıradan bir hata, e-posta gibi kişisel veriyi kayda taşır. SQL iskeletinin `infra/database/engine.py` dosyası bunu ve `pool_pre_ping=True`'yu varsayılan açar.

```text
uyarı  [DB] src/app/infra/database/engine.py: create_engine hide_parameters=True olmadan: hata ve kayıt SQL parametrelerini (kişisel veri) taşır, satır 5 (uyarı)
```

### UY: eşlemeli yerleşim

**Ne denetler.** Standart yerleşimde olmayan bir projede (`layout: mapped` ve `map:` satırları) kaç dosya standart dışı konumda, kaç dosya eşlenmemiş; ayrıca eşleme çakışmaları. Uyum sayısıdır, hata değildir. Biçim: `eşlemeli yerleşim: N dosya standart dışı konumda, M dosya eşlenmemiş (uyarı)`. Eşlemeli yerleşimde paket şekli kuralları (zorunlu `__init__`, paket kökünden import, kayıt listeleri) çalışmaz; bağımlılık ve sahiplik kuralları çalışır. Eşleme için bkz. [arch-files.md](../arch-files.md).

### RS: dış kaynak kaydı

**Ne denetler.** Yalnız `arch/resources.yaml` varsa ([arch-files.md](../arch-files.md#archresourcesyaml)):
- Etkin kaynağın `via` paketi infra envanterinde yok; envanterdeki bir infra paketi hiçbir kaynağa bağlı değil (`telemetry` sayılmaz).
- Kaynağın bağlantı anahtarını (`env`) kod okumuyor (`config/settings.py` Settings alanı ya da doğrudan okuma) ya da anahtar örnek ortam dosyasında (`.env.example`) yok.
- `status: removed` kaynağın paketi envanterde duruyor, anahtarı kodda okunuyor ya da örnek ortam dosyasında duruyor; kaldırma kararı (`decision`) yazılmamış ya da `arch/decisions.yaml`'da yok.
- Kayıt bozuk: eşleme değil, bilinmeyen alan, geçersiz `status`, büyük harfli olmayan anahtar.

**Neden.** Terk edilen sağlayıcının paketi kodda kalır, bağlantı anahtarı dağıtımda eksik kalır ve çalışma anında ortaya çıkar; "bu proje dışarıda kimle konuşuyor" sorusu beş dosya okunarak cevaplanır. Kayıt isteğe bağlı olduğu için uyarıdır.

```text
uyarı  [RS] arch/resources.yaml: authsaas kaldırıldı ama infra/authsaas paketi duruyor: paketi ve kullanımlarını sil (uyarı)
uyarı  [RS] arch/resources.yaml: mailer: bağlantı anahtarı örnek ortam dosyasında yok: MAIL_TOKEN (uyarı)
uyarı  [RS] src/app/infra/storage: hiçbir kaynağa bağlı değil: arch/resources.yaml'a kaynağını yaz (via: storage) (uyarı)
```

✓ Her dış kaynak bir satır, `via` ile paketine bağlı; `nightshift layout system` zinciri ve sapmaları gösterir.

### P0–P11: dağıtım

`nightshift layout check` `deploy/` klasörünü de denetler (P0 senaryo bloğu yok, P1 zorunlu dosya yok, P2 yer, P3 bildirilmemiş ortam, P4 depoda sır dosyası, P5 seed, P6 betik adı, P7 `Dockerfile.<x>`, P8 doldurulmamış iskelet, P9 geçersiz blok, P10 SQL projesinde iki veritabanı rolü ve göç adresi, P11 kodla uyum: kodun okuduğu ortam değişkeni `.env.example`'da yok ya da kodda iş/zamanlanmış iş var ama compose'da worker süreci yok). Bu kodlar taban listesine girmez; ayrıntı [../deploy/overview.md](../deploy/overview.md)'de.

---

## Taban listesi

Var olan bir projeyi nightshift'e bağlarken eski kodda yüzlerce ihlal olabilir. **Taban listesi** (`arch/baseline.json`) bilinen eski hataları dondurur: `nightshift layout check` onları saymaz ama özet satırında sayısını söyler; yeni hata ise sayılır.

```bash
nightshift layout baseline              # mevcut hataları tabana yazar (yalnız küçülür)
nightshift layout baseline --list       # yazmadan: kural ve pakete göre sayılar
nightshift layout baseline --list --details    # her kaydı tek tek
nightshift layout baseline --accept-growth     # listeyi büyütür (insan kararı)
```

**Kim çalıştırır.** İnsan (ya da `/nightshift:discover` akışı). Ajanlar listeyi okuyabilir (`--list`) ama yazamaz; writer'ın kuralı: "Taban listesi (`nightshift layout baseline`) senin değil.". İş worktree'sindeyken ana dizindeki taban listesi de geçerlidir: tabanı büyütmek ana dizinde verilen insan kararıdır ve iş dalındaki eski kopya onu görmezden gelmez.

Gerçek bir koşudan:

```text
$ nightshift layout baseline
arch/baseline.json: 3 ihlal (önce 0)

$ nightshift layout check
layout: 0 hata, 0 uyarı · tabanda 3 eski hata (nightshift layout baseline --list)

$ nightshift layout baseline --list --details
arch/baseline.json: 3 eski hata (check bunları saymaz; düzeldikçe liste küçülür)
  kural: A1 1, A2 1, A3 1
  paket:
    features/identity                2
    api/routes.py                    1
  kayıtlar:
    [A1] src/app/api/routes.py: 'api' bir katman değil (katmanlar)
    [A2] src/app/features/identity/utils.py: yasak dosya adı 'utils': torba ad
    [A3] src/app/features/identity/utils.py: features/identity kökünde bu dosya olmaz (izinliler)
```

Yeni bir ihlal eklenince:

```text
$ nightshift layout baseline
nightshift layout: taban listesi yalnız küçülür; 2 yeni ihlal var (önce düzelt). Büyütmek insan kararıdır: --accept-growth
```

Çıkış kodu 2'dir. Eski bir hata düzeltilince BL uyarısı çıkar ve `nightshift layout baseline` listeyi küçültür.

Kurallar:

- Yalnız **hatalar** tabana girer; uyarılar ve dağıtım (P) hataları girmez.
- Anahtar `[kural, yol, ileti]`'dir; yol kaynak köküne göredir (`features/identity/utils.py`). İletideki satır numaraları (`:31`, `satır 7`, `(satır 1)`; C6 ve B0 dahil) ve izinli dosya listeleri anahtara girmez; böylece satır kayması ya da standart genişlemesi eski hatayı "yeni" yapmaz.
- Yazma anında (`guard_scope`) tabandaki bir eski ihlalin dosyası düzenlenebilir; yeni yanlış yer yine kapalıdır.
- Taban listesi geçiş aracıdır: amaç boşalmasıdır.

## İstisna mekanizmaları

Satır içi istisna (örneğin `# noqa` ya da `# nightshift:ignore` yorumu) **yoktur**. Kuralın dışına çıkmanın yolları `arch/architecture.yaml`'dadır ve hepsi insan onayı ister:

| Alan | Neyi gevşetir | Zorunlu alan |
|---|---|---|
| `exceptions: [{from, to, why}]` | Yalnız import yönü kuralları B1/B2/B3 ve L1 saflık (dosya ya da klasör, modül ya da ad); LK, L3, B4 ve diğerlerini susturmaz | `from`, `to`, `why` |
| `lib.external: [{module, why}]` | L2 dış paket izin listesi | `module`, `why` |
| `confine: {paket: [yol]}` | B4 için ek SDK hapsi | – |
| `context: [Tip]` | C2 için ek bağlam tipi | – |
| `allow_files: [desen]` | A1, A3 ve profil şekli A4 (A2 ve profilin yasak yolları hariç) | – |
| `owns: {feature: [veri]}` | O1 veri sahipliği (kural değil, tanım) | – |
| taban listesi | Eski hataları dondurur | – |

`why` taşımayan istisna `architecture.yaml`'ı okunamaz yapar. İstisna eklemek ya da envanteri değiştirmek `nightshift close`'ta insan onayı gerektirir; kalıcı karar `arch/decisions.yaml`'a yazılır.

## Kırıcı API değişikliği

`nightshift close` ayrıca kırıcı API değişikliğini onaya bağlar (`*Out`'tan alan çıkması ya da tip değişmesi; `*In`'e varsayılansız alan eklenmesi, `*In`'den alan çıkması, varsayılanın kalkması, tipin daralması). Tabanda kendi tanımı dışında kaynakta hiç geçmeyen sınıf (scaffold yer tutucusu) yayınlanmamıştır, sayılmaz. Bu `nightshift layout check`'in bir kodu değildir; ayrıntı [contracts.md](contracts.md)'de.
