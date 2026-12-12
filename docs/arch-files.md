# arch/ klasörü ve nightshift'in proje dosyaları

Bu belge, nightshift'in bir projede tuttuğu bütün dosyaların başvurusudur: `arch/` altındaki mimari kayıtlar (`architecture.yaml`, akış dosyaları, `decisions.yaml`, paket kartları, koddan türetilen `entries`/`auth`/`tests`/`runtime`, `reviews.yaml`, `baseline.json`, `product.md`), `.claude/` altındaki iş durumu (`plan/`, `work/`, `ownership.yaml`, `rules/`) ve eklentinin kendi `schemas/*.json` dosyaları. Her dosya için kim yazdığı (insan, ajan, script), biçimi (gerçek örnekle) ve elle düzenlenip düzenlenmeyeceği yazılıdır. Bir projeyi nightshift ile yöneten ya da `arch/` içinde bir şeyi neden değiştiremediğini merak eden herkes okumalıdır. Kavramlar için [concepts.md](concepts.md), akış dosyasının ayrıntısı için [backend/contracts.md](backend/contracts.md), komutlar için [commands/layout.md](commands/layout.md) ve [commands/plan.md](commands/plan.md) belgelerine bakın.

## Özet tablo

| Dosya | Ne taşır | Kim yazar | Elle düzenlenir mi |
|---|---|---|---|
| `arch/architecture.yaml` | Katmanlar, envanter, veri sahipliği, testler | `nightshift layout init`/`scaffold` (script), insan onayıyla elle | Evet, insan onayıyla |
| `arch/flows/<feature>/<kavram>.yaml` | Akış niyeti (giriş, adımlar, dallar, testler) | Yazar ajan ya da insan; `draft` taslak üretir | Evet; niyet değişikliği onay ister |
| `arch/decisions.yaml` | Mimari kararlar | Ana oturum, yalnız kullanıcı onayından sonra | Yalnız insan onayıyla |
| `arch/resources.yaml` | Dış kaynaklar (veritabanı, e-posta, ödeme…): tür, kullanan infra paketi, bağlantı anahtarları | Ana oturum, insan onayıyla (isteğe bağlı) | Yalnız insan onayıyla |
| `arch/packages/<katman>.<paket>.yaml` | Paket kartı | `nightshift layout facts` (script); `contracts`/`notes` insan; `review` yalnız `nightshift layout review` | Yalnız `contracts` ve `notes` |
| `arch/entries.yaml` | Dışa açık her giriş | `nightshift layout facts` | Hayır (türetilir) |
| `arch/auth.yaml` | Kimlik doğrulama kanıtları | `nightshift layout facts` | Hayır (türetilir) |
| `arch/tests.yaml` | Test özeti, koşulmuş testler | `nightshift layout facts` (`--run` ile `verified`) | Hayır (türetilir) |
| `arch/runtime.yaml` | Süreçler, kuyruk, işler | `nightshift layout facts` | Hayır (türetilir) |
| `arch/reviews.yaml` | Akış başına "doğru/yanlış" gözden geçirmesi | `nightshift layout review <akış>` | Hayır |
| `arch/baseline.json` | Dondurulmuş eski ihlaller | `nightshift layout baseline` | Hayır (yalnız küçülür) |
| `arch/product.md` | Ürün tanımı ve özellik kartları | Ana oturum (`/nightshift:shape`), insan onayıyla | Evet, insan onayıyla |
| `.claude/plan/` | Fazlar ve görevler | `nightshift plan …` komutları | Hayır |
| `.claude/work/` | İş kayıtları, kilitler, olay günlüğü | `nightshift` komutları | Hayır |
| `.claude/ownership.yaml` | Alanlar, riskler, kapı komutları | `nightshift layout ownership --write` taslak; insan düzeltir | Evet (insan) |
| `.claude/rules/` | Alan kuralları, kontrol maddeleri | İnsan / taslak script | Evet (insan) |
| `schemas/*.json` | JSON şemaları (eklentide) | Eklentinin kendisi | Projeye ait değil |

Temel ilke: **aynı bilgi iki dosyada durmaz.** Niyet `flows/`'ta, karar `decisions.yaml`'da, dış kaynak `resources.yaml`'da, geri kalan her şey koddan türetilir. Türetilen bir dosyada elle yapılan değişiklik bir sonraki `nightshift layout facts` ile silinir. Hangi dosyayı kimin yazabileceğini ayrıca koruma betikleri (guard) zorlar: alt ajanlar (writer, tester, reviewer, deployer) `arch/decisions.yaml`, `arch/product.md`, `arch/baseline.json`, `.claude/plan` ve `.claude/work` dosyalarına okuma dışı Bash komutlarıyla dokunamaz, Edit/Write ile yalnız iş kaydındaki dosyalara yazabilir; `facts`, `review`, `baseline` ve `init` komutları alt ajanlara kapalıdır ([safety.md](architecture/safety.md)).

---

## arch/architecture.yaml

