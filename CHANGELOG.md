# Değişiklik günlüğü

## 1.14.0

Bakım şeridi ve faz arşivi: fazsız küçük düzeltme planın içinde, biten fazın işleri tek satırlık özetle ([#9](https://github.com/Arslanex/nightshift/issues/9)).

- Bakım şeridi `M`: `nightshift plan add M ...` ile açılan kalıcı, fazsız şerit (`.claude/plan/M.yaml`, durum `lane`, görev `M-I01`). Görev `proposed` başlar, tek tek onaylanır (`plan approve M-I01`); faz bitişini, `plan advance`'i ve `archive`'i tutmaz, kendisi arşivlenmez. `nightshift next` şerit görevlerini faz görevlerinden sonra verir ve faz geçişi önerisini gizlemez; paket ve dosya çakışması kuralları aynıdır. `arch` görevi ve envanterde olmayan paket şeride girmez. Şerit işi borcunu ve bayrağını etkin fazın görevine bırakabilir.
- `plan triage <B> plan` `--task` olmadan maddenin paketine şeritte `fix` görevi açar (`todo`: karar kullanıcının onayıdır); yinelenen karar aynı görevi kullanır.
- Faz arşivi: faz görevinin işi `.claude/work/archive/<faz>.jsonl`'a gider (şerit ve plansız iş yıl dosyasına); arşivlenen faz için `.claude/plan/archive/<faz>.summary.md` yazılır: iş başına durum, commit, risk, inceleme hükmü, inceleme sayısı, onay nedeni. Arşiv satırı artık risk ve tur taşır. Şemalar `M-` kimliğini tanır.
- `nightshift show` arşivlenmiş işi arşiv satırından gösterir.
- Yapılmayanlar: şerit için ayrı plan onayı, süre sınırı ya da biten görevlerinin budanması; olay günlüğünün faza bölünmesi; "bu dosyayı hangi iş değiştirdi" geçmiş komutu; faz düzeyi süre ve tur toplamı; eski yıl dosyalarındaki işlerin faz dosyalarına taşınması ve önceden arşivlenmiş fazlara özet; özetin `digest`'e girmesi.

## 1.13.0

Dış kaynak kaydı: projenin dışarıda kimle konuştuğu tek yerde ve kodla karşılaştırılarak ([#15](https://github.com/Arslanex/nightshift/issues/15)).

- `arch/resources.yaml` (isteğe bağlı, insan onaylı niyet): kaynak başına `kind`, `via` (kullanan infra paketi), `env` (bağlantı anahtarları), `status: removed` ve `decision`, serbest `note`. Servis ve kütüphane eşlemesi yazılmaz, koddan türetilir.
- Yeni uyarı RS (yalnız kayıt varsa): `via` paketi envanterde yok; hiçbir kaynağa bağlı olmayan infra paketi (`telemetry` hariç); bağlantı anahtarını kod okumuyor ya da `.env.example`'da yok; kaldırılan kaynağın paketi, okunan ya da örnek ortam dosyasında duran anahtarı; kaldırma kararı yazılmamış, karar kaydında yok ya da geçerli değil; bozuk kayıt (yinelenen anahtar ya da kaynak dahil). Sağlayıcı değişiminde etkin kaynağın da kullandığı paket ve anahtar kaldırılan kaynak için uyarı vermez.
- `nightshift layout system [--resource <ad>]`: kaynak → infra paketi (dış kütüphane, sürüm) → kullanan paketler → ortam anahtarı → compose servisi ve portu; kaynağa bağlı olmayan ortam anahtarları ve sapmalar. Kayıt yoksa kaynak olabilecek infra paketlerini ve koddaki ortam anahtarlarını listeler. Yalnız okur; bütün ajanlara açık.
- Şekillendirme: yeni üründe init'ten sonra kartların dış servis sütunundan kayıt yazılır; keşifle bağlanan projede `layout system` listesinden yazılıp onaylatılır; yeni dış kaynak görevden önce kayda girer.
- Yapılmayanlar: dışa açılış kaydı (`exposure`: alan adı, kenar sunucu, yollar, canlı süreçler) ve nginx/compose karşılaştırması; `plan check`'te kayıtsız kaynak onay satırı; kaynağa bağlı olmayan ortam okuması için uyarı (`layout system` listeler; ayar anahtarlarıyla karışıp gürültü yapardı); `via` eksiğinin hataya yükselmesi.

## 1.12.0

HTTP çekirdeği feature bilmez: paylaşılan güvenlik yapı taşları çekirdekte, feature kuralı yüzeyin `deps.py`'sinde; websocket kapanış kodu hata tablosundan ([#11](https://github.com/Arslanex/nightshift/issues/11)).

- `interface/http/security/`: `bearer` (taşıyıcı jeton okuma) ve `signature` (`valid_hmac`: onaltılık HMAC, sabit zamanlı karşılaştırma). Feature bilmez, yüzeyler paylaşır.
- `interface/api/deps.py` ve `interface/admin/deps.py`: `caller`, rol kapısı gibi feature'a bağlı bağımlılıklar yüzeyde, servisi çağırarak. Ortak kayıt dosyası `interface/*/deps.py`.
- Yeni uyarı B2: çekirdek (`deps.py`, `security/`, `middleware/` dahil) feature import ederse.
- Websocket: `errors.close_code(kod)` = 4000 + HTTP durumu (5xx ya da tabloda yoksa 1011). realtime bağlantıyı önce kabul eder, iş hatasında bu kodla kapatır, istemci ayrılınca kanal akışını kapatır. Belge: çekirdek zinciri websocket'e dokunmaz; kimlik ve Origin denetimi realtime'ın kendi ara katmanında, el sıkışmada.
- Belgeler: çekirdek ve yüzeylerin tek uygulama olduğu çizim, üç seviyeli ara katman, `caller` örnekleri yüzeyin `deps.py`'sinde ve `bearer` ile.
- Var olan projede geçiş (elle): `standards/backend/surfaces/http/security/` klasörünü `interface/http/security/`'ye kopyala; `interface/api/deps.py` aç; `interface/http/deps.py`'deki `caller` ve feature import'larını oraya taşı, rotaların import'unu güncelle. B2 uyarısı kalmayınca tamam.
- Yapılmayanlar: yüzeylerin `interface/http/<yüzey>/` altına taşınması ve geçiş komutu, `scaffold`'un `main.py` yüzey listesine satır eklemesi, realtime için şablon kimlik ara katmanı.

## 1.11.0

infra istemci paketlerinin şekli: dosya başına tek rol, paket içi tek yön; sağlayıcı hataları ve Retry-After core'dan ([#13](https://github.com/Arslanex/nightshift/issues/13)).

- Şekil (`core.yaml` `client_shape`): veri paketi ve `telemetry` dışındaki infra paketi `__init__`, `errors`, `types`, `parse`, `credentials`, `verify`, `client` dosyalarını taşır; `client.py` zorunlu; içe alma `errors → types → parse → credentials → verify → client` yönünde. Veri paketi adla değil içerikle tanınır (`repos/`, `migrations/`, `engine.py`, `uow.py`).
- İskelet: `layout scaffold infra <ad> --traits parse,credentials,…` rol dosyalarını açıklamalarıyla açar. Eski projeye `core/retry.py` yazar; `ProviderError` yoksa not düşer. `storage` gibi veri adı taşıyan istemci `--kind client` ile açılır.
- core: `retry.py` (`retry_after(başlık, now, cap)`: sayı ve HTTP tarihi; negatif, ondalık, okunamayan değer `None`; geçmiş tarih 0; üst sınır 10⁹ saniye) iskelete girdi.
- Denetim (uyarı): şekil dışı dosya, eksik `client.py`, ters iç import (A4; eşlemeli yerleşimde bakılmaz); istemci modülü 200 kod satırını aşınca SZ; CR: yerleşik hatadan türeyen sağlayıcı hatası, paket `core.retry` kullanmadan "Retry-After" geçmesi, iki infra paketinde aynı gövdeli özel yardımcı (adlardan bağımsız).
- Örnek `downloader`: `FetchError` `core.errors.Unavailable`'dan türer.
- Yapılmayanlar: mimari kaydında `kind` ve `traits`, `layout shape` komutu, görev ve paket kartında rol tablosu, var olan pakete rol dosyası ekleyen komut, üstel bekleme (`backoff`), uyarıların hataya çıkması.

## 1.10.0

core projenin küçük teknik standartlarının yeri: saat, kimlik, bağlam; ayarlar açılışta, kayıt JSON ve istek kimlikli ([#14](https://github.com/Arslanex/nightshift/issues/14)).

- Standart: core'a giriş için beş şart (katman importu yok, giriş-çıkış yok, teknik kavram, en az iki katman ya da her projede gerekli, seyrek değişir). Şartları sağlayan şey listede olmasa da core'a girer. İhtiyaç doğunca eklenen modüller (retry, secret, redact, pagination, values, health, idempotency) ve core'a girmeyenlerin yeri (singleton bootstrap'ta, ortam config'te, kayıt yapılandırması `infra/telemetry`'de) `standards/backend/README.md`'de.
- İskelet core: `clock.py` (zaman standardı: `Clock`, `SystemClock`, saat dilimi farkında UTC, ISO "Z"), `ids.py` (`new_id()`, zaman sıralı UUIDv7), `context.py` (istek ve iş bağlamı, contextvars), `errors.py`'de sağlayıcı hata ailesi (`ProviderError`, `RateLimited`, `Unavailable`, `Rejected`, `Misconfigured`). Olay zarfı kimliği `new_id`, correlation ve causation varsayılanı bağlamdan.
- config: `Settings.from_env()` ortamı açılışta bir kez okur; eksik ya da boş zorunlu değişkenlerin hepsi tek hatada. `bootstrap.start()` ayarları yükler ve kaydı yapılandırır; `main.py` onu çağırır.
- Kayıt: yeni projeler `infra/telemetry` ile gelir (satır başına JSON, bağlamdaki istek ve correlation kimliği). İstek kimliği ara katmanı bağlamı doldurur, çöken isteği istek kimliğiyle kaydeder; uvicorn `log_config=None` ile aynı JSON'a akar. Var olan projede `layout scaffold infra telemetry --kind telemetry` paketi (ve yoksa `core/context.py`'yi) yazar.
- Yeni denetim CR (uyarı): config, bootstrap ve main dışında ortam okuma; `core/clock.py` ya da `core/ids.py` varken doğrudan `datetime.now`/`uuid4` (model varsayılanı dahil); süreç girişi olup hiç kayıt yapılandırma çağrısı olmaması.
- Yapılmayanlar: koşullu modüllerin iskeleti (`scaffold core <ad>`; var olan proje `clock.py` ve `ids.py`'yi şablondan kopyalar), `layout anchor core`, core modülü kullanıcı sayımı ve iş kavramı kokusu, maskeleme filtresi, isteğe bağlı ayarların "kapalı" raporu, worker iskeletinde bağlam yazımı, Retry-After ayrıştırması (#13), CR'nin hataya çıkması.

## 1.9.0

RLS kuralları kiracı modelini bilir; uygulama rolüyle RLS testi iskelette ([#12](https://github.com/Arslanex/nightshift/issues/12), [#10](https://github.com/Arslanex/nightshift/issues/10)).

- Kiracı modeli `arch/decisions.yaml`'daki `{subject: tenancy, choice: single|multi}` satırından okunur. Tek kiracılıda politikalı RLS tablosunda FORCE istenmez.
- Karar yazılıysa ve dağıtım iki rolü kuruyorsa (betikte superuser olmayan giriş rolü) politikasız RLS tablosu `layout check` hatasıdır: "uygulama bu tabloları okuyamaz". Bilerek yalnız sahibin kullandığı tablo göçte `# rls-owner-only: <tablo> <gerekçe>` ile belirtilir. Karar yoksa "kiracı modeli kararı yok" uyarısı; okunamayan ya da çelişen karar uyarılır.
- `rls_problems(conn, tenancy="single")` tablo sahibi/FORCE ve kiracı sütunu denetimlerini atlar.
- SQL iskeleti `tests/integration/infra/database/test_rls.py` yazar: uygulama rolünün adresiyle (`DATABASE_URL`) bağlanır, `rls_problems` boş bekler; superuser ya da tablo sahibiyle kalkan ortam faz çıkışının ortam kapısında durur. Adres yoksa atlanır; faz çıkışında atlama hatadır.
- Rol betiği taraması yalnız `deploy/data` altındaki `.sh`/`.sql` dosyalarına (1 MB'a kadar) bakar; yorum satırları sayılmaz (P10 de).
- Yapılmayanlar: kiracı kararı değişince RLS göçlerinin gözden geçirme listesine girmesi, varsayılan bağlantı zaman aşımı (sürücüye özgü), "bir faz uyarı, sonra hata" geçişi, var olan projeye RLS testini yazan komut (şablon belgede).

## 1.8.0

Faz çıkışı çalışan sisteme bakar; yığın kararları önce donar ([#10](https://github.com/Arslanex/nightshift/issues/10)).

- Ortam kapısı: `arch/architecture.yaml` `tests.env` (`up` zorunlu, `migrate`, `run`, `down`). Faz çıkışında (`nightshift plan advance`, `nightshift archive`) servisler kalkar, göçler ileri, bir adım geri ve yeniden ileri koşar, test takımı `run` ile kapının servis adresleriyle koşar; `down` her durumda (hata, süre aşımı, Ctrl+C, SIGTERM) en sonda koşar. `up` ya da `migrate` hata verirse faz arşivlenmez (çıkış 3). Komutlar projenindir; çıktıları git dışında `.claude/work/locks/env-gate-<adım>.log`. Tanımlı değilse ve projede servis betiği ya da `infra/database` varsa `plan check` ve faz çıkışı uyarır. `shape` becerisi kapıyı Faz 0'da kurdurur.
- Geri dönüşü zor karar önce onaylanır: `arch/decisions.yaml`'da `reversible: false` ve `assumption: true` ya da `status: open` olan karar varken `plan approve <faz>` reddeder ve `plan advance` sıradaki fazı etkinleştirmez (çıkış 3). `shape` becerisi geri alınmaz varsayımları ve yığın önerilerini (veritabanı, barındırma, kimlik sağlayıcı, dış sağlayıcılar) tek tek onaylatır.
- Terk edilen karar: değişen karar silinmez, `status: superseded` ve `superseded_by` alır; işlere alıntılanmaz. Bağlı paketi (`packages`) kaynakta duruyor ve ona dokunan açık görev yoksa `plan check` temizlik görevi önerir.
- Yeniden keşif (`discover finalize`) karar kaydını baştan yazmaz: elle ya da `shape` ile yazılmış, blok biçimli ve yerine geçmiş satırlar korunur; yerine geçen ve açık kararlar önceki cevap sayılmaz; tek satırlık dolu liste dokunulmadan reddedilir.
- Okunamayan karar kaydı sessizce boş sayılmaz: `plan check` uyarır, faz onayı ve geçişi kullanıcıya sorarak durur. Kesilen nightshift komutu traceback yerine "durduruldu" ile 130 döner.
- Yapılmayanlar: "bir faz uyarı, sonra hata" geçişi (ortam kapısı tanımsızken yalnız uyarı), `rls_problems` bütünleşik test şablonu ve superuser denetimi, temizlik görevine ortam değişkenleri ve kullanılmayan paket uyarısının (B5) bağlanması.

## 1.7.0

Birikim bir kuyruk ([#9](https://github.com/Arslanex/nightshift/issues/9)).

- Birikim notu konu anahtarı ve önem ister: `nightshift flag <iş> <hedef> "<neden>" --backlog --topic <kisa-kebab> --severity security|data|ops|quality`. Aynı paket ve konu tek maddedir: yeniden yazılan bulgu yeni madde açmaz, kaç ayrı işte görüldüğü sayılır. Daha ağır önemle gelen not maddeyi yükseltir. Yeni madde açılırken aynı paketteki başka konular gösterilir. Maddeler `B<n>` kimliği alır; eski kimliksiz satırlar sırayla numaralanır.
- `nightshift plan backlog [--all]`: karar bekleyen maddeler önem ve tekrar sırasıyla. Plan gerekmez, herkes okur.
- `nightshift plan triage <B..> plan --task <görev> | defer | drop --why "<kullanıcının sözü>"`: kullanıcının kararı; alt ajanlar çalıştıramaz. `plan` yalnız yapılmamış göreve bağlar; görev düşürülürse madde yeniden karar bekler. `defer` şimdiki fazın sonrasına erteler, sonraki faz kapanışı yeniden sorar.
- Faz kapanışı birikime bakar: karar bekleyen `security` ya da `data` maddesi varken `nightshift plan advance` ve `nightshift archive` fazı arşivlemez (çıkış 3); `ops` ve `quality` maddeleri listelenir.
- Bulgu hâlâ varsa madde yeniden açılır: plana bağlandığı görev bitmiş ya da düşmüşken yeniden bulunursa, bırakılmış madde daha ağır önemle gelirse.
- `nightshift digest` karar bekleyen ilk beş maddeyi gösterir; sıradaki faz kapanışını tutacak maddeler kararlar listesine girer.
- Reviewer ve writer ajanları yazmadan önce listeye bakar ve aynı konu anahtarını kullanır; gece akışı birikim kararını vermez, sabah raporuna ekler.
- Yapılmayanlar: issue'daki bakım şeridi (faz dışı kalıcı görev şeridi; plan modeline yeni kavram) ve iş/olay günlüğünün faza göre arşivlenmesi. Plana alınacak madde için görev bir faza `nightshift plan add` ile eklenir. Eski, önemsiz maddelere önem atama yolu yok; `?` önemli madde kapıyı tutmaz.

## 1.6.0

Akışın görevlere bölünmesi, paket yüzeyi ve scaffold yer tutucusu ([#7](https://github.com/Arslanex/nightshift/issues/7)).

- Girişi kimin yazacağı plan sırasında görünür. Akışı taşıyan görev girişi de yazar; aynı akışı üst katmanda taşıyan açık görev varsa girişi ona erteler (bu mekanizma vardı). Akış yalnız servis görevine bağlıysa ve aynı fazda girişin paketine (ör. `interface/api`) dokunan ama akışı taşımayan görev varsa `plan check` ve `plan approve` uyarır ve akışı o göreve bağlayan `nightshift plan edit <görev> --flow <akış>` komutunu verir. Girişi kodda zaten olan akış uyarı üretmez. `start` becerisi: servis ve giriş ayrı görevlerdeyse akış ikisine bağlanır.
- Üreten görev, aynı fazdaki görevin kullanacağı adı paket kökünden açar. Feature ve lib paketleri başka paketten yalnız kökten (`__all__`) import edilir ve kullanan görev başka paketin köküne yazamaz. Görev kartı `açmalı` satırıyla adı söyler, kapanış ad açılmadan işi kapatmaz (`yüzey:`). Ad, akış adımının çağırdığı sınıf ya da işlev ve kullananın vermek zorunda olduğu parametrelerin aynı paketteki tipleridir (In şemaları); kısa metot adı ad istemez. Ad pakette tanımlıysa ona dokunan görev açar; henüz tanımlı değilse kullananın `after` ile beklediği son üretici açar. Test ve arch görevi ile eşlemeli yerleşim istek almaz.
- Yayınlanmamış şema sınıfı serbestçe değişir. Tabanda kendi tanımı dışında kaynağın hiçbir yerinde geçmeyen sınıfın (scaffold yer tutucusu `XOut`) silinmesi ya da değişmesi API sözleşmesi kırılması sayılmaz, insan onayı istemez. Başka dosyada ya da aynı dosyada başka bir sınıfın alanı veya tabanı olarak geçen sınıf yayınlanmıştır.
- Akışı taşımayan görevin kapanışta kaydettiği giriş ertelemesi teslim borcu değildir: uç görevi düşürülünce faz artık kilitlenmez. Kapanış bunu `bekletildi:` satırıyla ayrı gösterir (yalnız o akışın HTTP durumu, F8, üst görev yazana kadar sayılmadı).
- Issue'nun önerdiği katman kipi (`--layer`) ve yer tutucu işareti eklenmedi: var olan erteleme ve "kaynakta kullanılmıyor" ölçütü aynı işi görüyor, var olan projelere de uyuyor.
- Bilinen sınırlar: `açmalı` dönüş tiplerini ve `check` adımındaki hata sınıflarını istemez; henüz yazılmamış noktasız ad kartta "(işlevse; metotsa açılmaz)" diye işaretlenir.

## 1.5.0

- Faz çıkışı bütün testleri koşar, atlanan test kullanıcı kabul etmedikçe geçişi durdurur ([#10](https://github.com/Arslanex/nightshift/issues/10)). `nightshift plan advance` biten fazın dallarını birleştirdikten sonra test takımını ana dalda bir kez koşar (`tests.run`, kabuk sözdizimiyle olduğu gibi, süre sınırıyla). Kalan test ya da kabul edilmemiş atlanan test çıkış 3 verir ve faz arşivlenmez. Atlanan testler adıyla listelenir: pytest (`-rs` kendiliğinden eklenir), `unittest -v` (docstring'li ve `setUpClass` atlamaları dahil) ve `skip <dosya>::<test>` satırı yazan koşucular; adı okunamayan atlama `?` anahtarıyla yine kabul ister. Kullanıcı her birini `nightshift plan accept-skip <faz> "<anahtar>" --why "<sözü>"` ile kabul eder (alt ajanlar koşamaz); kabul o fazın çıkışı içindir.
- `nightshift archive` aynı kapıdan geçer: onaylı fazın dalları birleşmemişse reddeder ve `plan advance`'i gösterir; elle yürütülen fazda birleştirme kullanıcının kararıdır, testlerin koşulmadığını uyarıyla söyler.
- Mimari bildirimi okunamazsa faz çıkışı testsiz geçmez, `plan add` görev eklemez, `plan check` hata sayar (önce görev sessizce katmansız açılıyordu).
- Göç kökü paket dışında olabilir ([#6](https://github.com/Arslanex/nightshift/issues/6)). `alembic.ini` kaynak kökünden proje köküne doğru aranır (monorepo'da `backend/alembic.ini`); `script_location` kaynak kökü dışındaki bir klasörü gösterirse MG kuralı (downgrade, RLS politikası ve FORCE) oradaki sürümleri okur. Yerleşim, göç kilidi ve görev kapsamı paket dışı kökü zaten tanıyordu.
- Ajan bağlamı iş kaydından gelir ([#8](https://github.com/Arslanex/nightshift/issues/8)). `nightshift show W-xxxx --for writer|tester|reviewer|deployer` rolün ihtiyacını tek çıktıda verir: proje kökü, worktree, base, plan görevi, bütün alanların kural ve kontrol dosyaları, kapılar, tester raporunun commit'i ve önceki kapı sonuçları, önceki incelemenin commit'i ve kapatılacak bulguları. Ajanların ilk adımı bu komuttur; ana oturum görev mesajına yalnız iş kimliğini, isteği ve bulguları yazar. İnceleyicinin notu her must fix'i dosya:satır, vaka ve düzeltmeyle taşır.
- Kararlar kayıttan alıntılanır, aktarılmaz ([#8](https://github.com/Arslanex/nightshift/issues/8)). `arch/decisions.yaml` satırına isteğe bağlı `packages` ve `flows` bağı yazılır; `show --for` ve görev kartı (`plan show`) işe bağlı kararları olduğu gibi verir, bağsız kararlar "genel kararlar" olarak gelir, varsayımlar işaretlenir. Görev mesajı bir kararla çelişirse yazar durur (`karar-celiskisi`).
- Kapı ve faz çıkış testleri tek süre sınırlı koşucuyu kullanır; süre dolunca alt süreçler dahil durdurulur.
- Bilinen sınırlar: #10'un ortam kapısı (sistemi ayağa kaldıran faz kapısı), yığın kararı ön koşulu ve terk edilen karar temizliği sonraki sürüme kaldı; #6'da `scaffold` göç klasörünü yine paket içinde açar; #8'in karar bağı için araç öneri yapmaz (bağı kullanıcı onayıyla ana oturum yazar).

## 1.4.0

- RLS göç uyarısı (MG) tablonun politikasına bakar ([#12](https://github.com/Arslanex/nightshift/issues/12)). Politikalı RLS tablosunda FORCE yoksa eski uyarı; politikası hiç olmayan tabloda yeni uyarı: sahibi olmayan uygulama rolü bu tabloda hiçbir satır görmez (hata vermeden). Tek kiracılı projede yanlış "FORCE eksik" uyarısı kalkar. Göçler `downgrade()` dışında bütünüyle okunur; virgüllü `ENABLE …, FORCE …`, tırnaklı adlar, döngüyle (`f"… {t} …"`) yazılan SQL ve sonraki göçte `DISABLE` edilen tablo tanınır.
- `rls_problems()` politikası olmayan RLS tablosunu da bulur (arama yolundaki şemalarda); bilerek böyle bırakılan tablolar `ignore` ile verilir.
- SQL iskeletinin veritabanı motoru SQL parametrelerini hata metnine ve kayda yazmaz (`hide_parameters=True`, `pool_pre_ping=True`). Yeni DB uyarısı: `infra/` altında motor bu ayar olmadan kuruluyor.
- İki veritabanı rolü kurulur ([#10](https://github.com/Arslanex/nightshift/issues/10) yorumu). SQL projesinde `nightshift layout deploy-init` rol betiğini yazar: `deploy/data/postgres/initdb/01-roles.sh`. Göç rolü tabloların sahibidir, uygulama rolü yalnız veri yetkisi alır (superuser ya da BYPASSRLS değil). Betik yeniden koşturulabilir; var olan veritabanında bir kez elle koşulur, var olan tablolar, görünümler, diziler ve enum tipleri göç rolüne geçer. Yeni P10 uyarısı: betik yok ya da postgres servisine bağlanmamış, `.env.example`'da `MIGRATION_DATABASE_URL` yok, göç adımı göç adresini kullanmıyor.
- Dağıtım kodla uyumu denetler ([#10](https://github.com/Arslanex/nightshift/issues/10)). Yeni P11 uyarısı: kodun okuduğu ortam değişkeni hiçbir `.env.example`'da yok; kodda iş ya da zamanlanmış iş var ama compose'da worker süreci yok (işler canlıda koşmazdı).
- İş dalına başka dalın işi girmez ([#8](https://github.com/Arslanex/nightshift/issues/8)). Yazar `git merge`, `rebase`, `cherry-pick`, başka dalı gösteren `reset`, `checkout <dal> <yol>`, `restore --source <dal>` koşamaz; yol mu dal mı olduğu git'e sorulur. `/usr/bin/git` gibi yolla çağrılan git de artık kurallara tabidir (push dahil). Guard bir ret listesidir; asıl güvence kapanışın kapsam denetimidir.
- Türetilen dosyalar iş worktree'sinde yazılmaz ([#5](https://github.com/Arslanex/nightshift/issues/5), [#8](https://github.com/Arslanex/nightshift/issues/8)). `nightshift layout facts` orada yalnız neyin değişeceğini söyler (`--run` çıkış 1), bayatlık (AR) uyarı sayılmaz; kapanış ana dalda yeniler. Türetilen dosya iş dalına girmişse kapanış ayrı satırla söyler ve geri alma komutunu verir. Kullanıcının kendi worktree'si iş worktree'si sayılmaz.
- Bilinen sınırlar: P11 yalnız Python'da okunan değişkenlere bakar; rol betiği fonksiyon ve domain tiplerini devretmez; `git -C` ile depo dışından verilen ref ad biçiminden tahmin edilir.

## 1.3.2

- Düşürülen göreve ertelenmiş eksik faz onayını kilitlemez ([#3](https://github.com/Arslanex/nightshift/issues/3)). Bir görevin kapanışta ertelediği giriş ya da dal eksiğini teslim edecek görev düşürülünce, aynı akışı taşıyan başka görev eksiği devralır. Bitmiş görev yalnız iş kaydı varsa ve aynı eksiği kendisi ertelemediyse devralır; test görevi girişi devralmaz. Hata mesajı uygulanamayan "ya da geri al" yerine çalıştırılacak `nightshift plan add` komutunu verir.
- `nightshift plan edit <görev> --drop-after <görev>`: bekleme bağı görevi düşürmeden kaldırılır; gereksizleşen alt görevi düşürmek için bekleyenleri düşürmek gerekmez.
- Webhook, realtime ve mcp yüzeyinin giriş dosyasına elle eklenen HTTP uçları giriş ve kimlik kaydında yüzeyin önekiyle görünür ([#16](https://github.com/Arslanex/nightshift/issues/16)); önceden sessizce atlanıyordu. Şablonun `HANDLERS`'tan seçen genel dağıtıcısı uç sayılmaz; girişleri yine sağlayıcı tablosundan gelir.

## 1.3.1

- `nightshift open`, `rescope` ve `show` çıktısı `inceleyici: sonnet|opus|yok` satırını verir: inceleyici modeli kuralı beceriden komuta taşındı (onay, akış ya da `arch/` dosyası varsa opus, inceleme isteyen öbür işte sonnet).
- `nightshift:start` becerisi bölündü: plan yürütme (`plan.md`), akış niyeti (`flows.md`) ve dağıtım (`deploy.md`) yalnız gerektiğinde okunur. Her işte okunan metin yaklaşık yarıya indi (2538 → 1385 kelime); ölçümde iş başındaki bağlam 47k → 43k.

## 1.3.0

- Plan dışı işe dosya eklenebilir: `nightshift rescope W-xxxx --file <yol> --why "<neden>"`. Yazar değişen fonksiyonun kapsam dışı kalmış eski testine takılınca iş iptal edilmeden sürer; yol, yol kesişimi ve kaynak kilidi `open`'daki gibi denetlenir, sınıf gerekirse yükselir. Yalnız ana oturum çalıştırır.
- `nightshift gate W-xxxx flows` akış kapısını koşar (`layout verify <akışlar> --base <base> --run`, kapı süre sınırı olmadan); önceden reddediyordu ve tester iki ölçüm koşusunda buna takıldı.
- `nightshift flag --backlog` plan başlatılmamış projede de çalışır; inceleyici yönergesi bunu istiyordu.
- Ana oturum tester'a kapı dışı komut (ham pytest, ortam değişkeni, kapsam ölçümü) vermez; ek test dosyası `nightshift gate W-xxxx test -- <yol>` ile istenir. Ölçümde beş koşuda tester bu isteklere takılıp tur harcadı.

## 1.2.0

- Akış niyeti değişen plansız işte kilitlenme giderildi: akış dosyası (`arch/flows/`) onu teslim eden kodla aynı işte kalır, `nightshift area` onu bölme sebebi saymaz. Sınıf ve onay yine en sıkı alandan gelir.
- `flows` kapısı (`layout verify --base --run`), etkilenen akışlarda base'de de olan eksikleri bu işin hatası saymaz; satır "önceden de böyleydi" ile `?` olur. Adı verilen (`--flow`) akışlar her zaman tam olmalı. Eski kırığı olan projede iş kapanamıyordu.
- `nightshift open` var olmayan, iki ya da daha çok yeni klasör isteyen ve izlenen bir yola benzeyen yolu reddeder, o yolu önerir; yol gerçekten yeniyse `--new-dirs`.
- Maliyet: 190 bin satırlık projede üç görevde 1.1.0'a göre yaklaşık %38 düşük (her görev bir kez koşuldu, kabul testleri geçti):
  - `nightshift round`, inceleyici güncel commit'te `uygun` dediyse ve kapanışı insan onayı dışında bir eksik engellemiyorsa tur açmaz (çıkış 2, tur sayacı değişmez); kullanıcı yine de isterse onun sözü `--why` ile verilir.
  - Ana oturum kodu satır satır okumaz; dosya listesini çıkarır, imzası ya da davranışı değişen adı kullanan dosyaları ve testlerini `rg -l` ile kapsama katar, baktığı bir şey varsa yazara "Bulgular" olarak geçirir.
  - İnceleyici, insan onayı gerekmeyen, `arch/` dosyası olmayan ve `--flow` ile açılmamış işte Sonnet ile çağrılır; diğerlerinde Opus kalır. Yeniden inceleme, önceki inceleme tamsa yalnız o commit'ten bu yana farkı ve kapatılacak must fix'leri doğrular; `nightshift show` raporun commit'ini ve hükmünü basar, inceleyici notunu kesmez.
  - `nightshift open` kaynak kilitlerini (`locks`) işin dosyalarının düştüğü bütün alanlardan alır; akış dosyası kod işinde kalınca kod alanının kilidi kaybolmaz.
- Ölçüm betiği (`benchmarks/run.py`): arka plan ajanı olan oturumda her bildirim yeni bir result yazar ve hepsi aynı birikimli maliyeti taşır; bunlar toplanıp maliyet katlanıyordu. Oturum başına son result sayılır; `usage_stale` maliyetin eksik kalabileceğini bildirir.

## 1.1.0

- Ad değişti: eklenti, komut ve depo artık `nightshift` (depo `Arslanex/nightshift`, katalog `nightshift`). Beceriler `/nightshift:` önekiyle, ajanlar `nightshift:writer` gibi adlarla çağrılır. Eski kurulumdan geçiş için [Başlangıç: Eski adla kurduysanız](docs/before-you-start.md#eski-adla-crew-kurduysanız).
- Geriye uyum: `crew` komutu `nightshift`'e geçer (uyarı yazarak), `CREW_WHO` ve `CREW_ISSUE_REPO` okunmaya devam eder, `.claude/crew/issues/` ilk kullanımda `.claude/nightshift/issues/` olur. Korumalar iki adı aynı komut sayar. Bunlar bir sonraki büyük sürümde kalkar.
- Yazar koruması sıkılaştı (bir kısmı 1.0.2'de de açıktı):
  - Büyük harfli komut adları (`CREW`, `NightShift`, `NICE`, `Bash`) reddedilir; macOS dosya sistemi harfe duyarsız olduğu için aynı programı koşturuyorlardı.
  - Komutun herhangi bir yerinde `nightshift` ya da `crew` geçerse ardındaki alt komut da yazar kuralıyla denetlenir (`arch`, `script`, `time -o`, `python3 -X dev …`); tanınmayan sarmalayıcılar artık delik açmaz.
  - `nice -n 5`, `stdbuf -o 0`, `exec -a`, `sudo --user` gibi değer alan seçenekler soyulur.
  - Değişkenle verilen komut ya da alt komut (`$c approve`, `crew $x`), `eval`, baştaki `--` (`nightshift -- approve`, `plan -- advance`) reddedilir; bu son açık tester ve reviewer'da da vardı.
  - Komut koşturan git biçimleri yazara kapalı: `bisect run`, `difftool`, `mergetool`, `filter-branch`, `grep -O`.
- Issue temizleyicisinin sözlüğü eklentinin `.claude/` klasörünü (geliştirme worktree'leri) ve `node_modules/` taramaz; worktree'deki örnek proje adları sözlüğe girip temizlenmeden kalıyordu.

## 1.0.2

- Yazarda olağan satır içi kod yazımları reddedilir: `python3 -c` (`-W`/`-X` gibi değerli seçeneklerden sonra da), `uv run python -c`, `node -e`/`--eval`, `npx tsx -e`, `ts-node -e`, `perl -e`, `ruby -e`, `php -r`, `deno eval`, `fish -c`, `awk` içinde `system()`/`getline`, yorumlayıcıya stdin'den kod (`echo … | python3`, `python3 -`), `python3 -m timeit`/`pdb`/`code`, `npx -c`/`npm exec -c`. `timeout`, `find -exec`, `xargs`, `env -S` ardındaki kabuk ve yorumlayıcı metni de denetlenir. Bu bir ret listesidir, her aracı kapsamaz; amaç kodun diff'te görünen bir dosyadan koşulması.
- Yazarda git'in komut koşturabilen ayarları kapalı: `-c` yalnız güvenli anahtarlarla (`user.*`, `color.*`, `core.quotepath` …), `git config` yazma (takma ad, pager, hook yolu, include), `GIT_*`/`PAGER`/`EDITOR` ataması ve `xargs git` reddedilir. Commit mesajında ya da dosya adında "alias" geçmesi serbesttir.
- Kurulu eklenti eski sürümde kaldıysa PATH'teki `crew` de eski kalır: güncellemek için `claude plugin marketplace update saas-crew` ve `claude plugin update crew@saas-crew`, ardından Claude Code'u yeniden başlatın.

## 1.0.1

- `.env` koruması klasör taramasını da kapsar ve beyaz listeyle çalışır: güvenli olduğu gösterilemeyen tarama reddedilir. Claude Code'un `grep`'i dizinleri `-r` olmadan da gizli dosyalarla taradığı için güvenli bayrak listesi dışındaki her bayrak ve dosya olmayan her yol (`.`, `src`, `*`, `cd` sonrası göreli yol) özyineleme sayılır; özyinelemeli `grep` bitişik `--exclude='.env*'` ya da yalnız `*.<kod uzantısı>` `--include` ister. `rg`'de `--hidden`/`-uu`, kod uzantısı dışı pozitif `-g`, `--iglob` ya da `--type-add` varsa son glob `-g '!.env*'` olmalı. `git grep --untracked`, `git diff`/`git grep --no-index` ve tırnak dışı parantez (zsh `*(D)`) reddedilir; `bash -c`/`sh -c` metni (`-ec`, `-lc`, `-c --` dahil) de denetlenir; kabuğa stdin'den betik vermek (`echo … | bash`, `bash -s`) reddedilir.
- CI: `crew issue send` testi "gh yok" ortamını `PATH=/usr/bin:/bin` ile kuruyordu; gh'si `/usr/bin`'de olan makinede (GitHub Actions) gerçek gh çağrılıyordu. Test artık yalnız git'i gören bir PATH kullanır. Eski akış düzeni testi geçiş komutunun belgelerini (`flows-migrate`) istisna sayar; 1.0.0'da CI bu iki testte kırmızıydı.

## 1.0.0

İlk kararlı sürüm. Komut adları, bayrakları ve çıkış kodları, `arch/` ve `.claude/` kayıt biçimleri ve kural kodları artık anlamsal sürümlemeyle korunur: geriye uyumsuz değişiklik yalnız ana sürümde ve geçiş notuyla gelir.

**Belgeler.** Kök README yeniden yazıldı; `docs/` baştan kuruldu:
- `getting-started.md`, `concepts.md`, `workflows/` (sıfırdan proje, var olan proje, yeni özellik, gece yürütme, sağlık, dağıtım);
- `commands/` (her `crew`, `layout`, `plan`, `discover`, `issue`, `env` alt komutu ve `/crew:` becerileri, gerçek çıktılarla);
- `backend/` (katmanlar, her kural kodu ✗/✓ örnekle, kiracı ayrımı ve RLS, sözleşmeler, olaylar, sağlık, SaaS kalıpları, uçtan uca örnek);
- `arch-files.md`, `agents.md`, `safety.md`, `troubleshooting.md`, `internals.md`.

Her belge iki bağımsız denetçiyle koda karşı doğrulandı. Eski `guide.md`, `architecture.md` ve `backend-layers.md` bunlara dağıtıldı. Yeni `tests/test_docs.py` her alt komutun ve kural kodunun anlatıldığını ve göreli bağlantıların çözüldüğünü denetler.

**P1 saha ölçümü (onaylı planla gece yürütme) ve denetimlerden çıkan düzeltmeler:**
- Onaylı plandaki test görevi kendi akışının testini değiştirince (ya da bağını çevirince) kapanış artık plan onayıyla yetinir. Önceden plan bu görevi riskli diye onaylatsa da gece döngüsü insan onayı bekleyip duruyordu. Başka akışın testi, test silmek ve niyet değişikliği yine insana gider. Akış testi gerekçeleri akış kimliğini taşır.
- Dalın dolu `test:` bağını başka teste çevirmek ya da boşaltmak artık açıklama sayılmaz: `flow-diff` ✗ ve çıkış 1, `crew close` onay ister ("akış testi bağı değişti"). Boş bağı doldurmak (`eksik` ve `TODO` dahil) açıklama kalır. Yüksek riskli sınıfta değişiklik yalnız test bağlarındaysa gerekçe bunu söyler ("akış testi bağlandı" / "bağı değişti"); onaylı test görevi kendi akışı için plan onayıyla kapanır.
- `.env` koruması kabuk glob'larını da yakalar: noktayla başlayıp `.env`'e açılabilen glob'lar (`.env*`, `.en?`, `.[e]nv`, `.*`, `.e*.staging`) ve süslü parantez (`.{env,x}`). Kabukta `*` baştaki noktayla eşleşmediği için `ls src/*`, `cat *` serbesttir.
- Taban listesi anahtarı "satır N" biçimindeki satır numaralarını da atar: C6 ve B0 kaydı satır kayınca yeni hata sayılmaz. Kapanıştaki "taban listesi büyüdü" denetimi aynı anahtarı kullanır (eski biçimli liste yeniden yazılınca sahte büyüme görünmez).
- `exceptions` yalnız import yönü kurallarını (B1/B2/B3, L1) gevşetir; LK (test çifti üretimde) ve L3 (lib paket kökü) susmaz. **Yükseltme notu:** `exceptions` satırıyla bu importları da örten projelerde `crew layout check` yeni LK/L3 hatası verebilir; import'u paket kökünden yap ya da (eski kod için) `crew layout baseline --accept-growth` ile tabana al.
- `verify --run` "No module named …" çıktısını "koşulamadı" sayar (kaldı değil).
- Ret mesajları role göre yol gösterir: yazara Edit/Write ve çok `-m`, okuyuculara Read/Grep ve `sed -n`, hepsine `crew gate W-xxxx test -- <yol>`. İnceleyici yönergesi testi `crew gate` ile koşmayı söyler.
- crew issue taslakları: aynı sorun yeniden yazılınca açık taslağa "tekrar" olarak eklenir (başlık, yazan ve yer temizlenerek); taslak crew sürümünü taşır.
- Küçükler:
  - `crew round` eski engel sorusunu siler;
  - şablon kopyası `__pycache__`'i atlar;
  - `ownership.schema.json` `gate_timeout_minutes` tanır;
  - CI `guard_read` öz-testini de koşar;
  - PRIVACY: Context7'yi deployer da kullanır.

Önceki sürümden kalan, saha koşusunun alt ajan dökümlerinden çıkan sürtünme (9 koruma reddi ve yazarın test ortamı araması):

- Yazar testi ve lint'i iş kaydındaki komutla koşar: `crew gate W-xxxx test|lint` (sonuç kaydedilmez). Önceden `python3 -m pytest`'i tahmin ediyor, Python sürümlerini ve `uv run`'ı deniyor, ağdan paket indirip worktree'de `uv.lock` bırakıyor, veritabanı değişkeni olmadan koştuğu için testlerin yarısını atlıyordu. Yönergede heredoc ve yönlendirme engeli de yazılı.
- `crew layout flow-diff` tester ve inceleyiciye açıldı: inceleyicinin yönergesi koşmasını söylüyor, koruma reddediyordu.
- Tester ve inceleyici `sed -n 'A,Bp' <dosya>` ile satır aralığı okuyabilir; `-i`, `w`, `e` ve başka betikler engelli.
- Yeni `crew show W-xxxx` (salt okuma): risk, base, worktree, dosyalar, akışlar, kapı komutları ve son raporlar. Ajanlar bu komutu sezgiyle deniyordu (3 ret).

## 0.9.2

Dış göz ikinci incelemesinden; her madde testle ya da Postgres deneyiyle doğrulandı. Feature bağımlılık listesi (`depends:`) ve ağırlıklı kalite puanı alınmadı: döngü, yasak bağımlılık ve etki analizi zaten var (B3, `anchor`, `impact`); puan yerine kapanış kapıları geçer/kalır.

- **RLS ön koşulları:** Postgres'te denendi: superuser ve `BYPASSRLS` rolü RLS'yi `FORCE` ile bile aşar, tablo sahibi `FORCE` olmadan aşar; `WITH CHECK` yazılmazsa `USING` yazmaya da uygulanır; kiracı ayarı yoksa hiçbir satır görünmez. Standart iki rol ister (göç rolü sahip, uygulama rolü değil). İskelette `infra/database/rls.py` `rls_problems(conn)`: bağlanan rol superuser/BYPASSRLS mi, FORCE'suz RLS tablosunun sahibi mi, kiracı sütunu olup RLS'si kapalı tablo var mı (üç rolle denendi). Göçte RLS açılıp FORCE yazılmazsa MG uyarısı (gerçek projenin 34 göçünde sıfır uyarı). Dağıtım standardına veritabanı rolleri.
- **LLM:** ölçmek (token, maliyet, hız sınırı) `infra/llm`'in, kullanım hakkı (plan, bütçe, rezervasyon) sahibi feature'ın işi; önceki tarif bütçeyi infra'ya koyuyordu.
- **Olaylar:** `processed_events` en uzun yeniden oynatma süresinden uzun tutulur (varsayılan 30 gün, daha eski olay yeniden kuyruğa alınamaz); ölü mektup müdahalesi `event_actions` kaydı ve neden ister; dış sisteme giden etki olay kimliğini tekrar anahtarı verir.
- **Hazırlık:** `Container.OPTIONAL` bağımlılıklar `/health/ready`'de raporlanır ama 503 vermez; veritabanı her zaman kritik.
- **Model sınırı:** ORM modeli yalnız kalıcılık modelidir; `XOut` modelden genel çeviriyle türetilmez, iş kararı ORM davranışına dayanmaz; başka kalıcılık teknolojisi mimari karardır.

## 0.9.1

Dış göz incelemesinin ayıklanmış önerileri: gerçek hata düzeltmesi, ucuz denetimler, kısa tarifler. Ajanın işini zorlaştıracak öneriler (feature bağımlılık grafiği, `arch/events/` klasörü, göç adı kuralı, zorunlu LLM alt klasörleri) alınmadı.

- **Kiracı sızıntısı:** SQL'de kiracı ayarı artık transaction'la sınırlı. İskeletin `UnitOfWork(session_factory, tenant_id)` her transaction başında `set_config('app.tenant_id', :t, true)` çalıştırır; Postgres'te havuzdaki aynı bağlantıyla denendi: oturum düzeyi `SET` sonraki isteğe sızıyor, yenisi sızmıyor (hata ve rollback sonrası da). SQL profilinde oturum düzeyi `SET app.…` ve `set_config(..., false)` C1 hatasıdır. Interface'te kiracı başlığı (`X-Tenant…`) okumak C1 hatasıdır.
- **Kırıcı API değişikliği onayı:** `crew close`, feature `schema.py`'sinde şunları "API sözleşmesi kırıldı" gerekçesiyle insan onayına bağlar: `*Out`'tan alan ya da sınıf çıkması, `*Out` alan tipinin değişmesi, `*In`'e varsayılansız alan eklenmesi, `*In`'den alan çıkması (pydantic fazla alanı sessizce yok sayar; sahada eski adla gelen değer siliniyordu), `*In` alanının varsayılanının kalkması ya da tipinin daralması. Karşılaştırma teldeki adla (alias), aynı dosyadaki taban sınıflarla ve tip yazımından bağımsız (`Optional[X]` = `X | None`) yapılır; `model_config`, `ClassVar` alan sayılmaz, pydantic `Field(...)` ve `Field(default=...)` zorunludur.
- Yeni denetimler: lib'de `logging` (L1), `sendgrid`, `postmarker`, `resend`, `twilio` yalnız infra'da (B4), göç sürümünde `downgrade` yok ya da boşsa MG uyarısı.
- İskelet: `core/actor.py` (`Actor`, `Actor.system()`), `core/events.py` (olay zarfı: id, type, version, occurred_at, tenant_id, correlation_id, causation_id, payload), `interface/http/server.py` `/health/live` ve `/health/ready` (`Container.ready()`; bağımlılık yoksa 503), `interface/http/errors.py` istek doğrulama hatasını `{"error": "validation", "fields": [...]}` döner.
- Backend standardına "SaaS kalıpları": kimlik ve yetki, çok kiracılık (sistem aktörü, kiracılar arası yetki), feature'lar arası olay (zarf, sürüm, en az bir kez teslim ve tekrar eleme, yeniden deneme ve ölü mektup, saklama), arka plan işi, dosya yükleme, önbellek (süre sınırı zorunlu), gözlem, API sözleşmesi ve sürümü, sağlık ve kapanma, LLM kullanımı, göç, hata kodu, hangi yüzey. lib port sözleşmesi: zaman aşımı ve yeniden deneme uygulamada (`adapters.py`). Dağıtım standardına sağlık denetimi ve düzgün kapanma.
- Yeni belge `docs/backend-layers.md`: katman katman yapı, kurallar ve hangisinin denetlendiği.
- İçerik kuralları (C1) Python dosyasında yorumlara ve docstring'lere bakmaz: kuralı anlatan yorum hata sayılmaz.
- Sağlık ucu: `Container.ready()` hata verir ya da asılı kalırsa (`READY_TIMEOUT`, 2 sn) 503 döner; önceden 500 ya da bekleme.
- Doğrulama üç yoldan: kenar durum testleri, bağımsız ajan incelemesi (kalıtım, alias, `Optional` yazımı, `Field(default=...)`, iç içe parantez, `x_tenant: … Header()` bulguları düzeltildi) ve saha koşusu: güncel eklentiyle `claude -p` içinde `/crew:start` tam döngü (yazar, test, inceleme, düzeltme turu, yeniden inceleme; $1.64). Kapanış "API sözleşmesi kırıldı: … NoteBodyOut.blockers kaldırıldı" ile insan onayında durdu.
- Yanlış alarm ölçümü: yeni kurallar altı gerçek proje kopyasında (ajanların yazdığı iş dalları dahil) sıfır yeni bulgu verdi; ajanların yaptığı 6 şema değişikliğinin hepsi geriye uyumluydu ve hiçbiri onaya düşmedi.

## 0.9.0

Akış sürtünmesi: onay yalnız niyet değişince.

- Akış dosyası değişikliği üç türe ayrılır: yalnız açıklama, adımları koda eşitleme ve niyet (dal, hata kodu, giriş, test bağı, adımların yeni paketi ya da hata kodu). `crew close` yalnız niyet değişikliğinde onay ister; risk sınıfı zaten onay istiyorsa her akış değişikliği gerekçede görünmeye devam eder. `crew layout flow-diff` üç türü ayrı yazar.
- `verify` sıra satırı: yazılı adımlar kodda aynı sırayla bulunmalı; kodun ek adımları (commit, alan doğrulaması, yardımcı çağrısı) artık sırayı bozmaz. Kısa çağrı adı `Sınıf.metot`'un sonuyla eşleşir, `out` ve `in` adlandırma sayılır.
- Yeni `crew layout draft --sync <kimlik>`: tek akışın adımlarını koddan yeniden yazar; eşleşen adımın do/note/writes alanı, yorumlar ve diğer akışlar korunur. Yalnız yazar çalıştırabilir.
- Backend standardına "Yüzeyin dış sisteme ihtiyacı" kalıbı (kimlik doğrulama: infra → features servisi → bootstrap → ara katman). Paketi yalnız bootstrap kullandığında B5 hatası bu kalıbı gösterir.
- `interface/http/deps.py` plan ortak kayıt dosyalarına eklendi: giriş görevi arayan kişi, rol gibi bağımlılığı ayrı görev açmadan ekler (yalnız ekleme).
- `crew flag` ile bir göreve bağlanan iş, o görev düşürülünce sonsuza dek bekliyordu (`crew claim` reddediyordu). Artık bağ çözülür; `crew next` işi "devam ettirilebilir" gösterir.
- Uç gövdesi servis çağırmıyor da işi parametredeki `Depends(f)` yapıyorsa (ör. `/me` → `interface/http/deps.py` `caller`), giriş denetimi o fonksiyonu ve onun Depends'lerini izler; önceden "servisi çağırmıyor" diyordu. Yönlendirici düzeyindeki `dependencies=` koruyucu sayılır, izlenmez.
- SQL profili `infra database` iskeletinde `UnitOfWork` tipli depo alanları ve `__enter__ -> Self` ile gelir (akış analizi depo çağrılarını görür).
- Yükseltme notu: önceden "sıra" yüzünden kırmızı olan akışların bir kısmı yeşile döner; ek adımlar bilgi olarak görünür.

## 0.8.6

Yavaş ve asılı kapılar, çok sayıda paralel iş, günlerce kullanım ve gerçek Postgres ile yapılan denemelerin bulguları.

- `crew gate W-xxxx <lint|test>`: iş kaydındaki kapı komutunu worktree'de süre sınırıyla koşar; tester kapıları bununla koşar. Asılı ya da sonsuz bekleyen komut süre dolunca bütün süreç grubuyla durdurulur, kapı "süre aşıldı" ile düşer (çıkış 124). Önceden Bash aracı zaman aşımında süreci öldürmüyor, arka plana alıyordu; tester sessizce bekliyordu. Sınır `.claude/ownership.yaml` `gate_timeout_minutes` (varsayılan 20; taslak yazar).
- `crew claim` süre bütçesini yeniden başlatır: bütçe çalışma süresidir, kenarda ya da kesik geçen saatler sayılmaz. Önceden kullanıcı engeli birkaç saat sonra cevapladığında iş devralınır devralınmaz "bütçe aşıldı" diye duruyordu.
- `crew rescope` plan görevine bağlı olmayan işte de kapı komutlarını ve sınıfı sahiplik dosyasının bugünkü hâlinden alır (dosya eklemez). Önceden kullanıcı kapı komutunu düzeltince açık iş insan iptal edene kadar kilitli kalıyordu.
- `crew digest` kesik işleri gösterir ("kesik işler", son sinyalin ne kadar önce olduğu, `senden beklenen`'de devral ya da iptal) ve durumu değiştirmez; yaşam sinyali kesik ama `crew status` henüz koşmamış iş de kesik sayılır. Önceden gece ajanı ölen iş sabah raporunda hiç görünmüyordu.
- `crew archive` arşivlediği işlerin ana dala birleşmiş dallarını siler (`git branch -d`; birleşmemiş ya da worktree'si kirli dal durur ve söylenir). Önceden her işin dalı sonsuza dek kalıyordu.
- `crew layout verify --run` hiç test koşamayan komutu (yorumlayıcı ya da modül yok, import ya da toplama hatası) "kaldı" saymaz: dal "koşulamadı: <ilk hata satırı>" olur ve sonunda `tests.run` satırını düzeltme notu çıkar. Önceden kodla ilgisi olmayan bir import hatası her dalı nedensiz kırmızı gösteriyordu.
- `crew layout verify --run` iş worktree'sinde `tests.run`'ı ana dizindeki güncel `arch/architecture.yaml`'dan okur (ortam ayarıdır, kod değil; kapı komutlarının sahiplik dosyasından gelmesi gibi). Önceden kullanıcı test komutunu ana dalda düzeltince açık işin eski dalı eski komutla koşmaya devam ediyor, iş ancak ana dal elle birleştirilince ilerliyordu.
- Akış adımları `with Sınıf(...) as x:` (async dahil) hedefinin tipini `__enter__`/`__aenter__` dönüş bildiriminden ya da sınıfın kendisinden çıkarır; `__init__` ve bağlam girişinde `self.x = Sınıf(...)` ile kurulan alanların tipi de bilinir. Önceden `with UnitOfWork(...) as uow: uow.memberships.find(...)` gibi depo çağrıları akışta görünmüyor, yazar tipli yardımcı metotlarla dolanmak zorunda kalıyordu. Yükseltmeden sonra bu tür bir çağrıyı yazmamış eski bir akış kırmızıya dönebilir: `crew layout draft` ile koddan yeniden çıkar.
- Akış başka bir feature'ın servis metodunu çağırıyorsa o metodun attığı hata kodları da bu akışın dalı sayılır (ekip dışına 404 gibi); önceden çağıran akış bu dalı "niyette var, kodda atılmıyor" diye kırmızı gösteriyordu.
- `crew close` dalında hiç commit olmayan işi kapatmaz ("yazar değişiklik yapmadı"); değişiklik gerekmiyorsa `--abandon --why`. Önceden "done" ve "yerelde birleşti" diyordu.

## 0.8.5

- Issue temizleyicisi crew'un kendi standart yollarını silmiyor: `arch/architecture.yaml`, `.claude/ownership.yaml` gibi crew belge ve kodunda geçen yollar ile `node_modules/.bin/<araç>` olduğu gibi kalır; önceden `<proje dosyası (.yaml)>` ve `<proje yolu>` oluyor, metin okunmaz hâle geliyordu. Çıplak dosya adı yine yalnız crew'un gerçek dosyasıysa kalır.
- `crew open` iş kapısında doldurulmamış `{report}` ya da `{ids}` görürse uyarır ve düzeltme yolunu söyler (eski sürümle yazılmış ownership.yaml kalıntısı; Arslanex/saas-crew#1).
- `crew env` yardımı `--file`'ın worktree'den koşulsa da ana proje köküne göre çözüldüğünü söyler (canlı denemede belirsiz kalmıştı).

## 0.8.4

- Güvenlik: sonu `/` olmayan klasör yolu (`--file src/app/lib/passwords`) içindeki dar alanın sınıfını alır; önceden genel kod alanına (C2) düşüyor, C3 iş insan onayı istemeden kapanabiliyordu. `crew open` var olan klasörü `<yol>/` olarak kaydeder; `crew area` da aynı hesabı yapar.
- `crew layout draft` envanterde olmayan feature'da çökmüyor, envanteri gösteriyor; `crew layout plan <hedef>` olmayan akışta "eksik yok" demiyor; `crew layout errors <ad>` envanterde olmayan adda çekirdek kodlarını basmıyor.
- `crew discover root` frontend kökünü reddeder (keşif yalnız Python okur; frontend için `crew layout init frontend`); önceden boş bir keşif üretiyordu.
- Birleşmeden sonra türetilen harita dosyaları paket kartı olmayan projede (frontend) de commit'lenir: projede olmayan `arch/packages` yolu bütün `git add`'i düşürüyor, sebep boş görünüyor ve sonraki her birleşmede ağaç kirli sayılıp harita hiç yenilenmiyordu. Commit olmazsa git'in hatası yazılır.
- `crew layout ownership` frontend taslağında test kapısı kaynak ağacını koşar ve `tests.run`'daki `{report}` rapor seçeneklerini taşımaz (yalnız `verify --run`'ındır); önceden kapı `{report}` adlı dosya yazan, var olmayan `tests` klasörünü gösteren bir komut alıyordu.
- `crew plan init` birleştirme kuralı yazmadığında `.gitattributes`'ı commit etmeyi söylemez.
- `crew layout init frontend` eksik `package.json`, `tsconfig.json` ve `.gitignore` için not düşer.

## 0.8.3

- `crew env`: .env ile değer görmeden çalışma. `crew env` (keys) anahtar adlarını, dolu/boş bilgisini ve `.env.example`'daki açıklama satırını basar; `crew env check` eksik, fazla ve boş anahtarları verir; `crew env set KEY --value V | --stdin` ve `crew env unset KEY` tek anahtarı yazar, öbür satırlara dokunmaz, dosya iznini korur. Değer hiçbir çıktıya girmez; sır için `--stdin` değeri komut satırına ve konuşmaya sokmaz.
- Yazar, tester ve inceleyici `.env` dosyasını okuyamaz (Read, Grep, cat, grep…; örnek dosyalar serbest); `crew env keys/check` kullanılır, `set/unset` ana oturumundur. Önceden yalnız deployer engelliydi.
- Ana oturumun izin tablosu `.env` için `crew env`'i gösterir ve değeri okumamayı söyler.

## 0.8.2

Bütün özelliklerin gerçek kullanıcı gibi denenmesi (CLI, plan döngüsü, keşif, issue, dağıtım, şekillendirme, arka plan oturumları) ve bulunan sorunların düzeltmeleri.

### Düzeltildi
- `crew open`: kapı komutları işin dosyalarının düştüğü bütün alanlardan birleşir. Akış dosyası taşıyan plan görevi önceden yalnız `arch` alanını alıp lint ve test koşmadan kapanabiliyordu. Komutlar iş kaydına (`gate_commands`) ve çıktıya (`kapılar: lint (<komut>) ...`) yazılır; hiçbir alana düşmeyen dosya için uyarı verilir.
- Sahiplik taslağı: `package.json` taşıyan kök klasör (ör. frontend) kendi alanını alır, lint ve test komutları betiklerinden gelir. Dağıtım deseni `**/Dockerfile*`, yapılandırma alanı `.gitignore`'ı kapsar. Var olan projeler `crew layout ownership` ile taslağı yeniden üretip farkı almalı.
- `crew report --commit HEAD` ya da kısa sha tam sha'ya çözülür; önceden eski rapor sayılıyordu.
- `crew close --merge` birleşmeden sonra türetilen harita dosyalarını (`arch/entries.yaml`, `auth`, `tests`, `runtime`, paket kartları) yeniler ve ayrı bir commit'e yazar; birleşme sonrası kartlar bayat kalmıyor.
- `crew layout errors`: nesne biçimli hata kodları (`ErrorCode("x", ErrorKind.Y)`) ve türe göre HTTP tablosu (`HTTP_STATUS = {ErrorKind.Y: 409}`) okunur; sahte F8 hataları kalktı. Özelliğin kullanmadığı çekirdek kodlar listelenmez.
- `crew layout api` async fonksiyonu adıyla bulur.
- Taban anahtarı değişen listeleri (envanter, katmanlar, izinliler) taşımaz: yeni özellik eklemek S1/A1 ihlallerini "yeni" göstermiyor.
- Dağıtım kuralları tabana girmediği için check notu `--accept-growth` önermez; taşımaları ayrı bir dağıtım işine yönlendirir.
- `crew layout deploy`: `<ad>.conf` yanında `<ad>-staging.conf` varsa ek almayan site dosyası eksik ortamın (`production.conf`) adını alır; önceden eski adla kalıyor, deploy-init yanına boş bir `production.conf` iskeleti açıyordu.
- `crew discover`: ortak (`-`) cevaplı tablo sorusu her koşuda yeniden açılmıyor; cevap son tam koşudan sonra verildiyse `status` "bayat" der ve `finalize` reddeder; S4 özeti açık soru sayısını verir.
- `crew issue draft`: mutlak yollardaki proje ve kullanıcı adları başlıkta ve gövdenin her yerinde silinir, ev yolu bütünüyle `<proje yolu>` olur, silme notları tek satırda sayılır.
- Deployer koruması `crew layout deploy` önerilerini koşabilir: `mkdir -p` (yalnız deploy/, .github/workflows/, seed/ altında) ve `deploy/seed` → kökteki `seed/` taşıması. Önceden öneri koruma tarafından engelleniyor, iş takılıyordu.
- Akış taslağında adım cümlesi (`do`) kod açıklamasının ilk paragrafından gelir; birden çok satıra yayılan cümle satır sonunda kesilmiyor.
- Keşif becerisi kullanıcıya "dağıtım ve CI hiçbir alanda değil" demiyor; taslak bu alanları yazıyor.
- Veri modeli görevi (kilidi `migrations` olan alandaki paket) kaynak kökü dışındaki göç klasörünü de dosyalarına alır; önceden `backend/migrations/` kapsam dışında kalıyor, şema değişikliği yazılamıyordu.
- Yerleşim koruması tabandaki (kabul edilmiş) eski ihlalin dosyasının düzenlenmesine izin verir; aynı yanlış yere yeni dosya yine kapalıdır. Önceden eski kod hiç değiştirilemiyordu.
- Sağlık becerisi test eşlemesini sorulan kapsamla yazar (`crew layout audit <özellik> --write-tests`); önceden tek özellik için onay alıp bütün projeye yazıyordu. Komut çıktısı kapsamı söyler.
- Issue temizleyicisi `~/...` biçimli ev yollarını da bütünüyle siler.
- `crew layout scaffold infra database` ve `layout init backend --profile sql` ilişkisel veritabanı iskeleti açar (`engine.py`, `uow.py`, `base.py`, `models/`, `repos/`, `migrations/`); önceden genel istemci ya da belge deposu iskeleti geliyordu. sql projesine `--kind store`, nosql projesine `--kind database` reddedilir.
- Plan görevi yeni paketin üst klasörlerindeki boş `__init__.py` dosyalarını ortak dosya olarak alır; önceden kapsam dışı sayılıyor, inceleyici işi geri çeviriyordu.
- `crew plan check` onaysız fazın riskli görevini "onay bekliyor" diye gösterir. Faz onayından sonra tek tek onaylanan riskli görev kapanışta ayrıca insan onayı ister; `plan approve` bunu söyler.

### Eklendi
- Plan görevi kaynak kökü dışındaki uygulamaya ya da dağıtıma dokunabilir: `--touch side/<alan>` (`side/frontend`, `side/deploy`). Dosyaları ve kapıları aynı adlı sahiplik alanından gelir (dağıtım için `.github/` ve Dockerfile'lar dahil); katman sırasına girmez, sırası `--after` ile verilir.
- `crew plan phase --exit` yalnız akış kimliği alır; düz cümle reddedilir ve `--goal`'a yönlendirilir (şekillendirme becerisi de buna göre).
- `crew next` ve `crew digest`: beklediği görev biten iş "devam ettirilebilir: crew claim W-xxxx" satırında görünür; start döngüsü önce onları devralır.
- `crew open`: ana kopyada kurulu `node_modules` (kökte ya da bir alt klasörde, proje dışlıyorsa) worktree'ye sembolik bağla verilir; önceden frontend lint ve test kapısı yeni worktree'de hiç koşamıyordu.
- `crew plan edit <görev> --flow/--drop-flow/--touch/--after/--title`: bitmemiş görevin akışı, paketi ve sırası düşürüp yeniden eklemeden değişir (akış görevden sonra yazıldı, yanlış göreve bağlandı, alt katman işi üst paketten tek satır istiyor). Onay gerekçesi değişmezse faz onayı sürer, değişirse görev onaydan çıkar. Alınmış görevde `crew rescope` iş kaydını eşitler: dosyalar eklenir, akış kapısı görevin akışlarını izler, sınıf ve kapı komutları ancak sıkılaşır.
- `crew layout init backend` bağımlılık dosyası ve `.gitignore` yoksa söyler; şekillendirme becerisi görev açmadan araç zincirini (pyproject, test aracı, kullanıcı onaylı kurulum) kurar.
- Reviewer, görev kartında sonraki göreve ertelenmiş işaretli eksikleri (`→ <görev> yazar`) bulgu saymaz; önceden `verify` ✗ satırını düzeltilmesi zorunlu yazıyor, yazarın dokunamadığı dosya için tur boşa dönüyordu.
- Onaylı riskli göreve `crew plan edit --touch` ile paket eklenirse risk sınıfı aynı kalsa da görev plan onayından çıkar; kapanış `crew approve` ister. Önceden plan onayı genişleyen kapsamı da kapatıyordu.
- `crew issue` "öneri" türü yalnız mimari standart kusuru değil, komut ve çıktı iyileştirmesini de kapsar.
- `crew flag W-xxxx P1-U04 "<neden>"`: beklenecek görev adıyla verilebilir (aynı pakette birden çok görev varken). Kendiliğinden bağlarken işi zaten bekleyen görev (after ya da bayrak) seçilmez; önceden bayrak sonraki ekran görevine bağlanıp karşılıklı kilit kuruyordu.
- `crew flag` ile bir görevi bekleyen iş, beklediği görevin dosyalarıyla çakışmış sayılmaz (`take`, `claim`, `rescope`; aynı uygulamada `side/<ad>` düzeltmesi dahil); önceden ikisi birbirini bekliyordu.
- İş açıldıktan sonra ana kopyaya kurulan `node_modules` da worktree'ye bağlanır: `crew claim` ve `crew rescope` bağı kurar.
- `crew digest` elle (`git merge`) birleştirilen işi "birleşti (elle) → <dal>" diye gösterir (önceden "birleştirilmedi") ve açık işleri ayrı bölümde listeler.
- Deployer'ın yazabileceği ve `git mv` ile taşıyabileceği dosyalar deploy alanının desenleriyle aynı: `Dockerfile.prod` gibi ekli adlar ve alt klasördeki `.env.example` de dağıtım dosyası; önceden `git mv frontend/Dockerfile.prod frontend/Dockerfile` reddediliyordu.
- Tester kapı komutunu değiştirerek koşarsa (araya bayrak eklerse) ret mesajı izinli komutu gösterir; önceden "izin listesinde olmayan komut" deniyor, tester crew hatası sanıp issue taslağı yazıyordu.
- `crew rescope W-xxxx`: plan görevine bağlı açık işin kapsamını görevin bugünkü dosyalarıyla genişletir (yalnız ekler, çakışmayı denetler, yalnız ana oturum); kapı komutlarını sahiplik dosyasının bugünkü hâlinden yeniler (insan test komutunu değiştirdiyse); iş iptal edilmeden sürer.
- `crew layout scaffold --purpose "<cümle>"`: paket amaç satırı yer tutucu kalmaz.

## 0.8.1

Kopya projede insan gibi uçtan uca denemenin bulduğu düzeltmeler (sağlık → /crew:start → dal kararı → yazar → tester → reviewer → kapanış ve birleştirme).

### Düzeltildi
- C2L: `Mapping[str, MeterRights]` gibi içeriği tipli kap ham sayılmıyor; yalnız `Any`, çıplak `dict`/`Mapping` uyarı alır.
- L3: kökün `__all__` ile bilerek açtığı alt modül (`from app.lib.x import evals`) kökten alınmış sayılır; daha derin yol yine hata.
- L4 iletisi düzeltmeyi ihlal satırı gibi göstermiyor: "(doğrusu: from ..x import ...)".
- Kapanış: etkilenen (işin olmayan) akışların eksikleri geçici bir base worktree'sinde değerlendirilir; yalnız bu işin getirdiği eksik engeller. Önceden her dar iş başkasının akış borcuyla kapanamıyordu.
- İş worktree'sindeki denetim ana dizinde kabul edilen taban listesini de okur (tabanı büyütmek insan kararıdır ve ana dizinde verilir).
- Guard: tester ve reviewer `echo` koşabilir (çıkış kodu için; `$( )` ve yönlendirme yine kapalı).

### Eklendi
- `crew --version`.
- `crew layout check --since <ref>`: değişen dosyalardaki hataları ayrı sayar (işin payı); tester raporda işin ve önceden kalma hataları ayırır.
- Check özeti, tabanda hiç olmayan kural kodları görünce (sürüm yükseltmesi) ne yapılacağını söyler: `baseline --accept-growth` insan kararıdır.

## 0.8.0 — 2026-12-09

### Eklendi
- Backend standardına "Bir lib paketi nasıl yazılır" bölümü: lib iş kararını verir ve somut I/O yapmaz; saf kural paketi (`pure`) konu başına modülle, motor (`engine`) tek cephe (`engine.py`), kök yardımcıları ve aşamalarla (alt paket, kapısı `__init__.py`) yazılır. Motor durumsuzdur; süreç ömürlü bağımlılık kurucudan, işe özgü port metot argümanından gelir. `testing.py` yalnız testlerindir. Her lib tipinin tek kanonik yolu lib'in paket köküdür.
- Yeni hata kuralları: L1 lib'de somut I/O yok (saat, rastgelelik, ortam, dosya, süreç ve ağ modülleri; sözdizim ağacıyla, takma adlar çözülerek), L2 lib dış paket izin listesi (`core.yaml` artı `architecture.yaml` `lib.external: [{module, why}]`), L3 başka katman lib'i yalnız paket kökünden import eder, L4 motor katmanı (aşama yukarıyı bilmez, aşamaya kapısından girilir, kök yardımcısı aşama import etmez), LK üretim kodu `testing.py`'yi import etmez. Gerekçeli istisna var olan `exceptions` listesiyle yazılır.
- Yeni uyarılar: LY lib paketinin her klasöründe döngü, LT lib tipi kanonik yol dışından (bir feature üzerinden) alınıyor, feature onu yeniden dışa açıyor ya da tip interface'e ulaşıyor, C2L lib'in açık imzasında `dict`/`Any`/tipsiz parametre. SZ boyut uyarısı lib modüllerine genişledi.
- Paket kartında `lib` bölümü (`crew layout facts`): yüzey (cephe, config, port, tip, fonksiyon; dışarıda kullanılmayanlar), saflık, aşamalar ya da konu modülleri (seviye, döngü, kod satırı, kapı), kök yardımcılarını kullanan aşamalar, cephenin kapı atlamaları, tip dolaşımı. lib kartında port satırı uygulayıcıları ve `testing.py` test çiftlerini gösterir; uygulayıcı bulunamazsa `bilinmiyor` yazar. Var olan projelerde lib kartları bir kez "kodla uyuşmuyor" (AR) uyarısı verir: `crew layout facts` ile yenileyin.
- `crew layout anchor lib/<ad>`: dosya listesi yerine tek ekranlık özet (tür, saflık, cephe imzası, portlar, aşama seviyeleri, kullananlar); `crew layout anchor lib/<ad> <aşama>` aşamanın modüllerini kod satırıyla gösterir. Proje haritasında lib satırları türü ve saflığı gösterir.
- `crew issue draft --kind öneri`: ajan crew'un mimari standardında bir kusur görür ve daha iyi bir yol önerirse taslak yazar (iş yine kurallara uygun yoldan biter). Projenin kendi mimari kusuru rapor notuna `mimari öneri:` satırıyla yazılır; ana oturum kullanıcıya sorar.

### Değişti
- Commit'ler etiketlidir: başlık `<tür>(<katman/paket>): <kısa özet> [W-xxxx]` (`feat`, `fix`, `refactor`, `test`, `docs`, `perf`, `chore`), gövde değişiklik günlüğü gibi dosya başına `- <dosya>: <ne değişti> — <neden>`. Writer, deployer ve ana oturum bu biçimi kullanır; türetilen dosyalar `chore(arch): ...` ile commit'lenir.
- Dal kararı kullanıcıyla verilir: `/crew:start` ilk işten önce biten işlerin hangi dala birleşeceğini sorar (şu anki dal ya da yeni `<tür>/<konu>` dalı). Ajanlar PR açmaz; push, PR ve sürüm etiketi kullanıcının kararıdır.
- Port kuralı netleşti: port tek gerçek uygulamalı olabilir, `testing.py`'deki test çifti ikinci uygulama sayılır.
- C2 ve C2L'de düz değerli `Mapping[str, int]` ham veri sayılmaz (`dict[...]` gibi).
- lib iskeletleri motor düzenini ve `testing.py` kuralını açıklayan yorumlarla gelir.
- lib motor iskeletinin `__init__.py`'si config'i de dışa açar.

### Düzeltildi (bütün yapının uyum denetimi)
- SQL göçlerinin yeri tanımlı: `infra/database/migrations/` (alembic `env.py` ve `versions/`). Önceden göç dosyaları A4 hatası veriyordu. Taban listesi anahtarı A4'ün izinli dosya listesine bağlı değil; standart genişleyince eski kayıtlar yeniden hata olarak görünmez.
- Dal kararı plan onayından önce alınır (onay o dala bağlıdır); onaydan sonra dal değişirse plan yeniden onaylanır. Plansız işte birleştirme yine kullanıcının sözüyle olur.
- Yazar paket açmayı (scaffold `arch/architecture.yaml`'ı değiştirir) yalnız mimari görevde yapar; planlı paketi açan görev `--kind arch` olur. Reviewer mimari görevde `arch/decisions.yaml` değişikliğini düzeltme zorunluluğu saymaz.
- Yazarın git guard'ı: `git tag`, `switch`, `checkout -b`, dal açan/silen `branch`, `fetch`, `pull`, `clone`, `submodule`, `worktree` kapalı.
- Yol A'da (`init`) `crew layout ownership --write` adımı; sahiplik taslağına `deploy` (deploy/, .github/, Dockerfile, .env.example) ve `config` (pyproject, kilit dosyaları, alembic.ini, seed/) alanları eklendi. Önceden bu dosyalar sahipsiz kalıp her işte durduruyordu.
- Container başlatmak ve `nginx -t` kullanıcının işidir (alanın test komutu olarak yazılırsa tester koşar); belgeler ve guard açıklaması bununla uyumlu.
- C5 metni yeni port kuralıyla uyumlu; `loading.py` / `saving.py` yalnız alt pakette; yazara "dış kütüphane yalnız infra" yerine "I/O ve SDK kütüphaneleri yalnız infra, lib izin listesi".
- `--touch bootstrap` görev dosyası olarak `bootstrap.py`'yi verir (klasör değil). Birleştirme commit'i etiketli: `chore(merge): <başlık> [W-xxxx]`. `crew plan` yardımında `advance`; katman sırası core/config'ten worker/bootstrap'e kadar yazılı. README kod listesine D0–D2, T1, AR, PK, BL eklendi.

## 0.7.1 — 2026-12-09

### Değişti
- Servis boyutu (SZ) kod satırıyla ölçülür: boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz (`core.yaml`: `count: code`). Sınır 400'de kaldı; ölçü dosyadır. Belgeleyen projeler artık cezalandırılmıyor. Bir projede SZ uyarıları azalabilir.
- SZ mesajı standardın üç çaresini sırayla söyler: saf kararı `lib`'e taşı, dış çağrılı uzun metodu `loading.py` / `saving.py`'ye böl, kavrama göre alt paket aç.
- Backend standardı: alt paketin üç nedeni (kavramsal ayrışma, ayrı yaşam döngüsü, boyut); kitle başına bir ya da daha çok kavram sınıfı aynı `service.py`'de; `loading.py` / `saving.py` yalnız okur ve yazar, akış serviste kalır; admin sınıfı güvenlik sınırı değildir, yetki servis metodunda doğrulanır.
- `crew layout anchor features/<ad>`: alt paketli feature'da dosya listesi yerine önce kavram haritası (seviyeler, döngüler, alt paket sayıları); dosyalar `--files` ile. Büyük bir feature'da çapa yaklaşık beşte birine iner.
- `crew layout check` özet satırı taban listesindeki eski hataların sayısını da söyler (`· tabanda N eski hata`). Önceden "0 hata" yüzlerce kabul edilmiş eski hatayı gizleyebiliyordu.

### Eklendi
- CY uyarısı: feature içindeki `service.py` dosyalarının import grafiğinde doğrudan, dolaylı ya da kardeş alt paketler arası döngü. Ortak `schema`, `helpers`, `errors` kullanımı ve yalnız `if TYPE_CHECKING:` altındaki importlar döngü sayılmaz.
- Paket kartında `concepts` bölümü (yalnız feature, `crew layout facts` yazar): kavramlar, import yönüne göre seviyeler, döngüler, sınıf başına kod satırı, en uzun metotlar ve alt paketlerin koddan görülen nedeni (`schedule`, `infra/<ad>`, `size`, bilinmiyorsa `?`). Satır sayısı değişimi kartı bayatlatmaz. Var olan projelerde feature kartları bir kez "kodla uyuşmuyor" (AR) uyarısı verir: `crew layout facts` ile yenileyin.
- `crew layout baseline --list [--details]`: taban listesini yazmadan, kural ve pakete göre sayılarla gösterir. Salt okunur olduğu için alt ajanlara da açık; listeyi yazan biçim kapalı kalır.

## 0.7.0 — 2026-12-09

### Eklendi
- `/crew:issue` ve `crew issue draft | show | send | list | drop`: crew'un kendi kuralı, yapısı ya da aracı kullanıcının verdiği işi yapmaya izin vermediğinde, kendi içinde çeliştiğinde ya da yanlış davrandığında ajan bir taslak yazar ve kullanıcıya "bunu crew deposunda issue olarak açayım mı?" diye sorar; evet derse issue açılır (benzer açık issue varsa ona yorum olarak eklenebilir). Projenin kendi hataları buraya gelmez.
- Temizleyici: gönderilecek metinden proje yolu ve adı, ev dizini, git uzak adresi, e-posta, gizli anahtar biçimleri, IP adresi, crew'da geçmeyen kod adları ve proje dosya yolları çıkarılır.
- `send` yalnız `show` ile kullanıcıya gösterilmiş ve o andan beri değişmemiş metni gönderir; temizlenmemiş içerik taşıyan taslağı reddeder.
- Alt ajanlar (writer, tester, reviewer, deployer) yalnız taslak yazar ve raporlarında belirtir; ana oturum kapanışta bekleyen taslakları sorar. Oturum başında bekleyen taslaklar hatırlatılır.
- Guard: alt ajanlara `crew issue show/send/drop` kapalı; ana oturumda crew deposuna `gh issue create/comment` ya da `gh api …/issues` ile doğrudan yazmak engellenir (tek yol `crew issue send`).
- PRIVACY.md: issue'ların ne zaman, nereye ve hangi temizlikle gittiği.

## 0.6.4 — 2026-12-09

### Düzeltildi
- `/crew:health` bugünkü davranışı koddan doğrulamadan karar sorusu sormaz: "olabilir", "doğrulayamadım" denen bir durum "böyle kalsın" seçeneğiyle sunulmaz; doğrulama görevi önerilir ve akış `bilmiyorum` kaydedilir. Önceden doğrulanmamış bir hata "böyle kalsın" cevabıyla `doğru` kaydedilebiliyordu.
- `/crew:health` olası hatayı karar diye sormaz: kişiye yanlış bilgi veren ya da kayıtları çelişkili bırakan davranış (ör. "iptal edildi" postası gider ama abonelik sürer) kanıtıyla söylenir ve düzeltme görevi önerilir.

### Değişti
- `/crew:health` yalnız okuyan, ürün kararı olmayan akışları (listeleme, gösterme) beşer beşer tek soruda gösterir; para, silme, yetki ya da dış servise yazan akışlar tek tek anlatılır.

## 0.6.3 — 2026-12-09

### Düzeltildi
- `/crew:describe` akışın üstündeki yorumu özete çevirirken bilgiyi korur: belge atıfları (`§ 3`), sayılar, adlar ve gerekçeler özete aynen girer; özete sığmayan gerekçe varsa yorum yerinde kalır. Türkçe ve doğru `do` metinlerine dokunmaz. Önceden atıflar ve "neden" kısmı sadelik için siliniyordu.
- `crew layout init` bağlı projede (`arch/architecture.yaml` varken) yalnız "zaten var" demez: hiçbir şey yazmadığını ve ne yapılacağını (`crew layout check`, `/crew:shape`) söyler.

## 0.6.2 — 2026-12-09

### Düzeltildi
- `crew layout init` kodu olan projede çalışmaz: projede (testler, scriptler, deploy/, docs/ dışında) kaynak dosyası varsa hiçbir şey yazmadan durur ve `/crew:discover`'ı gösterir. Önceden var olan kodun üstüne şablon açıyor (NoSQL deposu, worker, kökte `tests/`) ve var olan kodu hata gösteriyordu.
- `crew layout init backend` profil ister (`--profile sql|nosql`): veri katmanı bir karardır, şablonun varsayılanı (nosql) sessizce yazılmaz. `/crew:shape` profili onaylanan veri kararından verir.
- Monorepo kökünde (`--root backend/src/app`) testler uygulamanın yanına açılır (`backend/tests/`).
- Paket tanımı (pyproject.toml, requirements.txt) olmayan Python projesi keşifte S0'da takılmaz: üst klasör aday olur, çatı importlardan okunur. Tek başına `manage.py` ayrı uygulama sayılmaz.
- `crew discover run` kullanıcının `crew discover root` seçimini silmez; aday bulunamazsa ya da seçilen kök aday değilse adaylar listelenir.
- `crew layout check` bütün satırları tek akışa (stdout) basar: önce hatalar, sonra uyarılar, en sonda özet. Önceden hatalar stderr'e gidiyordu ve `crew layout check | grep` hataları göstermiyordu. Çıkış kodu aynı: hata varsa 1.
- `check` çıktısında kod yolları proje köküne göredir (`backend/src/app/api/routes.py`); önceden kaynak köküne göre (`api/routes.py`) yazılıyor, dağıtım yollarıyla karışıyordu. Yalnız gösterim; `--json` ve taban listesi değişmedi.

## 0.6.1 — 2026-12-09

### Eklendi
- Akışlara insan dilinde açıklama: akışta `summary` (tek cümle: kim neyi başlatır, sonunda ne olur), her adımda `do` (ne okunur, yazılır, gönderilir), gerekirse dalda `summary`. `/crew:describe <özellik>` bunları dosya dosya yazar. `crew layout flow` önce özeti, her adımda önce cümleyi gösterir. Açıklama alanları gözden geçirme kayıtlarını bayatlatmaz; 0.6.0'ın yazdığı kayıtlar da bayatlamaz.
- `crew layout reviews --rehash`: eski sürümün gözden geçirme kayıtlarını, akış o günden beri değişmemişse yeni özete çevirir; `/crew:describe` açıklama yazmadan önce koşar, böylece ilk açıklama eski kayıtları bayatlatmaz.
- `crew layout flow-diff [--base REF]`: akış dosyalarındaki değişiklik yalnız açıklama mı, davranış mı değişti; davranış değiştiyse 1 ile çıkar.
- `crew layout audit`: `tam` satırı (verify ile aynı sayı: kodla aynı ve her dalın testi var) ve `açıklama` satırı. Özellik tablosunda `tam` sütunu.
- `arch/runtime.yaml` artık projenin test ve geliştirme servislerini taşır (`services:` ve `start:`): CI iş servisleri ve development compose'dan ad, imaj, makine portu ve kaynak dosya:satır; `deploy/scripts/dev/` altındaki servis betikleri ve başlattıkları servisler.
- Servis okuyucu compose ve Actions'taki yaygın port biçimlerini tanır: `ports:` ile aynı girintideki liste, satır sonu yorumu, uzun biçim (`published`/`target`), tek satırlık servis (`db: {image: ..., ports: [...]}`); aralıklar atlanır.
- `verify --run` ortam hazır değilse bağlanılamayan adresi projenin kendi servisine bağlar (`localhost:55442 -> postgres (.github/workflows/test.yml:61)`) ve başlatma betiğini söyler; projede karşılığı yoksa servis adı tahmin edilmez. `/crew:health` yalnız bu satırları kullanır.

### Düzeltildi (dağıtım; ilk kullanıcı denemesi)
- Taşıma önerileri senaryoya uyar: eski `docker-compose.yml` single'da `compose.yaml`'a, öbür senaryolarda `compose.development.yaml`'a gider; single'da ayrı ortam dosyası önerilmez, birleştirilmesi söylenir. Önerileri izleyen kişi local-prod ve staged'de tek turda temiz denetime varır.
- Hedef klasör varken klasör taşıması önerilmez (`git mv` eski klasörü yenisinin içine koyuyordu); dosya dosya önerilir. Öneriler kopyalanıp koşulacak `mkdir -p … && git mv …` satırlarıyla da verilir.
- Grupsuz betik için hedef önerilir (`scripts/Deploy_Prod.sh -> scripts/server/deploy-prod.sh`); ad düzeltmesi P6 satırında `→` ile gösterilir.
- `.github/workflows/` denetime girdi: bildirilmemiş ortamın workflow'u, single'da ortam workflow'u ve staged dışında `deploy.yml` P3; `ci.yml` için `test.yml` taşıma önerisi. Projenin başka workflow'ları serbesttir.
- P4 bütün depoda aranır (kökteki `.env` dahil; `.gitignore`'dakiler hariç). Depoya kayıtlı sır dosyası için `git rm --cached` ve değerleri değiştirme söylenir.
- `deploy-init`: ilk yazımda var olan nginx, Cloudflare ve izleme dosyalarından kenarı ve izlemeyi bulur; `--dry-run` yazılacak bloğu gösterir; blok değişmiyorsa öyle söyler; yeni blokla yerinde kalmayacak dosyaları ve `compose.yaml`'ın bölünmesi gibi elle yapılacak işi yazmadan önce listeler; olmayan `--app` klasörünü reddeder.
- Senaryo tahmini eski adları okur (`docker-compose.prod.yml` local-prod demektir).
- İskeletler doğrulamadan geçer: compose iskeletinde `services: {}`, tünel iskeletinde tek yakalama kuralı; workflow iskeleti yalnız elle tetiklenir ve bilerek kalır. `--app` listesinde olmayan ama Dockerfile'ı olan uygulama söylenir.
- Doğrulama komutlarında izleme compose'u ve `$PWD` ile nginx yolu.
### Not
- Güncellenen projede `crew layout check` `arch/runtime.yaml` için "kodla uyuşmuyor" uyarısı verir (yeni `services:` bölümü); ana dalda `crew layout facts` ile yenilenir.

### Düzeltildi (belge)
- Dağıtım belgesi: dış göz okumasındaki belirsizlikler (dosya adı kuralı, hata ve uyarı ayrımı, sırların yeri, `deploy-init` seçeneklerinin yeniden koşulunca davranışı, varsayılan düzen).

## 0.6.0 — 2026-12-09

### Eklendi
- Dağıtım standardı (`standards/deploy/README.md`). `deploy/` klasörü kapalı yerleşimdir: dosya adları her senaryoda aynıdır, senaryo yalnız hangi dosyaların zorunlu olduğunu söyler. Üç senaryo var: `single` (tek `compose.yaml`, yerelde ve sunucuda aynı), `local-prod` (yerelde uygulama doğrudan çalışır, sunucuda docker) ve `staged` (development, staging, production; ortam dosyaları servisleri `extends` ile `compose.base.yaml`'dan alır; isteğe bağlı qa). Kenar olarak nginx ve Cloudflare Tunnel, ayrıca izleme seçilebilir. Seed verisi kökteki `seed/` klasöründe durur. Test ayrı bir ortam değildir: testler development servislerini `deploy/scripts/dev/start-services.sh` ile kullanır.
- `arch/architecture.yaml` içinde `deploy:` bloğu (scenario, environments, edge, monitoring, apps). Bu bir mimari karardır: `/crew:shape` "Dağıtım senaryosu" adımında sonucuyla sorar ve kararı `arch/decisions.yaml`'a yazar.
- `crew layout check` dağıtımı P0–P9 kodlarıyla denetler: zorunlu dosya yok (P1), kapalı yerleşimin dışında (P2, doğru yer biliniyorsa `→` ile), bildirilmemiş ortam (P3), depoda sır dosyası (P4), deploy/ altında seed (P5), betik adı (P6), `Dockerfile.<x>` (P7, uyarı), doldurulmamış iskelet (P8, uyarı), geçersiz blok (P9). Dağıtım hataları taban listesine girmez. Blok yoksa yalnız uyarı verir (P0); sır dosyası her durumda hatadır.
- `crew layout deploy`: senaryoyu, zorunlu dosyaların durumunu (✓ var, ✗ yok, … iskelet), ortam başına doğrulama komutlarını, kurala uymayanları ve standarda taşıma önerilerini klasör başına toplu basar. Blok yoksa var olan dosyalardan senaryo tahmini verir. Hiçbir şey yazmaz.
- `crew layout deploy-init <senaryo> [--env qa] [--edge nginx|cloudflare] [--monitoring] [--app X] [--dry-run]`: bloğu yazar ya da değiştirir ve eksik zorunlu dosyaların iskeletini açar. İskeletler amaç cümlesi ve `crew:todo` işaretiyle açılır. Var olan dosyaya, taşınınca gelecek dosyaya ve `Dockerfile.<x>` olan uygulamanın Dockerfile'ına dokunmaz.
- `crew:deployer` ajanı. Dağıtım dosyalarını (deploy/, `.github/workflows/`, Dockerfile, `.dockerignore`, `.env.example`) resmi dokümanla yazar: Docker, nginx, Cloudflare, GitHub Actions, ShellCheck, Context7 üzerinden. Yerelde doğrular ve işin yazar yuvasını doldurur (`crew report --role writer`). `/crew:start` işin bütün dosyaları dağıtım dosyasıysa onu çağırır.
- Deployer'ın korumaları yerle sınırlar: Bash, Read, Grep ve Glob yalnız kendi iş worktree'sinin içini okur. Her yol gerçek yola çözülür; `~`, `{}`, `$` ve dışarı çıkan bağ reddedilir. Worktree yalnız depoya kayıtlı dosyaları taşıdığından `.env` ve ev klasöründeki kimlik dosyaları orada yoktur. Sırlar, her yazımı yakalayamayacak bir ad listesiyle değil, bu yer sınırıyla korunur. Bash'te açık olanlar: okuma; `git -C <worktree>` ile okuma, add, commit ve mv (mv yalnız dağıtım dosyaları arasında); `docker compose ... --env-file .env.example config --quiet`; `cloudflared tunnel --config <f> ingress validate|rule`; `bash -n`; seçeneksiz shellcheck, actionlint, hadolint ve yamllint; çıplak `crew`. Kapalı olanlar: container başlatmak ve `nginx -t` (deployer bu dosyaları kendisi yazdığından kod koşturmak ya da sır okutmak olurdu; tester ya da kullanıcı koşar), betik ve test koşmak, ssh, uzak docker, sarmalayıcı ve ortam ataması, `gh`, git'te genel seçenek, takma ad ve ağ. Yeni `guard_read.py` kancası Read, Grep ve Glob'u denetler. Dosya koruması deployer'ı dağıtım dosyalarına ve senaryoya uyan yollara bırakır; sır dosyası yazamaz.

### Düzeltildi
- `crew report`: birden çok `--role` (ya da `--r` gibi kısaltması) verilince koruma ilkine, komut ise sonuncusuna bakıyordu; bir rol başkasının raporunu yazabiliyordu. Artık her rolde tek `--role` kabul edilir ve komut seçenek kısaltmasını reddeder.

### Not
- Var olan projede `crew layout check` deploy/ klasörü için P0 uyarısı ve deploy/ altındaki seed için P5 uyarısı verebilir; ikisi de hata değildir. `crew layout deploy` taşıma önerilerini verir. Senaryo seçilince (`deploy-init`) yerinde olmayan dosyalar P2 hatası olur; bu yüzden taşımalar ilk deployer görevi olmalı.

## 0.5.3 — 2026-12-08

### Eklendi
- Akış başına gözden geçirme kaydı. `/crew:health` her akışın sonunda kullanıcının cevabını `crew layout review <akış> --state doğru|yanlış|bilmiyorum --note "<kararlar>"` ile `arch/reviews.yaml`'a yazar. Kayıtta akışın niyetinin ve kodunun o anki özeti de tutulur; biri değişirse akış "bayat" olur ve yeniden sorulur, yalnız açıklama değişikliği bayatlatmaz. `crew layout reviews [özellik]` akış akış durumu verir. `crew layout audit` tablosunda "gözden geçirme N/M" satırı var. `/crew:health` artık doğru diye bakılmış akışı yeniden sormaz; önce bayat, sonra "bilmiyorum" denen, sonra hiç bakılmayan akışlar gelir.

### Not
- 0.5.2'den sonra paket kartları ölçüm ve log nesnelerini artık bağımlılık saymaz. Güncellenen projede `crew layout check`, türetilen dosyalar için "kodla uyuşmuyor" ve taban listesi için "eski ihlal düzelmiş" uyarıları verebilir. Ana dalda `crew layout facts` ve `crew layout baseline` ile yenilenir.

## 0.5.2 — 2026-12-08

### Düzeltildi
- Akış kontrolleri modül düzeyindeki ölçüm ve log nesnelerinde birbirini tutmuyordu: adım çıkarıcı `metrics.SAYAC.set(...)` çağrısını adım saymıyor, bağımlılık kontrolü ise "gizli bağımlılık" diyordu; akış iki kontrolü birden geçemiyordu. Artık ikisi aynı kuralı kullanır: modülde atamayla kurulan nesne ne adım ne bağımlılıktır. Örnek projede billing'de kodla aynı akışlar 59'dan 68'e, bütün projede 242'den 255'e çıktı; yeni kızaran akış yok.
- `crew layout audit`: "ayrılan satırlar: adımlar 13" satırı kontrol sayısını akış sayısı gibi gösteriyordu. Artık ayrılan akış sayısını yazar, sebepleri onun altında akış sayısıyla verir.
- `crew layout verify --run`: ortam hazır değilse bağlanılamayan adresleri (host:port) listeler; varsayılan portu bilinen servisin adını yanına yazar, servis adı tahmin edilmez.
- `/crew:health`: kapalı servis yalnız bu adres satırından söylenir; "kodla aynı" satırında ayrılan akış sayısı ayrı yazılır.

## 0.5.1 — 2026-12-08

### Düzeltildi
- `crew layout verify --run`: testler veritabanına ya da bir servise bağlanamayınca dallar "kaldı" diye görünüyordu. Artık "koşulamadı: ortam hazır değil" yazar, akış ne tam ne kırmızı sayılır, sonda bağlantı hatası ve "servisleri başlatıp yeniden koş" önerisi çıkar; çıkış kodu yine 1'dir.
- `/crew:health <özellik>`: tablo ve test koşusu yalnız hedef özelliği kapsar (önce bütün projenin testleri koşuyordu). Sayılar tek kaynaktan (`audit`) verilir. Kapanışta da akış kimliği, hata kodu, komut ya da iç terim yazılmaz.

## 0.5.0 — 2026-12-08

### Eklendi
- Onaylı planı sormadan yürütme. Kullanıcı planı onaylayıp bırakabilir; `/crew:start` döngüsü görevleri dağıtır, yazar, test eder, inceletir, kapatır, yerel dala birleştirir ve faz bitince sıradaki onaylı faza geçer. Takılan işi kenara alır, bağımsız işlere devam eder ve sonunda sabah raporu verir. Push, PR, deploy, plan değişikliği, plan dışı mimari değişiklik ve dışa açık işlemler yine sorulur.
- `crew plan approve P<n> --why "<kullanıcının sözü>"`: fazın planını onaylar ve onayı faz dosyasına yazar. Onay görevleri ve aralarındaki riskli olanları kapsar; riskli olanlar mimari görevler ile ödeme, kimlik, şema gibi onay isteyen sınıflardır. `crew plan check` bu görevleri onaydan önce `onay` satırlarıyla gösterir. Kapanışta plan onayı insan onayının yerine geçer, ama reviewer raporu yine şarttır. Onaydan sonra eklenen görevi, insanın reddettiği işi ve build görevindeki plan dışı mimari ya da akış sözleşmesi değişikliğini kapsamaz.
- `crew close --merge`: kapanan işin dalını ana çalışma dizininin dalına yerelde birleştirir. Push yapmaz. Çakışmada birleştirmeyi geri alır; iş kapalı kalır ve durum sabah raporuna girer.
- `crew plan advance`: önce biten fazın dallarını birleştirir ve fazı arşivler. Sıradaki fazı yalnız onaylıysa etkinleştirir; değilse çıkış 3 ile durur. `crew next` faz bitince bu komutu söyler.
- `crew digest`: sabah raporu. Biten işleri birleşme durumu ve onay türüyle, kenara alınan işleri sorularıyla, bekleyen görevleri ve sıradaki fazın durumunu verir; sonunda kullanıcıdan beklenen kararları numaralı tek listede toplar.
- İzin tablosu: crew projesinde ana oturuma her başlangıçta (devam ve sıkıştırma sonrası da) SessionStart kancasıyla verilir. Sormadan yapılanlar (okuma ve ölçme), kullanıcının açık onayını isteyenler (akış, ürün ve karar dosyaları, `audit --write-tests`, kart onayı, taban listesini büyütmek, planı değiştirmek, commit, push), yalnız kullanıcının başlattığı beceriler (model bunları çağıramaz, yazılacak komutu söyler; alttaki komutu koşup becerinin işini kendisi yapmaz) ve "sessizlik onay değildir" kuralı. Var olan projelerde de eklenti güncellenince geçerli olur; proje dosyası değişmez.
- İzin tablosuna "onaylı plan yürütülürken" bölümü eklendi: sormadan yapılan adımlar ve onaylı planda da sorulanlar.

### Değişti
- Sonraki fazlara görev önceden eklenebilir, böylece bütün proje bir kerede planlanıp onaylanır. Fazlar yine sırayla etkinleşir. Biten faza görev eklenmez.

- Onaylı fazda onaydan sonra eklenen görev kendiliğinden başlamaz; kullanıcı `crew plan approve <görev>` (ya da fazı yeniden) onaylayınca başlar. Ana dala birleşemeyen kapalı iş varken `crew next` yeni görev vermez (her yeni iş o dalı birleştirmeye çalışıp düşerdi); kullanıcı birleştirince kendiliğinden açılır.
- Plan görevi birden çok alana düşerse alan, en sıkı sınıflı eşleşen alandır; kuralı ve kapıları ondan gelir (önce alan boş kalıyor, en riskli görev kapısız açılıyordu).
- Kullanıcının cevapladığı engelden sonra (`crew claim`) düzeltme turları sıfırdan başlar.

### Düzeltildi
- Guard: alt ajan `crew plan --who x approve ...` ya da `crew discover --who x finalize` ile ana oturumun komutlarına ulaşabiliyordu; yazar `git -C <ana dizin> push|merge|commit`, `git remote` ve `gh` çalıştırabiliyordu. Artık alt komut seçenekler atlanarak bulunur; yazarın git'i yalnız iş worktree'sinde çalışır, push ve `gh` kapalıdır.
- Mini YAML: `\"` içeren dizge (ör. kullanıcının tırnaklı sözü) yorum ya da ayraç sanılıp kaydı bozuyordu.
- Kapanış ertelemesi, teslim edecek görev henüz açıkken (`todo`) plan hatası sayılıyordu; artık yalnız düşürülmüş ya da olmayan görev hata.
- Plan görevi klasör olarak verildiğinde, geniş bir alanın içindeki dar ve daha sıkı alan (ör. C0 `src/**` içinde C3 `src/app/infra/store/**`) hesaba katılmıyordu; iş düşük sınıfla açılıyor, inceleme ve onay atlanıyordu. Artık klasörün içindeki en sıkı sınıf sayılıyor.


## 0.4.0 — 2026-12-08

### Değişti (geriye uyumsuz)
- Akış dosyalarında feature başına tek klasör var; alt klasör açılmaz. İç içe alt paketin akışları noktalı dosya adına yazılır: `features/billing/catalog/admin/` → `arch/flows/billing/catalog.admin.yaml`. Kimlikler değişmez (`billing.catalog.admin.create_plan`); kimlikten dosya: ilk parça klasör, son parça akışın adı, aradakiler noktalı dosya adı. Alt klasördeki akış dosyası F0 hatasıdır.

### Eklendi
- `crew layout audit [<feature>] [--details] [--write-tests]`: haritanın kalitesini script ile ölçer (token harcamaz): yapı, kapsam (her giriş bir akışta mı), akışların kodla uyumu, teste bağlı dallar, bağsız dalların kaçının aslında test edildiği (servis metodunu çağıran ve dalın hata kodunu söyleyen test) ve kaçının gerçekten testsiz olduğu, yanlış teste bağlı (şüpheli) ve aynı adlı teste bağlı (belirsiz) dallar, kart durumu. `--write-tests` tek kanıtlı bağları akış dosyalarına yazar; ajanlara kapalıdır. `/crew:health` tabloyu, `/crew:discover` doğrulamayı, `/crew:start` faz planlamayı bununla yapar; yazar bitirmeden, inceleyici incelerken işin feature'ında çalıştırır.
- Keşif, bir testin birkaç dalı sınadığı yerde (ör. tek test iki hata kodunu dener) bağı artık kurar; önce yalnız bir dala veriyordu ve diğer dallar "test: eksik" kalıyordu.
- Aynı adlı test birden çok dosyadaysa `verify`, `anchor`, `flow`, `impact` ve `errors` artık alfabetik ilk dosyayı değil akışa en yakın testi kullanır (servisin alt paketinin test klasörü, sonra feature, sonra feature'ı import eden test; smoke gibi canlı gruplar en son); eşit yakınlıkta birden çoksa `verify --run` hepsini koşar.
- `crew layout flow <kimlik> [--part intent|entry|steps|outcomes]`: tek akışı dosya açmadan verir: niyet, giriş ve servis (kodda dosya:satır), adımlar, dallar ve her dalın testi (dosya:satır). Kısa ad tek akışa denk gelirse yeter; dosya adı verilirse içindeki akışları listeler. Yazar, inceleyici, `/crew:start` ve `/crew:health` akışı bununla okur; dosyayı yalnız değiştirirken açar. Tester ve reviewer da kullanabilir.
- `crew layout flows-migrate` 0.3.0'ın iç içe klasörlerini noktalı dosya adlarına taşır; içerik ve kimlik aynı kalır, taban listesindeki yollar çevrilir, boşalan klasörler silinir. Hedef dosya zaten varsa hiçbir şey yazmaz. Taşıma onaylı paket kartlarını bayatlatmaz.

## 0.3.1 — 2026-12-08

### Değişti
- `/crew:health` akışı toptan "doğru mu?" diye sormaz. Akışı kullanıcının gözünden numaralı bir senaryo olarak anlatır, koddaki adları kelime kelime çevirmez (challenge "sınav" değil, robot doğrulaması), sonra yalnız ürün kararı olan durumları tek tek sorar: neye karar verileceği, bugün ne olduğu, seçenekler ve sonuçları. Teknik dallar sorulmaz.
- Akış kaydı ile kod çelişiyorsa `/crew:health` önce koddan bugünkü davranışı bulur ve onu söyler; kullanıcıya kaynakları tartıştırmaz. Her soru aynı dört satırlık kalıpla, kod adı ve İngilizce terim olmadan sorulur.
- Türetilen dosyalarda yalnız satır numarası kaydığında "kodla uyuşmuyor" (AR) uyarısı çıkmaz.

## 0.3.0 — 2026-12-08

### Değişti (geriye uyumsuz)
- Akış dosyaları tek standarda geçti: her feature bir klasör, dosya yolu koddaki alt paket yolunu izler (`arch/flows/<feature>/<kavram yolu>.yaml`; düz feature `arch/flows/<feature>/<feature>.yaml`). Dosyadaki ad noktasız kısa addır; kimlik `<feature>.<kavram yolu>.<ad>`, kimlikten dosya: son parçayı at, noktayı `/` yap. Böylece büyük feature tek dev dosyada toplanmaz ve okuyan yalnız ilgili kavramın dosyasını açar.
- Eski tek dosya düzeni (`arch/flows/<feature>.yaml`) ve noktalı anahtar F0 hatasıdır. Düz feature'ların kimliği bir parça uzar (`identity.login` → `identity.identity.login`).

### Eklendi
- `crew layout flows-migrate`: eski dosyaları yeni düzene böler, yorumları korur, taban listesindeki yolları ve kimlikleri çevirir, eski kimliği hâlâ geçiren dosyaları listeler.
- Bir dosyada 12'den çok akış FS uyarısı verir.
- Akış dosyası servisin koddaki alt paketinden başka yerdeyse FP uyarısı verir; standart artık denetleniyor.
- `crew layout plan` ve görev kartı, kodu olmayan servisin açılacağı yeri akış dosyasının yolundan söyler (`features/<feature>/<kavram>/service.py`).
- `crew layout find` akışı kısa adıyla da bulur.
- İki alt pakette aynı adlı servis sınıfı olduğunda akış, dosya yolunun gösterdiği alt paketin koduna bağlanır (verify, anchor, FP uyarısı ve taslak).
- `crew open --flow` iki parçalı backend kimliğini (eski biçim) baştan reddeder; yardım ve hata metni yeni biçimi gösterir.
- `flows-migrate`, iki eski anahtar aynı yeni ada düşüyorsa hiçbir şey yazmadan durur.
- Keşif ve `crew layout draft` taslağı kavram başına ayrı dosya olarak üretir; feature kartının özeti feature'ın bütün akış dosyalarını kapsar.

## 0.2.3 — 2026-12-08

### Düzeltildi
- Akış taslağı, çalışan sunucu ya da yük isteyen test gruplarından (`smoke`, `load`, `perf`, `bench`, `stress`) dal testi seçmez; bu testler olağan koşuda çalışmaz.
- Adı sınır ya da durum kodu söyleyen test (`flood`, `rate_limited`, `locked`, `exceeds`, `429`, `503` ...) başarılı dalın testi sayılmaz.

## 0.2.2 — 2026-12-08

### Düzeltildi
- Test komutu artık projeden çıkarılıyor: keşif ve `crew layout init` kilit dosyasına bakar (`uv.lock`, alt klasörde de; kökte `poetry.lock`) ve `tests.run` satırını ona göre yazar. Önceden her projeye `python -m pytest` yazılıyordu.
- `crew layout verify --run`, test komutunun programı makinede yoksa bunu adıyla söyler; önceden her test "kaldı" görünüyordu.

## 0.2.1 — 2026-12-08

### Eklendi
- `/crew:discover`: var olan projeyi bağlama artık bir beceri; keşfi koşar, sonucu düz dille anlatır, soruları seçenekli sorar ve onayla haritayı yazar.

## 0.2.0 — 2026-12-08

### Eklendi
- `/crew:shape`: istek kod yazılmadan önce sorularla ürün ya da özellik tanımına, fazlara ve onaya çevrilir. Yeni ürün, keşifle bağlanan proje ve var olan ürüne değişiklik için ayrı yollar.
- `/crew:health`: var olan özelliklerin akışlarını kullanıcıyla tek tek gözden geçirir (tamam mı, testler geçiyor mu, doğru mu).
- `outsider` ajanı: yalnız verilen tek belgeyi okuyan taze göz.
- Fazlı plan (`crew plan`, `crew next`, `crew archive`) ve faz sıra kapısı: bir faz arşivlenmeden sonraki etkinleşmez.
- Mimari haritası `arch/` klasöründe: envanter, akışlar, kararlar, türetilen dosyalar, paket kartları.
- `crew discover`: var olan projeyi koddan okuyup `arch/` üretir; risk alanları taslağını (`.claude/ownership.yaml`) da yazar.
- `crew layout ownership`: haritadan risk alanları taslağı.
- Planlı paketler (`planned:`): tasarımda öngörülen, kodu henüz açılmamış paketler.
- Feature sözleşmesi denetimi (C2–C6): servis `*In` alır `*Out` döner, depo model alır ve döner.
- Akışlarda isteğe bağlı `intent` alanı.
- Context7 doküman sunucusu eklentiyle gelir; yalnız writer kullanır.

### Değişti
- Feature paket kartı, akış dosyası değişince de bayatlar.
- Örnek projeler `arch/` yerleşimine ve feature sözleşmesine göre yeniden yazıldı.

## 0.1.0
- İlk sürüm: writer, tester, reviewer; iş kaydı, kilit, worktree, kapanış kapıları; `crew layout` standardı.
