# Backend standardı

Her backend projesi (sohbet botu, mesajlaşma, indirici…) aynı iskeleti kullanır. Değişen yalnız `arch/architecture.yaml` envanteridir.

## Üç katman

| Katman | Dosya | Kim değiştirir |
|---|---|---|
| Evrensel çekirdek | `core.yaml` | Hiçbir proje; yalnız bu paket |
| Profil | `profiles/nosql.yaml`, `profiles/sql.yaml` | Proje seçer |
| Proje envanteri | projenin `arch/architecture.yaml` dosyası | Yalnız insan onayıyla |

## Katmanlar ve import yönü

```
main.py   ─▶ interface/*, worker, bootstrap  süreç seçimi; yüzeyleri burada birleştirir, iş mantığı yok
interface ─▶ features ─▶ lib ─▶ core        interface yalnız features, core, config, bootstrap
            (yüzey ─▶ interface/http)       yüzeyler birbirini bilmez; yalnız http çekirdeğini kullanır
worker    ─▶ features                       worker motoru ve altyapıyı doğrudan çağırmaz
features  ─▶ infra, lib, core, config
infra     ─▶ core, config                   iş kuralı yok
lib       ─▶ core                           saf karar; paketler birbirini import etmez
bootstrap ─▶ infra, features                süreç ömürlü nesneleri bir kez kurar
```

## Bu kod nereye?

| Soru | Cevap |
|---|---|
| Dış sisteme (DB, ağ, LLM, depo) açılıyor mu? | `infra/<ad>` |
| Girdi alıp karar veriyor, I/O yok mu? | `lib/<ad>` (aşağıda: "Bir lib paketi nasıl yazılır") |
| Transaction, kilit, hak, kaydetme akışı mı? | `features/<ad>` servisi |
| Dışarıdan biri mi başlatıyor (istemci, sağlayıcı, ajan, operatör, başka servis)? | `interface/<yüzey>` (aşağıdaki tablo) |
| Biz mi başlatıyoruz (kuyruktaki iş, zamanlı iş)? | `worker` (`kinds.py`, `schedules.py`) |
| Kimin çağırdığı belirsiz mi? | Çağıran katman belirler. Yalnız `interface` kullanıyorsa `infra`'da olamaz |

## core: ne girer, ne girmez

`core` projenin **küçük teknik standartlarının** yeridir: zamanın nasıl tutulup yazıldığı, kimliğin nasıl üretildiği, hatanın, aktörün, olayın ve istek bağlamının şekli. Bir şey şu beş şartın hepsini sağlıyorsa core'a girer; aşağıdaki listede olması gerekmez:

1. Hiçbir uygulama katmanını import etmez (B1).
2. Giriş-çıkış yapmaz: ağ, disk, veritabanı, ortam değişkeni, kayıt yapılandırması yok.
3. Teknik kavramdır, iş kavramı değildir ("kimlik", "saat", "sayfa"; "program durumu", "üyelik kuralı" değil).
4. En az iki katman kullanır ya da standart onu her projede gerekli sayar.
5. Seyrek değişir: herkes ona bağlı olduğu için değişikliği pahalıdır.

**İskeletle gelenler:** `errors` (iş hatası tabanı `AppError` ve sağlayıcı hata ailesi `ProviderError`, `RateLimited`, `Unavailable`, `Rejected`, `Misconfigured`), `actor`, `events`, `clock` (zaman standardı: `Clock` protokolü, `SystemClock`, saat dilimi farkında UTC, ISO "Z" yazımı), `ids` (zaman sıralı UUIDv7: `new_id()`), `context` (istek ve iş bağlamı: istek kimliği, correlation, causation, aktör, kiracı; HTTP ara katmanı yazar, kayıt satırı ve olay zarfı okur), `retry` (`retry_after()`: Retry-After başlığından bekleme süresi; infra istemcileri kullanır).

**İhtiyaç doğunca eklenenler** (iskelet getirmez; koşul oluşunca aynı şartlarla yazılır):

| Modül | İçerik | Ne zaman |
|---|---|---|
| `backoff` | Üstel ve rastgele sapmalı bekleme süresi | ilk kendi kendine yeniden deneyen istemci |
| `secret` | Yazdırılınca ve kayda düşünce değeri gizleyen tip; ayarlar sırları bununla taşır | ayarlarda ilk sır |
| `redact` | E-posta, telefon, jeton maskeleme (saf) | kişisel veri işleyen ilk feature |
| `pagination` | Sayfa tipi, imleç kodlama ve çözme | ikinci sayfalı liste ucu |
| `values` | Teknik değer tipleri (normalize e-posta, https adresi, ülke kodu) | aynı değer iki katmanda doğrulanınca |
| `health` | Hazırlık denetimi protokolü | birden çok dış bağımlılık hazırlığa girince |
| `idempotency` | Girdiden kararlı idempotens anahtarı | webhook ve worker aynı anahtarı kullanınca |

**core'a girmeyenler ve yerleri:**

| İstek | Yer | Neden |
|---|---|---|
| Tek örnekli istemci (veritabanı, önbellek, kuyruk), singleton | `bootstrap` | Süreç başında bir kez kurulur, constructor ile verilir (C6) |
| Ortam değişkeni okuma, ayar sınıfı | `config` | Tek yerde, açılışta doğrulanır (`Settings.from_env`); eksiklerin hepsi tek hatada |
| Kayıt yapılandırması, hata izleme, telemetri gönderimi | `infra/telemetry` | Dışarıya açılır; `bootstrap.start()` süreç başında bir kez çağırır |
| Kayıt yazmak | her yerde `logging.getLogger(__name__)` | Sarmalayıcı yazılmaz |
| Gizli değer, jeton üretimi | feature ya da infra | Sırrın nasıl üretildiği güvenlik kararıdır |
| Test saati, sahte kimlik üretici | tests | Üretimde test çifti yok (LK) |
| İş kavramı, iş enum'u, para ve kural hesabı | lib ya da feature | core teknik kalır |
| HTTP durumu, hata gövdesi | `interface/http` | Taşımaya özeldir |
| Sağlayıcı arayüzü (posta gönderici protokolü gibi) | lib portları ya da feature | core sağlayıcı bilmez |
| İş saat dilimi, eşikler, sınırlar | `config` | Ürün ayarıdır |