**Ne:** projenin mimari bildirimi. Hangi standardın (`backend` ya da `frontend`) ve profilin (`sql`/`nosql`) kullanıldığı, kaynak kökü, her katmanın paket envanteri, veri sahipliği ve test komutu. `nightshift layout check` yerleşimi bu dosyaya göre denetler.
**Kim yazar:** `nightshift layout init` ilk halini yazar; `nightshift layout scaffold` yeni paketi envantere ekler; `nightshift discover finalize` var olan projeden çıkarır. Sonrası insandır.
**Elle düzenlenir mi:** Evet, ama yapısal değişikliktir: dosyayı değiştiren iş `nightshift close`'da insan onayı ister. Writer ajan bu dosyayı yalnız iş kaydında varsa (mimari görev, `--kind arch`) değiştirebilir; yoksa `nightshift block ... yetki-yok` ile durur.

Gerçek örnek (`examples/projects/downloader`):

```yaml
version: 1
standard: backend
profile: nosql          # nosql | sql
root: src/app           # kaynak kökü; son klasör adı paket adıdır
inventory:
  infra: [store, fetcher, transcoder, objects]
  lib: [media_plan]
  features: [downloads, library]          # soldaki feature yalnız sağındakileri import edebilir
  interface: [http, api]
owns:
  downloads: [downloads]
  library: [media]
tests:
  root: tests
  groups: [unit]
  run: "python3 tests/runner.py {ids}"
  # env: {up: "docker compose -p app-gate -f deploy/docker/compose.yaml up -d --wait db", migrate: "alembic upgrade head && alembic downgrade -1 && alembic upgrade head", run: "DATABASE_URL=postgresql://app_user:app@localhost:55432/app python -m pytest {ids}", down: "docker compose -p app-gate -f deploy/docker/compose.yaml down -v"}
exceptions: []
allow_files: []
confine: {}
```

