# `nightshift plan` komut başvurusu

Bu belge fazlı planı yöneten `nightshift plan` alt komutlarını anlatır: plan kurma, faz ve görev ekleme, onay, faz geçişi. Plan, birden çok işi sırayla ve paralel yürütmek isteyen, gece ya da gözetimsiz çalıştırmayı düşünen kişiler içindir. Görevleri işe çeviren `nightshift next`, `nightshift take`, `nightshift flag` ve `nightshift digest` [nightshift.md](nightshift.md)'de anlatılır. Akışın bütününü [../execution/overnight.md](../execution/overnight.md) gösterir.

## Genel bilgiler

**Plan** bir ya da birkaç **faz**dan oluşur. Her faz bir hedefi ve görevleri olan bir paket işidir. **Görev**, tek bir işe (`W-xxxx`) dönüşecek en küçük birimdir. Plan dosyaları `.claude/plan/` altındadır; `nightshift plan` komutlarının yanında `nightshift take`, `nightshift flag` ve `nightshift archive` de oraya yazar. Elle düzenleme. Plan yokken `nightshift plan`, `nightshift next` ve `nightshift plan tasks` `nightshift: plan yok: önce nightshift plan init` der ve 1 ile çıkar.

| Yol | İçerik |
|---|---|
| `.claude/plan/index.yaml` | Faz listesi ve durumları |
| `.claude/plan/P1.yaml` | Bir fazın hedefi, çıkış akışları, onayı ve görevleri |
| `.claude/plan/backlog.yaml` | Birikim: fazsız bulgular, paket + konu başına tek madde (`nightshift flag --backlog`) |
| `.claude/plan/M.yaml` | Bakım şeridi: faz dışı küçük düzeltmeler (ilk görevle açılır) |
| `.claude/plan/archive/` | Biten fazlar ve özetleri (`P1.summary.md`: iş başına tek satır) |

Görev kimliği `P1-F01` biçimindedir: faz, katman kodu, sıra. Kod harfleri standardın `core.yaml` dosyasındaki `plan.codes` tablosundan gelir: `L` lib, `I` infra, `F` features, `E` interface, `W` worker, `B` bootstrap, `C` core ve config; `U` yan uygulama (`side/<alan>`); `X` karışık katmanlar. Bu tablo backend içindir; önyüz projesinde `core.yaml` `shared: S, widgets: U, templates: T, pages: G, app: A` verir.

Görev türleri: `build` (yeni kod), `test` (yalnız test), `fix` (hata düzeltme), `arch` (mimari: akış, paket ya da karar yazar; her zaman `proposed` başlar ve insan onayı ister).

Görev durumları: `todo`, `taken` (işe çevrildi), `waiting` (`nightshift flag` ile başka görevi bekliyor), `blocked`, `done`, `failed`, `dropped`, `proposed` (onay bekliyor).

Faz durumları: `planned`, `active`, `done`. Aynı anda tek faz aktif olur. Faz, bütün görevleri bitince ve her `exit` akışı biten bir görevin akışlarında geçince `done` olur.

**Bakım şeridi (`M`).** Faza girmeyen küçük düzeltmeler için kalıcı şerittir; faz değildir, durumu hep `lane`. İlk `nightshift plan add M ...` ile açılır; görev kimliği `M-I01` biçimindedir. Şerit görevi `proposed` başlar ve tek tek onaylanır (`nightshift plan approve M-I01`); şeridin toplu plan onayı yoktur. Şerit fazın bitişini, `plan advance`'i ve `archive`'i tutmaz, kendisi arşivlenmez; biten görevlerinin işleri `nightshift archive` ile arşive gider. `nightshift next` şerit görevlerini faz görevlerinden sonra sıralar ve açık şerit görevi faz geçişi önerisini gizlemez. Paket ve dosya çakışması kuralları aynıdır; şerit görevleri birbirini katman sırasıyla beklemez. `arch` görevi ve envanterde olmayan paket şeride girmez (çıkış 2): o mimari karardır, bir faza `arch` görevi olarak eklenir. Şerit görevinin kapsamı `plan edit --touch` ile genişlerse görev yeniden onay bekler. Süzgeçsiz `plan tasks` şeridin yalnız açık görevlerini gösterir.

