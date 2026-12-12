# Sözlük

Bu belge nightshift'in kullandığı terimleri tek tek açıklar. Her terim bir paragraf ve bir örnektir. nightshift'i ilk kez kullanan herkes, diğer belgelerde takıldığı sözcüğü burada arar. Komutların tam başvurusu [commands/slash.md](commands/slash.md) altındadır.

## İş (W-xxxx)

İş, nightshift'in yürüttüğü en küçük yazma birimidir: tek bir amaç, bir dosya listesi, bir worktree. Kimliği `W-` ve dört hanedir (`W-0001`). Kimlikler yeniden kullanılmaz. Bir iş `nightshift open` (ya da plan görevinden `nightshift take`) ile açılır, `nightshift close` ile kapanır. Kapanmış iş (`done`, `abandoned`, `cancelled`) yeniden açılmaz; devamı yeni bir iştir.

```text
W-0001 açıldı
  worktree: <worktree>
  branch: nightshift/W-0001
  risk: C3 (inceleme: True, onay: True)
  kapılar: lint (nightshift layout check), test (python -m pytest -q tests)
  inceleyici: opus
```

İşin durumu şunlardan biridir: `in_progress` (yazılıyor), `blocked` (engelli), `stalled` (kesik), `done`, `abandoned`, `cancelled`.

## İş kaydı

İş kaydı, işin bütün bilgisini tutan dosyadır: `.claude/work/W-xxxx-<başlık>.yaml`. İçinde başlık, durum, risk, dosya listesi, kapılar, tur sayısı, dal, base commit, worktree yolu ve süre sınırı vardır. Olaylar (rapor, onay, durum değişikliği) ayrıca `.claude/work/events.jsonl` dosyasına satır satır eklenir. İkisi de projede, git'te durur. Kaydı elle düzenleme; yazan nightshift komutlarıdır ve guard ajanların buna dokunmasını engeller. Görmek için `nightshift show W-0001`.

## Kilit

Kilit, aynı dosyaya iki işin aynı anda dokunmasını önler. İş açılırken dosya listesi için atomik olarak bir kilit dosyası yazılır (`.claude/work/locks/`, git dışı). İşin dosyalarıyla kesişen bir iş açılmak istenirse nightshift reddeder ve çıkış kodu 5 verir. Ajanlar çalışırken `nightshift beat` ile yaşam sinyali yazar; sinyal 30 dakika (varsayılan) kesilirse kilit eskir. Kilit kendiliğinden düşmez: `nightshift status` ya da `nightshift next` çalışınca eskimiş kilidi düşürür ve işi `stalled` yapar (`nightshift digest` yalnız gösterir). Süre bütçesi de ayrıdır: her iş `budget_minutes` kadar çalışma süresi alır (varsayılan 120; `nightshift layout ownership` taslağı 60 yazar); dolunca `nightshift beat` çıkış 4 verir ve ajan durur. Bütçe çalışma süresidir: `nightshift claim` onu yeniden başlatır. Örnek ret:

```text
nightshift: yol kesişimi, iş açılmadı:
  W-0001: src/app/infra/mail/ ↔ src/app/infra/mail/x.py
```

Ortak kayıt dosyaları (`HANDLERS`, `STATUS` gibi) istisnadır: birçok iş bunlara yalnız satır ekleyebilir.

## Worktree

Worktree, git'in aynı depodan açtığı ikinci çalışma klasörüdür. Her iş kendi worktree'sinde çalışır: `<proje>-wt/W-0001`. Ajanlar yalnız orada yazar; ana kopyan etkilenmez. Ana kopyadaki `node_modules` worktree'ye bağlanır.

## Dal (nightshift/W-xxxx)