| Anahtar | Anlamı |
|---|---|
| `standard`, `profile`, `root` | Standart, veri profili, kaynak kökü |
| `inventory` | Katman başına paket listesi (kapalı yerleşim: listede olmayan paket açılamaz). `features` sırası importu belirler (B3) |
| `owns` | Her koleksiyon ya da tablo tek feature'ındır; başkası yalnız o feature'ın servisiyle ulaşır (O1). `shared` herkesin |
| `tests` | `root`, `groups` (unit, integration, e2e…), `run`: tek tek test kimliklerini koşan komut (`{ids}`); `env`: faz çıkışının ortam kapısı (`up` zorunlu, `migrate`, `run`, `down`; projenin kendi kabuk komutları, ayrıntı [plan advance](commands/plan.md#nightshift-plan-advance)) |
| `exceptions` | Gerekçeli istisnalar: `{from: <yol>, to: <ne>, why: "..."}` |
| `allow_files` | Kapalı yerleşimde adı geçen özel dosyalar |
| `confine` | Ek SDK hapsi (paket → izinli yollar) |
| `planned` | Tasarımda öngörülen ama kodu açılmamış paketler (`/nightshift:shape` yazar); kodsuz olması hata değildir, `nightshift layout scaffold` onu envantere taşır |
| `lib: {external: [...]}` | lib katmanına izinli dış paketler; her satır `{module, why}` |
| `context: [Tip]` | Servis metotlarının bağlam olarak alabileceği projeye özgü tipler |
| `deploy:` | Dağıtım senaryosu ve ortamlar ([deploy/overview.md](deploy/overview.md)) |
| `layout: mapped`, `map:` | Standarda uymayan projeyi taşımadan anlatır: gerçek dosyaları katman/paket yerlerine bağlar |

Başka kaynak örnekleri `examples/architecture/` altındadır (`chatbot.yaml`, `downloader.yaml`, `frontend.yaml`, `messaging.yaml`): proje tiplerine göre yalnız envanteri gösteren kısa dosyalardır.

---

## arch/flows/<feature>/<kavram>.yaml

**Ne:** akışın niyeti: bir girişin (`entry`) hangi servis metodunu çağırdığı, kod sırasıyla adımlar, dallar ve her dalın testi. Kod ve testle birlikte "akış = kod = test" üçlüsünü kurar; `verify` bunları karşılaştırır.
**Kim yazar:** yeni projede `/nightshift:shape` ve yazar ajan; var olan projede `nightshift layout draft <feature>` koddan taslak üretir (ekrana basar, yazmaz) ve insan ya da ajan dosyaya kaydeder. `nightshift layout draft --sync <akış>` adımları koda eşitler (yalnız yazar). `/nightshift:describe` açıklama (`summary`, `do`) yazar.
**Elle düzenlenir mi:** Evet. Yalnız açıklama ve adımları koda eşitleme onay istemez; dal, hata kodu, giriş, yeni paket gibi niyet değişikliği `nightshift close`'da insan onayı ister.

Dosya adı feature'ın koddaki alt paket yolunu noktayla izler (düz feature'da `<feature>/<feature>.yaml`; `features/billing/catalog/admin/` için `billing/catalog.admin.yaml`), alt klasör açılmaz; akış kimliği `<feature>.<kavram>.<ad>`dır; dosya başına en çok 12 akış. Eski tek dosya (`arch/flows/<feature>.yaml`) ve iç içe klasör düzeni F0 hatasıdır; `nightshift layout flows-migrate` taşır.

Gerçek örnek (`examples/projects/downloader/arch/flows/library/library.yaml`, kısaltılmış):

```yaml
# Kitaplık: tamamlanmış videolar.

link:
  entry: GET /v1/library/{media_id}/link
  service: LibraryService.link
  steps:
    - {call: "MediaRepo.get", uses: "infra/store:media", out: "row", do: "videoyu bul"}
    - {check: "row is None", raises: "not_found"}
    - {call: "ObjectsClient.signed_url", uses: "infra/objects", do: "imzalı indirme bağlantısı üret"}
  outcomes:
    ok:        {returns: LinkOut, test: test_link_signs_object_url}
    not_found: {error: not_found, test: test_link_unknown_media}
```

Alanların tam anlamı, komutlar (`flow`, `verify`, `plan`, `draft`, `flow-diff`) ve örnekler: [backend/contracts.md](backend/contracts.md). Baştan sona bir akışın yazılışı: [backend/walkthrough.md](backend/walkthrough.md).

---

## arch/decisions.yaml

**Ne:** mimari kararlar: konu, seçim, gerekçe, tarih. Keşif cevapları dahil; yeniden keşif bunları önceki cevap sayar ve aynı soruyu sormaz. Mimari değişiklik önce burada karar olur, sonra `architecture.yaml` değişir.
**Kim yazar:** ana oturum, yalnız kullanıcının onayladığı kararı yazar (`/nightshift:shape`, `/nightshift:discover`, `/nightshift:health`). Alt ajanlar yazamaz; ajan mimari bir öneri bulursa rapor notuna `mimari öneri: …` satırı yazar, ana oturum kullanıcıya sorar.
**Elle düzenlenir mi:** Yalnız insan onayıyla. Dosyayı değiştiren iş `nightshift close`'da insan onayı ister.

`nightshift layout init` boş dosyayı şöyle açar:

```yaml
# Mimari kararlar: her satır insan onayıyla yazılır (konu, seçim, gerekçe).
# Mimari değişiklik önce burada karar olur, sonra architecture.yaml değişir.
decisions: []
```

`nightshift discover finalize` her cevabı tek satırlık bir kayıt olarak yazar (biçim örneği; adlar uydurmadır):

```yaml
decisions:
  - {subject: "backend/app/routers/mixed.py", choice: "order", why: "sipariş ekranının uçları", date: "2026-01-15", by: "kullanıcı", source: "discover"}
```

Bir karar belirli paketleri ya da akışları bağlıyorsa satıra isteğe bağlı `packages: ["features/orders"]` ve `flows: ["orders.checkout"]` alanları yazılır (yine insan onayıyla). `nightshift show <W-xxxx> --for <rol>` bu bağlarla işe dokunan kararları ajana olduğu gibi alıntılar; ana oturum kararı kendi cümlesiyle aktarmaz.

`/nightshift:shape` ile yazılan kayıtlar ayrıca gerekçeyi, reddedilen seçeneği, `reversible: true|false` ve varsayımsa `assumption: true` alanlarını taşır. Kullanıcının henüz cevaplamadığı karar `status: open` ile yazılabilir. Geri dönüşü zor (`reversible: false`) bir karar varsayım ya da açıkken faz planı onaylanmaz (`nightshift plan approve`); kullanıcı onaylayınca `assumption` kaldırılır ya da seçim yazılır. Karar değişince eski satır silinmez: `status: superseded` ve `superseded_by: "<yeni kararın konusu>"` alır, yenisi eklenir. Yerine geçen karar işlere alıntılanmaz; `packages` alanındaki paket kodda duruyorsa `nightshift plan check` temizlik görevi önerir. Standardın "ilk gün karar" istediği konular: tek kiracılı mı çok kiracılı mı (satır `{subject: tenancy, choice: single|multi}`; RLS denetimi bunu okur, [backend/tenancy.md](backend/tenancy.md)), kimlik feature'ının adı, API sürüm kaldırma tarihleri, olay sürümü geçişi, LLM aşım payı.

---

## arch/resources.yaml

**Ne:** projenin dışarıda kimle konuştuğu: kaynak başına bir satır (veritabanı, önbellek, e-posta sağlayıcısı, ödeme, telemetri). Kaynağı kullanan servisler ve kütüphaneler yazılmaz; paket kartlarından türetilir (elle yazılan eşleme ilk değişiklikte bayatlar).
**Kim yazar:** ana oturum, kullanıcının onayıyla (`/nightshift:shape`). Dosya isteğe bağlıdır; yoksa hiçbir şey denetlenmez.
**Elle düzenlenir mi:** Yalnız insan onayıyla.

```yaml
# Dış kaynaklar: niyet, insan onaylı. Servis ve kütüphane eşlemesi koddan türetilir (nightshift layout system).
resources:
  db:       {kind: postgres, via: database, env: [DATABASE_URL], note: "kritik; geliştirmede docker, canlıda yönetilen"}
  mailer:   {kind: email-api, via: mailer, env: [MAIL_TOKEN]}
  calendar: {kind: saas-api, via: calendar, env: [CAL_KEY, CAL_SECRET], note: "gelen: webhooks/calendar"}
  authsaas: {kind: saas-api, via: authsaas, env: [AUTH_KEY], status: removed, decision: "kimlik sağlayıcı"}
```

Her kaynak tek satırlık akış eşlemesidir (`{...}` satır kırılmaz) ya da girintili blok.

| Alan | Anlamı | Denetlenir mi |
|---|---|---|
| `via` | Kaynağı kullanan infra paketinin adı | Evet: envanterde olmalı; envanterdeki her infra paketi bir kaynağa bağlı olmalı (`telemetry` süreç kurulumudur, sayılmaz) |
| `env` | Bağlantı ortam anahtarları | Evet: kod okumalı (Settings alanı ya da doğrudan okuma), örnek ortam dosyasında (`.env.example`) olmalı |
| `status` | `active` (varsayılan) ya da `removed` | Kaldırılan kaynağın paketi, kodda okunan ya da örnek ortam dosyasında duran anahtarı uyarı verir; etkin bir kaynağın da kullandığı paket ve anahtar sayılmaz (sağlayıcı değişimi) |
| `decision` | Kaldırma kararının konusu (`arch/decisions.yaml` `subject`) | Evet: `removed` kaynakta olmalı, karar kaydında bulunmalı ve açık ya da yerine geçilmiş olmamalı |
| `kind`, `note` | Tür (compose eşleşmesinde de kullanılır) ve serbest not (kritiklik, ortam farkı, gelen uç) | Hayır; `nightshift layout system` gösterir |

Sapmalar `nightshift layout check`'te `RS` uyarısıdır ([backend/rules.md](backend/rules.md)). `nightshift layout system` kaynak → infra paketi → kullanan paketler → ortam anahtarı → compose servisi zincirini ve sapmaları gösterir; dosya yoksa kaynak olabilecek infra paketlerini ve koddaki ortam anahtarlarını listeler.

---

## arch/packages/<katman>.<paket>.yaml

**Ne:** paket kartı: paketin amacı, türü (`pure`, `engine`, `adapter`, `data`, `feature`), bağımlılıkları, kullananlar, `operations` (giriş, çıkış, attığı hata kodları, etkileri, hangi akışlarda geçtiği, testi, kod yeri) ve tipler. Dosya açmadan paketi anlamak için ajanlar bunu okur (`nightshift layout anchor`, `nightshift layout api`).
**Kim yazar:** `nightshift layout facts` kodu okuyup yazar. `contracts` ve `notes` alanları insanındır ve yeniden üretimde korunur. `review` alanını yalnız `nightshift layout review <katman/paket>` yazar (insan kararı, kaynak özetiyle damgalar).
**Elle düzenlenir mi:** Yalnız `contracts` ve `notes`. Diğer her şey bir sonraki `facts`'te silinir. Kaynak değişince onaylı kart `bayat` olur (`check` PK uyarısı).

Gerçek örnek (`examples/projects/identity/arch/packages/lib.passwords.yaml`, kısaltılmış):

```yaml
package: lib/passwords
kind: pure
purpose: "Parola özeti: üret ve doğrula (I/O yok)."
review: {state: "bekliyor", at: "", hash: ""}
contracts: []
notes: []
depends: {lib: [], infra: [], features: [], external: []}
used_by: [features/identity]
ports: {}
lib:
  surface: {functions: [hash_password, verify_password]}
  purity: {state: saf, exceptions: []}
  ...
operations:
  "hash_password": {in: "password: str", out: "str", flows: [identity.identity.register], used_by: [features/identity], tests: {}, code: "src/app/lib/passwords/hashing.py:4"}
  "verify_password": {in: "password: str, digest: str", out: "bool", flows: [identity.identity.login], used_by: [features/identity], tests: {}, code: "src/app/lib/passwords/hashing.py:8"}
types: []
```

Kartları okuma sırası ve onay: `nightshift layout packages` (infra → lib → feature'lar; bağımlılık önce); onay: `nightshift layout review lib/media_plan` → `onaylandı: arch/packages/lib.media_plan.yaml` ve kartta `review: {state: "onaylandı", at: "2026-12-09", hash: "bba3e46427d7"}`. `depends.external` dış kütüphaneleri kilit dosyasındaki (`uv.lock`, `poetry.lock`, `requirements.txt`) sürümle yazar. Feature ve lib kartlarında kavram haritası (`concepts`/`lib` bölümü) bilgidir, kural değildir.

---

## Türetilen dosyalar: entries, auth, tests, runtime

Dördü de koddan üretilir ve başlarında bunu söyler. **Kim yazar:** `nightshift layout facts` (script). **Elle düzenlenir mi:** Hayır; `check` bunları kodla karşılaştırır ve uyuşmazsa AR uyarısı verir (`ana dalda nightshift layout facts ile yenile`). Görev dallarında yazılmaz (paralel dallar aynı dosyayı yazar, birleşmede çakışır): yazar ve ajanlar ellemez; `nightshift close --merge` birleşmeden sonra `facts`'i kendisi koşar ve değişeni ayrı commit'ler (`chore(arch): türetilen dosyaları yenile`).

Komut:

```bash
nightshift layout facts                  # dört dosyayı ve paket kartlarını yeniler
nightshift layout facts --run [tür…]     # ayrıca test türlerini koşar ve tests.yaml verified'a yazar
```

```
$ nightshift layout facts
facts: arch/entries.yaml, arch/auth.yaml, arch/tests.yaml, arch/packages/infra.store.yaml, arch/packages/lib.passwords.yaml, arch/packages/features.identity.yaml yenilendi
```

### arch/entries.yaml

Dışarı açılan her giriş (HTTP, CLI, iş, zamanlanmış iş, webhook, ws, tool, event): kod yeri, kimlik doğrulama, bağlı akış, giriş başına test dosyası sayısı.

```yaml
# özet: http 3 · akışı olan 3, akışsız 0 · testi bulunmayan 3
http:
  identity:
    - {at: "POST /v1/auth/login", code: "src/app/interface/api/routes/identity.py:16", auth: "public", flow: "identity.identity.login", tests: {}}
    - {at: "POST /v1/auth/register", code: "src/app/interface/api/routes/identity.py:11", auth: "public", flow: "identity.identity.register", tests: {}}
```

Webhook, realtime ve mcp yüzeylerinin girişleri sağlayıcı ya da kanal tablosundan (`EVENTS`, `CHANNELS`, `TOOLS`) okunur; yüzeyin giriş dosyasına (`app.py`) elle eklenen HTTP ucu (ör. `POST /webhooks/billing`) da `http` altında, yüzeyin önekiyle listelenir. Şablonun `HANDLERS` listesinden seçen genel dağıtıcısı (`POST /webhooks/{provider}`) uç sayılmaz. İşleyici klasöründeki (`providers/` …) dosyalara ve websocket'e elle yazılan uçlar listelenmez; onları tabloya kaydet.

`flow` boşsa giriş akışsızdır (F4 hatası). `tests` HTTP için yol eşleşmesiyle, CLI için komutla, iş için iş adıyla hesaplanır.

### arch/auth.yaml

Kimlik doğrulama kanıtları: mekanizma (çerez, bearer, jwt, totp, parola özeti… dosya:satır), koruyucular ve uç sayıları, ara katman önekleri, açık uçlar. `mechanism` yalnız kanıttır; hangi stratejinin geçerli olduğu insan kararıdır ve `decisions.yaml`'a yazılır.

```yaml
# özet: 3 HTTP ucu · koruyuculu 0 · açık 3 · isteğe bağlı oturum 0
mechanism: {}
guards: {}
middleware:
  - {name: request_id, at: "src/app/interface/http/middleware/request_id.py:1", prefixes: []}
public:
  - "POST /v1/auth/login"
  - "POST /v1/auth/register"
```

### arch/tests.yaml

Test türleri (unit, integration, e2e, smoke, özel) için dosya ve test sayısı, testi olmayan girişler ve `verified`. `verified` yalnız `nightshift layout facts --run` testleri gerçekten koşunca dolar (sonuç, commit, tarih); koşulmamışsa hiçbir şey doğrulanmış sayılmaz.

```yaml
# özet: 1 dosya, 6 test · testi bulunmayan giriş 3/3 · testi bulunmayan akış dalı 0/6
root: "tests"
run: "python -m pytest -q {ids}"
kinds:
  unit: {files: 1, tests: 6}
untested_entries:
  - "POST /v1/auth/login"
verified: {}   # testler bu araçla henüz koşulmadı: hiçbir şey doğrulanmış sayılmaz
```

### arch/runtime.yaml

Süreçler (api, worker, cli), kuyruk arka ucu ve kanıtı (veritabanı `SKIP LOCKED`, redis, kütüphane), uyandırma (pg-notify, pub/sub), işler ve zamanlanmış işler (runner, feature, akış). Kuyruğun türü kanıttan okunur, karar değildir; değişiklik `decisions.yaml`'a yazılır. Kanıtı olmayan alan boştur.

```yaml
processes:
  api: {entry: "src/app/interface/http/server.py"}
queue:
  backend: "-"   # db: tablo + SKIP LOCKED talep; redis: liste/akış; library: kuyruk kütüphanesi
  evidence: {}
  wake: {}
jobs:
  - {name: "download", runs: "DownloadsService.run", feature: "downloads", code: "src/app/worker/kinds.py:4", flow: "downloads.downloads.run"}
schedules: []
```

(`jobs` satırı `examples/projects/downloader` projesindendir.)

---

## arch/reviews.yaml

**Ne:** `/nightshift:health` becerisi her akışı düz dille anlatıp kullanıcıya sorar; kullanıcının cevabı (`doğru`, `yanlış`, `bilmiyorum`) ve kararları burada durur. Kayıt akışın niyet ve kod özetini (`hash`) taşır: biri değişince akış `bayat` olur ve yeniden sorulur.
**Kim yazar:** yalnız `nightshift layout review <akış> --state … --note …` (kullanıcının cevabından sonra; alt ajanlara kapalı).
**Elle düzenlenir mi:** Hayır.

```
$ nightshift layout review downloads.downloads.status --state doğru --note "durum salt okur"
downloads.downloads.status: doğru (arch/reviews.yaml)
```

```yaml
# Akış gözden geçirmeleri (/nightshift:health): kullanıcının cevabı. Elle düzenlenmez; nightshift layout review <akış> yazar.
flows:
  "downloads.downloads.status": {state: "doğru", at: "2026-12-09", hash: "2fa62a13301e", note: "durum salt okur"}
```

Durum görmek için `nightshift layout reviews` (`bakılmadı`, `doğru`, `yanlış`, `bilmiyorum`, `bayat`).

---

## arch/baseline.json

**Ne:** var olan projeyi nightshift'e bağlarken bulunan eski ihlallerin dondurulmuş listesi. `check` bu satırları saymaz ama özet satırında sayısını söyler (`tabanda 1 eski hata`); yeni ihlaller engellenir. Liste yalnız küçülür.
**Kim yazar:** `nightshift layout baseline` (insan ya da ana oturum; writer ve diğer alt ajanlar çalıştıramaz). Büyütmek `--accept-growth` ister ve `nightshift close`'da onay gerektirir.
**Elle düzenlenir mi:** Hayır.

Biçim: `[kural, yol, mesaj]` üçlülerinin JSON listesi.

```
$ nightshift layout baseline
arch/baseline.json: 1 ihlal (önce 0)
```

```json
[
 [
  "C1",
  "infra/database/repos/scope_bad.py",
  "kiracı ve istek ayarı transaction'la sınırlıdır: SET LOCAL ya da set_config(..., true); oturum düzeyi ayar havuzdaki bağlantıyla sonraki isteğe sızar"
 ]
]
```

Listeyi yazmadan görmek: `nightshift layout baseline --list` (kural ve pakete göre sayılar; `--details` her kaydı basar).

---

## arch/product.md

**Ne:** ürünün düz dille tanımı: kim için, hangi sorun, başarı ölçüsü, özellik kartları, faz planı. `/nightshift:shape` bu dosyayı yazar; sonraki istekler bu kartlara bağlanır.
**Kim yazar:** ana oturum, kullanıcıyla konuşarak ve onayıyla. Alt ajanlar yazamaz (koruma engeller). Var olan projede bir kez geriye dönük yazılır (koddan çıkan özellik haritası kullanıcıya doğrulatılır).
**Elle düzenlenir mi:** Evet, insan onayıyla.

Başlıklar sabittir (Türkçe, bir sayfayı geçmez): `Ürün` · `Kim için, hangi sorun` · `Başarı ölçüsü` · `İştah` · `Kapsam dışı` · `Özellikler` (özellik başına kart: amaç, kullanan, veri, dış servis, bağlı olduğu özellik, faz) · `Temel kararlar` · `En riskli varsayım` · `Neden başarısız olabilir` · `Fazlar` · `Varsayımlar` · `Sözlük`.

---

## .claude/plan/

**Ne:** fazlı işin tek yeri. `nightshift plan` komutlarının okuduğu ve yazdığı plan.

```
.claude/plan/
├── index.yaml     faz başına tek satır
├── P1.yaml        bir fazın amacı, çıkış akışları, görev başına tek satır
├── backlog.yaml   birikim: fazsız bulgular, paket + konu başına tek madde (nightshift flag --backlog)
├── M.yaml         bakım şeridi: faz dışı küçük düzeltmeler (görev başına onay; faz geçişini tutmaz)
└── archive/       biten fazlar ve özetleri (P<n>.summary.md: iş başına tek satır)
```

**Kim yazar:** `nightshift plan init|phase|add|approve|drop|advance|accept-skip|triage` ana oturumun komutlarıdır; görev satırlarındaki `status`, `work`, `on` alanlarını yalnız nightshift yazar (`take` → taken, `close` → done…). Writer ajan yalnız `nightshift flag` ile öneri açabilir; reviewer da yalnız `nightshift flag <iş> <hedef> "<neden>" --backlog` ile birikime yazabilir (tester bayrak açmaz).
**Elle düzenlenir mi:** Hayır. Dosyaların başındaki yorum bunu söyler.

`nightshift plan init` dosyaları açar ve ortak kayıt dosyaları için `.gitattributes` (`merge=union`) yazar; `.claude/plan` ve `.gitattributes` commit edilmelidir (worktree'ler birleştirme kurallarını tabandan alır):

```
$ nightshift plan init
.claude/plan/index.yaml
.claude/plan/backlog.yaml
.gitattributes (7 union kuralı)
commit et: .gitattributes ve .claude/plan (worktree'ler birleştirme kurallarını tabandan alır)
```

`index.yaml` ve bir faz dosyası (`nightshift plan phase P1 --title … --goal … --exit <akış>` ve `nightshift plan add P1 --kind build --title … --touch features/downloads --flow <akış>` sonrası):

```yaml
# nightshift plan: fazlar (her faz .claude/plan/<P>.yaml; biten faz archive/ altında).
phases:
  P1: {title: Ilk surum, status: planned}
```

```yaml
# P1 fazı. Görev satırlarının status, work ve on alanlarını yalnız nightshift yazar; elle düzenleme.
title: Ilk surum
goal: Kullanici indirme baslatir
exit: [downloads.downloads.request]   # faz ancak bu akışlar tamamlanmış görevlerle verify edilince biter
status: planned
tasks:
  P1-F01: {kind: build, title: Indirme istegi, touches: [features/downloads], flows: [downloads.downloads.request], status: todo}
```

Görev kimliği `P<faz>-<katman kodu><sıra>`'dır (`P1-F01`: faz 1, feature katmanı, sıra 01). Plan komutları [commands/plan.md](commands/plan.md) belgesindedir.

---

## .claude/work/

**Ne:** iş kayıtları, kilitler ve olay günlüğü. Bir iş (`W-0001`) açıldığında worktree'si, dosyaları, kapıları ve durumu burada izlenir.

```
.claude/work/
├── W-0001-mediaout-sadelestir.yaml    iş kaydı (id + başlıktan türeyen ad)
├── events.jsonl                       olay günlüğü (her satır bir olay)
├── locks/                             işin tuttuğu kaynak kilitleri
└── archive/<faz|yıl>.jsonl            kapanan işlerin olayları (nightshift archive; faz görevinin işi faz dosyasına)
```

**Kim yazar:** yalnız `nightshift` komutları (`open`, `claim`, `report`, `approve`, `close`…); ajanlar `nightshift report`, `nightshift beat`, `nightshift block` gibi komutlarla dolaylı yazar. Bash ya da Edit ile elle yazmak koruma tarafından engellenir.
**Elle düzenlenir mi:** Hayır.

İş kaydı (gerçek koşudan, kısaltılmış; mutlak yollar `<…>` ile değiştirilmiştir):

```yaml
id: W-0001
title: MediaOut sadelestir
status: done
owner: main-session
risk: C2
files:
  - src/app/features/library/schema.py
  - src/app/features/library/service.py
gates:
  - lint
  - test
requires:
  review: true
  approval: false
rounds: 0
max_rounds: 2
branch: nightshift/W-0001
base: 74089f36ac245a4d66955c1a2af2d05d786c893a
worktree: <proje>-wt/W-0001
opened: 2026-12-09T21:10:33
deadline: 2026-12-09T22:10:33
next: writer
gate_commands:
  lint:
    - nightshift layout check
  test:
    - python3 tests/runner.py tests
```

Olay günlüğü (`events.jsonl`, her satır JSON; kısaltılmış):

```json
{"t": "2026-12-09T21:10:33", "who": "main-session", "item": "W-0001", "event": "created", "why": "MediaOut sadelestir", "data": {"files": ["src/app/features/library/schema.py", "..."], "risk": "C2", "requires": {"review": true, "approval": false}, "gates": ["lint", "test"]}}
{"t": "2026-12-09T21:10:41", "who": "main-session", "item": "W-0001", "event": "report", "data": {"role": "tester", "commit": "45bc010015…", "dirty": 0, "gates": {"lint": {"result": "pass"}, "test": {"result": "pass"}}}}
{"t": "2026-12-09T21:10:46", "who": "main-session", "item": "W-0001", "event": "approved", "why": "istemciler seconds kullanmiyor", "data": {"commit": "45bc010015…"}}
{"t": "2026-12-09T21:10:46", "who": "main-session", "item": "W-0001", "event": "status", "from": "in_progress", "to": "done", "why": "tamam", "data": {"kind": "closed"}}
```

Durumu okumak için `nightshift status`, `nightshift show W-xxxx`, `nightshift next`, `nightshift digest`. Rol ve iş akışı için [agents.md](architecture/agents.md) ve [concepts.md](concepts.md).

---

## .claude/ownership.yaml

**Ne:** hangi yolun hangi alana, kural dosyasına, riske ve kapı komutuna ait olduğu. Risk sınıfı (örnekte `C0`, `C2`, `C3`) kapanışta inceleme ve insan onayı gerekip gerekmediğini belirler; kapı komutları tester'ın koştuğu lint ve test komutlarıdır.
**Kim yazar:** `nightshift layout ownership` haritadan bir taslak üretir (`--write` ile dosyayı yazar, dosya yoksa); hassas alanı (veri modeli, kimlik, yetki, para) ad ve katmandan tahmin eder. Taslak tahmindir; insan gözden geçirir ve düzeltir. `nightshift discover finalize` bunu bir kez yazar.
**Elle düzenlenir mi:** Evet (insan). `.claude/ownership.yaml` kendisi `arch` alanındadır ve C3'tür: değişikliği insan onayı ister.

Gerçek örnek (`examples/projects/downloader` için üretilen taslak, kısaltılmış):

```yaml
version: 1
max_rounds: 2
budget_minutes: 60
gate_timeout_minutes: 20
areas:
  sensitive:            # infra/store: veri modeli
    paths: ["src/app/infra/store/**"]
    risk: C3
    rules: .claude/rules/project.md
    lint: ["nightshift layout check"]
    test: ["python3 tests/runner.py tests"]
  arch:                 # mimari haritası, kurallar ve bu dosya: yapısal değişiklik
    paths: ["arch/**", ".claude/ownership.yaml", ".claude/rules/**"]
    risk: C3
    rules: .claude/rules/project.md
  code:
    paths: ["src/**", "tests/**"]
    exclude: ["src/app/infra/store/**"]
    risk: C2
    rules: .claude/rules/project.md
    lint: ["nightshift layout check"]
    test: ["python3 tests/runner.py tests"]
  docs:
    paths: ["docs/**", "*.md"]
    exclude: ["arch/**", ".claude/**"]
    risk: C0
    rules: .claude/rules/project.md
unowned: []
risk:
  C0: {review: false, approval: false, note: "belge, yorum"}
  C2: {review: true, approval: false, note: "uygulama kodu"}
  C3: {review: true, approval: true, note: "veri modeli, kimlik, yetki, para, mimari"}
```

| Anahtar | Anlamı |
|---|---|
| `max_rounds`, `budget_minutes`, `stale_after_seconds`, `gate_timeout_minutes` | İş başına inceleme turu, süre bütçesi (dakika), yaşam sinyali kesiliş süresi (saniye), tek kapının süre sınırı (dakika, varsayılan 20) |
| `areas.<ad>.paths` / `exclude` | Alana giren yollar (glob) ve çıkarılanlar |
| `areas.<ad>.risk` | Risk sınıfı; `risk:` tablosuna işaret eder |
| `areas.<ad>.rules` | Alanın kural dosyası (`.claude/rules/…`) |
| `areas.<ad>.lint` / `test` | Kapı komutları; bir işin dosyaları birden çok alana düşerse hepsinin komutu koşar |
| `areas.<ad>.locks` | Aynı anda tek işin tutabileceği kaynak adları |
| `unowned` | Hiçbir alana girmeyen ama bilerek serbest bırakılan yollar (`nightshift unowned` listeler) |
| `risk.<sınıf>` | `review` ve `approval` bayrakları: inceleme ve insan onayı gerekir mi |

Bir yolun alanını sormak için `nightshift area <yol>`. Şema: `schemas/ownership.schema.json`.

---

## .claude/rules/

**Ne:** alan kuralları (`project.md` gibi, ownership `rules:` alanının gösterdiği dosyalar) ve inceleyicinin kontrol maddeleri (`.claude/rules/checks/`). Yazar ve inceleyici ajanlar ilgili alan kuralını okur.
**Kim yazar:** `nightshift layout ownership --write` kısa bir `project.md` taslağı da yazar; sonrası insandır.
**Elle düzenlenir mi:** Evet (insan); `arch` alanında olduğu için değişiklik onay ister.

Taslak örnek:

```markdown
# Proje kuralları

- Yerleşim ve import yönü: `nightshift layout check` (standart: backend, profil: nosql). Temiz olmadan teslim yok.
- Mimari haritası `arch/` altındadır; türetilen dosyalar elle düzenlenmez.
- Akışın niyeti `arch/flows/<feature>/<kavram>.yaml`'dadır; kod ona uyar, her dalın testi vardır (`nightshift layout verify`).
```

Projenin `AGENTS.md` dosyasına eklenmesi önerilen "ne nerede" tablosu `examples/AGENTS.snippet.md` içindedir.

## .claude/discover/

Var olan projeyi keşfederken (`nightshift discover`) geçici notlar burada durur (envanter önbelleği, sorular, cevaplar). Git'e alınmaz ve `nightshift discover finalize` açık soru kalmayınca kalıcı sonucu `arch/` altına döküp bu klasörü siler. Elle düzenlenmez; cevaplar `nightshift discover answer` ile verilir ([commands/discover.md](commands/discover.md)).

---

## schemas/*.json

Bunlar projenin değil eklentinin dosyalarıdır (`<eklenti>/schemas/`): nightshift'in kendi kayıtlarının JSON Schema tanımları. Çalışma zamanında yüklenmezler; eklentinin testleri kayıtların biçimini bunlara karşı doğrular. Bir kaydın alanlarını merak ediyorsanız başvuru olarak okuyun.

| Dosya | Neyi tanımlar |
|---|---|
| `work-item.schema.json` | İş kaydı (`.claude/work/W-*.yaml`): `id` (`W-0001`), `title`, `status` (`in_progress`, `awaiting_human`, `awaiting_report`, `awaiting_review`, `awaiting_tests`, `blocked`, `stalled`, `done`, `abandoned`, `cancelled`), `owner`, `files`, `gates`, `gate_commands`, `requires`, `rounds`, `branch`, `base`, `worktree`, `block`, `flows`, `locks`… |
| `event.schema.json` | Olay günlüğü satırı (`.claude/work/events.jsonl`): `t`, `who`, `item` (`W-0001`, `D-0001`, `P1`, `P1-F01`), `event` (`created`, `status`, `note`, `report`, `approved`, `rejected`, `mode_change`, `plan`), `from`, `to`, `why`, `data` |
| `ownership.schema.json` | Sahiplik dosyası (`.claude/ownership.yaml`): `areas`, `risk`, `max_rounds`, `budget_minutes`, `stale_after_seconds`, `gate_timeout_minutes`, `unowned` |

Bu şemaların `.claude/work/` içinde tuttuğunuz dosyalarla birebir aynı olması gerekmez: örneğin gerçek iş kayıt dosyasının adı `W-0001-<başlık>.yaml`'dır, şema başlığı `W-*.yaml` der.

---

## Hangi komut hangi dosyayı yazar

| Komut | Yazdığı dosya |
|---|---|
| `nightshift layout init` | `arch/architecture.yaml`, `decisions.yaml`, türetilen dosyalar |
| `nightshift layout scaffold` | Yeni paket dosyaları, `architecture.yaml` envanteri |
| `nightshift layout facts` | `entries`, `auth`, `tests`, `runtime`, `packages/*.yaml` (`contracts`, `notes`, `review` korunur) |
| `nightshift layout draft --sync` | Bir akış dosyasının `steps` listesi |
| `nightshift layout review` | `reviews.yaml` ya da kartın `review` alanı |
| `nightshift layout baseline` | `baseline.json` |
| `nightshift layout ownership --write` | `.claude/ownership.yaml`, `.claude/rules/project.md` |
| `nightshift plan …` | `.claude/plan/*`, `.gitattributes` |
| `nightshift open/report/approve/close…` | `.claude/work/*` |

İlgili: [backend/overview.md](backend/overview.md), [backend/contracts.md](backend/contracts.md), [concepts.md](concepts.md), [internals.md](architecture/internals.md).