Denetim: CR uyarısı ([rules.md](../../docs/backend/rules.md#cr-core-standartları)); geçiş adımları [core.md](../../docs/backend/core.md).

## Yüzeyin dış sisteme ihtiyacı (kimlik doğrulama gibi)

Ara katman ya da uç (`interface/*`) bir dış sisteme gitmek zorunda kalırsa (jeton ya da belge doğrulama, imza kontrolü,
hız sınırı sayacı) `infra`'yı doğrudan import edemez (B1). Kalıp hep aynıdır:

```
infra/<sağlayıcı>          belgeyi doğrular, ham sonucu döner (iş kuralı yok)
features/<ad>/service.py   XService.authenticate(token) -> kimlik (*Out) ya da hata kodu; kuralı burada (rol, durum)
bootstrap.py               servisi bir kez kurar, yüzeye verir
interface/<yüzey>/deps.py  (api, admin) yalnız servisi çağırır (FastAPI Depends); hata kodunu tek tablodan HTTP durumuna çevirir
```

Paketi yalnız `bootstrap` kurup yüzeye verirse B5 hatası çıkar (sağlayıcı iş kuralını atlayıp yüzeye sızmış olur).
`deps.py` ortak kayıt dosyasıdır: her yüzey görevi kendi bağımlılığını sona ekler, var olan satırı değiştirmez. Hangi feature: kimliğin sahibi olan (kişiler, hesaplar); yoksa küçük bir `features/auth` açılır. Kimlik doğrulamanın dalları
(geçersiz, süresi dolmuş, askıda) o servisin akışında yazılır ve testlenir; her uç tekrar yazmaz.

## Bir feature nasıl yazılır

Her feature aynı okunur; veri tek yönde ve tek biçimde akar:

```
yüzey (routes/…) ──XIn──▶ servis ──model──▶ depo (infra/<veri>/repos)
                          │  ▲                 │
                          │  └────model────────┘
                          ├──hazır veri──▶ lib (saf karar) ──sonuç tipi──▶ servis
                          └──XOut──▶ yüzey
```

| Dosya | İçinde ne var | Kural |
|---|---|---|
| `schema.py` | `*In`, `*Out` | Başka sınıf olmaz (Enum ve `_özel` taban hariç). Ara nesne, DTO, eşleyici yok (C3, A2) |
| `service.py` | Servis sınıfları: kitle başına (`XService` kullanıcı, `XAdminService` operatör) bir ya da daha çok kavram sınıfı, hepsi aynı dosyada | Açık yüzey `*In` + düz kimlik + bağlam alır, yalnız `*Out` / düz değer / `None` döner; en çok 3 düz değer, fazlası `*In` (C2). İşlem başına sınıf yazılmaz |
| `infra/<veri>/repos/<ad>.py` | Depo | Model alır, model döner; `dict`, `Any`, `**kwargs` yok. `add/save/insert/upsert` tek bir model alır: modeli servis kurar, depo yalnız kaydeder (C4) |
| `infra/<veri>/models` ya da `collections` | Model | Servis modeli buradan (paket kökünden) alır; model servisten dışarı çıkmaz, `XOut`'a doğrudan çevrilir |
| `helpers.py` | Paketin iki yerde kullanılan fonksiyonu | Tek kullanıcılı iş kullanıldığı dosyada `_ad()` olur (HP uyarısı) |
| `errors.py` | Hata kodları | HTTP durumu taşımaz; durum tek tabloda (`interface/http/errors.py`, F8) |

Akış tek servis metodunda yukarıdan aşağı okunur: yükle → karar (`lib` fonksiyonu ya da `_özel` fonksiyon) → modeli kur → depoya ver → `Out` dön. Akış başka dosyaya saklanmaz.

**Model sınırı.** ORM modeli (ya da NoSQL belgesi) yalnız kalıcılık modelidir; ayrı bir domain modeli katmanı açılmaz. Sınır şöyle çizilir:
- Model servisten dışarı çıkmaz: yüzeye, worker'a ve başka feature'a `*Out` ya da düz değer gider (C2); lib'e girmez (L1).
- Dış sözleşme modelden türetilmez: `XOut` elle yazılır, `from_orm`/`model_validate(model)` ile modelin bütün alanlarını açan genel çeviri yapılmaz; sütun eklemek API'yi kendiliğinden değiştirmemeli.
- İş kararı modelin ORM davranışına dayanmaz: tembel yükleme (lazy load), `expire`, olay dinleyicisi ya da hibrit özellik karar vermez; karar yüklenen değerlerle `lib`'de ya da `_özel` fonksiyonda verilir.
- Başka bir kalıcılık teknolojisi gerekirse (ör. bir feature için belge deposu) bu mimari karardır (`decisions.yaml`); servis kodu yine depo ve `*Out` üzerinden konuştuğu için değişiklik depo ve modelle sınırlı kalır.

Diğer kurallar:

- **Port yalnız motorundur (C5).** Feature içinde `Protocol` tanımlanmaz. Port `lib/<ad>/ports.py`'de, uygulaması feature'ın `adapters.py`'sinde durur; lib'in `testing.py`'sindeki test çifti ikinci uygulama sayılır (ayrıntı: "Bir lib paketi nasıl yazılır"). Motor veritabanını görmez: okur port ile, yazılacak her şeyi sonuç tipinde döner.
- **Nesne ömrü (C6).** `infra` ve `features` içinde modül düzeyinde istemci, `global` durum, singleton olmaz. Süreç ömürlü nesneyi `bootstrap.py` bir kez kurar; sınıf constructor'dan alır. Saf fonksiyonda `@cache` serbesttir.
- **Yavaş dış çağrı sırasında transaction açık tutulmaz** (öneri, denetlenmez): kilit → yükle → dış çağrı → kaydet. Uzun yükleme ve kaydetme kısımları alt pakette `loading.py` ve `saving.py`'ye alınabilir. Bu iki dosya yalnız depodan okur ve depoya yazar, karar vermez; onları yalnız aynı alt paketin `service.py`'si çağırır (paketin `__init__.py`'si dışa açmaz). Adımların sırası, hata yönetimi, transaction, kilit ve yeniden deneme servis metodunda görünür kalır; "akış başka dosyaya saklanmaz" kuralı bu yüzden bozulmaz.
- **Boyut kod satırıyla ölçülür, ölçü dosyadır.** Her `service.py` (feature kökünde ya da alt pakette) 400 kod satırını geçince SZ uyarısı verir (uyarıdır, işi durdurmaz); boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz (belgelemek boyutu büyütmez). 400 bir inceleme eşiğidir, kalite garantisi değil. Dosya büyüdüğü için bölünecekse çareler sırayla denenir: (1) saf kararı `lib/<ad>`'a taşı; (2) dış çağrılı uzun metodu alt pakette `loading.py` / `saving.py`'ye böl (bu iki dosya feature kökünde açılmaz); (3) kavrama göre alt paket aç: `support/inbox/service.py`. Kardeş `ticket_service.py` açılamaz (A2).
- **Alt paket üç nedenle açılır:** kavramsal ayrışma (dosya birbirinden bağımsız iş kavramlarını taşıyor; boyuttan bağımsızdır, 400'ün altında da açılır ve yukarıdaki sırayı beklemez), ayrı yaşam döngüsü (kendi zamanlaması, dış servisi ya da kendinden başlayıp biten iş akışı) ya da boyut (ilk iki çareden sonra dosya hâlâ sınırı aşıyor). "Admin tarafı" ya da "küçük parça" tek başına neden değildir: admin sınıfı kullanıcı sınıfıyla aynı `service.py`'de, küçük parça üst kavramın servisinde durur.
- **Servisler döngü kurmaz (CY uyarısı).** Alt paket üst paketin `schema.py`, `helpers.py`, `errors.py`'sini kullanabilir; üst `__init__.py` alt paketleri dışa açabilir. Bir `service.py` başka bir alt paketin `service.py`'sini (üstünü, altını ya da aynı üstün altındaki kardeş alt paketi) import edebilir, ama feature içindeki servisler arasında doğrudan (A ↔ B) ya da dolaylı (A → B → C → A) döngü olmaz; `nightshift layout check` döngüyü yolu ile gösterir. Bağımlılık yönünü seçerken genel olan (çok kavramın kullandığı) aşağıda, özel olan yukarıda durur.
- **Admin işlemi verinin sahibi feature'dadır** (`XAdminService`); ayrı bir "admin" feature'ı başkasının verisine yazmaz. **Admin sınıfı bir düzen tercihidir, güvenlik sınırı değildir:** yetki, yüzeydeki denetime ek olarak servis metodunda bağlamdan (`*Actor`) doğrulanır; worker ya da başka feature çağırdığında da geçerlidir, yetkisiz çağrı testle kapsanır.
- **Kavram haritası koddan türetilir** (bilgidir, kural değildir; feature'ı okumaya başlamak içindir). `nightshift layout facts` feature'ın paket kartına `concepts` bölümünü yazar: kavramlar (burada kavram = feature kökünün bir alt paketi), import yönüne göre seviyeler (her seviye yalnız alttakileri import eder), döngüler, sınıflar ve kod satırları, en uzun metotlar, alt paketlerin koddan görülen nedeni (`schedule`, alt paketin üst kavramdan farklı olarak kullandığı `infra/<ad>`, `size`: üst servise katılsa sınır aşılır; hiçbiri görülmezse `?`, uyarı değildir). `nightshift layout anchor features/<ad>` önce bu haritayı basar.
- **Bağlam tipleri projeye özgüdür.** Çekirdek `*Actor`, `*Context`, `*Page`, `PageRequest` tanır; SQL profili `UnitOfWork` ekler; proje `arch/architecture.yaml` içinde `context: [Tip]` ile kendi tipini ekler.

SQL profilinde ek olarak: feature `session.add/execute/…` çağırmaz, veritabanına yalnız depo ile gider (C1).

## Bir lib paketi nasıl yazılır

**lib, projenin iş kararlarını veren koddur ve hiçbir somut I/O yapmaz.** Saf kural paketi yalnız hesaplar. Motor, çalışmanın ortasında dış işe ihtiyaç duyarsa bunu yalnız kendi portlarından ister; portların uygulamaları lib'in dışındadır. Kısaca: lib kararın sahibidir, feature o kararın işleticisidir (yükler, lib'e verir, sonucu kaydeder).

| Soru | Cevap |
|---|---|
| Girdi alıp karar veriyor, I/O yok mu? | Saf kural paketi: `nightshift layout scaffold lib <ad> --kind pure` |
| Karar verirken çalışmanın ortasında dış iş gerekiyor mu (LLM çağrısı, arama, ilerleme bildirimi), ya da karar birden çok aşamadan geçiyor mu? | Motor: `--kind engine`; dış iş port ile, uygulaması feature'da. Portsuz motor olabilir (yalnız aşamalı saf hesap) |
| Kriptografik sır, tuz, kimlik üretmek mi? | Üretim feature ya da infra'da; lib üretilmiş değeri argümanla alır (hesaplama ve doğrulama lib'de kalır) |
| `async` mı? | Tür ölçütü değildir. Saf kural paketi varsayılan olarak senkrondur; tür I/O ihtiyacına göre seçilir |

**Saf kural paketi (`pure`):** konu başına bir modül (`refunds.py`, `upgrades.py`), ortak tipler `types.py`'de. Modüller birbirini kullanabilir, döngü kurmaz. Port ve alt paket yoktur: port ya da aşama gerekiyorsa paket motordur; konular birbirinden bağımsız kaldıkça paket saf kalır, büyüyorsa ikiye ayrılır.

**Motor (`engine`):**

```
lib/<ad>/
├── __init__.py     amaç + __all__: cephe, config, portlar, sonuç tipleri
├── engine.py       cephe: tek orkestratör
├── config.py       ayarlar (frozen)
├── ports.py        Protocol'ler: yalnız çalışmanın ortasındaki dış iş
├── types.py        dış sözleşme: girdi ve sonuç tipleri
├── testing.py      port test çiftleri (yalnız testler kullanır)
├── text.py         aşamaların ortak saf kodu (isteğe bağlı)
└── <aşama>/        alt paket = aşama; __init__.py aşamanın kapısıdır
```

Terimler: **paket kökü** = `lib/<ad>/__init__.py`; **kök yardımcısı** = kökteki diğer modüller (`types.py`, `config.py`, `ports.py`, `text.py`…; `engine.py` ve `testing.py` hariç); **aşama** = alt paket. Kurallardan L ile başlayanlar denetlenir; "(inceleme)" yazanları reviewer okur.

1. **Cephe tek orkestratördür (inceleme).** Aşamaları sırayla çağıran yalnız `engine.py`'dir. Başka katmanlar lib'i yalnız paket kökünden import eder (L3): `from app.lib.<ad> import XEngine`.
2. **Aşamalar kapıdan kullanılır (L4).** `from .scoring import score`; `from .scoring.score import ...` değil.
3. **Aşamalar yukarıyı bilmez (L4).** Aşama `engine.py`'yi ve paket kökünü import etmez; kök yardımcılarını ve gerekirse başka bir aşamanın kapısını kullanır. Kök yardımcısı aşama import etmez.
4. **Döngü yok (LY uyarısı).** Aşamalar arası ve bir klasördeki modüller arası bağımlılık tek yönlüdür. İki aşama birbirine ihtiyaç duyuyorsa ortak kısım köke iner. Yalnız bir aşamanın kullandığı kök yardımcısı o aşamanın içine taşınır.
5. **Port yalnız çalışmanın ortasındaki dış iş içindir (inceleme).** Girdi önceden yüklenip argümanla verilebiliyorsa port açılmaz. Port tek gerçek uygulamalı olabilir: `testing.py`'deki test çifti ikinci uygulama sayılır. Saat bir porttur (`ports.py`'de `Clock`, kurucudan gelir, testte `FixedClock`); tek bir "şimdi" yetiyorsa argüman da olur. Rastgele değer argümanla gelir. Port çağrısı (LLM gibi) servisin transaction'ı dışında yapılır: kilit → yükle → motor → kaydet.
6. **Motor durumsuzdur (inceleme).** Bir çağrının verisi motorun alanlarında saklanmaz; aynı motor nesnesi eşzamanlı çağrılarda paylaşılır. Bütün çağrılar için aynı olanlar (LLM istemcisi, saat, config) kurucudan gelir. Motor süreç ömürlüdür: kurucu çağrısı feature'ın `wiring.py`'sindedir, onu `bootstrap.py` bir kez çağırır (C6); bootstrap lib'i doğrudan import etmez. Tek bir işe ait port (ilerleme bildirimi gibi) cephe metodunun argümanıdır.

7. **Port sözleşmesi (inceleme).** Zaman aşımı, yeniden deneme, hız sınırı ve sağlayıcı hatasının çevirisi portun gerçek uygulamasının (`adapters.py`, altındaki `infra` istemcisi) işidir; lib bunları bilmez. Port metodu ya sonucu döner ya da lib'in `ports.py`'de tanımladığı tek istisnayı (ör. `LlmUnavailable`) fırlatır; motor bu istisnaya göre karar verir (aşamayı atla, sonuçta "eksik" işaretle). İptal: uzun port çağrısı `async` ise iptal (görev iptali) yukarı geçer, motor yakalamaz.

**`testing.py` (LK):** yalnız testler kullanır; üretim kodu import etmez, adları `__all__`'da yer almaz. Testler kaynak ağacının dışındadır, L3 onlara uygulanmaz: `from app.lib.<ad>.testing import FixedClock` ile alırlar.

**Ortak kurallar:**

- **Somut I/O yok (L1).** Saat (`datetime.now`, `time.time`…), rastgelelik (`random`, `secrets`, `uuid4`), ortam (`os.environ`), dosya (`open`, `Path.read_text`…), süreç ve ağ modülleri sözdizim ağacıyla, takma adlar çözülerek aranır. Gerekçeli istisna insan onayıyla `arch/architecture.yaml` içindeki `exceptions` listesine yazılır: `{from: lib/<ad>/<dosya>.py, to: secrets, why: "..."}`. Statik analiz izin verilen bir paketin içine gizlenmiş I/O'yu göremez; bu yüzden L2 L1'in tamamlayıcısıdır.
- **Dış paket izin listesi (L2).** lib yalnız standart kütüphaneyi ve saf paketleri kullanır: çekirdeğin listesi (`pydantic`, `regex`…) artı projenin insan onayı ve gerekçeyle eklediği modüller: `lib: {external: [{module: argon2, why: "parola özeti: deterministik hesaplama"}]}`. `module` alt modül de olabilir (`argon2.low_level`). Veritabanı, HTTP ve kuyruk istemcileri listede olmadığı için burada yakalanır.
- **Tek kanonik yol (LT uyarısı).** lib'in iş tipi lib'in paket kökünden alınır; feature onu kendi yüzeyinden yeniden dışa açmaz, başka feature onu feature üzerinden almaz. lib tipi interface'e (HTTP gövdesi, CLI çıktısı) ulaşmaz: dış sözleşme feature'ın `*Out`'udur. Genel teknik tip (kimlik, sayfa, aktör) `core`'dadır; iş kavramı sırf iki yerde kullanılıyor diye `core`'a taşınmaz. İki ayrı alanın lib paketi aynı kavrama ihtiyaç duyarsa (lib → lib yasak) her paket kavramı kendi dilinde tanımlar, feature çevirir; kavram gerçekten tek alanınsa iki paket birleşir. Hangisi olduğu kullanıcının verdiği mimari karardır (`arch/decisions.yaml`).
- **Boyut (SZ uyarısı)** her lib modülünde 400 kod satırıdır (servisle aynı sayım). **Açık imza (C2L uyarısı):** `__all__`'daki fonksiyon ve metotların parametre ve dönüşü tiplidir; `dict`, `Any` yalnız `_özel` fonksiyonlarda.
- **lib'e model, oturum ya da istemci girmez; lib'den yalnız lib tipi çıkar.** Çeviri servis metodunda ya da aynı `service.py`'deki `_özel` fonksiyondadır; ayrı eşleyici dosyası açılmaz.
- **Hata.** lib kararı sonuç tipinde döner; geçersiz girdi ya da port hatası için kendi istisna sınıflarını fırlatır (`types.py` ya da `errors.py`). Hata koduna ve HTTP durumuna çeviri feature'dadır.

**Paket kartı ve çapa.** `nightshift layout facts` lib kartına `lib` bölümünü yazar: yüzey (cephe, config, port, tip, fonksiyon; dışarıda adıyla kullanılmayanlar bilgi olarak), port uygulayıcıları (aynı metotları taşıyan sınıflar; bulunamazsa `bilinmiyor`, uydurulmaz) ve test çiftleri, saflık durumu, aşamalar ya da konu modülleri (seviye, döngü, kod satırı, kapı), kök yardımcılarını kullanan aşamalar, tiplerin dolaştığı yerler. `nightshift layout anchor lib/<ad>` önce bu özeti basar; `nightshift layout anchor lib/<ad> <aşama>` aşamanın modüllerini gösterir.

## Zorunlu denetim

`nightshift layout check`. Kurallar: A1 kapalı yerleşim, A2 yasak adlar, A3 feature dosyaları, A4 profil ve birim şekli, B1 katman matrisi, B2 yalıtım (lib paketleri birbirini, yüzeyler birbirini import etmez; çekirdek yüzey bilmez), B3 feature sırası, B4 SDK hapsi, B5 infra kullanımı, C1 içerik (işleyici klasöründe `try` yok; SQL'de feature oturum çağırmaz; SQL'de oturum düzeyi `SET app.…` yok; interface kiracı başlığı okumaz), C2 servis In/Out, C3 şema adları, C4 depo model alır/döner, C5 feature'da port yok, C6 modül düzeyinde istemci yok, L1 lib'de somut I/O yok, L2 lib dış paket izin listesi, L3 lib'e yalnız paket kökünden, L4 motor katmanı, LK test çifti üretimde yok, S1 işleyici dosya adı, S2 zincir kaydı, S3 işleyici kaydı, F8 HTTP durum tablosu, D0–D2 paket `__init__.py` (sözdizimi, amaç, `__all__`). Uyarılar: HP tek kullanıcılı yardımcı, SZ büyüyen servis, lib ya da infra istemci modülü (kod satırı), A4 infra istemci şekli, CR core standartları (ortam, saat, kimlik, kayıt, sağlayıcı hatası, Retry-After, tekrar eden yardımcı), CY feature içinde servis döngüsü, LY lib içinde döngü, LT lib tipi kanonik yol dışında ya da interface'te, C2L lib açık imzası, T1 test klasöründe `__init__.py` eksik, AR türetilmiş dosya kodla uyuşmuyor, PK onaylı kart bayat, BL taban listesinde düzelmiş kayıt, MG göçte geri alma yok, DB veritabanı motoru `hide_parameters=True` olmadan. `nightshift close` ayrıca kırıcı API değişikliğini (`*Out`'tan alan çıkması ya da tip değişmesi; `*In`'e zorunlu alan, `*In`'den alan çıkması, varsayılanın kalkması, tipin daralması) onaya bağlar. MG göçte politikalı RLS tablosunda FORCE yazılmamasını ve politikasız RLS'yi de uyarır. Taban listesi (`arch/baseline.json`) bilinen eski hataları tutar; check bunları saymaz ama özet satırında sayısını söyler, `nightshift layout baseline --list` nerede toplandıklarını gösterir.

Yeni paket elle açılmaz: `nightshift layout scaffold <katman> <ad> [--kind ...]`.
Kinds: `features` flat | engine (engine: lib motorunu kullanan feature; `wiring.py` motoru kurar, `adapters.py` portları uygular), `lib` engine | pure, `infra` client | database | store | telemetry. `client` dosya rolleriyle gelir (`--traits errors,types,parse,credentials,verify`; şekil `core.yaml` `client_shape`, bkz. [infra.md](../../docs/backend/infra.md#client)). `interface` için tür yoktur: ad yüzeyin adıdır ve şablon `surfaces/<ad>/` klasöründen kopyalanır (`nightshift layout scaffold interface webhooks`). `init` boş projede `http` ve `api` yüzeylerini açar.

## NoSQL profili

| SQL'de | NoSQL'de |
|---|---|
| `models/` + göç (`infra/database/migrations/`, alembic `env.py` ve `versions/`; proje kökündeki `alembic.ini` oraya işaret eder) | `collections/` + tek `indexes.py` kaydı |
| UnitOfWork | Çoklu belge transaction'ı yok: idempotency anahtarı + `outbox.py` |
| RLS | Taban repo (`tenant.py`) her sorguya kiracı anahtarını ekler |
| `SKIP LOCKED` kuyruk | İş = belge, `leases.py` ile koşullu güncellemeyle kira |

## Giriş yüzeyleri (interface ve worker)

`interface` dışarının başlattığı her girişi taşır; `worker` bizim başlattığımızı (kuyruk ve saat). Her ikisi de servisi çağırmaktan başka iş yapmaz.

### Kararlar (birbiriyle çelişmez; çelişki gibi görünen sorular burada kapanır)

| Soru | Karar | Neden |
|---|---|---|
| HTTP bir yüzey mi? | Hayır. `interface/http` **taşıma çekirdeğidir**: sunucu, ortak zincir, hata tablosu, `deps.py`, `security/`. Rota ve feature bilmez. | HTTP üstünden giren birden çok yüzey var (api, admin, webhooks, realtime, mcp); ortak olan tek yerde durur. |
| Webhook'lar api'nin içinde mi? | Hayır. `interface/webhooks` **ayrı yüzey paketidir**, api'nin yanında durur ve aynı çekirdeği kullanır. | Kimlik doğrulaması (imza, oturum değil), zinciri (replay, dedupe), hata davranışı (hızlı 2xx) ve ölçeklenmesi farklı. |
| Ayrı paketse ayrı süreç mi? | Küçükken **aynı süreç**: `main.py` bütün HTTP yüzeylerini tek uygulamada önekleriyle bağlar. Büyüyünce **ayrı süreç**: `python -m app.main http webhooks`. Kod değişmez, yalnız dağıtım. | Paket sınırı kodun sınırıdır, süreç sınırı dağıtımın. İkisi ayrı karar. |
| Yüzeyler birbirini kullanabilir mi? | Hayır (B2). Yüzey yalnız `interface/http` çekirdeğini import eder; çekirdek hiçbir yüzeyi bilmez (B2). Birleştirme `main.py`'de. | Bir yüzeyi ayrı sürece taşırken diğerlerini sürüklememek için. |
| `events` ile `worker` farkı? | `interface/events` başka bir servisin/aracının yayınladığı olayı tüketir (dışarı başlatır). `worker` bizim kuyruğa koyduğumuz işi (`job`) ve zamanlanmış işi (`schedule`) koşar. | Başlatan kim sorusu yeri belirler. |
| `cli` ile `main.py` farkı? | `interface/cli` operatör komutlarıdır (servis çağırır). `main.py` yalnız hangi sürecin kalkacağını seçer, iş mantığı taşımaz. | |
| Hatalar nerede HTTP durumuna çevrilir? | Tek yerde: `interface/http/errors.py` `STATUS` tablosu. HTTP'den giren (http, webhook, ws, tool) her akışın hata kodu orada olmalı (F8). İşleyici `try` yazmaz (C1). CLI ve events kendi `app.py`'sinde karar verir (çıkış kodu, yeniden deneme). | Aynı hata her yüzeyde aynı duruma düşer. |
| Ajan araçları neden `mcp`? | `tools` yasak torba adıdır (A2). Yüzey adı kapalı listededir ve hiçbir ad kuralıyla çakışmaz (test bunu denetler). | |

### Yüzeyler (kapalı liste)

| Yüzey | Kim başlatır | Giriş dosyası | İşleyici klasörü (dosya adı) | Kayıt tablosu | Akış girişi (`arch/flows/<feature>/<kavram>.yaml`) |
|---|---|---|---|---|---|
| `http` | — (çekirdek) | `server.py` + `errors.py`, `deps.py`, `security/` | — | `STATUS` | — |
| `api` | tarayıcı, mobil, frontend | `app.py` (`PREFIX=/v1`) | `routes/<feature>.py` | `HANDLERS` | `POST /v1/downloads` |
| `admin` | iç ekip paneli | `app.py` (`PREFIX=/admin`) | `routes/<feature>.py` | `HANDLERS` | `GET /admin/users` |
| `webhooks` | ödeme, git, e-posta sağlayıcısı | `app.py` (`POST /webhooks/{provider}`) | `providers/<sağlayıcı>.py` | `EVENTS` | `webhook stripe paid` |
| `realtime` | açık bağlantılı istemci | `app.py` (WebSocket `/{channel}`) | `channels/<feature>.py` | `CHANNELS` | `ws progress` |
| `mcp` | yapay zekâ ajanı | `app.py` (katalog + `POST /{tool}`) | `handlers/<feature>.py` | `TOOLS` | `tool fetch` |
| `events` | başka servis / mesaj aracı | `app.py` (`dispatch`) | `topics/<feature>.py` | `TOPICS` | `event media.removed` |
| `cli` | operatör | `app.py` (`run`) | `commands/<feature>.py` | `COMMANDS` | `cli downloads.get` |
| `worker` | biz (kuyruk, saat) | `app.py` (`RUNTIME`) | — | `kinds.py` `KINDS`, `schedules.py` `SCHEDULES` | `job download`, `schedule sweep` |

Başka giriş: `call` (başka feature'ın çağırdığı servis; sınıf `__all__`'da olmalı).

Her yüzey aynı şekildedir, başka dosya ya da klasör açılamaz (A4):

```
interface/<yüzey>/
  __init__.py          amaç satırı; dışa yalnız `surface` (ya da dispatch/run)
  app.py               PREFIX, MIDDLEWARE = [...], HANDLERS = [...]; tek giriş
  deps.py              (api, admin) yüzeye özel Depends: caller, rol; feature servisini çağırır
  middleware/<ad>.py   yalnız bu yüzeyin zinciri; MIDDLEWARE listesinde değilse S2
  <işleyiciler>/<ad>.py ince: girdi al, servisi çağır, dön; HANDLERS'ta değilse S3, adı feature değilse S1
```

Yol tek kaynaktan kurulur: yüzey `PREFIX` + router `prefix` + uç yolu. Akış dosyası (`arch/flows/<feature>/<kavram>.yaml`) tam yolu yazar (`/v1` + `/downloads` + `""` = `POST /v1/downloads`); öneki değiştirmek akışları kırar ve `verify` bunu gösterir.

### Ara katman (middleware) üç seviyededir

| Seviye | Yeri | Ne için | Örnek |
|---|---|---|---|
| Çekirdek | `interface/http/server.py` `MIDDLEWARE` + `http/middleware/` | Her HTTP isteği, yüzeyden bağımsız | request_id, erişim kaydı, gövde boyu sınırı |
| Yüzey | `interface/<yüzey>/app.py` `MIDDLEWARE` + `<yüzey>/middleware/` | O yüzeyin kimliği ve korumaları | api: cors, oturum, kiracı, hız sınırı; webhooks: replay, dedupe; mcp: ajan anahtarı, bütçe |
| Uç | `interface/<yüzey>/deps.py` (FastAPI `Depends`) | Tek uca özel koşul; feature servisini çağırır | caller, rol, kota, sahiplik |

Sıra listede yazandır, dıştan içe; çekirdek önce, yüzey sonra. Çekirdek feature bilmez (B2 uyarısı): paylaşılan teknik doğrulama `interface/http/security/`'de, feature kuralı yüzeyin `deps.py`'sinde; websocket ve kapanış kodları için bkz. [interface.md](../../docs/backend/interface.md#ara-katman-middleware-üç-seviyededir). HTTP dışı zincirler (`worker` `RUNTIME`, `events` `MIDDLEWARE`) `wrap(işleyici) -> işleyici` biçimindedir (yeniden deneme, zaman aşımı, kiracı bağlamı). Çapa (`nightshift layout anchor`) her yüzeyin zincirini ve oradan giren akışları tek ekranda gösterir.

### Küçük ve büyük dağıtım

| | Küçük (tek ekip, erken ürün) | Büyük (SaaS, ayrı ölçeklenen trafik) |
|---|---|---|
| Süreçler | `app.main http` (bütün HTTP yüzeyleri) + `app.main worker` | yüzey başına süreç: `http api`, `http webhooks`, `http mcp`; ayrı worker havuzları |
| Kod | aynı | aynı; `main.py` `SURFACES` listesinden seçer |
| Ne değişir | — | dağıtım, ölçek, ağ kuralları (ör. webhooks yalnız sağlayıcı IP'lerine açık) |
| Ne zaman ayır | — | trafik profili ya da güvenlik sınırı farklılaşınca; önce ölçüm |

## SaaS kalıpları

Gerçek bir SaaS'ın ilk haftalarında çıkan konuların her biri için tek tarif. Hepsi yukarıdaki katman ve yerleşim
kurallarına uyar; yeni klasör türü açmaz. Tarifin dışına çıkmak mimari karardır (`arch/decisions.yaml`, insan onayıyla).

### Kimlik ve yetki

- **Kimliğin sahibi tek feature'dır:** hesap, kişi ya da `identity` (proje hangisini seçtiyse; ad kararı `decisions.yaml`'a yazılır). Kayıt, giriş, parola, OAuth ve oturum/jeton doğrulama orada; başka feature kullanıcı tablosuna dokunmaz (O1).
- **Doğrulama zinciri:** `infra/<sağlayıcı>` jetonu ya da imzayı doğrular → kimlik feature'ının servisi `authenticate(token) -> ActorOut` kuralı koyar (askıda hesap, süresi dolmuş jeton) → yüzeyin `deps.py`'sindeki `caller` bağımlılığı (ör. `interface/api/deps.py`) yalnız bu servisi çağırır; çekirdek `interface/http` feature bilmez (bkz. "Yüzeyin dış sisteme ihtiyacı").
- **Aktör tipi `core`'dadır** (`core/actor.py`, iskelette gelir): `Actor(id, tenant_id, roles)`. Feature'lar onu bağlam olarak alır (`*Actor` kuralı); kimlik feature'ının `*Out`'u değil, bu tip dolaşır. Alan eklemek (ör. `scopes`) mimari karardır.
- **Yetki iki yerde:** yüzey kaba kapıyı tutar (`deps.py`'de `require_role("admin")`), servis metodu kesin kuralı bağlamdan doğrular (sahiplik, rol). Servis worker'dan ya da başka feature'dan çağrıldığında da kural geçerlidir; yetkisiz çağrının testi servis akışının bir dalıdır.

### Çok kiracılık

- **Karar ilk gün verilir** (`decisions.yaml`, satır `{subject: tenancy, choice: single|multi}`): tek kiracılı ya da çok kiracılı. `layout check` RLS kurallarını bu satıra göre uygular. Tek kiracılıda `Actor.tenant_id` her zaman `None`'dır ve hiçbir tabloda kiracı sütunu açılmaz. Sonradan çok kiracılığa geçmek bir göç fazıdır.
- **Çok kiracılıda kiracı istekten değil aktörden gelir:** `caller` kimliği doğrularken kiracıyı da çözer; istemcinin gönderdiği kiracı başlığına güvenilmez (`interface` içinde `"x-tenant…"` dizgesi ya da `x_tenant…: … Header()` parametresi C1 hatasıdır; başka adlı başlık inceleyiciye kalır).
- **Kiracı bağlamı veri katmanında zorlanır:** SQL'de RLS; NoSQL'de `tenant.py` taban deposu. Servis kiracı süzgecini elle yazmaz.
- **SQL'de kiracı transaction'la sınırlıdır.** `UnitOfWork(session_factory, tenant_id)` her transaction başında (`after_begin`) `set_config('app.tenant_id', :t, true)` çalıştırır: değer transaction bitince (commit, rollback, hata) düşer, UoW içindeki her yeni transaction'da yeniden kurulur. Oturum düzeyi `SET app.…` havuzdaki bağlantıyla sonraki isteğe sızar; `nightshift layout check` koddaki `SET app.…` ve `set_config(..., false)` yazımını C1 hatası sayar (yorum ve docstring sayılmaz; değişkenle verilen `false` yakalanmaz, inceleyici bakar). RLS politikası boş değeri hiçbir satırla eşlemez: `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid` (sütun metinse `::uuid` yok).
- **RLS'nin ön koşulları (Postgres'te denendi):** superuser ve `BYPASSRLS` rolü RLS'yi `FORCE` ile bile her zaman aşar; tablo sahibi `FORCE ROW LEVEL SECURITY` yoksa aşar. Bu yüzden iki rol vardır: göç rolü tabloların sahibidir, uygulama rolü (`DATABASE_URL`) sahip, superuser ya da `BYPASSRLS` değildir ve yalnız gereken tablolara `SELECT/INSERT/UPDATE/DELETE` alır. Her kiracılı RLS tablosu `ENABLE` ve politikayla birlikte `FORCE` alır (yoksa göçte MG uyarısı). Politikasız RLS tablosunu sahibi olmayan uygulama rolü hiç göremez (hata vermeden boş): tek kiracılı projede RLS açılmaz, koruma rol yetkileriyledir; açılacaksa uygulama rolüne politika yazılır (MG uyarır; kiracı kararı yazılıysa ve iki rol kuruluysa hata). `WITH CHECK` yazılmazsa Postgres `USING` koşulunu yazmaya da uygular: başka kiracı adına ekleme ve güncelleme reddedilir; ayrı yazma koşulu gerekmedikçe yazılmaz. Kiracı ayarı yoksa `NULLIF(...)` hiçbir satırla eşleşmez: varsayılan ret.
- **İzolasyon kanıtı:** iskeletin `infra/database/rls.py` `rls_problems(conn)` fonksiyonu katalogdan dört şeye bakar: bağlanan rol superuser ya da BYPASSRLS mi, FORCE'suz bir RLS tablosunun sahibi mi, politikası olmayan RLS tablosu var mı, kiracı sütunu olup RLS'si kapalı tablo var mı. Bütünleşik test uygulama rolüyle bağlanıp boş liste bekler (iskelet yazar: `tests/integration/infra/database/test_rls.py`); her kiracılı tablo için bir test de A kiracısıyla yazıp B kiracısıyla okur (görmemeli) ve B adına yazmayı dener (reddedilmeli).
- **Sistem aktörü:** zamanlanmış iş, olay tüketicisi ve göç insan değildir: `Actor.system(tenant_id)`. Kiracılı veriye dokunan iş kiracıyı açıkça verir (iş verisinden); kiracısız sistem aktörü kiracı verisi göremez.
- **Kiracılar arası işlem** (destek ekibinin başka kiracıyı görmesi, toplu rapor) ayrı bir yetkidir: `XAdminService` metodunda `actor.has("cross_tenant")` denetlenir, kiracı her çağrıda açıkça verilir ve işlem denetim kaydına yazılır. Kiracı değiştirme ucu yoktur.
- **Kuyruğa giren her iş kiracıyı taşır:** iş verisinde `tenant_id`; worker işi koşmadan önce aynı bağlamı kurar (`worker/app.py` `RUNTIME` zincirinde kiracı sarmalayıcısı).

### Feature'lar arası olay

Feature'lar tek yönde import eder; ters yönlü tepki ("ödeme bitti → sipariş güncellensin") olayla kurulur, import ile değil.

```
features/payments servis   aynı transaction'da OutboxRepo.add(Event("payment.paid", {...}))
infra/database/repos/outbox.py   (NoSQL: infra/store/outbox.py) olay tablosu; yalnız ekler ve okur
worker/schedules.py        "outbox" zamanlanmış işi: bekleyen olayları okur, KINDS'a iş olarak koyar, işaretler
worker/kinds.py            "orders.on_payment_paid" -> features/orders runner'ı -> OrdersService.on_payment_paid
```

- **Zarf** `core/events.py` `Event`'tir (iskelette gelir): `id, type, version, occurred_at, tenant_id, correlation_id, causation_id, payload`. Olay adı `<sahip feature>.<geçmiş zaman fiil>`; payload yalnız kimlik ve düz değer taşır (model değil). Olay adları sahip feature'ın `schema.py`'sinde bir Enum'dur (`PaymentsEvent.PAID = "payments.paid"`).
- **Sürüm:** payload'a alan eklemek serbesttir; alan çıkarmak ya da anlamını değiştirmek `version`'ı artırır. Geçiş süresince yayımlayan eski sürümü de yazar ya da tüketici iki sürümü de okur; eski sürüm bütün tüketiciler geçince kalkar (karar `decisions.yaml`).
- **Teslim en az bir kezdir; tüketici tekrarı kendisi eler.** Dinleyen, olayın etkisini yazdığı transaction'da `processed_events(event_id, consumer)` satırını da yazar (tekil anahtar). Etki yazılıp onay (outbox işaretleme) yitse bile ikinci teslim bu satıra çarpar ve hiçbir şey yapmaz.
- **Yeniden deneme:** outbox satırı `pending → done | failed`; `attempts`, `next_at`, `last_error` alanları. Varsayılan 5 deneme, üstel bekleme (1, 2, 4, 8, 16 dk); kalıcı iş hatası (`ErrorKind` iş hatası) hiç yeniden denenmez. `failed` satırlar ölü mektup kutusudur: `cli` komutuyla listelenir ve elle yeniden kuyruğa konur.
- **Saklama:** `done` outbox satırları zamanlanmış işle 7 gün sonra silinir; `failed` satırlar elle çözülene kadar kalır. `processed_events` satırları olayın yeniden oynatılabileceği en uzun süreden (ölü mektuptan yeniden kuyruğa alma ve elle yeniden oynatma dahil) daha uzun tutulur; varsayılan 30 gün ve bu süreden eski olay yeniden kuyruğa alınamaz (komut reddeder). Böylece silinen eleme kaydı yüzünden aynı olay iki kez işlenmez.
- **Elle müdahale kaydı:** ölü mektuptan yeniden kuyruğa alma ya da olayı atma `cli` komutuyla yapılır ve `event_actions(event_id, action, actor, reason, at)` satırı yazar; neden zorunludur.
- **Tekrar eleme sınırı:** `processed_events(event_id, consumer)` tekil anahtardır ve etkiyle aynı veritabanı transaction'ında yazılır. Etki başka bir sisteme gidiyorsa (e-posta, ödeme sağlayıcısı) bu garanti yoktur: çağrı sağlayıcının tekrar anahtarıyla (`idempotency key` = olay kimliği) yapılır.
- Dış servise olay yayımlamak (mesaj aracı) aynı outbox'tan worker işiyle yapılır; dışarıdan gelen olay `interface/events` yüzeyinden girer.

### Arka plan işi ve kullanıcıya bildirim

- Uzun iş kuyruğa konur (`job <tür>`), uçtan hemen `202` + iş kimliği döner.
- İlerleme ve sonuç işin sahibi feature'ın tablosuna yazılır; istemci ya okur (`GET .../{id}`) ya da `interface/realtime` kanalına abone olur.
- Gerçek zamanlı itme: worker sonucu yazar ve `infra/database/notify.py` (pg-notify; NoSQL'de pub/sub istemcisi) ile duyurur; `realtime` kanal işleyicisi feature servisinin abonelik metodunu çağırır. Feature `interface`'i bilmez.
- E-posta, SMS, push: `infra/<sağlayıcı>` istemcisi; gönderim her zaman worker işidir (outbox'tan), transaction içinde dış çağrı yapılmaz. Şablon metni bildirimi gönderen feature'dadır.

### Dosya yükleme

- Dosya uygulama sürecinden geçmez: `infra/objects` istemcisi imzalı yükleme adresi üretir; feature servisi kaydı (`pending`) açıp adresi döner; istemci doğrudan depoya yükler; onay ucu (`POST .../{id}/complete`) servisi çağırır, servis nesneyi doğrular ve kaydı tamamlar.
- Küçük dosya zorunlu olarak uçtan geçecekse işleyici baytları `*In` alanında servise verir; boyut sınırı çekirdek ara katmandadır.
- Virüs taraması, küçük resim üretme gibi işler worker işidir (olay: `files.uploaded`).

### Önbellek

- İstemci `infra/cache`'tedir; yalnız feature servisi kullanır. lib önbellek bilmez; interface kullanmaz (HTTP önbellek başlıkları hariç).
- Anahtar sahibi feature adıyla başlar (`orders:{id}`); başka feature'ın anahtarını okumak O1 ihlalidir.
- Önbellek doğruluk kaynağı değildir: yazma önce veritabanına, sonra anahtar silinir.
- Her anahtarın süre sınırı (TTL) vardır; süresiz anahtar yazılmaz. Süre, verinin ne kadar bayat kalabileceğine göre servis metodunda seçilir.

### Gözlem (log, metrik, iz)

- Log: modül düzeyinde `logger = logging.getLogger(__name__)` serbesttir (istemci sayılmaz). lib log yazmaz; kararını sonuç tipinde döner. Gizli değer ve kişisel veri loga yazılmaz.
- İstek kimliği çekirdek ara katmanda (`http/middleware/request_id.py`) üretilir ve log bağlamına konur; worker işi kimliği kuyruğa koyandan taşır.
- Metrik ve iz kurulumu `bootstrap`'tadır; `infra` istemcileri ve worker zinciri ölçer. Servise ölçüm kodu serpiştirilmez.

### Sağlık ve kapanma

- `interface/http/server.py` iki uç açar (iskelette gelir, akış değildir): `/health/live` süreç ayakta mı (bağımlılık denetlemez); `/health/ready` trafik alabilir mi: `Container.ready()` her dış bağımlılığı kısa zaman aşımıyla dener; kritik biri yoksa, denetim hata verirse ya da süre (`READY_TIMEOUT`) dolarsa `503`. `Container.OPTIONAL`'daki bağımlılıklar (ör. e-posta sağlayıcısı) raporlanır ama trafiği durdurmaz; onları kullanan iş bağımlılık yokken kendi hatasını döner ya da kuyrukta bekler. Veritabanı her zaman kritiktir.
- Düzgün kapanma: HTTP süreci SIGTERM'de yeni isteği keser, süren isteklerin bitmesini bekler (uvicorn varsayılanı). Worker SIGTERM'de yeni iş almayı bırakır, elindeki işi bitirir ya da süre dolunca bırakır; bırakılan iş kira süresi bitince yeniden alınır (bu yüzden her iş yeniden koşulabilir olmalı).
- Eşzamanlılık: worker aynı anda en çok `WORKER_CONCURRENCY` iş koşar (ayar `config`'te); kuyruk büyürse süreç sayısı artırılır, tek süreçte sınırsız iş açılmaz.
- Bağlantı havuzu boyutu ve sorgu zaman aşımı `config`'tedir; `engine.py` bunları okur. Transaction'ın üst süresi `statement_timeout` ile sınırlanır.

### LLM kullanımı

- İstemci `infra/llm`'dedir: sağlayıcı seçimi, model adı, zaman aşımı, yeniden deneme, hız sınırı ve token/maliyet kaydı istemcinin işidir. Model adları ve fiyatlar `config`'tedir.
- Her çağrı kullanım kaydı bırakır: `feature, model, input_tokens, output_tokens, cost, tenant_id, correlation_id`. Ölçmek infra'nın işidir: token ve maliyet hesabı, sağlayıcı hız sınırı ve teknik kota (`RateLimited` istisnası).
- **Kullanım hakkı iş kuralıdır:** "bu kiracının planı bu işleme yetiyor mu" kararını sahibi feature verir (ör. `billing` ya da `usage`): çağrıdan önce kalan hakkı sorar, çağrıdan sonra gerçekleşen maliyeti düşer. Plan ve fiyat tablosu o feature'ındır; `infra/llm` plan bilmez. Eşzamanlı çağrılarda hak, çağrıdan önce tahmini maliyetle ayrılır (rezervasyon) ve sonra gerçek maliyetle düzeltilir; aşım payı plan kararıdır (`decisions.yaml`).
- lib motoru LLM'i yalnız kendi portundan görür (`ports.py`); hangi modelin kullanılacağını bilmez. İstem (prompt) metni motorun kararıdır ve lib'de durur; istemci yalnız taşır.
- LLM çağrısı transaction dışında yapılır: kilit → yükle → motor (LLM) → kaydet.

### Veritabanı göçü

- Göçler varsayılan olarak `infra/database/migrations/versions/`'tadır. Göç kökü paketin dışında da olabilir: proje kökündeki `alembic.ini` `script_location`'ı kaynak kökü dışındaki bir klasörü gösterirse (ör. `migrations/`, içinde `env.py` ve `versions/`) MG kuralı o kökü okur. Paket dışı kök, göçü çalışma zamanı imajından ve uygulama rolünden ayırır; `alembic upgrade head` ve `downgrade` kökte yapılandırmasız çalışır. Dosya adı `<sıra>_<feature>_<ne>.py` (ör. `0007_orders_add_status.py`). Göç, modeli değiştiren görevin içinde yazılır.
- Bir göç yalnız tek feature'ın tablolarına dokunur (sahiplik `architecture.yaml` `owns`). İki feature'ı etkileyen değişiklik iki göçtür.
- Her göçün geri alması (`downgrade`) yazılır; yoksa ya da boşsa `nightshift layout check` MG uyarısı verir. Geri alınamayan göç nedenini `raise NotImplementedError("...")` ile yazar. Sütun silmek ya da yeniden adlandırmak iki adımdır: önce kod eski ve yeni ile çalışır, sonraki sürümde eski kaldırılır (kesintisiz dağıtım).
- Veri göçü (satırları dönüştürmek) şema göçünden ayrıdır; büyük tabloda worker işiyle parça parça yapılır.

### API sözleşmesi ve sürümü

- Dış sözleşme feature'ın `*In`/`*Out` sınıflarıdır; OpenAPI çatı tarafından bunlardan üretilir, elle yazılmaz.
- **Geriye uyumlu (serbest):** `*Out`'a alan eklemek, `*In`'e varsayılanlı alan eklemek, yeni uç, yeni hata kodu.
- **Kırıcı:** `*Out`'tan alan ya da sınıf çıkarmak, alanın tipini değiştirmek; `*In`'e varsayılansız alan eklemek, `*In`'den alan çıkarmak ya da adını değiştirmek (pydantic bilinmeyen alanı sessizce yok sayar: eski adla gelen değer kaybolur; uç fazla alanı reddetmeliyse `extra="forbid"`), `*In` alanının varsayılanını kaldırmak ya da tipini daraltmak. Karşılaştırma teldeki adla (alias) ve aynı dosyadaki taban sınıflarla yapılır; `Optional[X]` ile `X | None` aynıdır. `nightshift close` bunları "API sözleşmesi kırıldı" gerekçesiyle insan onayına bağlar; yayınlanmamış sınıf (scaffold yer tutucusu) sayılmaz ([contracts.md](../../docs/backend/contracts.md)).
- Kırıcı değişiklik gerekiyorsa eski uç kalır, yeni sürüm yeni yüzey önekidir (`PREFIX = "/v2"`, ayrı `routes/`); eski sürümün kaldırılma tarihi `decisions.yaml`'a yazılır. Alanı yeniden adlandırmak: önce yeni alanı ekle, istemciler geçince eskisini kaldır (iki sürüm).

### Hata kodu yüzeyler arasında

| Yüzey | Hata kodu nereye çevrilir |
|---|---|
| api, admin, webhooks, realtime, mcp | `interface/http/errors.py` `STATUS` (HTTP durumu; ws ve mcp gövdesinde `{"error": kod}`) |
| cli | `interface/cli/app.py`: kod → çıkış kodu |
| events, worker | kendi `app.py`/`RUNTIME`'ı: geçici hata yeniden denenir, kalıcı hata (`ErrorKind` iş hatası) denenmez, işaretlenir |

İstek doğrulama hataları da aynı gövde biçimini kullanır (`{"error": "validation", "fields": [...]}`); çatının varsayılan biçimi çekirdek hata işleyicisinde çevrilir.

### Hangi yüzey? (örnekler)

| Giriş | Yüzey |
|---|---|
| Stripe HTTP ile ödeme olayı gönderiyor | `webhooks` (`providers/stripe.py`) |
| Başka iç servisimiz Kafka/SQS'e olay bırakıyor | `events` (`topics/<feature>.py`) |
| Kendi feature'ımızın olayı | `worker` (outbox → `kinds.py`), yüzey değil |
| Her gece rapor | `worker` (`schedules.py`) |
| Operatör elle yeniden gönderim | `cli` (`commands/<feature>.py`) |
| Yapay zekâ ajanı veri istiyor | `mcp` (`handlers/<feature>.py`) |
