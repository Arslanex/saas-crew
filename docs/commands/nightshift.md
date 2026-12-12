# `nightshift` komut başvurusu

Bu belge `bin/nightshift` içindeki bütün alt komutları anlatır: iş açma, kilit, tur, engel, rapor, onay, kapanış kapıları, durum okuma ve plan yürütme komutları. Çıkış kodlarını, iş ve engel durumlarını, hangi rolün hangi komutu çalıştırabildiğini de burada bulursun. `nightshift`'u ilk kez kuran geliştirici de, ajanların ne yaptığını denetleyen kişi de okumalı. `nightshift layout`, `nightshift plan`, `nightshift discover`, `nightshift issue` ve `nightshift env` kendi belgelerindedir; burada yalnız kısa giriş ve bağlantı var.

İçindekiler: [Genel bilgiler](#genel-bilgiler) · [Bir işin yaşam döngüsü](#bir-işin-yaşam-döngüsü) · [Okuma komutları](#okuma-komutları) · [Plan yürütme](#plan-yürütme) · [Başka belgede anlatılanlar](#başka-belgede-anlatılanlar)

## Genel bilgiler

### Ne işe yarar

`nightshift`, birden çok ajanın aynı depoda birbirini ezmeden çalışmasını sağlayan komut satırı aracıdır. Her iş için ayrı bir **worktree** (aynı depodan ikinci bir çalışma klasörü) ve ayrı bir dal açar, işin dosyalarına kilit koyar, ajanların raporlarını kaydeder ve işi yalnız kapılar geçilince kapatır. Yalnız Python standart kütüphanesi kullanır.

```bash
nightshift [--version] <komut> [seçenekler]
```

```text
$ nightshift --version
nightshift 1.0.0
```

(Sürüm numarası yayın sürümüne göre değişir.)

Her alt komut `--who <ad>` kabul eder (olayı kimin yazdığı; varsayılan `NIGHTSHIFT_WHO` ortam değişkeni, o da yoksa `main-session`). Bu değişkeni nightshift'in kendisi ya da hook'lar atamaz; ajanlar kimliklerini `--who` ile vermeli, vermezlerse olay `main-session` adıyla yazılır. `--who` alt komuttan sonra yazılır (`nightshift status --who w`); alt komuttan önce verilirse (`nightshift --who w status`) argparse hatası olur. Devreden komut ailelerinde (`plan`, `layout`, `discover`, `env`, `issue`) ise aile adından hemen sonra, kendi alt komutundan önce yazılır: `nightshift plan --who w tasks` çalışır, `nightshift plan tasks --who w` hata verir.

### Kayıtlar nerede

Proje kökü `CLAUDE_PROJECT_DIR` değişkeninden, yoksa çalışma klasörünün git kökünden bulunur. İş worktree'sinden çağrılsa bile kayıtlar ana checkout'taki `.claude/work/` altındadır:

| Yol | İçerik |
|---|---|
| `.claude/work/W-0001-<başlık>.yaml` | İş kaydı: durum, risk, dosyalar, kapılar, tur sayısı, dal, taban commit'i, worktree yolu |
| `.claude/work/events.jsonl` | Her olay bir satır: `created`, `status`, `report`, `approved`, `rejected`, `note`, `plan` |
| `.claude/work/locks/W-0001.lock` | İşin kilidi ve yaşam sinyali; git'e girmez (klasörde `*` yazan bir `.gitignore` var) |
| `.claude/work/archive/<faz>.jsonl`, `<yıl>.jsonl` | `nightshift archive` ile arşivlenen kapalı işler (faz görevinin işi faz dosyasına, öteki yıl dosyasına) |
| `<proje>-wt/W-0001/` | İşin worktree'si (proje klasörünün yanında) |
| `nightshift/W-0001` | İşin dalı |

Kayıt dosyalarını elle düzenleme. `.claude/work/` ve `.claude/plan/` yazarı yalnız `nightshift` komutlarıdır; guard bunu ajanlara kapatır ([../architecture/safety.md](../architecture/safety.md)).

Bir plan görevinden (`nightshift take`) açılmış gerçek bir iş kaydı:

```yaml
id: W-0001
title: "P1-L01 Parola özeti kütüphanesi"
status: in_progress
owner: main-session
area: sensitive
risk: C3
files:
  - src/app/lib/passwords/
  - tests/unit/lib/passwords/
  - src/app/__init__.py
  - src/app/lib/__init__.py
  - tests/__init__.py
  - tests/unit/__init__.py
  - tests/unit/lib/__init__.py
  - src/app/bootstrap.py
  - src/app/main.py
locks: []
gates:
  - lint
  - test
requires:
  review: true
  approval: true
rounds: 0
max_rounds: 2
branch: nightshift/W-0001
base: 7b0a91b4b29c4b0b3f58cab0f76a4e96fcfba324
worktree: <proje>-wt/W-0001
opened: 2026-12-09T21:26:35
deadline: 2026-12-09T22:26:35
next: writer
updated: 2026-12-09T21:26:35
gate_commands:
  lint:
    - nightshift layout check
  test:
    - "git diff --check HEAD~1"
shared:
  - src/app/__init__.py
  - src/app/lib/__init__.py
  - tests/__init__.py
  - tests/unit/__init__.py
  - tests/unit/lib/__init__.py
  - src/app/bootstrap.py
  - src/app/main.py
task: P1-L01
```

`shared`, plan görevinin ortak kayıt dosyalarıdır (birleştirmede yalnız satır eklenebilen dosyalar). Plan dışı bir işte `shared` ve `task` yoktur; `flows` alanı `--flow` verilince eklenir. `area` alanı, `--area` verilmeden açılan plan dışı işte boş kalır (sınıf yine dosyalardan hesaplanır).

### Kimlikler

- İş: `W-0001` biçimi (`W-` ve dört rakam). Sıradaki numarayı kayıtlar, olaylar ve arşiv birlikte belirler; numara yeniden kullanılmaz.
- Plan görevi: `P1-F01` biçimi (faz, katman kodu, sıra). Ayrıntı: [plan.md](plan.md).
- Kimlik biçimi yanlışsa komut `geçersiz iş kimliği` diyerek 2 ile çıkar.

### İş durumları

İş kaydındaki `status` alanı:

| Durum | Anlamı | Nasıl girilir | Nasıl çıkılır |
|---|---|---|---|
| `in_progress` | İş açık, ajan çalışıyor, kilit canlı | `nightshift open`, `nightshift claim`, `nightshift round` (engelli işi de açar), `nightshift reject` | `nightshift block`, kilit düşmesi, `nightshift close`, `nightshift cancel` |
| `blocked` | İş kenara alındı; kilit ve dosyalar tutuluyor, `block` alanında durum ve soru var | `nightshift block`, `nightshift flag` | `nightshift claim` |
| `stalled` | Yaşam sinyali `stale_after_seconds` (varsayılan 1800 sn) boyunca gelmedi; kilit düştü | `nightshift status` ya da `nightshift next` kilidi düşmüş `in_progress` işi bulunca (`nightshift digest` yalnız okur, düşürmez) | `nightshift claim` |
| `done` | Kapı geçildi, iş kapandı | `nightshift close` | kapalı iş yeniden açılmaz |
| `abandoned` | Değişiklik gerekmediği için bırakıldı | `nightshift close --abandon` | kapalı |
| `cancelled` | İnsan iptal etti | `nightshift cancel` | kapalı |

Kapalı üç durum (`done`, `abandoned`, `cancelled`) son durumdur: tur, engel, rapor, onay ve ret yalnız açık işe yazılır, kapalı iş için `... kapalı (done); yeni iş aç` denir. Eski sürümlerin kayıtlarında `awaiting_human`, `awaiting_report`, `awaiting_review`, `awaiting_tests` durumları görülebilir; bu sürüm onları yazmaz, açık iş sayar.

`nightshift status` çıktısındaki `ONAY BEKLİYOR` bir durum değil, hesaplanmış bir satırdır: onay isteyen, `in_progress` ve tester (gerekiyorsa reviewer) raporu bağlanmış iş. Rapor `pass` ya da `fail` olsun fark etmez; satır yalnız raporun var olduğunu söyler. Onay verilmiş olsa da iş kapanana kadar satır durur.

### Engel durumları

`nightshift block <iş> <durum> "<soru>"` işi `blocked` yapar. Durum şu beşinden biri olmalı, yoksa komut 2 ile çıkar:

| Durum | Ne zaman | Kim cevaplar |
|---|---|---|
| `eksik-baglam` | İş için gereken bilgi (istek, kural, veri) yok | Kullanıcı |
| `yetki-yok` | İş, ajanın yetkisi dışında bir şey istiyor (iş kaydı dışına yazma, dış sistem, sır) | Kullanıcı |
| `karar-celiskisi` | İki kaynak çelişiyor ya da onaylı bir kararla uyuşmuyor | Kullanıcı |
| `dogrulama-basarisiz` | Tur sınırı ya da süre bütçesi aşıldı, kapı geçmiyor | Kullanıcı |
| `bagimlilik-bekliyor` | Başka bir görevin bitmesi bekleniyor; `nightshift flag` bunu kurar, elle de verilebilir | Kimse: görev bitince `nightshift claim` |

`nightshift status` ve `nightshift status --json` engel sayılarını ayrıca verir (`karar-celiskisi=1, eksik-baglam=1`). Engeli kullanıcı cevaplayınca `nightshift claim <iş>` ile iş geri alınır; tur sayacı sıfırlanır.

### Risk sınıfları ve gerekenler

Sınıflar projenin `.claude/ownership.yaml` dosyasında `risk:` altında tanımlıdır; `nightshift layout ownership` taslağı üretir. Varsayılan taslak:

| Sınıf | İnceleme | İnsan onayı | Not |
|---|---|---|---|
| `C0` | hayır | hayır | belge, yorum |
| `C2` | evet | hayır | uygulama kodu |
| `C3` | evet | evet | veri modeli, kimlik, yetki, para, mimari |

İşin sınıfı **dosyalarından** hesaplanır: her dosyanın düştüğü alanların en sıkısı. `--area` ve `--risk` sınıfı ancak yükseltir; düşürmek `... sınıfından düşük: sınıf düşürülemez` ile 2 döner. Hiçbir alana girmeyen dosya varsa sınıf `?` kalır ve nightshift onu en sıkı sayar (inceleme ve onay ister). Aynı dosya `unowned:` listesindeyse iş hiç açılmaz.

Ayarlar `.claude/ownership.yaml` kökünde:

| Anahtar | Varsayılan | Anlamı |
|---|---|---|
| `max_rounds` | 2 | İşin düzeltme turu sınırı (`nightshift round`) |
| `budget_minutes` | 120 | İşin süre bütçesi, dakika (`nightshift beat` denetler). `nightshift layout ownership` taslağı `60` yazar |
| `stale_after_seconds` | 1800 | Bu kadar yaşam sinyali gelmezse kilit düşer |
| `gate_timeout_minutes` | 20 | `nightshift gate` komut başına süre sınırı |

### Çıkış kodları

| Kod | Anlamı | Örnek |
|---|---|---|
| 0 | Tamam | |
| 1 | Ret ya da hata | kapanış eksikleri, kayıt yok, `nightshift scope` kapsam dışı dosya buldu, `nightshift unowned` sahipsiz dosya buldu, beklenmeyen hata |
| 2 | Kullanım hatası | yanlış kimlik biçimi, bilinmeyen engel durumu, `--file` yok, `--risk` düşürme, hüküm uygunken `--why`'sız `round`, argparse hatası |
| 3 | Tur sınırı aşıldı ya da kullanıcı kararı gerekir | `nightshift round` 3. tur; `nightshift plan advance` sıradaki faz onaysız |
| 4 | Süre bütçesi aşıldı | `nightshift beat` |
| 5 | Çakışma | yol kesişimi, bağımlılık dalı birleşmedi |
| 124 | `nightshift gate` süre sınırı | komut ve alt süreçleri öldürüldü |

`nightshift gate` ayrıca sarmaladığı komutun kendi çıkış kodunu döner. `nightshift layout`, `nightshift env` ve diğerlerinin kodları kendi belgelerinde.

### Kim hangi komutu çalıştırabilir

Roller: **ana oturum** (kullanıcıyla konuşan Claude Code oturumu; insan da aynı komutları terminalde yazabilir), **writer**, **tester**, **reviewer**, **deployer**. Kural `scripts/guard_bash.py` içindedir: alt ajanlar yalnız izin listesindeki komutları koşar, ana oturum ve insan için kısıt yoktur (tek istisna: nightshift deposuna `gh` ile issue yazmak, bkz. [issue.md](issue.md)). Alt ajanlara kapalı komutta guard çıkış kodu 2 ve gerekçe verir.

| Komut | Ana oturum / insan | writer | tester | reviewer | deployer |
|---|---|---|---|---|---|
| `open`, `claim`, `rescope`, `round`, `take`, `archive` | evet | hayır | hayır | hayır | hayır |
| `approve`, `reject`, `close` | evet | hayır | hayır | hayır | hayır |
| `cancel` | yalnız insan (ajan çağırmaz) | hayır | hayır | hayır | hayır |
| `beat`, `block`, `status`, `show`, `scope`, `area`, `next`, `gate` | evet | evet | evet | evet | evet |
| `report` | evet | yalnız `--role writer` | yalnız `--role tester` | yalnız `--role reviewer` | yalnız `--role writer`, `--verdict` ve `--gate` yok |
| `flag` | evet | evet | hayır | yalnız `--backlog` ile | evet |
| `digest`, `unowned` | evet | evet | hayır | hayır | hayır |
| `layout` | hepsi | `LAYOUT_WRITER` kümesi | `LAYOUT_READ` kümesi | `LAYOUT_READ` kümesi | `LAYOUT_READ` ve `deploy` |
| `plan` | hepsi | `(boş)`, `tasks`, `show`, `check` | aynı | aynı | aynı |
| `discover` | hepsi | `(boş)`, `questions`, `group`, `files` | aynı | aynı | aynı |
| `issue` | hepsi | `draft`, `list` | aynı | aynı | aynı |
| `env` | hepsi | `keys`, `check` | aynı | aynı | hayır |

Küme içerikleri guard'daki adlarla:

- `NIGHTSHIFT_READ` = `report beat block status show scope area next gate`.
- `NIGHTSHIFT_WRITER_DENIED` = `open claim round approve reject close cancel take archive rescope` (writer bunların dışında kalan her `nightshift` komutunu çalıştırabilir).
- `LAYOUT_READ` = `check audit anchor flow flow-diff verify plan impact draft api find errors packages system`; ayrıca `nightshift layout baseline --list` (yazmaz). `audit --write-tests` ve tester/reviewer için `draft --sync` kapalıdır.
- `LAYOUT_WRITER` = `LAYOUT_READ` + `scaffold`; `draft --sync` yalnız writer'ındır.
- Deployer: `LAYOUT_READ` + `deploy`. `deploy-init` yalnız ana oturumun.

Ayrıntılı rol açıklaması: [../architecture/agents.md](../architecture/agents.md). Guard'ın genel işleyişi: [../architecture/safety.md](../architecture/safety.md).

### Kapanış kapıları

`nightshift close` bir işi ancak bütün kapılar geçilince `done` yapar. Eksiklerin hepsi tek seferde, madde madde listelenir ve komut 1 ile çıkar. Kapılar sırasıyla:

| Kapı | Neyi denetler | Mesaj örneği |
|---|---|---|
| Durum | İş zaten kapalı mı, engelli mi | `iş engelli: Hangi eşik?` (engel sorusu) |
| Çalışma ağacı | Worktree'de commit'lenmemiş dosya var mı | `çalışma ağacı temiz değil (1 dosya)` |
| Commit | Dalda taban commit'inden sonra commit var mı (yazar hiçbir şey yapmadıysa `done` ve "birleşti" yanıltır) | `dalda commit yok (yazar değişiklik yapmadı); ...: nightshift close W-0001 --abandon --why "<neden gerekmedi>"` |
| Kapsam | Değişen her dosya iş kaydının `files` listesinde mi (düz yol kendisini ve altını, `*` içeren desen yalnız eşleşeni açar) | `iş kaydı dışında değişiklik: README.md, docs_x.md` |
| Ortak kayıt dosyaları | `shared` dosyalarda (ör. `bootstrap.py`, `main.py`) yalnız satır ekleniyor mu; var olan satır değişirse ya da silinirse birleştirme bozulur | `kayıt dosyasında yalnız ekleme yapılır: src/app/main.py (1 satır değişti/silindi, ilki: '"""Süreç girişleri: hangi yüzeyler hangi süreçte. Küçükken t')` |
| Mimari bildirimi | `arch/architecture.yaml` işin içinde silinmiş mi; `nightshift layout check` yeni hata veriyor mu (ilk 10 hata `mimari [kural] yol: mesaj` olarak yazılır; ertelenen akışın F8'i sayılmaz) | `mimari [D1] features/identity/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)` |
| Akışlar | İşin `--flow` ile bağlı akışları (ve işin değiştirdiği paketleri kullanan başka akışlar) niyet = kod = test mi (`nightshift layout verify` ile aynı denetim); işin kırmadığı, taban commit'inde de eksik olan akışlar sayılmaz | `akış identity.identity.register [dal ok] testi yazılmamış` |
| Paket yüzeyi | Plan görevinde: görev kartının `açmalı` satırındaki adlar (aynı fazdaki başka görevin akışının bu paketten çağırdığı) paket kökünün `__all__`'ında mı | `yüzey: features/library LibraryService adını paket kökünden açmıyor (__init__.py __all__); P1-F02 onu kökten import edecek` |
| Tester raporu | Rapor var mı, `commit` değeri HEAD ile aynı mı (bayat değil), kirli ağaçta mı alınmış, işin her kapısı (`gates`) `pass` mi | `tester raporu yok`, `tester raporu bayat (rapor 9d7a543599, HEAD a3ab598d8c)`, `tester raporu kirli ağaçta alınmış (15 dosya): kapılar commit'i değil o hâli sınadı; temiz ağaçta yeniden koş`, `kapı geçmedi: test (fail)`, `kapı geçmedi: flows (raporda yok)`, `kapı geçmedi: test (raporda yok)` |
| Reviewer raporu | `requires.review` doğruysa: rapor var mı, HEAD ile aynı commit mi, hüküm `uygun` mu | `reviewer raporu yok`, `reviewer raporu bayat (rapor 9d7a543599, HEAD a3ab598d8c)`, `reviewer hükmü: düzeltilmeli` |
| İnsan onayı | `requires.approval` doğruysa: son olay HEAD commit'ine yazılmış bir `approved` olmalı | `insan onayı yok`, `insan onayı yok (son olay ret)`, `insan onayı bayat (onaydan sonra commit değişti)` |

Onayı zorunlu kılan ek durumlar: `arch/architecture.yaml` ya da `arch/decisions.yaml` değişmişse, akış niyeti değişmişse (dal, hata kodu, giriş, yeni paket; gerekçe `akış niyeti değişti: <dosya> <akış>`), akışın test bağı değişmişse (`akış testi bağı değişti: ...`), API şeması kırıcı biçimde değişmişse (`*Out`'tan alan çıkması, `*In`'e zorunlu alan eklenmesi; yayınlanmamış sınıf, ör. scaffold yer tutucusu, sayılmaz), taban listesi (`arch/baseline.json`) büyümüşse, bir akışın testi değişmiş ya da silinmişse iş, sınıfı ne olursa olsun `insan onayı yok — gerekçe: ...` der. Yüksek riskli sınıfta (onay isteyen) akış dosyasındaki her değişiklik gerekçe olarak görünür (`akış sözleşmesi değişti: <dosya>`; değişiklik yalnız test bağlarındaysa `akış testi bağlandı: …` ya da `akış testi bağı değişti: …`, ki onaylı test görevi kendi akışı için bunu plan onayıyla kapatır); örnek gerçek çıktı:

```text
$ nightshift close W-0001
nightshift: W-0001 kapatılamaz, eksikler:
  - mimari [D1] features/identity/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
  - mimari [D2] features/identity/__init__.py: dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)
  - akış identity.identity.register [dal ok] testi yazılmamış
  - tester raporu yok
  - reviewer raporu yok
  - insan onayı yok — gerekçe: akış sözleşmesi değişti: arch/flows/identity/identity.yaml
```

Bu çıktıda işin `__init__.py`'si bozulmuş ve akış dosyasında `ok` dalının testi `eksik` yapılmıştı; mimari denetim ve akış kapısı birlikte düşer.

**Plan onayı** bazı işlerde insan onayının yerine geçer: iş bir plan görevine bağlıysa, görev onaylı fazın `risky` listesindeyse ve işin değişiklik gerekçesi yoksa (ya da görev `arch` türündeyse) kapanış `(onay: plan P1)` diye geçer. Test görevi yalnız akış testini değiştirdiyse (silmeden) de plan onayıyla kapsanır. Plan onayı **incelemenin yerine geçmez**: reviewer raporu yine şarttır. Ayrıntı: [plan.md](plan.md).

Kapı komutları işin kaydında `gate_commands` altındadır; tester onları `nightshift gate` ile koşar.

---

## Bir işin yaşam döngüsü

Tipik sıra: `open` → (writer: `beat`, `report`) → (tester: `gate`, `report`) → (reviewer: `report`) → gerekirse `round` → (`approve`) → `close`. Aşağıdaki çıktılar `identity` örnek projesinin kopyalarında gerçekten koşuldu; mutlak yollar `<proje>` ve `<worktree>` ile değiştirildi, uzun çıktı `…` satırıyla kesildi. Kopyada sahiplik dosyası `nightshift layout ownership --write` ile üretildi ve commit'lendi; örnek makinede `pytest` kurulu olmadığı için `test` kapı komutu `git diff --check HEAD~1` olarak değiştirildi (gerçek projede `python -m pytest -q tests` gibi bir komut olur). Bazı çıktılar bilerek bozulmuş bir durumda alındı (eksik rapor, kirli ağaç, kilit düşmesi); metin bunu söyler. İş numaraları örnekten örneğe değişir, çünkü örnekler ayrı kopyalarda koşuldu.

### nightshift open

**Ne yapar.** Yeni bir iş açar: dosyalarının sınıfını ve kapılarını hesaplar, çakışma denetler, kilidi alır, `<proje>-wt/W-xxxx` worktree'sini ve `nightshift/W-xxxx` dalını açar, iş kaydını yazar. Dal, `--base` verilmezse o anki `HEAD`'den açılır. Kurulu `node_modules` ana kopyadan worktree'ye bağlanır (git'e girmez).

**Kim çalıştırır.** Ana oturum ya da insan. Ajanlar çalıştıramaz.

**Söz dizimi.**

```bash
nightshift open --title "<başlık>" --file <dosya|klasör> [--file ...] \
          [--area <alan>] [--risk <sınıf>] [--gate <ad> ...] [--lock <kaynak> ...] \
          [--flow <akış> ...] [--review] [--approval] [--owner <ad>] [--base <ref>] [--id W-xxxx]
```

| Bayrak | Anlamı |
|---|---|
| `--title` | Zorunlu. İş başlığı; kayıt dosya adının da kaynağı |
| `--file` | İşin dosyaları ya da klasörleri (yinelenebilir, en az bir). Depo içinde göreli olmalı; var olan klasör `/` ile biter ve altındaki her dosyayı kapsar |
| `--area` | Sahiplik alanı adı; sınıfı ancak yükseltir |
| `--risk` | Sınıf; dosyalardan hesaplanandan düşük olamaz |
| `--gate` | Kapı adı (yinelenebilir). Verilirse varsayılan listenin yerini alır; varsayılan: alanların `lint` ve `test` komutu olan kapıları |
| `--lock` | Aynı anda tek işin tutabileceği kaynak adı (alanın `locks:` listesine eklenir) |
| `--flow` | İşin teslim ettiği ya da etkilediği akış (yinelenebilir): backend `<feature>.<kavram>.<ad>`, frontend `widgets.<ad>`. `flows` kapısı eklenir; kapanışta akışın tam olması zorunlu olur |
| `--review`, `--approval` | Sınıf istemese de inceleme ya da insan onayını zorunlu kıl |
| `--new-dirs` | Var olmayan bir yol iki ya da daha çok yeni klasör istiyor ve son iki parçası var olan bir yolla aynıysa iş açılmaz (`backend/src/app` yerine `backend/app` gibi yanlış yazım; yazar o dosyaya dokunamaz, plansız iş kayda sonradan yol ekleyemez). Hata o var olan yolları önerir. Yol gerçekten yeniyse bu bayrakla doğrula. Tek yeni klasör (yeni paket), benzeri olmayan yeni ağaç (ör. ilk `deploy/` dosyaları) ve plan görevleri (`take`) denetlenmez. |
| `--owner` | Kayıttaki sahip adı (varsayılan `NIGHTSHIFT_WHO`, o da yoksa `main-session`; `--who` değil) |
| `--base` | Worktree'nin açılacağı ref (varsayılan `HEAD`) |
| `--id` | Kimliği kendin ver (varsayılan: sıradaki numara) |

Son satır, işi incelemeye çağırırken kullanılacak modeli verir: onay, akış ya da `arch/` dosyası varsa `opus`, inceleme isteyen öbür işte `sonnet`, incelemesiz sınıfta `yok`. `nightshift rescope` ve `nightshift show` bu satırı işin bugünkü kaydıyla yeniden verir.

**Örnek.**

```text
$ nightshift open --title "Notlar belgesine giriş ekle" --file docs/notes.md
W-0001 açıldı
  worktree: <proje>-wt/W-0001
  branch: nightshift/W-0001
  risk: C0 (inceleme: False, onay: False)
  kapılar: -
  inceleyici: yok

$ nightshift open --title "Girişte hatalı parola sayacı" --file src/app/features/identity/ --flow identity.identity.login
W-0002 açıldı
  worktree: <proje>-wt/W-0002
  branch: nightshift/W-0002
  risk: C3 (inceleme: True, onay: True)
  kapılar: lint (nightshift layout check), test (git diff --check HEAD~1), flows
  akışlar: identity.identity.login
  inceleyici: opus
```

Aynı dosyaya ikinci iş açılırsa (exit 5):

```text
$ nightshift open --title "Çakışma 2" --file docs/notes.md
nightshift: yol kesişimi, iş açılmadı:
  W-0001: docs/notes.md ↔ docs/notes.md
```

Hiçbir alana girmeyen dosyada uyarı stderr'e yazılır; iş yine açılır, sınıf `?` (en sıkı) olur ve kapı gelmez:

```text
$ nightshift open --title "Alansız" --file Makefile
uyarı: alansız dosya, kapı yok ve sınıf bilinmiyor (.claude/ownership.yaml'a alan ekle; nightshift layout ownership taslak verir): Makefile
W-0003 açıldı
  worktree: <proje>-wt/W-0003
  branch: nightshift/W-0003
  risk: ? (inceleme: True, onay: True)
  kapılar: -
  inceleyici: opus
```

Kapı komutunda `{ids}` ya da `{report}` gibi doldurulmamış yer tutucu varsa uyarı verilir (tester komutu olduğu gibi koşar):

```text
$ nightshift open --title "Giriş" --file src/app/features/identity/
uyarı: kapı komutunda doldurulmamış yer tutucu ({ids}): tester onu olduğu gibi koşar ve ağaçta o adla dosya kalır, kapanış reddedilir. .claude/ownership.yaml'daki komuttan çıkar, sonra nightshift rescope W-0001
W-0001 açıldı
  worktree: <proje>-wt/W-0001
  branch: nightshift/W-0001
  risk: C3 (inceleme: True, onay: True)
  kapılar: lint (nightshift layout check), test (python -m pytest -q {ids})
  inceleyici: opus
```

Reddedilen çağrılar:

```text
$ nightshift open --title x
nightshift: en az bir --file gerekli

$ nightshift open --title y --file /etc/passwd
nightshift: dosya yolu depo içinde göreli olmalı: /etc/passwd

$ nightshift open --title y --file docs/a.md --risk C0 --flow bad
nightshift: geçersiz akış kimliği: bad (backend <feature>.<kavram>.<ad>, ör. identity.identity.register, identity.password.request_reset; frontend widgets.<ad>)

$ nightshift open --title y --file src/app/features/identity/service.py --risk C0
nightshift: --risk C0 dosyaların sınıfından (C3) düşük: sınıf düşürülemez

$ nightshift open --title t --file Makefile
nightshift: Makefile unowned listesinde: nightshift bu dosyada iş açmaz (elle yönetilir)
```

(Hepsi 2 ile çıkar; sonuncusunda `Makefile` sahiplik dosyasının `unowned:` listesine eklenmişti.)

**Çıkış kodları.** 0 açıldı · 1 `--base` ref'i yok (`git rev-parse ... başarısız`) · 2 `--file` yok, yol depo dışında, `--risk` düşük, geçersiz `--flow` ya da `--id` kimliği, dosya `unowned:` listesinde · 5 yol ya da kaynak kilidi kesişimi.

**İlgili.** [nightshift claim](#nightshift-claim), [nightshift close](#nightshift-close), [nightshift area](#nightshift-area), [../execution/feature-implementation.md](../execution/feature-implementation.md).

### nightshift claim

**Ne yapar.** Kilidi düşmüş (`stalled`) ya da kenara alınmış (`blocked`) işi devralır ve `in_progress` yapar. Çakışma yeniden denetlenir. Kenardaki iş engelli bir kullanıcı sorusuydu ise tur sayacı sıfırlanır; süre bütçesi bugünkü bütçeyle yeniden başlar (kenarda geçen saatler sayılmaz). `bagimlilik-bekliyor` engelinde beklenen görevin dalı worktree'ye birleştirilir; beklenen görev düşürüldüyse bağ kalkar.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift claim <W-xxxx> [--why "<neden>"]
```

**Örnek.** Engelli işi devralmak:

```text
$ nightshift block W-0004 karar-celiskisi "Kilitleme eşiği kaç deneme olsun?"
W-0004 engellendi (karar-celiskisi): Kilitleme eşiği kaç deneme olsun?

$ nightshift claim W-0004 --why "eşik 5"
W-0004 devralındı

$ nightshift claim W-0004
nightshift: W-0004 devralınamaz, durum: in_progress
```

Kilidi düşmüş (yaşam sinyali `stale_after_seconds` boyunca gelmemiş) işi devralmak. Ölçmek için örnekte `stale_after_seconds: 1` ayarlanmış ve iki sn beklenmişti:

```text
$ nightshift status
açık iş: 2
  W-0004 [stalled] kilit=yok tur=0 Kilitleme eşiği
  W-0005 [stalled] kilit=yok tur=0 Başka
KESİK W-0004: kilit düşmüş; nightshift claim W-0004
KESİK W-0005: kilit düşmüş; nightshift claim W-0005
kilit düşürüldü: W-0004
kilit düşürüldü: W-0005
engel sayıları: karar-celiskisi=1

$ nightshift beat W-0005
nightshift: W-0005 kilidi yok (düşmüş olabilir); nightshift claim W-0005

$ nightshift claim W-0005
W-0005 devralındı
```

Plan görevinin altında `bagimlilik-bekliyor` ile bekleyen işi devralmak: beklenen görev bitmeden komut reddeder, bitince beklenen görevin dalını worktree'ye birleştirir:

```text
$ nightshift claim W-0002
nightshift: W-0002 hâlâ P1-I01 görevini bekliyor (durum: taken)

$ nightshift claim W-0002
P1-I01 dalı birleştirildi (1 uç)
W-0002 devralındı
```

**Çıkış kodları.** 0 devralındı · 1 durum `stalled`/`blocked` değil, beklenen görev bitmedi · 5 yol kesişimi ya da kilit zaten alınmış ya da bağımlılık dalı birleşmedi.

**İlgili.** [nightshift block](#nightshift-block), [nightshift status](#nightshift-status), [nightshift flag](#nightshift-flag).

### nightshift rescope

**Ne yapar.** Açık işin kaydını bugünkü duruma eşitler. İki biçimi var:

- **Plan görevine bağlı iş:** kapsamı görevin bugünkü dosyalarıyla genişletir (yalnız ekler, çıkarmaz), akış kapısını görevin akışlarına uydurur, kapı komutlarını sahiplik dosyasından yeniler, sınıfı gerekirse yükseltir. Çakışma denetlenir. Görev sonradan akış ya da paket aldıysa (`nightshift plan edit`) iş iptal edilmeden sürer.
- **Plan dışı iş:** kapı komutları ve sınıf `ownership.yaml`'ın bugünkü hâlinden yenilenir. `--file <yol> --why "<neden>"` dosya ekler (yalnız ekler): yazar kapsam dışı bir dosyaya takıldıysa (ör. değişen fonksiyonun eski testi) iş iptal edilmeden sürer. Yol, yol kesişimi ve kaynak kilidi (`locks`) `nightshift open`'daki gibi denetlenir (çakışmada çıkış 5); sınıf gerekirse yükselir, iş yeni alanın kilidini alır. Plan görevine bağlı işte `--file` reddedilir; dosya göreve eklenir.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift rescope <W-xxxx> [--file <yol> ... --why "<neden>"] [--new-dirs]
```

**Örnek.** Plan görevine bağlı iş (görev sonradan `infra/store` aldı):

```text
$ nightshift plan edit P1-F01 --touch infra/store
P1-F01   taken    build features/identity, infra/store Kimlik kaydı ve girişi [W-0002]
  not: görevde açık iş var: nightshift rescope W-0002 iş kaydını görevin yeni hâline getirir
  not: onaylı kapsam genişledi (+infra/store; risk C3 (sensitive)): P1-F01 onaydan çıktı; kullanıcı onaylarsa nightshift plan approve P1 --why "<sözü>" ya da kapanışta nightshift approve W-0002

$ nightshift rescope W-0002
W-0002 kapsamı genişledi: src/app/infra/store/, tests/unit/infra/store/, src/app/infra/__init__.py, tests/unit/infra/__init__.py

$ nightshift rescope W-0002
W-0002: kapsam güncel
```

Plan dışı iş: kapılar ve sınıf yenilenir; `--file` ile dosya eklenir:

```text
$ nightshift rescope W-0001
W-0001: kapılar ve sınıf güncel (dosya eklemek için --file <yol> --why '<neden>')

$ nightshift rescope W-0001 --file src/b.py
nightshift: plan dışı işe dosya eklemek --why "<neden>" ister

$ nightshift rescope W-0001 --file src/b.py --why "a'yı kullanan test"
W-0001 kapsamı genişledi: src/b.py

$ nightshift rescope W-0001 --file migrations/0002.py --why "göç gerekiyor"
  sınıf yükseldi: C3 (inceleme: True, onay: True)
W-0001 kapsamı genişledi: migrations/0002.py
```

Kapı komutu değişirse (burada `.claude/ownership.yaml`'daki `test` komutu değişti) eski tester raporu eski komutladır; `nightshift rescope` bunu söyler ve kapıların yeniden koşulmasını ister:

```text
$ nightshift rescope W-0004
W-0004 kapı komutları: lint: nightshift layout check; test: sleep 30
  kapıları yeniden koştur (eski tester raporu eski komutladır)
```

Olmayan iş `nightshift: iş kaydı yok: W-0009` ile 1 döner.

**Çıkış kodları.** 0 · 1 iş kapalı ya da yok · 5 yeni dosyalar başka işle kesişiyor.

**İlgili.** [plan.md](plan.md) (`nightshift plan edit`), [nightshift close](#nightshift-close).

### nightshift beat

**Ne yapar.** İşin kilidine yaşam sinyali yazar ve süre bütçesini denetler. Ajan her geçişte (writer → tester → reviewer) bir kez çağırır; `stale_after_seconds` boyunca sinyal gelmezse kilit düşer ve iş `stalled` olur.

**Kim çalıştırır.** Ana oturum ve dört ajan.

**Söz dizimi.**

```bash
nightshift beat <W-xxxx>
```

**Örnek.**

```text
$ nightshift beat W-0001
ok

$ nightshift beat W-0005
nightshift: W-0005 kilidi yok (düşmüş olabilir); nightshift claim W-0005

$ nightshift beat W-0004
nightshift: süre bütçesi aşıldı (2026-12-09T21:25:55); dur ve nightshift block ile bildir
```

(Üçüncü çıktıda bütçeyi aşmak için `budget_minutes: 0` verilmişti; parantez içi, bütçenin dolduğu andır.)

**Çıkış kodları.** 0 · 1 kilit yok (`nightshift claim` gerekir) · 4 süre bütçesi (`budget_minutes`) aşıldı: işi `nightshift block <iş> dogrulama-basarisiz "..."` ile kenara al.

**İlgili.** [nightshift block](#nightshift-block), [nightshift claim](#nightshift-claim).

### nightshift round

**Ne yapar.** Reviewer "düzeltilmeli" dediğinde (ya da tester kapısı kırmızı kaldığında) bir düzeltme turu açar: tur sayacını artırır ve durumu `in_progress` yapar. Sayaç `max_rounds` değerini aşarsa tur açmaz, `round_limit` notu yazar ve kullanıcıya sormanı ister.

Güncel commit'te inceleyici hükmü `uygun` ise ve kapanışı insan onayı dışında bir eksik engellemiyorsa tur açmaz (çıkış 2; tur sayacı değişmez): should fix ve nice to have kapanışı engellemez, tur ise yazar, tester ve inceleyiciyi yeniden koşturur. Hükümden sonra insan reddi (`nightshift reject`) geldiyse ya da rapor bayatsa tur açılır. Kullanıcı bulguların yine de düzeltilmesini isterse onun sözüyle `--why` verilir; söz olaya yazılır.

**Kim çalıştırır.** Ana oturum.

**Söz dizimi.**

```bash
nightshift round <W-xxxx> [--why "<kullanıcı sözü>"]
```

**Örnek.**

```text
$ nightshift round W-0002
tur 1/2

$ nightshift round W-0002
tur 2/2

$ nightshift round W-0002
nightshift: tur sınırı aşıldı: 2 tur yapıldı; dur ve kullanıcıya sor
```

Kapalı işte `nightshift: W-0003 kapalı (abandoned); yeni iş aç` der ve 1 döner.

**Çıkış kodları.** 0 · 3 tur sınırı aşıldı (kullanıcıya sor; onaylı plan döngüsünde işi `nightshift block <iş> dogrulama-basarisiz "..."` ile kenara al).

**İlgili.** [nightshift report](#nightshift-report), [nightshift block](#nightshift-block).

### nightshift block

**Ne yapar.** İşi kenara alır: durum `blocked`, `block` alanına durum, soru ve zaman yazılır. Kilit ve dosyalar tutulur; bağımsız işler sürer. Plan görevine bağlı işte görev satırı da senkronlanır.

**Kim çalıştırır.** Ana oturum ve dört ajan (ajan bir soruyla ilerleyemiyorsa yazar ve durur).

**Söz dizimi.**

```bash
nightshift block <W-xxxx> <eksik-baglam|yetki-yok|karar-celiskisi|dogrulama-basarisiz|bagimlilik-bekliyor> "<soru>"
```

**Örnek.**

```text
$ nightshift block W-0004 karar-celiskisi "Kilitleme eşiği kaç deneme olsun?"
W-0004 engellendi (karar-celiskisi): Kilitleme eşiği kaç deneme olsun?

$ nightshift block W-0004 bilinmeyen "x"
nightshift: engel durumu şunlardan biri olmalı: eksik-baglam, yetki-yok, karar-celiskisi, dogrulama-basarisiz, bagimlilik-bekliyor

$ nightshift status
açık iş: 1
  W-0004 [blocked] kilit=var tur=0 Kilitleme eşiği
ENGEL W-0004 (karar-celiskisi): Kilitleme eşiği kaç deneme olsun?
engel sayıları: karar-celiskisi=1
```

Soruyu kullanıcıya aynen ilet; cevap gelince `nightshift claim <iş>` çalıştır.

**Çıkış kodları.** 0 · 2 bilinmeyen engel durumu · 1 iş kapalı.

**İlgili.** [Engel durumları](#engel-durumları), [nightshift claim](#nightshift-claim), [nightshift flag](#nightshift-flag).

### nightshift report

**Ne yapar.** Bir rolün raporunu işe bağlar. Rapor, işin worktree'sindeki bir commit'e bağlanır (`--commit` verilmezse `HEAD`); kapanış raporun commit'inin güncel olmasını ister. Çıktı raporun güncel mi (`güncel`) bayat mı (`BAYAT`) olduğunu ve worktree'deki commit'lenmemiş dosya sayısını söyler.

**Kim çalıştırır.** Her rol yalnız kendi raporunu yazar: writer `--role writer`, tester `--role tester`, reviewer `--role reviewer`. Guard tek `--role` ister ve kısaltmaları (`--r`, `--ver`) reddeder. Deployer yazar rolüyle `--role writer` bağlar; `--verdict` ve `--gate` kullanamaz.

**Söz dizimi.**

```bash
nightshift report <W-xxxx> --role <writer|tester|reviewer> \
            [--gate <ad>=<pass|fail|skip>[:<neden>] ...] [--verdict <uygun|düzeltilmeli>] \
            [--commit <ref>] [--note "<metin>"]
```

| Bayrak | Anlamı |
|---|---|
| `--role` | Zorunlu. `writer`, `tester` ya da `reviewer` |
| `--gate` | Kapı sonucu, yinelenebilir (tester). `fail:` ve `skip:` sonrasına neden yazılır |
| `--verdict` | `uygun` ya da `düzeltilmeli`. Reviewer raporunda zorunlu |
| `--commit` | Raporun bağlandığı commit (varsayılan `HEAD`) |
| `--note` | Serbest metin; yalnız `nightshift show` gösterir (`nightshift digest` göstermez) |

**Örnek.**

```text
$ nightshift report W-0002 --role writer --note "eşik notu eklendi"
rapor bağlandı: writer commit c8eca7f664 (güncel), kirli dosya 1

$ nightshift report W-0002 --role writer --note "eşik notu eklendi"
rapor bağlandı: writer commit e92d8622ef (güncel), kirli dosya 0

$ nightshift report W-0002 --role tester --gate lint=pass --gate test=pass --gate flows=pass --note "kapılar geçti"
rapor bağlandı: tester commit e92d8622ef (güncel), kirli dosya 0

$ nightshift report W-0002 --role reviewer --verdict uygun --note "kapsam içinde"
rapor bağlandı: reviewer commit e92d8622ef (güncel), kirli dosya 0
```

İlk çağrıda writer dosyayı değiştirmiş ama commit'lememişti (`kirli dosya 1`, rapor eski commit'e bağlandı); commit'ten sonra ikinci çağrı yeni commit'e bağlandı. Rapor `HEAD` dışında bir commit'e bağlanırsa `güncel` yerine `BAYAT` yazılır:

```text
$ nightshift report W-0001 --role writer --commit HEAD~1
rapor bağlandı: writer commit 79bb4b799e (BAYAT), kirli dosya 1
```

Reddedilen çağrılar:

```text
$ nightshift report W-0002 --role tester --gate lint=ok
nightshift: kapı biçimi ad=pass|fail|skip[:neden]: lint=ok

$ nightshift report W-0002 --role reviewer
nightshift: reviewer raporu --verdict ister

$ nightshift report W-0002 --role boss
nightshift: rol şunlardan biri olmalı: writer, tester, reviewer

$ nightshift report W-0004 --role writer --commit nope
nightshift: commit bulunamadı: nope

$ nightshift report W-0099 --role writer
nightshift: iş kaydı yok: W-0099
```

Kırmızı bir kapıyı rapora yazmak:

```text
$ nightshift report W-0002 --role tester --gate lint=pass --gate test=fail:kapı-kırmızı --note "bir kapı kırmızı"
rapor bağlandı: tester commit e92d8622ef (güncel), kirli dosya 0
```

(`fail:` ve `skip:` sonrasındaki neden rapora yazılır; kapanış `kapı geçmedi: test (fail)` der.)

**Çıkış kodları.** 0 · 1 commit bulunamadı, iş yok ya da kapalı · 2 rol, hüküm ya da kapı biçimi yanlış; reviewer `--verdict` vermedi.

**İlgili.** [nightshift gate](#nightshift-gate), [nightshift close](#nightshift-close), [../architecture/agents.md](../architecture/agents.md).

### nightshift approve

**Ne yapar.** İşin o anki `HEAD` commit'i için insan onayı yazar. Onay commit'e bağlıdır: sonradan yeni commit gelirse onay bayatlar ve kapanış `insan onayı bayat` der.

**Kim çalıştırır.** Yalnız kullanıcının bu oturumda yazdığı sözle, ana oturum ya da insan. `--why` o sözdür. Ajanlar ve plan döngüsü kendiliğinden onay vermez.

**Söz dizimi.**

```bash
nightshift approve <W-xxxx> [--why "<kullanıcının sözü>"]
```

**Örnek.**

```text
$ nightshift approve W-0002 --why "evet, eşik 5 olsun"
onay yazıldı: W-0002 @ e92d8622ef
```

Onay kapalı işe yazılmaz: `nightshift: W-0003 kapalı (abandoned); yeni iş aç` (exit 1).

**Çıkış kodları.** 0 · 1 iş kapalı ya da worktree yok.

**İlgili.** [nightshift reject](#nightshift-reject), [nightshift close](#nightshift-close), [/nightshift:work](slash.md#nightshiftwork).

### nightshift reject

**Ne yapar.** İnsan reddi yazar: iş `in_progress` olur, son onay/ret olayı `rejected` kalır; kapanış `insan onayı yok (son olay ret)` der. Ardından bulgular writer'a döner. Reddin ardından yeni `nightshift approve` eski reddi geçersiz kılar.

**Kim çalıştırır.** Kullanıcının sözüyle ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift reject <W-xxxx> --why "<neden>"
```

**Örnek.**

```text
$ nightshift reject W-0002 --why "eşik sabit kodlanmış, ayara taşı"
ret yazıldı: W-0002

$ nightshift reject W-0002
usage: nightshift reject [-h] [--who WHO] --why WHY id
nightshift reject: error: the following arguments are required: --why
```

**Çıkış kodları.** 0 · 1 iş kapalı · 2 `--why` yok.

**İlgili.** [nightshift approve](#nightshift-approve), [nightshift round](#nightshift-round).

### nightshift close

**Ne yapar.** Bütün [kapanış kapılarını](#kapanış-kapıları) denetler; geçerse işi `done` yapar, kilidi bırakır, plan görev satırını günceller. Geçmezse hiçbir şeyi değiştirmeden eksikleri listeler.

**Kim çalıştırır.** Ana oturum ya da insan.

**Söz dizimi.**

```bash
nightshift close <W-xxxx> [--merge] [--remove-worktree]
nightshift close <W-xxxx> --abandon --why "<neden gerekmedi>"
```

| Bayrak | Anlamı |
|---|---|
| `--abandon` | Kapıları atlar, işi `abandoned` yapar. Yazar değişiklik yapmadıysa kapanış önerir. Kapalı (`done`, `abandoned`, `cancelled`) işi reddeder: `nightshift: W-xxxx zaten kapalı (<durum>)`, çıkış 1 |
| `--why` | Kapanış gerekçesi (kayda yazılır) |
| `--merge` | `done` ise `nightshift/W-xxxx` dalını ana çalışma dizininin o anki dalına yerelde `--no-ff` birleştirir. Push yok |
| `--remove-worktree` | İşin worktree'sini siler |

`--merge` davranışı: dal ana dala zaten girmişse çıktıda yine `yerelde birleşti` görünür (kayda `zaten birleşmiş` notu düşer); ana dizinde yarım kalmış bir birleştirme varsa dokunulmaz; çakışırsa birleştirme geri alınır, iş yine `done` kalır ve `merge_failed` olayı yazılır (dal durur; sabah raporu sorar). Plan onayı bir dal adı kaydettiyse yalnız o dala birleştirilir. Birleşme başarılıysa türetilen harita dosyaları (`arch/entries.yaml`, `auth.yaml`, `tests.yaml`, `runtime.yaml`, `arch/packages/`) `nightshift layout facts` ile yenilenir ve ayrı bir commit olur. Yenileme olmazsa çıktıya iki satırdan biri eklenir: `türetilen dosyalar yenilenmedi: ana dizinde commit'lenmemiş değişiklik var (nightshift layout facts elle)` (kullanıcının türetilen dosyalarda commit'lenmemiş değişikliği var, nightshift dokunmaz) ya da `türetilen dosyalar yenilenemedi: <son hata satırı>` (`nightshift layout facts` hata verdi); ikisinde de `nightshift layout facts` elle çalıştırılır.

**Örnek.** Eksikli kapanış (kırmızı kapı, flows kapısı raporda yok, rapor ve onay yok), sonra reviewer düzeltilmeli diyince ve insan reddedince:

```text
$ nightshift close W-0002
nightshift: W-0002 kapatılamaz, eksikler:
  - kapı geçmedi: test (fail)
  - kapı geçmedi: flows (raporda yok)
  - reviewer raporu yok
  - insan onayı yok

$ nightshift close W-0002
nightshift: W-0002 kapatılamaz, eksikler:
  - reviewer hükmü: düzeltilmeli
  - insan onayı yok

$ nightshift close W-0002
nightshift: W-0002 kapatılamaz, eksikler:
  - insan onayı yok (son olay ret)
```

Kirli ağaçta, engelli işte ve bayat raporda eksikler:

```text
$ nightshift close W-0001
nightshift: W-0001 kapatılamaz, eksikler:
  - iş engelli: Hangi eşik?
  - çalışma ağacı temiz değil (1 dosya)
  - tester raporu kirli ağaçta alınmış (1 dosya): kapılar commit'i değil o hâli sınadı; temiz ağaçta yeniden koş
  - kapı geçmedi: test (raporda yok)
  - reviewer raporu yok
  - insan onayı yok
```

Kayıt dosyasında var olan satır değişmişse (plan görevi; `src/app/main.py` ortak kayıt dosyasıdır):

```text
$ nightshift close W-0002
nightshift: W-0002 kapatılamaz, eksikler:
  - kayıt dosyasında yalnız ekleme yapılır: src/app/main.py (1 satır değişti/silindi, ilki: '"""Süreç girişleri: hangi yüzeyler hangi süreçte. Küçükken t')
  - tester raporu yok
  - reviewer raporu yok
```

Kapılar geçince:

```text
$ nightshift close W-0002 --merge --remove-worktree
W-0002 done; kilit bırakıldı
  yerelde birleşti: nightshift/W-0002 → main (push yok)
  türetilen dosyalar yenilendi ve commit'lendi: arch/packages/features.identity.yaml
```

Türetilen dosyalar zaten güncelse son satır çıkmaz:

```text
$ nightshift close W-0001 --merge --remove-worktree
W-0001 done; kilit bırakıldı
  yerelde birleşti: nightshift/W-0001 → main (push yok)
```

Plan onayıyla kapanan iş:

```text
$ nightshift close W-0001 --merge --remove-worktree
W-0001 done; kilit bırakıldı (onay: plan P1)
  ertelendi: giriş:identity.identity.register → P1-F01
  ertelendi: giriş:identity.identity.login → P1-F01
  ertelendi: giriş:identity.identity.logout → P1-F02
  yerelde birleşti: nightshift/W-0001 → main (push yok)
```

`ertelendi:` satırı, işin eksiği olan bir giriş ya da dal testinin aynı fazdaki başka bir açık görev tarafından teslim edileceğini söyler. O görev düşürülürse faz bitmiş sayılmaz. `bekletildi:` satırı işin taşımadığı bir akışın girişidir: iş borçlu değildir, yalnız o akışın HTTP durum satırı (F8) üst görev yazana kadar bu kapanışta sayılmamıştır.

Yazar hiçbir şey yapmadıysa:

```text
$ nightshift close W-0001
nightshift: W-0001 kapatılamaz, eksikler:
  - dalda commit yok (yazar değişiklik yapmadı); değişiklik gerekmiyorsa: nightshift close W-0001 --abandon --why "<neden gerekmedi>"
  - tester raporu yok

$ nightshift close W-0003 --abandon --why "değişiklik gerekmedi"
W-0003 abandoned; kilit bırakıldı

$ nightshift close W-0003
nightshift: W-0003 kapatılamaz, eksikler:
  - W-0003 zaten kapalı
```

Birleşmedi mesajı (iş kapanmıştır, dal duruyor):

```text
$ nightshift close W-0004 --merge --remove-worktree
W-0004 done; kilit bırakıldı
  birleşmedi: çakışma: CONFLICT (content): Merge conflict in src/app/features/identity/service.py (iş kapandı; dal nightshift/W-0004 duruyor, sabah raporunda: nightshift digest)
```

(Çıkış kodu yine 0'dır. Bu çıktıda aynı satırı hem iş dalı hem ana dal değiştirmişti.)

**Çıkış kodları.** 0 kapandı (birleşme başarısız olsa da 0, çünkü iş kapandı) · 1 eksik var.

**İlgili.** [Kapanış kapıları](#kapanış-kapıları), [nightshift approve](#nightshift-approve), [nightshift digest](#nightshift-digest), [nightshift archive](#nightshift-archive).

### nightshift cancel

**Ne yapar.** İşi iptal eder: durum `cancelled`, kilit bırakılır, gerekçe kayda yazılır. Worktree `--remove-worktree` verilmezse durur (çıktı yolunu söyler).

**Kim çalıştırır.** **Yalnız insan.** Ajanlar ve `/nightshift:start` döngüsü bu komutu çalıştırmaz; işi bırakmak gerekirse kullanıcıya "iptal için `nightshift cancel <W-xxxx> <not>` yaz" denir. Guard alt ajanlar için komutu engeller.

**Söz dizimi.**

```bash
nightshift cancel <W-xxxx> "<not>" [--remove-worktree]
```

**Örnek.**

```text
$ nightshift cancel W-0005 "vazgeçildi"
W-0005 iptal edildi; kilit bırakıldı; worktree duruyor: <proje>-wt/W-0005

$ nightshift cancel W-0004 "vazgeçildi" --remove-worktree
nightshift: W-0004 zaten kapalı (abandoned)
```

**Çıkış kodları.** 0 · 1 iş zaten kapalı.

**İlgili.** [nightshift close](#nightshift-close) (`--abandon` farkı: iş değişiklik gerektirmediği için kapanır, iptal ise vazgeçilmiştir), [nightshift archive](#nightshift-archive).

---

## Okuma komutları

### nightshift status

**Ne yapar.** Açık işleri, engelleri, kesik işleri ve onay bekleyenleri listeler. Çalışırken kilidi düşmüş `in_progress` işleri `stalled` yapar (`kilit düşürüldü: W-xxxx`); yani salt okuma değildir.

**Kim çalıştırır.** Ana oturum ve dört ajan.

**Söz dizimi.**

```bash
nightshift status [--json]
```

`--json` aşağıdaki anahtarlarla tek nesne verir: `open`, `blocked`, `stalled`, `awaiting_approval`, `dropped`, `block_counts`.

**Örnek.**

```text
$ nightshift status
açık iş: 2
  W-0001 [in_progress] kilit=var tur=0 Notlar belgesine giriş ekle
  W-0002 [in_progress] kilit=var tur=1 Girişte hatalı parola sayacı
ONAY BEKLİYOR W-0002: nightshift approve W-0002 --why "..."

$ nightshift status --json
{
  "open": [
    {
      "id": "W-0001",
      "title": "Notlar belgesine giriş ekle",
      "status": "in_progress",
      "rounds": 0,
      "lock": true,
      "files": [
        "docs/notes.md"
      ]
    },
    {
      "id": "W-0002",
      "title": "Girişte hatalı parola sayacı",
      "status": "in_progress",
      "rounds": 1,
      "lock": true,
      "files": [
        "src/app/features/identity/"
      ]
    }
  ],
  "blocked": [],
  "stalled": [],
  "awaiting_approval": [
    {
      "id": "W-0002",
      "title": "Girişte hatalı parola sayacı",
      "status": "in_progress",
      "rounds": 1,
      "lock": true,
      "files": [
        "src/app/features/identity/"
      ]
    }
  ],
  "dropped": [],
  "block_counts": {}
}
```

Engelli işte (`nightshift block` sonrası) ve kapanmış işlerin ardından:

```text
$ nightshift status
açık iş: 1
  W-0002 [blocked] kilit=var tur=0 P2-L01 Sıfırlama kodu
ENGEL W-0002 (eksik-baglam): Sıfırlama bağlantısı kaç dakika geçerli olsun?
engel sayıları: eksik-baglam=2

$ nightshift status
açık iş: 0
engel sayıları: bagimlilik-bekliyor=1
```

`ONAY BEKLİYOR` satırı, onay zaten yazılmış olsa bile iş kapanana kadar durur (komut onayın HEAD'e yazılıp yazılmadığına bakmaz; yukarıdaki ilk çıktıda `nightshift approve` henüz çağrılmamıştı). Kilidi düşmüş işte `KESİK` ve `kilit düşürüldü` satırları çıkar (örnek [nightshift claim](#nightshift-claim)'de). Satırlar: `ENGEL` (durum ve soru), `KESİK` (kilidi düşmüş, `nightshift claim` önerilir), `ONAY BEKLİYOR`, `kilit düşürüldü`, `engel sayıları` (olay kaydındaki geçmiş toplamı; iş kapansa da düşmez).

**Çıkış kodları.** 0.

**İlgili.** [/nightshift:work](slash.md#nightshiftwork), [nightshift show](#nightshift-show), [nightshift digest](#nightshift-digest).

### nightshift show

**Ne yapar.** Tek işin özetini verir: durum, risk, tur, taban commit'i, dal, worktree, dosyalar, akışlar, kapı komutları, açık engel ve her rolün son raporu. Hiçbir şeyi değiştirmez; arşivdeki işi arşiv satırından kısaca gösterir (`(arşivde)`: durum, commit, risk, hüküm, inceleme sayısı, onay nedeni, base, dal, akışlar).

**Kim çalıştırır.** Ana oturum ve dört ajan. Ajanların ilk adımı `nightshift show <W-xxxx> --for <rol>`: ana oturum görev mesajına yalnız iş kimliğini, isteği ve bulguları yazar; bağlamın geri kalanı iş kaydından gelir.

**Rol bağlamı (`--for writer|tester|reviewer|deployer`).** Proje kökü, worktree, dal, base, plan görevi; yazar ve dağıtım yazarı için kural dosyaları, dosyalar, kapılar, işe bağlı kararlar ve düzeltme turunda kapatılacak bulgular; tester için kapılar; inceleyici için ayrıca kontrol dosyaları, tester raporunun commit'i, inceleyici modeli, önceki incelemenin commit'i ve notu. Kural ve kontrol dosyaları işin dosyalarının düştüğü bütün alanlardandır. Kararlar `arch/decisions.yaml`'dan olduğu gibi alıntılanır: bir kararın `packages` alanındaki paket işin bir dosyasının yolunda geçiyorsa ya da `flows` alanı işin akışıysa (feature öneki de olur) karar işe bağlıdır. Bağı olmayan kararlar "genel kararlar" başlığıyla yine olduğu gibi alıntılanır; `assumption: true` olan satır "varsayım" diye işaretlenir.

**Söz dizimi.**

```bash
nightshift show <W-xxxx> [--for writer|tester|reviewer|deployer]
```

**Örnek.**

```text
$ nightshift show W-0002
W-0002 [in_progress] Girişte hatalı parola sayacı
  risk C3 (inceleme: True, onay: True)  tur 0/2
  base 5dfcd32ea42f514938de529be0da65ebd9caa20f  dal nightshift/W-0002
  worktree <proje>-wt/W-0002
  dosyalar:
    src/app/features/identity/
  akışlar:
    identity.identity.login
  kapı lint: nightshift gate W-0002 lint  (nightshift layout check)
  kapı test: nightshift gate W-0002 test  (git diff --check HEAD~1)
  kapı flows: nightshift layout verify identity.identity.login --base 5dfcd32ea42f514938de529be0da65ebd9caa20f --run
```

Yazarın bağlamı (kararın bağı `packages: ["features/identity"]`):

```text
$ nightshift show W-0002 --for writer
W-0002 [in_progress] Girişte hatalı parola sayacı  (bağlam: writer)
  proje kökü <proje>
  worktree <proje>-wt/W-0002  dal nightshift/W-0002  base 5dfcd32ea42f514938de529be0da65ebd9caa20f
  kural dosyaları: .claude/rules/backend.md
  dosyalar: src/app/features/identity/
  akışlar: identity.identity.login
  kapı lint: nightshift gate W-0002 lint
  kapı test: nightshift gate W-0002 test
  kapı flows: nightshift gate W-0002 flows
  ilgili kararlar (arch/decisions.yaml, olduğu gibi; aktarma, kaydı uygula):
    - Kilitleme: beş hatalı denemeden sonra 15 dakika  (neden: kaba kuvvet)
  genel kararlar (paket ya da akış bağı yok; işine dokunanı uygula):
    - Kiracı modeli: tek kiracılı  (neden: tek şirket)
```

Engelli ve rapor bağlanmış bir plan görevi işinde açık engel ve son raporlar da yazılır (dosya listesi `…` ile kesildi):

```text
$ nightshift show W-0002
W-0002 [blocked] P2-L01 Sıfırlama kodu
  risk C3 (inceleme: True, onay: True)  tur 0/2  görev P2-L01
  base e4b15b5646fda0abd6f1d5320ab02d72a805c97c  dal nightshift/W-0002
  worktree <proje>-wt/W-0002
  dosyalar:
    src/app/lib/passwords/
    tests/unit/lib/passwords/
…
  kapı lint: nightshift gate W-0002 lint  (nightshift layout check)
  kapı test: nightshift gate W-0002 test  (git diff --check HEAD~1)
  engel (eksik-baglam): Sıfırlama bağlantısı kaç dakika geçerli olsun?
  son writer raporu (2026-12-09T21:34:36) commit 7c41d2e9a0: kod yazıldı
```

Kapalı iş de gösterilir (durum köşeli parantezde; tester/reviewer/writer son raporları dahil); arşivdeki ve olmayan iş:

```text
$ nightshift show W-0001
W-0001 [done] P1-F01 Kütüphane  (arşivde)
  done, commit 8e1b3cfc32, risk C0, hüküm uygun, inceleme 1, onay: gerekmedi
  base fba56d82dbb16153b6064baad9d1d7a2e561b931  dal nightshift/W-0001  kapandı 2026-12-12T23:00:04
    akış library.library.browse

$ nightshift show W-0009
nightshift: iş kaydı yok: W-0009

$ nightshift show abc
nightshift: geçersiz iş kimliği: abc
```

**Çıkış kodları.** 0 · 1 kayıt yok ya da iş arşivde · 2 kimlik biçimi yanlış.

**İlgili.** [nightshift status](#nightshift-status), [nightshift gate](#nightshift-gate).

### nightshift gate

**Ne yapar.** İş kaydındaki kapı komutunu (`lint`, `test`) işin worktree'sinde süre sınırıyla koşar. Komut `gate_timeout_minutes` (varsayılan 20 dk) içinde bitmezse süreç grubuyla öldürülür ve kapı `süre aşıldı` ile düşer. Çıktı olduğu gibi akar. Sonuç kaydedilmez; kaydı tester `nightshift report --gate` ile yazar. `nightshift gate W-xxxx flows` işin akışlarıyla `nightshift layout verify <akışlar> --base <base> --run` koşar; kapı süre sınırı uygulanmaz, her dalın kendi sınırı vardır; ek argüman almaz (çıkış 2).

**Kim çalıştırır.** Tester (kapıları böyle koşar), writer ve reviewer (bir testi doğrulamak için), ana oturum. Yorumlayıcıyı ya da `pytest`'i doğrudan çağırmak yerine bunu kullan: iş kaydındaki ortamla koşar.

**Söz dizimi.**

```bash
nightshift gate <W-xxxx> <lint|test> [-- <komutun sonuna eklenecek argümanlar>]
```

**Örnek.**

```text
$ nightshift gate W-0002 lint
nightshift gate lint: nightshift layout check  (süre sınırı 20 dk)
layout: 0 hata, 0 uyarı
nightshift gate lint: çıkış 0, 0 sn

$ nightshift gate W-0002 test
nightshift gate test: git diff --check HEAD~1  (süre sınırı 20 dk)
nightshift gate test: çıkış 0, 0 sn

$ nightshift gate W-0002 test -- src/app/features/identity
nightshift gate test: git diff --check HEAD~1 src/app/features/identity  (süre sınırı 20 dk)
nightshift gate test: çıkış 0, 0 sn
```

`--` sonrası argümanlar kapı komutunun sonuna olduğu gibi eklenir; gerçek bir projede bu, `python -m pytest -q tests` komutuna `-- tests/unit/features/identity` gibi bir yol vermek demektir (komut satırında görünür).

Kapı kırmızıysa komutun çıktısı akar ve komutun çıkış kodu dönülür (burada `git diff --check` satır sonunda boşluk buldu):

```text
$ nightshift gate W-0002 test
nightshift gate test: git diff --check HEAD~1  (süre sınırı 20 dk)
src/app/features/identity/service.py:20: trailing whitespace.
+    # Hatalı parola sayacı eşiği: 5 deneme 
nightshift gate test: çıkış 2, 0 sn
```

Komutun yorumlayıcısı yoksa kabuk 127 döner:

```text
$ nightshift gate W-0002 test
nightshift gate test: python -m pytest -q tests  (süre sınırı 20 dk)
/bin/sh: python: command not found
nightshift gate test: çıkış 127, 0 sn
```

Süre sınırı aşılırsa süreç grubu öldürülür ve komut 124 döner (burada `gate_timeout_minutes: 0.02` ve `sleep 30` komutuyla denendi):

```text
$ nightshift gate W-0004 test
nightshift gate test: sleep 30  (süre sınırı 0.02 dk)
nightshift gate: test süre sınırını aştı (0.02 dk; komut ve alt süreçleri durduruldu). Rapor: --gate test=fail:süre aşıldı (0.02 dk). Sınır .claude/ownership.yaml gate_timeout_minutes
```

Reddedilen çağrılar (hepsi 1 ile çıkar):

```text
$ nightshift gate W-0001 test
nightshift: W-0001 kaydında 'test' kapı komutu yok (kapılar: -)

$ nightshift gate W-0002 nope
nightshift: W-0002 kaydında 'nope' kapı komutu yok (kapılar: lint, test)

$ nightshift gate W-0001 flows
nightshift: W-0001 kaydında akış ya da base yok: flows kapısı yok
```

**Çıkış kodları.** Komutun çıkış kodu · 124 süre sınırı aşıldı (rapora `--gate test=fail:süre aşıldı (20 dk)` yaz) · 1 kayıtta o kapı yok ya da worktree yok.

**İlgili.** [nightshift report](#nightshift-report), [../architecture/agents.md](../architecture/agents.md).

### nightshift scope

**Ne yapar.** Değişen dosyaların işin `files` listesi içinde kalıp kalmadığına bakar. Kimlik verilmezse dal adından, çalışma klasörü adından ya da kaydın `branch` alanından bulunur (CI'da `GITHUB_HEAD_REF` de okunur). `.claude/work/` altı sayılmaz.

**Kim çalıştırır.** Ana oturum ve dört ajan; CI adımı olarak da kullanılır.

**Söz dizimi.**

```bash
nightshift scope [<W-xxxx>] [--base <ref>]
```

**Örnek.**

```text
$ nightshift scope W-0002
W-0002: değişen dosyaların hepsi iş kaydı kapsamında

$ nightshift scope W-0004
W-0004: iş kaydı dışında 2 dosya:
  README.md
  docs_x.md
```

Kapsam dışı dosyalar stderr'e yazılır. Kimlik verilmeden ana dalda çağrılırsa iş bulunamaz; geçersiz `--base` git hatasıyla 1 döner:

```text
$ nightshift scope
nightshift: 'main' dalının iş kaydı yok: nightshift open ile iş açın ya da kaydın `branch` alanına bu dalı yazın

$ nightshift scope W-0004 --base nope
nightshift: git diff --name-only --no-renames nope HEAD başarısız: fatal: ambiguous argument 'nope': unknown revision or path not in the working tree.
Use '--' to separate paths from revisions, like this:
'git <command> [<revision>...] -- [<file>...]'
```

İş worktree'sinden kimliksiz çağrılırsa kimlik dizin adından (`W-0004`) bulunur ve çıktı aynıdır.

**Çıkış kodları.** 0 kapsam içinde · 1 kapsam dışı dosya var, dalın iş kaydı yok ya da `--base` geçersiz · 2 kayıtta taban commit'i yok ve `--base` verilmedi.

**İlgili.** [nightshift close](#nightshift-close) (kapsam kapısı), [nightshift rescope](#nightshift-rescope).

### nightshift unowned

**Ne yapar.** Git'te izlenen ama hiçbir alana girmeyen ve `unowned:` listesinde de bildirilmemiş dosyaları listeler (en çok `--limit`, varsayılan 50). Dosyalar stderr'e yazılır.

**Kim çalıştırır.** Ana oturum, writer (guard'a göre); tester, reviewer ve deployer çalıştıramaz.

**Söz dizimi.**

```bash
nightshift unowned [--limit <n>]
```

**Örnek.**

```text
$ nightshift unowned
her izlenen dosya bir alanda ya da unowned listesinde

$ nightshift unowned
2 dosya ne alanda ne de unowned listesinde:
Makefile
notlar.txt

$ nightshift unowned --limit 1
2 dosya ne alanda ne de unowned listesinde:
Makefile
```

Sahipsiz dosya varsa komut 1 ile çıkar (liste stderr'e yazılır). `--limit` yalnız yazılan dosya sayısını sınırlar; başlıktaki sayı toplamdır. Çözüm: dosyayı `.claude/ownership.yaml`'da bir alana ya da `unowned:` listesine ekle ([../concepts.md](../concepts.md)).

**Çıkış kodları.** 0 · 1 sahipsiz dosya var.

**İlgili.** [nightshift area](#nightshift-area), [layout.md](layout.md) (`nightshift layout ownership`).

### nightshift area

**Ne yapar.** Verilen yolları sahiplik alanlarına, kural dosyasına ve risk sınıfına çözer; JSON basar. Var olan klasör `/` ile ele alınır, içindeki dar alanlar da hesaba girer (`nightshift open` ile aynı hesap). Hiçbir alana girmeyen ya da sınıfsız bir alandaki yol varsa `risk` `null` olur: etki hesaplanamaz, düşük sayma.

**Kim çalıştırır.** Ana oturum ve dört ajan. `/nightshift:start` işi açmadan önce çalıştırır.

**Söz dizimi.**

```bash
nightshift area <yol> [<yol> ...]
```

**Örnek.**

```text
$ nightshift area docs/notes.md src/app/features/identity/service.py
{
  "areas": {
    "docs": {
      "paths": [
        "docs/notes.md"
      ],
      "rules": ".claude/rules/project.md",
      "checks": [],
      "risk": "C0"
    },
    "sensitive": {
      "paths": [
        "src/app/features/identity/service.py"
      ],
      "rules": ".claude/rules/project.md",
      "checks": [],
      "risk": "C3"
    }
  },
  "unowned": [],
  "risk": "C3",
  "requires": {
    "review": true,
    "approval": true
  },
  "split": true
}
```

`split: true` birden çok alana düşüldüğünü söyler: yollar ayrık alt işlere bölünür, her alt iş tek alanın dosyalarını alır. Akış dosyası (`arch/flows/...`) bölme sayılmaz, onu teslim eden kodla aynı işte kalır; birden çok alan varken `split: false` ise çıktıdaki `area` en sıkı alandır ve `nightshift open --area`'ya verilir (sınıf ve onay bütün alanlardan gelir). Sahipsiz bir dosyada `risk` `null` olur:

```text
$ nightshift area Makefile
{
  "areas": {},
  "unowned": [
    "Makefile"
  ],
  "risk": null,
  "requires": {
    "review": true,
    "approval": true
  },
  "split": false
}
```

Depo dışı yol ve yolsuz çağrı 2 ile çıkar:

```text
$ nightshift area ../x
nightshift: dosya yolu depo içinde göreli olmalı: ../x

$ nightshift area
usage: nightshift area [-h] [--who WHO] paths [paths ...]
nightshift area: error: the following arguments are required: paths
```

**Çıkış kodları.** 0 · 2 yol depo dışında.

**İlgili.** [nightshift open](#nightshift-open), [/nightshift:start](slash.md#nightshiftstart).

---

## Plan yürütme

Bu komutlar `.claude/plan/` altındaki fazlı planla çalışır; plan yoksa `plan yok: önce nightshift plan init` der. Planın kendisi ([nightshift plan](#nightshift-plan)) [plan.md](plan.md)'de anlatılır.

### nightshift next

**Ne yapar.** Etkin fazda şimdi aynı anda başlatılabilecek görevleri ve bekleyenleri listeler. Bakım şeridinin (`M`) onaylı görevleri faz görevlerinden sonra gelir. Beş küme: `başlatılabilir (aynı anda)`, `devam ettirilebilir` (beklediği görev bitti: `nightshift claim`), `sürüyor`, `bekliyor` (nedenleriyle: katman sırası, `after`, paket meşgul, dosya çakışması, onaysız görev), `onay bekleyen öneri`. Kilidi düşmüş işleri önce `stalled` yapar. Hiçbir iş kalmadıysa ve faz bittiyse `faz geçişi: nightshift plan advance` önerir.

**Kim çalıştırır.** Ana oturum ve dört ajan.

**Söz dizimi.**

```bash
nightshift next [<faz>] [--json]
```

**Örnek.**

```text
$ nightshift next
başlatılabilir (aynı anda):
  P1-L01   todo     build lib/passwords              Parola özeti kütüphanesi
bekliyor:
  P1-F01   katman sırası: alt katman bitmedi (P1-L01)
  P1-F02   katman sırası: alt katman bitmedi (P1-L01); after: P1-F01
```

Görev alındıktan sonra (`nightshift take`) `sürüyor` kümesi görünür:

```text
$ nightshift next
sürüyor:
  P1-L01   taken W-0001
bekliyor:
  P1-F01   katman sırası: alt katman bitmedi (P1-L01)
  P1-F02   katman sırası: alt katman bitmedi (P1-L01); after: P1-F01
```

Alt katman bitince sıradaki görev başlatılabilir olur; aynı pakete ikinci görev, birincisi bitene kadar `aynı turda ... aynı paket` ya da `paket meşgul` nedeniyle bekler:

```text
$ nightshift next
başlatılabilir (aynı anda):
  P1-F01   todo     build features/identity          Kimlik kaydı ve girişi
bekliyor:
  P1-F02   after: P1-F01; aynı turda P1-F01 ile aynı paket: features/identity
```

Bir iş `nightshift flag` ile başka görevi bekliyorsa (`P1-I01` önerisi onaylanmamışken ve onaylandıktan sonra):

```text
$ nightshift next
sürüyor:
  P1-F01   waiting W-0002 → P1-I01
bekliyor:
  P1-F02   after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
onay bekleyen öneri:
  P1-I01   onay bekliyor (from P1-F01)

$ nightshift next
başlatılabilir (aynı anda):
  P1-I01   todo     build infra/store                kullanıcı tablosuna son_giris alanı gerekiyor
sürüyor:
  P1-F01   waiting W-0002 → P1-I01
bekliyor:
  P1-F02   katman sırası: alt katman bitmedi (P1-I01); after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
```

Beklenen görevin işi bitince:

```text
$ nightshift next
devam ettirilebilir (beklediği görev bitti):
  P1-F01   P1-I01 bitti: nightshift claim W-0002 (bağımlılık dalı birleşir), sonra writer
bekliyor:
  P1-F02   after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
```

Faz bitince, ya da faz henüz onaylanmamışken:

```text
$ nightshift next
dağıtılacak görev yok
faz geçişi: nightshift plan advance (biten: P1; sıradaki: P2 onaylı)

$ nightshift next
dağıtılacak görev yok
faz geçişi: nightshift plan advance (biten: P1; sıradaki: yok ya da onaysız, geçişten sonra dur)

$ nightshift next
dağıtılacak görev yok
sıradaki faz P1 onaylı değil: dur, nightshift digest ile rapor ver
```

(Üçüncü çıktı, ilk fazı henüz onaylanmamış bir planda alınmıştır.) Plan yoksa:

```text
$ nightshift next
nightshift: plan yok: önce nightshift plan init
```

`--json` her küme için `id`, `touches`, `title`, `why` alanlarını verir:

```text
$ nightshift next --json
{
  "ready": [
    {
      "id": "P1-L01",
      "touches": [
        "lib/passwords"
      ],
      "title": "Parola özeti kütüphanesi",
      "why": []
    }
  ],
  "resume": [],
  "waiting": [
    {
      "id": "P1-F01",
      "touches": [
        "features/identity"
      ],
      "title": "Kimlik kaydı ve girişi",
      "why": [
        "katman sırası: alt katman bitmedi (P1-L01)"
      ]
    },
    …
  ],
  "proposed": [],
  "running": []
}
```

**Çıkış kodları.** 0 · 1 plan yok.

**İlgili.** [nightshift take](#nightshift-take), [nightshift claim](#nightshift-claim), [plan.md](plan.md), [../execution/overnight.md](../execution/overnight.md).

### nightshift take

**Ne yapar.** Bir plan görevini işe çevirir: görevin dosyalarından ve sınıfından iş kaydını açar (`nightshift open` ile aynı hesap; `arch` türü görev onay ister), worktree'yi kurar, daha önce biten alt katman görevlerinin dallarını worktree'ye birleştirir, görevi `taken` yapar. Görev kartı: `nightshift plan show <görev>`.

Reddedilir: faz aktif değilse, görev `todo`/`failed` değilse, `nightshift next` o görevi başlatılabilir saymıyorsa (katman sırası, `after`, paket meşgul, onaydan sonra eklenmiş, birleşmemiş önceki iş). Bağımlılık dalı çakışırsa iş `abandoned` yapılır ve komut 5 döner.

**Kim çalıştırır.** Ana oturum.

**Söz dizimi.**

```bash
nightshift take <P1-F01>
```

**Örnek.**

```text
$ nightshift take P1-L01
W-0001 açıldı
  worktree: <proje>-wt/W-0001
  branch: nightshift/W-0001
  risk: C3 (inceleme: True, onay: True)
  kapılar: lint (nightshift layout check), test (git diff --check HEAD~1)
  inceleyici: opus
  kart: nightshift plan show P1-L01
```

Reddedilen çağrılar:

```text
$ nightshift take P1-L01
nightshift: P1-L01 alınamaz, durum: taken

$ nightshift take P1-F01
nightshift: P1-F01 şimdi başlatılamaz:
  katman sırası: alt katman bitmedi (P1-L01)

$ nightshift take P9-F01
nightshift: faz yok: P9

$ nightshift take P1-L01
nightshift: P1 aktif değil (durum planned): nightshift plan phase P1 --activate
```

(İlk üçü exit 1, 5, 1; sonuncusu faz henüz etkinleştirilmemişken, exit 1.) Başlatılan işin kaydı [Kayıtlar nerede](#kayıtlar-nerede) bölümündeki örnektir (`shared` ve `task` alanları).

**Çıkış kodları.** 0 · 1 faz aktif değil ya da görev alınamaz · 5 görev şimdi başlatılamaz ya da bağımlılık dalı birleşmedi (aynı görevi tekrar alma, `nightshift next`'e dön).

**İlgili.** [nightshift next](#nightshift-next), [nightshift open](#nightshift-open), [plan.md](plan.md).

### nightshift flag

**Ne yapar.** İş, kendi paketinin dışında bir değişikliğe ihtiyaç duyduğunda çağrılır. Hedefe göre bir öneri görevi açar ya da var olan göreve bağlanır ve işi `bagimlilik-bekliyor` ile bekletir (iş kilidini ve dosyalarını tutar, ama aynı dosyalar için kesişim sayılmaz). Öneri görevi `proposed` durumundadır: kullanıcı `nightshift plan approve <görev> --why ...` ile onaylayana kadar başlamaz; onaylı plan gece yürütülürken sorulmaz, iş bekler ve sabah raporuna (`nightshift digest`) girer. Düzeltme bitince `nightshift next` "devam ettirilebilir" der, `nightshift claim` dalı birleştirir.

Hedef biçimleri: `katman/paket` (ör. `infra/store`; üst katman hedefi reddedilir), akış kimliği (`<feature>.<kavram>.<ad>`) ya da bekleyeceğin görev (`P1-U04`; aynı pakette birden çok görev varsa). `--backlog` ile iş bekletilmez; bulgu fazsız `.claude/plan/backlog.yaml`'a yazılır (reviewer'ın mimari borç ve risk bulguları böyle gelir); bunun için plan gerekmez, `nightshift plan init` birikimi korur. Birikim notu `--topic` (kısa kebab konu anahtarı) ve `--severity` (`security`, `data`, `ops`, `quality`) ister. Aynı paket ve konu anahtarı varsa yeni madde açılmaz: işler ve tekrar sayısı güncellenir, daha ağır önem maddeyi yükseltir (kurallar: [nightshift plan triage](plan.md#nightshift-plan-triage)). Yeni madde açılırken aynı paketteki başka konular listelenir. `--topic` ve `--severity` `--backlog` olmadan reddedilir. Liste ve karar: [nightshift plan backlog](plan.md#nightshift-plan-backlog), [nightshift plan triage](plan.md#nightshift-plan-triage).

**Kim çalıştırır.** Writer ve deployer (iş bekletir), reviewer (yalnız `--backlog`), ana oturum. Tester çalıştıramaz: kırmızı kapıyı raporlar. İş plan görevine bağlı değilse `nightshift block` kullanılır.

**Söz dizimi.**

```bash
nightshift flag <W-xxxx> <katman/paket|akış|görev> "<neden>" [--backlog --topic <konu> --severity <security|data|ops|quality>]
```

**Örnek.**

```text
$ nightshift flag W-0002 infra/store "kullanıcı tablosuna son_giris alanı gerekiyor"
P1-I01 önerildi (proposed); W-0002 bekliyor.
  ana oturum: kullanıcı onaylarsa nightshift plan approve P1-I01 --why "<kullanıcının sözü>"; onaylı plan gece yürütülüyorsa sorma, iş bekler ve sabah raporuna (nightshift digest) girer

$ nightshift status
açık iş: 1
  W-0002 [blocked] kilit=var tur=0 P1-F01 Kimlik kaydı ve girişi
ENGEL W-0002 (bagimlilik-bekliyor): P1-I01: kullanıcı tablosuna son_giris alanı gerekiyor
engel sayıları: bagimlilik-bekliyor=1

$ nightshift flag W-0002 lib/passwords "ileride parola politikası eklenebilir" --backlog --topic password-policy --severity quality
birikime yazıldı: B1 lib/passwords password-policy (quality) — ileride parola politikası eklenebilir

$ nightshift flag W-0005 lib/passwords "parola politikası yok" --backlog --topic password-policy --severity quality
birikimde zaten vardı: B1 (2 iş, durum open; tekrar) — ileride parola politikası eklenebilir

$ nightshift flag W-0002 nope "x"
nightshift: hedef katman/paket ya da akış olmalı: nope
```

Kullanıcı öneriyi onaylayınca görev başlatılabilir olur (`nightshift plan approve` [plan.md](plan.md)'de):

```text
$ nightshift plan approve P1-I01 --why "tabloya alan eklensin"
P1-I01 todo
  not: risk C3 (sensitive); bu onay görevi başlatır, kapanışta ayrıca insan onayı ister (nightshift approve <W-xxxx>)
```

**Çıkış kodları.** 0 · 1 iş plan görevine bağlı değil ya da kapalı, hedef beklenemez (karşılıklı kilit) · 2 hedef katman/paket ya da akış değil.

**İlgili.** [nightshift block](#nightshift-block), [nightshift claim](#nightshift-claim), [plan.md](plan.md).

### nightshift digest

**Ne yapar.** Sabah raporu: plan tablosu; belirli süredeki biten işler (birleşme durumu ve onay türüyle: `birleşti → main`, `birleşti (elle)`, `BİRLEŞMEDİ: ...`, `onay: plan P1`); kesik işler (yaşam sinyali kesilmiş); açık işler; kenara alınanlar ve soruları; devam ettirilebilir ve bekleyen görevler; onay bekleyen öneriler; sıradaki faz; karar bekleyen birikim maddeleri (önem ve tekrar sırasıyla ilk beşi; `security` ve `data` maddeleri ayrıca kararlar listesine girer). Sonunda kullanıcıdan beklenen kararlar tek numaralı listede. Yalnız okur.

Süre penceresi: `--hours` verilirse o kadar saat; verilmezse son plan onayından ya da faz açılışından beri, en az 24 saat. Birleşemeyen iş (`BİRLEŞMEDİ`) çözülene kadar yeni görev alınmaz; rapor bunu `senden beklenen` listesine yazar.

**Kim çalıştırır.** Ana oturum, writer (guard'a göre); tester, reviewer ve deployer çalıştıramaz.

**Söz dizimi.**

```bash
nightshift digest [--hours <n>]
```

**Örnek.** Bir iş kenarda beklerken:

```text
$ nightshift digest
plan:
  P1   active   Kimlik — Kişi kayıt olur, girer ve çıkar
       lib, infra: 1/2 · features: 0/2 · çıkış akışı 0/2
       done 1, proposed 1, todo 1, waiting 1
  P2   planned  Parola sıfırlama — Kişi unuttuğu parolayı yeniler
       görev yok
biten işler (son plan onayından ya da 24 saatten beri):
  W-0001 P1-L01   birleşti → main; onay: plan P1  P1-L01 Parola özeti kütüphanesi
kenara alınan işler:
  W-0002 P1-F01   (bagimlilik-bekliyor): P1-I01: kullanıcı tablosuna son_giris alanı gerekiyor
bekleyen görevler:
  P1-F02   after: P1-F01; paket meşgul: features/identity (P1-F01 W-0002)
onay bekleyen öneriler:
  P1-I01   kullanıcı tablosuna son_giris alanı gerekiyor (onay bekliyor (from P1-F01))
sıradaki faz: P2 Parola sıfırlama (onaylı değil)
senden beklenen:
  1. P1-I01 önerisi: kullanıcı tablosuna son_giris alanı gerekiyor — onaylarsan nightshift plan approve P1-I01
  2. P2 planı: gözden geçir ve onayla (nightshift plan check P2)
```

Faz bitmiş ama bir dal birleşememişken (iş kapanmıştır, dal durur; çözülene kadar yeni görev alınmaz):

```text
$ nightshift digest
plan:
  P1   done     Kimlik — Kişi kayıt olur, girer ve çıkar
       lib, infra: 3/3 · features: 1/1 · çıkış akışı 2/2
       done 4
  P2   planned  Parola sıfırlama — Kişi unuttuğu parolayı yeniler
       görev yok
biten işler (son plan onayından ya da 24 saatten beri):
  W-0001 P1-L01   birleşti → main; onay: plan P1  P1-L01 Parola özeti kütüphanesi
  W-0002 P1-F01   birleşti → main  P1-F01 Kimlik kaydı ve girişi
  W-0003 P1-I01   birleşti → main  P1-I01 kullanıcı tablosuna son_giris alanı gerekiyor
  W-0004 P1-F02   BİRLEŞMEDİ: yerel birleştirme olmadı: çakışma: CONFLICT (content): Merge conflict in src/app/features/identity/service.py  P1-F02 Çıkış akışı
sıradaki faz: P2 Parola sıfırlama (onaylı değil)
senden beklenen:
  1. W-0004 dalı nightshift/W-0004 birleşmedi (yerel birleştirme olmadı: çakışma: CONFLICT (content): Merge conflict in src/app/features/identity/service.py): sen birleştir ya da benden çözmemi iste; çözülene kadar yeni görev alınmaz
  2. P2 planı: gözden geçir ve onayla (nightshift plan check P2)
```

Plan yoksa ya da beklenen karar kalmadıysa:

```text
$ nightshift digest
senden beklenen: yok
```

(Plan arşive taşındıktan sonra biten faz tek satırdır: `P1   done     Kimlik  (4 görev, archive/P1.yaml)`; `--hours 1` ile pencere bir saate iner.)

**Çıkış kodları.** 0.

**İlgili.** [../execution/overnight.md](../execution/overnight.md), [/nightshift:start](slash.md#nightshiftstart).

### nightshift archive

**Ne yapar.** Biten fazları `.claude/plan/archive/` altına (önce `nightshift plan advance` ile aynı birikim kapısı: karar bekleyen `security` ya da `data` maddesi varken çıkış 3 ve hiçbir şey, kapanmış işler de, taşınmaz; sonra aynı ortam kapısı (`tests.env`: up, migrate, down) ve faz çıkış testleri koşar: kalan ya da kabul edilmemiş atlanan test varsa çıkış 3 ve hiçbir şey taşınmaz; fazın dalları ana dala girmemişse testler fazın kodu olmadan koşmaz: onaylı fazda `archive` reddeder ve `nightshift plan advance`'i gösterir (birleştirir ve testleri koşar), elle yürütülen fazda birleştirme kullanıcının kararıdır, faz arşivlenir ve testlerin koşulmadığı, yani kapının atlandığı uyarıyla söylenir), kapanmış iş kayıtlarını (`done`, `abandoned`, `cancelled`) olaylarıyla birlikte taşır: faz görevinin işi `.claude/work/archive/<faz>.jsonl`'a, bakım şeridinin ve plansız iş `.claude/work/archive/<yıl>.jsonl`'a. Arşivlenen faz için `.claude/plan/archive/<faz>.summary.md` yazılır (git'te kalır): iş başına tek satır (iptal edilip yeniden alınan görevin her işi ayrı), görev, iş, durum, commit, risk, son inceleme hükmü, inceleme sayısı ve onay nedeni (onay gerekmediyse `gerekmedi`, plan onayıyla kapandıysa `plan P1`, bitmemiş işte `-`); özet işler arşive geçtikçe yenilenir. Şeridin işi `--merge`'siz kapandıysa dalı arşivde de durur ve söylenir (fazdaki gibi `advance` birleştirmez). Hiçbir şey silinmez, tam geçmiş git'tedir. Canlı bir planın görevine bağlı iş arşivlenmez. Arşivlenen işin dalı ana dala birleşmişse (ve worktree'si temizse) silinir; birleşmemiş ya da kirli worktree'li dal durur ve söylenir.

**Kim çalıştırır.** Ana oturum.

**Söz dizimi.**

```bash
nightshift archive [--days <n>]
```

`--days` yalnız bu kadar gün önce kapanmış işleri taşır (varsayılan 0: hepsi).

**Örnek.**

```text
$ nightshift archive --days 1
arşivlenen faz: -; arşivlenen iş: 0

$ nightshift archive
arşivlenen faz: -; arşivlenen iş: 4 (W-0001 … W-0005)
silinen dal (ana dala birleşmiş): 4
```

Plan fazı bitmişse faz da taşınır; birleşmemiş dal durur ve söylenir:

```text
$ nightshift archive
arşivlenen faz: P1; arşivlenen iş: 4 (W-0001 … W-0004)
silinen dal (ana dala birleşmiş): 3
duran dal (birleşmemiş ya da worktree'si kirli; elle bak): nightshift/W-0004
```

Arşivlenmiş işi `nightshift show` arşiv satırından gösterir (`(arşivde)`, özet satırı, base, dal, akışlar); onu değiştiren komutlar `arşivde (.claude/work/archive/); kapanmış iş değiştirilemez` der.

**Çıkış kodları.** 0.

**İlgili.** [nightshift plan advance](plan.md#nightshift-plan-advance), [nightshift close](#nightshift-close).

---

## Başka belgede anlatılanlar

Bu beş komut `nightshift` içinden çağrılır ama kendi betiği ve belgesi vardır. Hepsi `--who` bayrağını alt komuttan sonra kabul eder (`nightshift plan --who x show P1`; `nightshift --who x plan` hata verir); argümanlar betiğe aynen geçer.

### nightshift layout

Mimari standardı (`arch/`) denetleyen, harita okuyan ve iskelet açan komut ailesi: `check`, `scaffold`, `anchor`, `verify`, `flow`, `audit`, `plan`, `impact`, `ownership`, `baseline`, `init`, `facts`, `packages`, `review`, `reviews`, `flow-diff`, `flows-migrate`, `deploy`, `deploy-init`, `draft`, `api`, `find`, `errors`, `system`. İş worktree'sinden çağrılırsa o ağaç denetlenir (yazarın değişiklikleri oradadır), değilse proje kökü. Hepsi [layout.md](layout.md)'de.

### nightshift plan

Fazlar ve görevler: `(boş)`, `tasks`, `show`, `check`, `init`, `phase`, `add`, `edit`, `approve`, `drop`, `advance`. Yürütme komutları (`nightshift next`, `take`, `flag`, `digest`, `archive`) bu belgede, planın yapısı [plan.md](plan.md)'de.

### nightshift discover

Kodu olan ama `arch/` klasörü olmayan projeyi nightshift'e bağlayan keşif: `run`, `root`, `questions`, `answer`, `group`, `files`, `report`, `finalize`, `clean`. Betik LLM çağırmaz; yalnız açık soruları kullanıcıya bırakır. [discover.md](discover.md).

### nightshift issue

nightshift'in kendi eksiğini, çelişkisini ya da hatasını nightshift deposuna taşıyan taslak, gösterim ve gönderim akışı: `draft`, `show`, `send`, `list`, `drop`. Göndermek her zaman kullanıcı onayıyla. [issue.md](issue.md).

### nightshift env

`.env` dosyasıyla değer görmeden çalışma: `keys`, `check`, `set`, `unset`. Değer hiçbir çıktıya girmez. [env.md](env.md).

---

Sorun giderme için [../troubleshooting.md](../troubleshooting.md), kavramlar için [../concepts.md](../concepts.md), slash komutları için [slash.md](slash.md).