Her işin dalı `nightshift/W-xxxx` adını taşır ve işin worktree'siyle birlikte açılır. Ajanların commit'leri bu dalda kalır. Dallar nightshift'indir: elle dal açma ya da silme. Kapanışta `nightshift close --merge` dalı ana çalışma dizininin o anki dalına yerelde birleştirir (push yoktur). Hangi dala birleşeceği, ilk işten önce sana sorulur. Faz bitince `nightshift archive` birleşmiş işlerin dallarını ve worktree'lerini siler (birleşmemiş ya da worktree'si kirli dal durur ve söylenir); `nightshift close --remove-worktree` o işin worktree'sini kapanışta siler.

## Kapı

Kapı, işin kapanabilmesi için geçmesi gereken otomatik denetimdir. Üç tür vardır:

| Kapı | Ne koşar |
|---|---|
| `lint` | alanın `ownership.yaml`'daki lint komutları (genellikle `nightshift layout check`) |
| `test` | alanın test komutu |
| `flows` | `nightshift gate W-xxxx flows` (`nightshift layout verify <akışlar> --base <base> --run`): işin akışları kodla ve testlerle tutarlı mı |

Kapıları tester koşar: `nightshift gate W-0001 test`. Komut süre sınırıyla koşar (`gate_timeout_minutes`, varsayılan 20); asılı kalırsa durdurulur ve kapı "süre aşıldı" ile düşer (çıkış 124). Kapanış, kapıların güncel commit'te geçtiğini ister.

## Risk sınıfı

Her dosya `.claude/ownership.yaml` içindeki bir alana, her alan bir risk sınıfına bağlıdır. İşin sınıfı dosyalarından çıkar ve en sıkı olan geçerlidir. `--risk` yalnız yükseltir, düşüremez. Sınıf adları projeye aittir; `nightshift layout ownership` taslağı üç sınıf yazar:

| Sınıf | İnceleme | Onay | Taslakta ne |
|---|---|---|---|
| `C0` | yok | yok | belge, yorum |
| `C2` | var | yok | uygulama kodu |
| `C3` | var | var | veri modeli, kimlik, yetki, para, mimari, dağıtım ve bağımlılık dosyaları |

`C1` taslakta yoktur; istersen tabloya sen eklersin. Tabloda bulunmayan ya da alansız bir dosyanın sınıfı bilinmez ve bilinmeyen sınıf düşük sayılmaz: hem inceleme hem onay ister. `unowned` listesindeki dosyada iş açılmaz.

```bash
nightshift area src/app/lib/passwords/hashing.py README.md
```

Çıktının sonunda `"risk": "C3"` ve `"requires": {"review": true, "approval": true}` görürsün.

## İnceleme ve onay

**İnceleme** reviewer'ın işi diff'e kural ve kontrol dosyalarına göre bakıp hüküm vermesidir (`uygun` ya da `düzeltilmeli`). **Onay** sensin: yalnız hassas sınıfta kapanıştan önce "bu değişikliği onaylıyor musun" diye sorulur. Onayı yalnız insan verir: `nightshift approve W-0001 --why "<senin sözün>"`; ret için `nightshift reject`. Onaydan sonra commit değişirse onay bayatlar ve yeniden istenir. Onaylı planda bu onay, planı onaylarken verdiğin onayla karşılanır (bkz. [execution/overnight.md](execution/overnight.md)).

## Düzeltme turu

Reviewer ya da tester kırmızı bulursa iş writer'a geri döner. Her geri dönüş bir turdur (`nightshift round W-0001`). En çok 2 tur yapılır (`max_rounds`); üçüncü tur denenirse nightshift reddeder ve çıkış kodu 3 verir, iş sana sorulur. Kapılar geçmiş ve inceleyici `uygun` demişse (yalnız should fix ya da nice to have) tur açılmaz; bulgular sana özetlenir, yine de düzeltilsin istersen söylersin.

```text
tur 2/2
nightshift: tur sınırı aşıldı: 2 tur yapıldı; dur ve kullanıcıya sor
```

## Faz (P0, P1…)

Faz, planın büyük parçasıdır; kimliği `P` ve sayıdır. `P0` yürüyen iskelettir (ilk akışın en ince uçtan uca hâli), `P1` ilk kullanılabilir sürümdür, sonrakiler yalnız başlık ve amaçtır. Bir faz arşivlenmeden sonraki faz etkinleşmez. Faz, görevleri bittiğinde ve çıkış akışları doğrulandığında kendiliğinden `done` olur. Plan `.claude/plan/` altındadır: `index.yaml`, her faz için `P<n>.yaml`, `backlog.yaml`, `archive/`.

## Görev (P1-F01)

Görev, fazın içindeki tek paketlik iş satırıdır. Kimliği `P<faz>-<kod><sıra>` biçimindedir: `P1-F01` = faz 1, features katmanı, ilk görev. Önek harfi görevin dokunduğu katmandan gelir (standardın `plan:` bloğunda):

| Harf | Backend katmanı | Harf | Frontend katmanı |
|---|---|---|---|
| `C` | core, config | `S` | shared |
| `L` | lib | `U` | widgets |
| `I` | infra | `T` | templates |
| `F` | features | `G` | pages |
| `E` | interface | `A` | app |
| `W` | worker | | |
| `B` | bootstrap | | |

Kaynak kökü dışındaki uygulama ya da dağıtım görevi (`--touch side/frontend`, `side/deploy`) `U` alır. Birden çok katmana dokunan görev `X` koduyla kabul edilir; her görev tek pakete dokunsun diye böyle görev açmak bir gelenektir, ret değildir. Görevin **türü** (`kind`) dörttür:

| Tür | Anlamı |
|---|---|
| `build` | yeni davranış yaz |
| `test` | eksik testleri yaz |
| `fix` | hatayı önce kırmızı bir testle göster, sonra düzelt |
| `arch` | yeni paket, akış ya da mimari karar; onay ister |

Görev durumu: `proposed` (öneri; yalnız onayla başlar), `todo`, `taken`, `blocked`, `waiting`, `done`, `failed`, `dropped`. Durumu nightshift yazar, elle değiştirme. Görev kartı için `nightshift plan show P1-F01`.

## Backlog

Backlog (`.claude/plan/backlog.yaml`) faza bağlanmamış bulguların birikimidir. Reviewer kapsamı aşan mimari borcu ya da riski `nightshift flag ... --backlog --topic <konu> --severity <önem>` ile oraya yazar; bir işi bekletmez. Aynı paket ve konu tek maddedir: ikinci kez bulunan madde yeniden açılmaz, tekrar sayısı artar. Önem `security` (güvenlik), `data` (veri bütünlüğü), `ops` (işletim) ya da `quality` (kalite) olur. Karar senindir: `nightshift plan triage` ile maddeyi bir göreve bağlarsın (plana al; görev vermezsen faz dışı bakım şeridinde `M` düzeltme görevi açılır), sonraki faza ertelersin ya da bırakırsın. Faz kapanışı birikime bakar: `security` ya da `data` maddesi kararsızken faz arşivlenmez, ötekiler listelenir. `nightshift digest` karar bekleyen maddeleri gösterir.

## Bayrak

Bayrak, writer'ın kendi paketinin dışında bir değişiklik gerektiğini bildirmesidir: `nightshift flag W-0001 infra/store "<neden>"`. Nightshift bir öneri görevi açar (ya da fazdaki açık göreve bağlar) ve işi bekletir (`bagimlilik-bekliyor`). Öneri ancak senin onayınla (`nightshift plan approve`) yürür. Bayrak yalnız aynı ya da alt katmana açılır; üst katmana bayrak açılmaz, o `--backlog` olur. Yalnız plan görevine bağlı iş bayrak açabilir; plan görevi olmayan iş `nightshift block` kullanır.

## Engel

Ajan işe devam edemezse `nightshift block W-0001 <durum> "<soru>"` yazar; iş `blocked` olur. Beş durum vardır: `eksik-baglam`, `yetki-yok`, `karar-celiskisi`, `dogrulama-basarisiz`, `bagimlilik-bekliyor`. Engeli sen cevaplayınca `nightshift claim W-0001` işi geri alır. Ayrıntı: [troubleshooting.md](troubleshooting.md).

## Akış

Akış, bir girişten (HTTP ucu, webhook, komut) başlayan davranışın niyetidir: giriş, kodun sırasıyla adımları, dalları (başarı ve her hata) ve her dalın testi. `arch/flows/<özellik>/<kavram>.yaml` içinde yaşar. Kimliği `<özellik>.<kavram>.<ad>`'dır (`identity.identity.register`). Niyet kodla `nightshift layout verify` ile karşılaştırılır. Niyeti değiştirmek (dal silmek, hata kodu değiştirmek) senin onayını ister.

```bash
nightshift layout flow identity.identity.register
```

```text
akış identity.identity.register  (arch/flows/identity/identity.yaml:3; …)
  giriş   POST /v1/auth/register  interface/api/routes/identity.py:11
  servis  IdentityService.register  features/identity/service.py:14
  adımlar (4)
  …
  dallar
    ok     döner UserOut      test test_register_ok  …
    taken  hata email_taken   test test_register_email_taken  …
```

## Paket kartı

Paket kartı, bir paketin koddan türetilen tek sayfalık özetidir: amaç, tür, bağımlılıklar, kullananlar, işlemler (girdi, çıktı, hatalar, etkiler), dış kütüphane sürümleri. `arch/packages/<katman>.<paket>.yaml` içindedir. Ajanlar dosya gezmek yerine kartı okur. İnsan alanları (`contracts`, `notes`, onay durumu `review`) korunur; kaynak değişirse onaylı kart "bayat" olur. Görmek için `nightshift layout anchor <katman/paket>`.

## Taban listesi

Taban listesi (`arch/baseline.json`), var olan projedeki eski ihlallerin dondurulduğu listedir. Eski kod seni engellemez; yalnız yeni ihlaller engellenir. Liste yalnız küçülür. Büyütmek `--accept-growth` ister ve kapanışta onay gerektirir; writer bu komutu çalıştıramaz. Bkz. `nightshift layout baseline`.

## Digest

`nightshift digest`, sabah raporudur. Plan tahtasını, son saatlerde biten işleri, kenara alınan işleri ve sorularını, bekleyen görevleri ve numaralı "senden beklenen" listesini verir. Yalnız okur, durumu değiştirmez.

```text
kenara alınan işler:
  W-0001 P0-I01   (karar-celiskisi): Posta sağlayıcısı belirsiz: hangisi?
senden beklenen:
  1. W-0001 (P0-I01): Posta sağlayıcısı belirsiz: hangisi?
```

## Issue taslağı

nightshift'in kuralı ya da aracı işi yapmana izin vermezse ya da yanlış davranırsa, ajan bir issue taslağı yazar (`nightshift issue draft`). Taslak yalnız yerelde durur: `I-0001 taslak yazıldı (gönderilmedi)`. Ana oturum sana metni gösterir ve "nightshift deposunda issue olarak açayım mı" diye sorar; yalnız "evet" dersen temizlenmiş metin gönderilir. Projenin kendi hataları buraya girmez. Ayrıntı: [safety.md](architecture/safety.md#issue-temizleyicisi), [commands/issue.md](commands/issue.md).

## İlgili

[planning/new-project.md](planning/new-project.md) senaryoları, [agents.md](architecture/agents.md) roller, [internals.md](architecture/internals.md) iç yapı.