Katman sırası: bir fazda alt katman bitmeden üst katman görevi başlamaz (`core`/`config` < `lib`/`infra` < `features` < `interface`/`worker`/`bootstrap`). Yan uygulama görevleri (`side/...`) bu sıraya girmez; sırası yalnız `--after` ile verilir.

Plan, guard'a göre writer, tester, reviewer ve deployer için yalnız okunur: `(boş)`, `tasks`, `show`, `check`. Yazan alt komutları ana oturum ya da insan çalıştırır.

### Hata biçimi

Hatalar `nightshift: <mesaj>` biçiminde stderr'e yazılır. Çıkış kodları: 0 tamam, 1 ret (faz yok, görev kapalı, plan hatalı), 2 kullanım hatası, 3 `advance` onay bekliyor, 5 `advance` birleştirme çakışması.

## Komutlar

### nightshift plan

**Ne yapar.** Argümansız çağrılınca plan tahtasını gösterir: her faz için durum, başlık, hedef, katman başına biten/toplam görev, çıkış akışı sayısı ve durum sayıları. Arşivlenmiş faz tek satırdır. Faz yoksa nasıl açılacağını söyler.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift plan
```

**Örnek.**

```text
$ nightshift plan
P1   active   Kimlik — Kişi kayıt olur, girer ve çıkar
     lib, infra: 1/2 · features: 0/2 · çıkış akışı 0/2
     done 1, proposed 1, todo 1, waiting 1
P2   planned  Parola sıfırlama — Kişi unuttuğu parolayı yeniler
     görev yok
M    şerit    Bakım şeridi: 1 açık, 2 bitmiş (M-I03)
```

**Çıkış kodları.** 0. **İlgili.** [nightshift plan tasks](#nightshift-plan-tasks), [../execution/overnight.md](../execution/overnight.md).

### nightshift plan tasks

**Ne yapar.** Görevleri tek satırda listeler (kimlik, durum, tür, dokunduğu paketler, başlık, bağlı iş ve beklediği görev). Süzgeçsiz çağrılırsa aktif fazı ve bakım şeridinin açık görevlerini listeler.

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift plan tasks [<faz>] [--layer <katman|kod>] [--kind <tür>] [--status <durum[,durum]>] [--flow <akış>]
```

**Örnek.**

```text
$ nightshift plan tasks P1 --status done,dropped
P1-L01   done     build lib/passwords              Parola özeti kütüphanesi [W-0001]
P1-F01   dropped  build features/identity          Kimlik akışları [W-0002]
P1-I01   done     build infra/store                kullanıcı tablosuna son_giris alanı gerekiyor [W-0003]
```

