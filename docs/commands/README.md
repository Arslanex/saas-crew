# Komut listesi

nightshift'in bütün komutları tek sayfada, ne işe yaradıklarıyla. Ayrıntı, bayraklar ve örnek çıktılar her satırdaki bağlantıdadır.

İki tür komut vardır:

- **Slash komutları** (`/nightshift:...`): Claude Code içinde sen yazarsın. Bir becerinin adımlarını başlatırlar.
- **Terminal komutları** (`nightshift ...`): becerilerin ve ajanların kullandığı araçlardır. Bir kısmını sen de çalıştırırsın (durum, onay, rapor); çoğunu nightshift kendisi çalıştırır.

Slash, iş ve plan komutları backend ve frontend projesinde aynıdır; fark yalnız `nightshift layout` altındadır.

"Kim" sütunu: **sen** = senin çalıştırman beklenir; **ns** = nightshift (ana oturum ya da ajanlar) çalıştırır; **ikisi** = ikisi de.

## Slash komutları

| Komut | Ne yapar | Belge |
|---|---|---|
| `/nightshift:discover` | Var olan projeyi bağlar: kodu okur, sorar, `arch/` haritasını yazar | [slash.md](slash.md#nightshiftdiscover) |
| `/nightshift:shape <istek>` | Kod yazmadan ürünü ya da özelliği tasarlar, fazlara böler | [slash.md](slash.md#nightshiftshape) |
| `/nightshift:start <istek> [--plan]` | Bir işi yazdırır; onaylı planı sona kadar yürütür | [slash.md](slash.md#nightshiftstart) |
| `/nightshift:work` | Açık işler, kilitler, engeller, bekleyen onaylar | [slash.md](slash.md#nightshiftwork) |
| `/nightshift:health [özellik]` | Özelliklerin akışları tamam mı, testleri geçiyor mu | [slash.md](slash.md#nightshifthealth) |
| `/nightshift:describe <özellik>` | Akışlara düz dille açıklama yazar | [slash.md](slash.md#nightshiftdescribe) |
| `/nightshift:issue` | nightshift'in kendi hatası için issue taslağı; yalnız onayınla gönderir | [slash.md](slash.md#nightshiftissue) |

## İş komutları

Bir işin açılışından kapanışına kadar kullanılan komutlar. Ayrıntı: [nightshift.md](nightshift.md).

| Komut | Kim | Ne yapar |
|---|---|---|
| `nightshift status` | ikisi | Açık, engelli, kesik ve onay bekleyen işler |
| `nightshift show W-xxxx` | ikisi | Tek işin dosyaları, riski, kapıları, son raporları |
| `nightshift approve W-xxxx --why "..."` | ns (sözünle) | Riskli işe insan onayı (commit'e bağlı); sen "evet" deyince ana oturum yazar |
| `nightshift reject W-xxxx --why "..."` | ns (sözünle) | Reddet; iş düzeltmeye döner |
| `nightshift cancel W-xxxx "..."` | sen | İşi iptal et (ajanlar çalıştıramaz) |
| `nightshift claim W-xxxx` | ikisi | Kesik ya da engelli işi devral |
| `nightshift archive` | ikisi | Kapanmış işleri arşive taşı, birleşmiş dalları sil |
| `nightshift open` | ns | İş aç: dosyalar, risk, kilit, worktree, dal |
| `nightshift rescope W-xxxx` | ns | Açık işin kapsamını ya da kapı komutlarını güncelle |
| `nightshift beat W-xxxx` | ns | Yaşam sinyali, süre bütçesi denetimi |
| `nightshift gate W-xxxx <kapı>` | ns | Kapı komutunu worktree'de süre sınırıyla koş; sonucu tester raporlar |
| `nightshift report W-xxxx --role ...` | ns | Rol raporunu commit'e bağla |
| `nightshift round W-xxxx` | ns | Düzeltme turu aç (en çok 2) |
| `nightshift block W-xxxx <durum> "..."` | ns | İşi kenara al, soruyu kaydet |
| `nightshift close W-xxxx` | ns | Kapanış kapılarını denetle ve kapat |
| `nightshift scope` | ikisi | Değişen dosyalar iş kaydının içinde mi (CI'da da) |
| `nightshift area <yollar>` | ns | Yolları alana, kurala ve risk sınıfına çöz |
| `nightshift unowned` | ikisi | Hiçbir alana girmeyen dosyalar |

## Plan komutları

Fazlar ve görevler. Ayrıntı: [plan.md](plan.md).

| Komut | Kim | Ne yapar |
|---|---|---|
| `nightshift plan` | ikisi | Plan tahtası: fazlar, katman başına biten/toplam görev |
| `nightshift plan tasks` | ikisi | Görevler tek satırda |
| `nightshift plan show <görev>` | ikisi | Görev kartı |
| `nightshift plan check P<n>` | ikisi | Hatalar ve onay isteyecek görevler |
| `nightshift plan approve P<n> --why "..."` | sen (sözünle) | Fazı onayla; gece sormadan yürür |
| `nightshift digest` | ikisi | Sabah raporu |
| `nightshift next` | ns | Şimdi başlatılabilecek görevler |
| `nightshift take <görev>` | ns | Görevi işe çevir |
| `nightshift flag W-xxxx <hedef> "..."` | ns | Paket dışı ihtiyaç: öneri görevi aç, işi beklet |
| `nightshift plan init`, `phase`, `add`, `edit`, `drop`, `advance` | ns (onayınla) | Planı kur ve değiştir |

## Mimari komutları (`nightshift layout`)

Projenin `arch/` haritasını okur, denetler ve yazar. Ayrıntı: [layout.md](layout.md). Son iki sütun komutun backend ve frontend projesinde çalışıp çalışmadığını gösterir.

| Komut | Ne yapar | Backend | Frontend |
|---|---|---|---|
| `check` | Mimari kuralları bütün projeye uygular (lint kapısı) | ✓ | ✓ |
| `verify` | Akışlar tam mı: niyet, kod ve testler tutuyor mu (`flows` kapısı) | ✓ | ✓ |
| `anchor` | Projeyi tanımanın ilk adımı: paket haritası, girişler | ✓ | ✓ |
| `facts` | Türetilen harita dosyalarını koddan yenile | ✓ | ✓ |
| `packages` | Paket kartları ve onay durumları | ✓ | ✓ |
| `flow-diff` | Kodla niyet arasındaki fark | ✓ | ✓ |
| `scaffold` | Yeni paketin iskeletini aç, envantere kaydet | ✓ | ✓ |
| `baseline` | Var olan ihlallerin taban listesi | ✓ | yalnız `--list` |
| `init` | Boş projeye iskelet kur (backend'de `--profile sql\|nosql`) | ✓ | ✓ |
| `flow` | Tek akışın niyeti, adımları, sonuçları | ✓ | — |
| `plan` | Bir akış ya da paket için kodda eksik olanlar | ✓ | — |
| `impact` | Değişikliğin etkilediği paketler, akışlar, testler | ✓ | — |
| `api` | Bir paketin dış yüzeyi (imzalar) | ✓ | — |
| `find` | Bir adın tanımlı olduğu yer | ✓ | — |
| `errors` | Bir özelliğin hata kodları | ✓ | — |
| `system` | Dış kaynaklar (`arch/resources.yaml`): paket, kullananlar, ortam anahtarı, compose; sapmalar | ✓ | — |
| `audit` | Sağlık tablosu (yapı, kapsam, test bağı) | ✓ | — |
| `draft` | Akışı olmayan özellik için akış taslağı | ✓ | — |
| `review` | Paket kartının insan gözden geçirmesini kaydet | ✓ | — |
| `reviews` | Akış gözden geçirmelerini listele | ✓ | — |
| `ownership` | `.claude/ownership.yaml` taslağı | ✓ | ✓ |
| `flows-migrate` | Eski düzendeki akış dosyalarını taşı | ✓ | ✓ |
| `deploy` | Dağıtım bloğunu ve dosyalarını denetle | ✓ | ✓ |
| `deploy-init` | Dağıtım iskeletini yaz | ✓ | ✓ |

Frontend'de çalışmayan komut 2 ile çıkar: `flow`, `plan`, `impact`, `api`, `find`, `errors` ve `system` `<komut> frontend için yok; anchor ve verify var` der; `audit` `nightshift layout verify kullan`, `baseline` (yazarken) `taban listesi yalnız backend için` der. Frontend standardı: [../frontend/overview.md](../frontend/overview.md).

## Diğer komutlar

| Komut | Kim | Ne yapar | Belge |
|---|---|---|---|
| `nightshift env check` | ikisi | `.env` eksikleri, değer göstermeden | [env.md](env.md) |
| `nightshift env keys` | ikisi | Anahtarlar ve dolu/boş durumu | [env.md](env.md) |
| `nightshift env set ANAHTAR --stdin` | sen | Değeri kendi terminalinde yaz | [env.md](env.md) |
| `nightshift discover ...` | ns | Keşfin adımları (`/nightshift:discover` kullanır) | [discover.md](discover.md) |
| `nightshift issue ...` | ns | nightshift issue taslağı ve gönderimi (onayınla) | [issue.md](issue.md) |

## Çıkış kodları

| Kod | Anlamı |
|---|---|
| 0 | Tamam |
| 1 | Ret ya da hata |
| 2 | Kullanım hatası |
| 3 | Tur sınırı ya da kullanıcı kararı gerekiyor |
| 4 | Süre bütçesi aşıldı |
| 5 | Çakışma (aynı dosyada başka iş) |