**Çıkış kodları.** 0 · 1 faz yok. **İlgili.** [nightshift plan show](#nightshift-plan-show).

### nightshift plan show

**Ne yapar.** Görev kartını yazar: yazarın işe başlamak için okuyacağı tek çıktı. Kart; durum, paketin amacı ve yüzeyi, paketin kullandıkları, açması gereken adlar (`açmalı`: aynı fazda açık başka bir görevin akışı bu paketten bir sınıf ya da işlev çağırıyor, ya da çağrılanın parametre tipi bu paketin şeması, ve ad paket kökünün `__all__`'ında yok; kullanan paket adı yalnız kökten import eder, kapanış ad açılmadan işi kapatmaz; çağrılanın varsayılanlı ve `_` ile başlayan parametre tipleri istenmez; pakete birden çok görev dokunuyorsa henüz yazılmamış ad kullananın beklediği son göreve düşer, aralarında sıra olmayan birden çok son görev varsa adı yazan görev kendi ağacında onu tanımlı bulduğu için kapanışta açar), `--after` bağı, akışın girişi ve eksik adımları, işe bağlı kararlar (`arch/decisions.yaml` satırındaki `packages` ya da `flows` bağıyla, olduğu gibi; bağsız kararların sayısı ve `show --for writer` yolu), dosyalar, yalnız-satır-ekle kayıt dosyaları, kural ve "bitti" ölçütü satırlarını içerir. Uzun kart kısaltılır.

**Kim çalıştırır.** Herkes. Writer görevi aldıktan sonra kartı okur (`nightshift take` çıktısı `kart:` satırıyla yönlendirir).

**Söz dizimi.**

```bash
nightshift plan show <P1-F01>
```

**Örnek.**

```text
$ nightshift plan show P2-F01
P2-F01 arch  Parola sıfırlama paketi   (faz P2: Kişi unuttuğu parolayı yeniler)
durum   proposed
paket   features/passwordreset — yeni paket
akış    passwordreset.passwordreset.request: arch/flows'ta yok (önce arch görevi ya da niyeti yaz)
araç    hata kodları nightshift layout errors passwordreset; yer nightshift layout find <ad>
karar   Sıfırlama kodu: 15 dakika geçerli, tek kullanımlık  (arch/decisions.yaml, olduğu gibi)
karar   genel 3 karar: nightshift show <W-xxxx> --for writer
dosya   src/app/features/passwordreset/
dosya   arch/flows/passwordreset/
kayıt   src/app/bootstrap.py  (yalnız satır ekle)
işaret  üst klasörlerin __init__.py dosyaları (5): yoksa boş aç, varsa dokunma
kural   başka pakete dokunma; gerekirse: nightshift flag <W-xxxx> <paket|akış> "<neden>"; mimari değişiklik: kapanışta insan onayı
bitti   nightshift layout verify passwordreset.passwordreset.request tam, nightshift layout check temiz
```

(Çıktı kısaltıldı.) **Çıkış kodları.** 0 · 1 görev yok. **İlgili.** [nightshift take](nightshift.md#nightshift-take).

### nightshift plan check

**Ne yapar.** Planı denetler. `HATA` satırları faz onayını ve ilerlemeyi engeller; `uyarı` satırları bilgi verir; `onay` satırları kapanışta insan onayı isteyecek görevleri gösterir. Denetler: mimari bildiriminin (`arch/architecture.yaml`) okunabilmesi (okunamazsa `plan add` de görev eklemez: katman ve dosyalar ondan gelir), çıkış akışının hiçbir görevde olmaması, taşıyıcı görevi olmayan yetim akışlar, olmayan katman ya da envanterde olmayan paket, `after` döngüsü ve olmayan/düşürülmüş `after`, çok katmana dokunan görev, tersine katman sırası, olmayan akış, aynı fazdaki başka görevin paketini kullanan akışta `after` eksikliği, girişi belirsiz akış (akışı taşıyan görev girişi de yazar; girişi henüz kodda olmayan akışta aynı fazda girişin paketine, ör. `interface/api`, dokunan ama akışı taşımayan görev varsa uyarı; `plan approve` da gösterir; girişi o yazacaksa akışı ona da bağlayan `plan edit` komutuyla: iki görev aynı akışı taşıyınca alttaki girişi üsttekine erteler), fazda 40'tan çok görev (`P1: 41 görev (> 40): fazı böl` uyarısı). Kararlara da bakar: onay bekleyen geri dönüşü zor karar (faz onayını tutar) ve yerine geçen (`status: superseded`) kararın `packages` alanındaki paket kodda duruyor, ona dokunan açık görev yoksa temizlik görevi önerisi (uyarı).

**Kim çalıştırır.** Herkes (okuma).

**Söz dizimi.**

```bash
nightshift plan check [<faz>]
```

**Örnek.**

```text
$ nightshift plan check P2
HATA   P2: çıkış akışı passwordreset.passwordreset.confirm hiçbir görevde yok
uyarı  P2-L01: after P2-F01 üst katmanda (katman sırası ters)
onay   P2-F01: mimari görev (akış/paket/karar yazar) — onay bekliyor: nightshift plan approve P2 (onaysız kapanışta kullanıcıya sorulur)
plan check: 1 hata, 1 uyarı
```

**Çıkış kodları.** 0 hata yok · 1 en az bir `HATA`. **İlgili.** [nightshift plan approve](#nightshift-plan-approve).

### nightshift plan init

**Ne yapar.** Planı kurar: `.claude/plan/index.yaml`, `backlog.yaml` ve `.gitattributes` içine ortak kayıt dosyaları için `merge=union` kuralları (git, iki işin eklediği satırları birleştirsin). Sonra oluşanları commit etmeni söyler. Plan zaten varsa dokunmaz.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan init
```

**Örnek.**

```text
$ nightshift plan init
.claude/plan/index.yaml
.claude/plan/backlog.yaml
.gitattributes (7 union kuralı)
commit et: ...
```

**Çıkış kodları.** 0. **İlgili.** [nightshift plan phase](#nightshift-plan-phase).

### nightshift plan phase

**Ne yapar.** Faz açar ya da var olanı günceller: başlık, hedef, çıkış akışları. `--activate` fazı aktif yapar; bunun için önceki fazın arşivlenmiş olması gerekir. Faz yalnız aktifken görev dağıtır.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan phase <P1> [--title "<başlık>"] [--goal "<hedef>"] [--exit <akış> ...] [--clear-exit] [--activate]
```

| Bayrak | Anlamı |
|---|---|
| `--title`, `--goal` | Başlık ve düz cümleyle hedef |
| `--exit` | Çıkış akışı kimliği (`<feature>.<kavram>.<ad>`). Düz cümle kabul etmez; cümle `--goal`'a yazılır |
| `--clear-exit` | Çıkış akışlarını temizler |
| `--activate` | Fazı etkin yapar |

**Örnek.**

```text
$ nightshift plan phase P1 --title "Kimlik" --goal "Kişi kayıt olur, girer ve çıkar" --exit identity.identity.register --exit identity.identity.login
P1 planned: Kimlik

$ nightshift plan phase P2 --exit "parola yenilenir"
nightshift: --exit akış kimliği alır (<feature>.<kavram>.<akış>, ör. teams.teams.create): 'parola yenilenir'. Düz cümleyle çıkış ölçütü --goal'a yazılır; akış dosyası yazılınca kimliği --exit ile ekle

$ nightshift plan phase P7
nightshift: yeni faz --title ister

$ nightshift plan phase X
nightshift: geçersiz faz kimliği: X (P1, P2 ...)
```

**Çıkış kodları.** 0 · 1 etkinleştirme engelli · 2 `--exit` akış kimliği değil, yeni fazda `--title` yok, faz kimliği geçersiz. **İlgili.** [nightshift plan advance](#nightshift-plan-advance).

### nightshift plan add

**Ne yapar.** Faza görev ekler. Kimlik katman koduna göre otomatik verilir. `--touch` görevin dokunacağı paketleri (`katman/paket` ya da `side/<alan>`) söyler. Onaylı fazda eklenen görev onaya dahil olmaz; kullanıcı onaylayana kadar başlamaz. `arch` türü `proposed` başlar. Mimari bildirimi okunamıyorsa görev eklenmez (çıkış 1): katman kodu ve dosyalar bildirimden gelir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan add <P1|M> --title "<başlık>" --touch <katman/paket> [--touch ...] [--kind build|test|fix|arch] [--flow <akış[#dal]> ...] [--after <görev> ...]
```

**Örnek.**

```text
$ nightshift plan add P1 --kind build --title "Parola özeti kütüphanesi" --touch lib/passwords
P1-L01   todo     build lib/passwords              Parola özeti kütüphanesi

$ nightshift plan add M --kind fix --title "Kayıt satırı kesilmiyor" --touch infra/store
M-I01    proposed fix   infra/store                Kayıt satırı kesilmiyor

$ nightshift plan add P2 --title x
nightshift: en az bir --touch (katman/paket) gerekli

$ nightshift plan add P2 --title x --touch nope/x
nightshift: katman yok: nope (katmanlar: core, config, infra, lib, features, interface, worker, bootstrap)

$ nightshift plan add P2 --title x --touch lib/passwords --after T99
nightshift: after: görev yok: T99

$ nightshift plan add P9 --title x --touch lib/passwords
nightshift: faz yok: P9
```

**Çıkış kodları.** 0 · 1 yalnız faz yok (`nightshift: faz yok: P9`) · 2 `--touch` yok, olmayan katman, olmayan `--after` (`after: görev yok: T99`), geçersiz `--kind`. **İlgili.** [nightshift plan edit](#nightshift-plan-edit), [nightshift plan check](#nightshift-plan-check).

### nightshift plan edit

**Ne yapar.** Görevin başlığını, akışlarını, dokunduğu paketleri ya da `after` bağını değiştirir (`--drop-flow` akış çıkarır, `--drop-after` bekleme bağını kaldırır: beklenen görev gereksizleşince onu düşürebilmek için). Görevin açık işi varsa söyler: `nightshift rescope <iş>` ile iş kaydı yeni hâline getirilir. Onaydan çıkma yalnız riskli görevde olur (görevin riski değişmişse ya da kapsamı genişlemiş ve hâlâ riskliyse); riskli olmayan görevin kapsamı genişleyince onay etkilenmez.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan edit <P1-F01> [--title "<başlık>"] [--flow <akış> ...] [--drop-flow <akış> ...] [--touch <paket> ...] [--after <görev> ...] [--drop-after <görev> ...]
```

**Örnek.**

```text
$ nightshift plan edit P1-F01 --touch infra/store
P1-F01   taken    build features/identity, infra/store Kimlik kaydı ve girişi [W-0002]
  not: görevde açık iş var: nightshift rescope W-0002 iş kaydını görevin yeni hâline getirir
  not: onaylı kapsam genişledi (+infra/store; risk C3 (sensitive)): P1-F01 onaydan çıktı; kullanıcı onaylarsa nightshift plan approve P1 --why "<sözü>" ya da kapanışta nightshift approve W-0002

$ nightshift plan edit P2-L01 --after P2-L01
nightshift: görev kendini bekleyemez
```

**Çıkış kodları.** 0 · 1 görev yok ya da kapalı · 2 geçersiz değer (olmayan katman, olmayan `--after`, görevin kendini beklemesi). **İlgili.** [nightshift rescope](nightshift.md#nightshift-rescope).

### nightshift plan approve

**Ne yapar.** İki biçimi var:

- **Faz onayı** (`P1`): planı denetler (hata varsa reddeder), geri dönüşü zor ama kullanıcının onaylamadığı karar varsa reddeder (çıkış 3; `arch/decisions.yaml`'da `reversible: false` ile `assumption: true` ya da `status: open`; `no`/`yes`, büyük harf de tanınır; kayıt okunamıyorsa da reddeder: plan bu kararların üstüne kurulur), `proposed` görevleri `todo` yapar, onay kaydı yazar: kullanıcının sözü, onaylanan görevler, riskli görevler ve ana dal. Riskli görev, kapanışta insan onayı isteyecek olandır (`arch` türü ya da onay isteyen risk sınıfı); komut bunları tek tek yazar. Onaylı görev, kapanışta ayrıca `nightshift approve` istemez ("plan onayı"); **inceleme yine şart**. Onaydan sonra eklenen görev onay kapsamında değildir.
- **Görev onayı** (`P1-I01`): `proposed` görevi `todo` yapar; bu onay yalnız görevi başlatır. Görev riskliyse (`arch` türü ya da onay isteyen risk sınıfı) kapanışta insan onayı yine istenir; riskli değilse sınıfı onay istemez (akış niyeti, API sözleşmesi gibi değişiklikler yine insana gider).

Onay kullanıcının sözüdür: `--why` o sözdür. Ana oturum kullanıcıdan bu söz gelmeden onaylamaz.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan approve <P1|P1-I01> --why "<kullanıcının sözü>"
```

**Örnek.**

```text
$ nightshift plan approve P1 --why "planı onaylıyorum, ana dalda kal"
P1 planı onaylandı: 3 görev
  onaylı riskli görev P1-L01: risk C3 (sensitive)

$ nightshift plan approve P1-I01 --why "tabloya alan eklensin"
P1-I01 todo
  not: mimari görev (akış/paket/karar yazar); bu onay görevi başlatır, kapanışta ayrıca insan onayı ister (nightshift approve <W-xxxx>)
```

**Çıkış kodları.** 0 · 1 plan hataları, görev yok, faz bitti · 3 geri dönüşü zor karar onay bekliyor. **İlgili.** [nightshift close](nightshift.md#nightshift-close) (plan onayının yerine geçtiği durumlar).

### nightshift plan advance

**Ne yapar.** Biten fazı kapatır: fazın işlerinin birleşmemiş dallarını ana dala yerelde birleştirir, bütün test takımını ana dalda bir kez koşar (`tests.run`, test kökü), fazı arşivler, sıradaki fazı (onaylıysa) aktif yapar. Faz bitmemişse, birikimde karar bekleyen `security` ya da `data` maddesi varsa, testler kalıyorsa, kabul edilmemiş atlanan test varsa, sıradaki faz onaylı değilse ya da onayda hata varsa durur.

**Atlanan test.** Atlanan test hiç koşmamış testtir: veritabanı adresi yokken atlanan entegrasyon testi faz boyunca yeşil görünür ama hiçbir şeyi sınamamıştır. Bu yüzden faz çıkışında atlanan her test ya ortam kurulup koşturulur ya da kullanıcının sözüyle tek tek kabul edilir (`nightshift plan accept-skip`). Adlar pytest (`-rs` kendiliğinden eklenir), `unittest -v` ve `skip <dosya>::<test>` satırı yazan koşuculardan okunur; adı okunamayan atlamalar `?` anahtarıyla listelenir. Kabul yalnız o fazın çıkışı içindir; sonraki faz yeniden sorar. pytest anahtarı `dosya: neden` olduğundan aynı dosyada aynı nedenle atlanan bütün testleri kapsar; `?` anahtarı o fazda adı okunamayan bütün atlamaları kapsar. `tests.run` yoksa testler koşulmaz ve bu söylenir.

**Ortam kapısı.** `arch/architecture.yaml` `tests.env` tanımlıysa testler çalışan sisteme karşı koşar:

- `up` (zorunlu): servisleri kaldırır.
- `migrate`: göçler ileri, bir adım geri, yeniden ileri.
- `run`: test takımını kapının servis adresleriyle koşan komut (`{ids}` ister; yoksa `tests.run`). Adresi test komutuna bu verir; `up` ayrı kabukta koşar, ortam değişkeni geçmez. SQL projesinde `DATABASE_URL` uygulama rolünün adresidir (göçler `migrate`'te `MIGRATION_DATABASE_URL` ile): iskeletin RLS testi superuser ya da tablo sahibiyle kalkan ortamı kapıda durdurur.
- `down`: her durumda en sonda koşar (hata, süre aşımı, Ctrl+C ya da SIGTERM ile durdurulma dahil).

Komutlar projenindir; nightshift kendi başına konteyner kaldırmaz. Kapı kendi ortamını kullanmalıdır (ör. ayrı compose proje adı `-p <ad>-gate` ve ayrı port): `down` geliştirme servislerine dokunmamalı. `up` ya da `migrate` hata verirse faz arşivlenmez (çıkış 3); çıktıları git dışındaki `.claude/work/locks/env-gate-<adım>.log` dosyasına gider (arka plana bırakılan süreç kapıyı tutmaz). Her adım ayrı `gate_timeout_minutes` alır. Tanımlı değilse ve projede `deploy/scripts/dev/start-services.sh` ya da `infra/database` varsa `plan check` ve faz çıkışı uyarır, kapı tutmaz.

**Kararlar.** Sıradaki fazı etkinleştirmeden önce geri dönüşü zor onaysız karara bakar ([plan approve](#nightshift-plan-approve)); onaydan sonra yazılmış olsa da faz etkinleşmez (çıkış 3).

**Birikim.** Testlerden önce birikime bakar: karar bekleyen `security` ya da `data` maddesi fazı tutar (çıkış 3), ötekiler listelenir. Ayrıntı: [nightshift plan triage](#nightshift-plan-triage).

**Kim çalıştırır.** Ana oturum ya da insan. `nightshift next` faz bitince `faz geçişi: nightshift plan advance` önerir.

**Söz dizimi.**

```bash
nightshift plan advance
```

**Örnek.**

```text
$ nightshift plan advance
faz çıkış testleri: python -m pytest -q tests -rs
nightshift: faz çıkışında 2 atlanan test var, 1 anahtar kabul edilmedi; faz arşivlenmedi. Atlanan test hiç koşmamış testtir: ortamı kur ve yeniden koş, ya da kullanıcıya göster; kabul ederse nightshift plan accept-skip P1 "<anahtar>" --why "<kullanıcının sözü>"
  tests/integration/test_db.py: DATABASE_URL yok

$ nightshift plan accept-skip P1 "tests/integration/test_db.py: DATABASE_URL yok" --why "veritabanı P2'de kurulacak"
P1: atlanan test kabul edildi: tests/integration/test_db.py: DATABASE_URL yok

$ nightshift plan advance
faz çıkış testleri: python -m pytest -q tests -rs
faz çıkış testleri geçti (2 atlanan, hepsi kabul edildi)
arşivlenen faz: P1
P2 active: Parola yenileme

$ nightshift plan advance
nightshift: P1 sürüyor; faz bitmeden geçilmez (nightshift next)
```

**Çıkış kodları.** 0 · 1 faz bitmedi · 3 birikimde karar bekleyen güvenlik ya da veri maddesi var, ortam kapısı kalkmadı ya da göçler başarısız, testler kalıyor, kabul edilmemiş atlanan test var, sıradaki faz onaylı değil ya da planda hata var (kullanıcıya sor) · 5 birleştirme çakışması. **İlgili.** [nightshift next](nightshift.md#nightshift-next), [nightshift archive](nightshift.md#nightshift-archive).

### nightshift plan backlog

**Ne yapar.** Birikimde karar bekleyen maddeleri önem ve tekrar sayısına göre sıralar; `--all` plana alınan ve bırakılanları da gösterir. Satır: kimlik, önem, paket, konu anahtarı, kaç ayrı işte görüldüğü (birden çoksa işleriyle), durum, başlık. Kimliksiz eski maddeler sırayla `B<n>` alır; önemleri `?` olur, faz kapanışını tutmaz. Plan gerekmez.

**Kim çalıştırır.** Herkes (okuma). Reviewer birikime yazmadan önce aynı konunun var olup olmadığına buradan bakar.

**Söz dizimi.**

```bash
nightshift plan backlog [--all]
```

**Örnek.**

```text
$ nightshift plan backlog
B1   security infra/db  sql-params-in-logs  2 iş (W-0003, W-0007)  open — SQL parametreleri kayda yazılıyor
B2   quality  lib/text  abbrev  1 iş  open — kısaltma ortak olabilir
```

**İlgili.** [nightshift flag](nightshift.md#nightshift-flag), [nightshift plan triage](#nightshift-plan-triage).

### nightshift plan triage

**Ne yapar.** Birikim maddesine kullanıcının kararını yazar; gerekçe maddeye ve olay günlüğüne girer.

- `plan`: maddeyi onu karşılayacak, henüz yapılmamış göreve bağlar (`--task`; görevi önce `nightshift plan add` ile aç; onaylı faza eklenen görev `nightshift plan approve` ister). `--task` verilmezse bakım şeridinde maddenin paketine `fix` görevi açılır, `todo` başlar (karar kullanıcının onayıdır); aynı karar yinelenirse aynı görev kullanılır. Hedef paket envanterde yoksa ya da paket değilse görev açılmaz (çıkış 2): yeni paket bir faza `arch` görevi olarak eklenir. Şeride bağlanan `security`/`data` maddesi faz kapanışını artık tutmaz; görev şeritte bekler. Görev düşürülürse madde yeniden karar bekler.
- `defer`: şimdiki fazın sonrasına erteler; o fazın kapanışı geçer, sonraki faz kapanışı yeniden sorar.
- `drop`: bırakır.

Faz kapanışı (`nightshift plan advance` ve `nightshift archive`) karar bekleyen `security` ya da `data` maddesi varken fazı arşivlemez (çıkış 3); `ops` ve `quality` maddeleri yalnız listelenir.

Kararlı madde yeniden bulunursa tekrar sayısı artar. Yeni not daha ağır önem taşıyorsa önem yükselir. Şu durumlarda madde yeniden açılır: plana bağlandığı görev bitmiş ya da düşmüşse, ya da bırakılmış maddenin önemi yükselmişse (bulgu hâlâ var).

**Kim çalıştırır.** Ana oturum ya da insan, yalnız kullanıcı karar verdikten sonra. Alt ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift plan triage <B..> plan [--task <görev>] --why "<kullanıcının sözü>"
nightshift plan triage <B..> defer --why "<kullanıcının sözü>"
nightshift plan triage <B..> drop --why "<kullanıcının sözü>"
```

**Örnek.**

```text
$ nightshift plan add P2 --kind build --title "Göç rolü ve kayıt süzgeci" --touch infra/db
P2-I03
$ nightshift plan triage B1 plan --task P2-I03 --why "P2'de düzeltilsin"
B1   security infra/db  sql-params-in-logs  2 iş (W-0003, W-0007)  planned → P2-I03 — SQL parametreleri kayda yazılıyor

$ nightshift plan triage B4 plan --why "bakımda düzelt"
M-I02    todo     fix   infra/store                Nesne adı doğrulanmıyor
B4   quality  infra/store  object-name  1 iş  planned → M-I02 — Nesne adı doğrulanmıyor
```

**Çıkış kodları.** 0 · 1 madde ya da görev yok, görev bitmiş ya da arşivde · 2 `--task`'sız `plan` kararında hedef paket değil ya da envanterde yok. **İlgili.** [nightshift plan advance](#nightshift-plan-advance).

### nightshift plan accept-skip

**Ne yapar.** Faz çıkışında atlanan bir testi kullanıcının sözüyle kabul eder; faz dosyasına `accepted_skips` satırı ve olay günlüğüne kayıt yazar. Anahtar, `nightshift plan advance`'in listelediği satırdır (pytest'te `dosya: neden`, `unittest -v`'de `paket.modül.Sınıf.test`, `skip` satırı yazan koşucularda `dosya::test`, adı okunamayanlar için `?`).

**Kim çalıştırır.** Ana oturum ya da insan, yalnız kullanıcı kabul ettikten sonra. Alt ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift plan accept-skip <P1> "<anahtar>" --why "<kullanıcının sözü>"
```

**Çıkış kodları.** 0 · 1 faz yok ya da arşivlenmiş. **İlgili.** [nightshift plan advance](#nightshift-plan-advance).

### nightshift plan drop

**Ne yapar.** Görevi `dropped` yapar (silmez; kayıt kalır). Bir iş görevi tutuyorsa ya da başka görev `after` ile onu bekliyorsa reddeder. Düşürülen görevin çıkış akışı artık hiçbir görevde yoksa `nightshift plan check` hata verir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift plan drop <P1-F02> --why "<neden>"
```

**Örnek.**

```text
$ nightshift plan drop P2-L01 --why "gerek kalmadı"
P2-L01 dropped
```

**Çıkış kodları.** 0 · 1 görevi iş tutuyor ya da başkası bekliyor. **İlgili.** [nightshift plan edit](#nightshift-plan-edit).
