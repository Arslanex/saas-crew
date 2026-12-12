# İç yapı

Bu belge nightshift'e katkı verecekler içindir: paketin iki parçası, durum dosyaları, zorlama noktaları, takılma önlemleri, ilkeler, mimari standardının motoru (`archmap`, `plan.py`, `discover`), klasör düzeni, testlerin koşulması ve sürüm düzeni. Kullanıcı olarak nightshift'i kullanıyorsan [../before-you-start.md](../before-you-start.md) ve [concepts.md](../concepts.md) yeterlidir. Komutların başvurusu [../commands/nightshift.md](../commands/nightshift.md) ve `arch/` dosyalarının ayrıntısı [arch-files.md](../arch-files.md) belgesindedir.

## Klasör düzeni

| Klasör | İçerik |
|---|---|
| `bin/` | `nightshift` komutu: iş kaydı, atomik kilit, worktree, kapanış kapıları (tek dosya, yalnız standart kütüphane) |
| `scripts/` | Motorlar ve korumalar. `layout.py` (mimari denetimi), `archmap.py` (proje haritası ve akış doğrulaması), `archfacts.py` (koddan türetilen dosyalar), `archaudit.py` (harita denetimi), `libmap.py` (lib katmanı), `uimap.py` (frontend sözleşmesi), `deploymap.py` (dağıtım standardı), `plan.py` (fazlar ve görevler), `discover.py` (var olan projeyi okuma), `issue.py` (nightshift issue), `envfile.py` (`nightshift env`), `guard_bash.py`, `guard_scope.py`, `guard_read.py` (koruma hook'ları), `session_context.py` (SessionStart) |
| `hooks/` | `hooks.json`: hook tanımları ([safety.md](safety.md)) |
| `skills/` | `/nightshift:` becerileri: `discover`, `shape`, `start`, `work`, `health`, `describe`, `issue` (her biri `SKILL.md`) |
| `agents/` | Rol dosyaları: `writer`, `tester`, `reviewer`, `deployer`, `outsider` ([agents.md](agents.md)) |
| `standards/` | Standartlar: `backend/` (`core.yaml`, `profiles/`, `surfaces/`, `template/`, `README.md`), `frontend/` (`core.yaml`, `template/`, `README.md`), `deploy/README.md` |
| `schemas/` | JSON şemaları: `work-item`, `event`, `ownership` |
| `tests/` | Birim testleri ve örnek veri (`tests/fixtures/`) |
| `benchmarks/` | Ölçüm düzeneği: `tasks.md`, `tasks.json`, `arms.json`, `run.py`, `fixture/`, `acceptance/`, `solutions/` |
| `examples/` | Örnek sahiplik dosyası, kural dosyaları, CI adımı, örnek mimari dosyaları ve üç örnek proje (`projects/`: kimlik servisi, indirici, React arayüzü) |
| `.claude-plugin/` | `plugin.json` (sürüm, depo adresi) ve `marketplace.json` |
| `.mcp.json` | Context7 doküman sunucusu |
| `docs/` | Bu belgeler |

## İki parça

- **Paket (bu repo, genel):** roller, skill'ler, hook'lar, `bin/nightshift`, şemalar.
- **Proje (`.claude/` altında, özel):** `ownership.yaml`, kural ve kontrol dosyaları, iş kayıtları.
- Paket hiçbir projeye bağlı değildir: bağımsızlık testi izlenen dosyalarda projeye özgü ad ya da yol bırakmaz. Bağlama adımları ve örnekler: README ve `examples/`.
- Projeden projeye değişen bilgi projede, değişmeyen pakette durur.

## Roller

Roller ve izinleri: [agents.md](agents.md). Ekip bir ajan değil, parametredir: projedeki `.claude/ownership.yaml` yola göre alanı, kural dosyasını, kontrol dosyasını ve risk sınıfını verir. İşin sınıfı dosyalarından çıkar (en sıkı olan); `--area` ve `--risk` ancak yükseltir, düşüremez. Alansız dosya sınıfsızdır (inceleme + onay); `unowned` listesindeki dosyada iş açılmaz. Reviewer bulguları must fix / should fix / nice to have diye gruplar (en fazla 10, dışarıda kalanın sayısı yazılır).

## Akış

Büyük ya da geri alınması pahalı istek önce `/nightshift:shape` ile şekillendirilir (aşağıda). `/nightshift:start` → `nightshift open` (iş kaydı, atomik kilit, iş başına git worktree) → writer → tester → risk gerektiriyorsa reviewer (en fazla 2 düzeltme turu) → gerekiyorsa insan onayı → `nightshift close`. Reviewer hükmü yalnız must fix (hata, güvenlik, veri kaybı, kural ihlali, kapsam dışı dosya, bayat kanıt) varsa "düzeltilmeli" olur.

`nightshift cancel <iş> <not>` işi iptal eder, kilidi bırakır, olay yazar. Yalnız insan çağırır: writer, tester ve reviewer için guard engeller. Kapalı iş (done, abandoned, cancelled) yeniden açılmaz: tur, engel, rapor, onay ve ret kapalı işte reddedilir; devamı yeni iştir.

Akışı ana oturum yürütür; orkestratör ajanı yoktur.

## Durum

- İş kayıtları projede: `.claude/work/W-*.yaml` ve `events.jsonl` (git'te), `locks/` (git dışı).
- Eklenti klasörüne durum yazılmaz.

## Zorlama

- `guard_bash.py`: tester ve reviewer yalnız izin listesindeki okuyan komutları koşar; korumanın kabuktan farklı okuyabileceği yazım (`#` yorumu, `$'...'`, komut değiştirme, yönlendirme) tümden engellenir. Her rol yalnız kendi raporunu yazar (`nightshift report --role` rolle eşleşmeli). Writer için iş yaşam döngüsü komutları sarmalayıcıyla da kapalıdır (`/yol/nightshift`, `python3 .../nightshift`, `env`, `command`, `xargs`, `bash -c`); `git push` ve iş kayıtlarına, plana, `arch/decisions.yaml` ile `arch/baseline.json`'a Bash'le yazmak da.
- Deployer için Bash yalnız izin listesidir ve **yalnız kendi iş worktree'sinin içini okur**: her yol argümanı (`cd` dahil) gerçek yola çözülür, worktree dışına çıkan, `~`, `{}`, `$` taşıyan ya da bağla dışarı çıkan yol reddedilir. Worktree yalnız depoya kayıtlı dosyaları taşır; `.env` ve ev klasöründeki kimlik dosyaları orada yoktur, bu yüzden sırlar ad listesiyle değil yerle korunur. İzinli olanlar: cat, ls, head, tail, wc, find, grep, rg (dış program ve bağ izleme seçenekleri kapalı); `git -C <worktree>` ile okuma, add, commit, mv (mv yalnız dağıtım dosyaları arasında; genel seçenek, takma ad, `--no-index`, `-F`, ağ kapalı); `docker compose -f <f> --env-file .env.example config --quiet`; `cloudflared tunnel --config <f> ingress validate|rule`; `bash -n <tek betik>`; seçeneksiz shellcheck, actionlint, hadolint, yamllint; çıplak `nightshift` (ya da eklentinin kendi `bin/nightshift`'u). Container başlatmak, `nginx -t`, betik ve test koşmak kapalıdır: compose dosyasını ve nginx yapılandırmasını deployer yazdığından bunlar kod koşturmak ya da sır okutmak olurdu. `nightshift report` her rolde tek `--role` alır; komut seçenek kısaltmasını kabul etmez.
- `guard_read.py` (Read|Grep|Glob): deployer bu araçlarla da yalnız iş worktree'sinin içini okur; writer, tester ve reviewer `.env` dosyalarını okuyamaz. Ana oturuma karışmaz. Sınır: Grep ve Glob'ta yalnız `path` alanına bakılır; klasör yoluyla arama `.env` içeriğini döndürebilir.
- `guard_scope.py`: writer'ın iş kaydı dışına yazmasını engeller; deployer yalnız dağıtım dosyalarına (deploy/, `.github/workflows/`, Dockerfile, `.dockerignore`, `.env.example`) ve yerleşimi `deploy:` senaryosuna uyan yola yazar. Kapsamda desen (`src/*.py`) yalnız eşleştiğini açar; düz yol kendisini ve altını.
- `nightshift close`: kanıt commit'i HEAD ile aynı değilse, tester raporu kirli ağaçta alındıysa, gereken inceleme/onay olayı yoksa, iş branch'inin taban commit'ine göre değişen dosyalardan biri iş kaydının dışındaysa (dosyaları listeler), kayıtta taban yoksa ya da tabanda var olan `arch/architecture.yaml` silindiyse kapatmaz.
- `session_context.py` (SessionStart kancası): `arch/architecture.yaml` olan projede ana oturuma her başlangıçta, devamda ve sıkıştırmadan sonra izin tablosunu verir: sormadan yapılanlar (okuma ve ölçme), kullanıcı onayı isteyenler (`arch/flows`, `arch/product.md`, `arch/decisions.yaml`, `audit --write-tests`, `review`, `baseline --accept-growth`, planı değiştiren `nightshift plan` komutları, commit, push), yalnız kullanıcının başlattığı beceriler (listesi becerilerin `disable-model-invocation` ayarından çıkar) ve "sessizlik onay değildir" kuralı. Kural dosyası projeye bir kez yazıldığından tablo eklentiyle gelir; eklenti güncellenince her projede kendiliğinden güncellenir. Proje dışında ve hata durumunda sessizdir, oturumu engellemez.
- CI: `nightshift scope` aynı kapsam denetimini PR'da yapar (yeniden adlandırma silme + ekleme sayılır).

Sınır: writer'ın Bash'i dosya düzeyinde denetlenmez (`sed -i` gibi bir komut worktree içinde iş kaydı dışına yazabilir); bunu `nightshift close` ve CI kapsam adımı yakalar. Worktree dışına Bash'le yazılanı hiçbir kapı görmez: guard yalnız bilinen durum dosyalarını korur. Ana oturum Bash ve okuma guard'larının dışındadır (insan adına çalışır); `guard_scope` ise ana oturum bir iş worktree'sinin içine yazarken onu da iş kaydına ve yerleşime bağlar. `tests.run` komutu worktree'deki manifestten okunur; manifest değişikliği kapanışta insan onayı ister, ama tester onu onaydan önce koşar (tester zaten yazarın test kodunu koşar). `.env` okumayı guard deployer için (worktree dışı) ve writer, tester, reviewer için (`.env` dosyaları; Bash'te `.env` adı ya da onunla eşleşebilecek glob) engeller; klasör taraması da `.env`'i dışlamadıkça reddedilir. Denetim beyaz listedir (`env_guard`, `recursive_env_leak`): `grep`'te güvenli bayrak listesi dışındaki her bayrak ve dosya olmayan her yol özyineleme sayılır (Claude Code'un grep'i dizinleri `-r`'siz tarar); özyinelemeli grep bitişik `--exclude='.env*'` ya da yalnız `*.<kod uzantısı>` `--include` ister; `rg`'de gizli bayrak, kod uzantısı dışı pozitif glob, `--iglob` ya da `--type-add` son glob olarak `-g '!.env*'` ister; tırnak dışı parantez (zsh niteleyicisi), `git grep --untracked`/`--no-index` kapalıdır; `cd` sonrası göreli yollar dosya sayılmaz; `bash -c` metni de aynı denetimden geçer.

Koruma bağlantısı (belgeden ve canlı denemeden doğrulandı): hook girdisi alt ajan çağrısında `agent_type` taşır (`nightshift:tester` gibi); eklenti ajanları frontmatter'da hook tanımlayamaz. Bu yüzden korumalar `hooks/hooks.json`'dadır ve script `agent_type`'a göre süzer. Ana oturuma Bash ve okuma guard'ları karışmaz; `guard_scope` yalnız ana oturum bir iş worktree'sine yazarken devreye girer.

## Takılma önlemleri

- 2 tur sınırı; aynı hata ikinci kez çıkarsa dur.
- İş başına süre ve tur bütçesi.
- Beş engel durumu: eksik bağlam, yetki yok, karar çelişkisi, doğrulama başarısız, bağımlılık bekliyor (yalnız `nightshift flag` yazar).
- Yaşam sinyali kesilen kilit düşer.

## İlkeler

- Kuralı script ya da CI zorlar.
- Her bilginin tek kaynağı vardır.
- Rol dosyaları kısadır ve eylem tarif eder.
- Yeni parça ancak ölçümle girer.
- Dış kütüphane bilgisi kurulu sürümden okunur: sürüm paket kartında, imza kurulu pakette; doküman aracı (Context7; eklentiyle birlikte gelir, `.mcp.json`, kurulum ve anahtar gerekmez) writer ve deployer'da, yalnız bunlar yetmediğinde. Depo ve PR araçları alt ajanlara verilmez (birleştirme, push ve PR insanın kararıdır).
- Koruma hook'ları şüphede engeller; diğer hook'lar hata verince oturumu durdurmaz ve süre sınırı taşır.

## Mimari standardı (`nightshift layout`)

Kapalı yerleşim, projeden bağımsız bir motorla zorlanır (`scripts/layout.py`, yalnız stdlib).

- **Girdi:** projenin `arch/architecture.yaml` dosyası (standart, profil, kaynak kökü, envanter, gerekçeli istisnalar) + `standards/<standart>/core.yaml` + isteğe bağlı profil.
- **Kurallar:** A1 kapalı yerleşim, A2 yasak adlar, A3 paket dosya kümeleri, A4 profil ve birim şekli, B1 katman matrisi, B2 yalıtım (lib paketleri, yüzeyler; çekirdek yüzey bilmez), B3 sıralı katman (yalnız paket kökü), B4 SDK hapsi, B5 kullanılmayan ya da yanlış katmandaki paket, C1 içerik kuralları (işleyicide `try` yok), S1 işleyici dosya adı = feature (webhooks'ta sağlayıcı), S2 zincir dosyası listede kayıtlı, S3 işleyici dosyası `HANDLERS`'ta kayıtlı.
- **Üç zorlama noktası:** `guard_scope` (yazma anında yalnız yerleşim ve ad kuralları), `nightshift close` (tüm kurallar; `arch/architecture.yaml` değiştiyse insan onayı şart), CI (`nightshift layout check`).
- **Sınır:** Bash ile yazılan dosyayı hook görmez; `nightshift close` ve CI yakalar. "Mantık doğru katmanda mı" sorusunu makine yalnız kısmen yakalar (B5 gibi); kalanı reviewer'ın işidir.
- **Standartlar:** `backend` (core + `nosql`/`sql` profili) ve `frontend` (sayfa = veri, tembel widget, slotlu şablon). Yeni standart eklemek `standards/<ad>/core.yaml` yazmaktır; motor değişmez.

#### Proje haritası (`scripts/archmap.py`)

Ajanın projeyi dosya dosya gezmeden bilmesi için. Kalıcı mimari bilgisi tek yerde, projenin `arch/` klasöründedir; yapı, proje sıfırdan kurulsa da (`nightshift layout init`) var olan projeden okunsa da (`nightshift discover`) aynıdır:

| Dosya | Ne taşır | Kim değiştirir |
|---|---|---|
| `arch/architecture.yaml` | katmanlar, envanter, `owns` (her veri tek feature'ın), `tests` (kök, gruplar, koşma komutu); standart dışı projede `layout: mapped` ve `map:` | insan onayıyla |
| `arch/flows/<feature>/<kavram yolu>.yaml` | akış niyeti; feature başına tek klasör, dosya adı feature'ın koddaki alt paket yolunu noktayla izler (düz feature: `<feature>/<feature>.yaml`; `features/billing/catalog/admin/` → `billing/catalog.admin.yaml`; alt klasör F0 hatası), anahtar noktasız kısa ad, kimlik `<feature>.<kavram yolu>.<ad>`, dosya başına en çok 12 akış (FS uyarısı); eski tek dosya ve iç içe klasör düzeni F0 hatasıdır, `nightshift layout flows-migrate` taşır (kimlik değişmez); okumak için `nightshift layout flow <kimlik>`: entry, service, steps (kod sırasıyla; aşağıda), outcomes (ok: returns, writes; hata ve sessiz dallar; her dalın testi) | insan onayıyla |
| `arch/decisions.yaml` | mimari kararlar: konu, seçim, gerekçe, tarih (keşif cevapları dahil; yeniden keşif bunları önceki cevap sayar) | yalnız insan onayıyla |
| `arch/resources.yaml` | dış kaynaklar: tür, kullanan infra paketi (`via`), bağlantı anahtarları, kaldırılanlar ve kararı (isteğe bağlı; `nightshift layout system`, RS) | insan onayıyla |
| `arch/baseline.json` | dondurulmuş ihlaller (yalnız küçülür) | araç |
| `arch/entries.yaml` | dışa açık her giriş (HTTP, CLI, iş, zamanlanmış iş, webhook, ws, tool, event): kod yeri, auth, akış, test sayısı | koddan türetilir (`nightshift layout facts`) |
| `arch/auth.yaml` | auth kanıtları (çerez, bearer, jwt, totp, parola özeti… dosya:satır), koruyucular ve uç sayıları, ara katman önekleri, açık uçlar | koddan türetilir |
| `arch/tests.yaml` | test türleri (unit, integration, e2e, smoke, özel) dosya/test sayısı, testi olmayan girişler, `verified` (yalnız `nightshift layout facts --run` testleri gerçekten koşunca: sonuç, commit, tarih) | koddan türetilir; verified koşudan |
| `arch/runtime.yaml` | süreçler (api, worker, cli), kuyruk arka ucu ve kanıtı (db `SKIP LOCKED` / redis / kütüphane), uyandırma (pg-notify, pub/sub), işler ve zamanlanmış işler (runner, feature, akış) | koddan türetilir |
| `arch/reviews.yaml` | akış başına gözden geçirme: `state` (doğru, yanlış, bilmiyorum), `at`, `hash` (niyet ve kod özeti), `note` (kullanıcının kararları) | yalnız `nightshift layout review <akış>` (kullanıcının cevabı); elle düzenlenmez |
| `arch/packages/<katman>.<paket>.yaml` | paket kartı: amaç, tür (pure, engine, adapter, data, feature), `depends`, `used_by`, `ports`, `operations` (in, out, raises, effects, flows, used_by, tests, kod yeri), `types`; `depends.external` dış kütüphaneleri kilit dosyasındaki (`uv.lock`, `poetry.lock`, `requirements.txt`) kurulu sürümle yazar; insan alanları `contracts`, `notes` ve `review {state, at, hash}` yeniden üretimde korunur | koddan türetilir; `review` yalnız `nightshift layout review` (insan) |
| paket `__init__.py` | ilk satır amaç, `__all__` yüzey | writer |

Aynı bilgi iki dosyada durmaz: niyet `flows/`, karar `decisions.yaml`, dış kaynak `resources.yaml`, geri kalan her şey koddan türetilir ve elle düzenlenmez. Türetilmiş dosyada elle değişiklik bir sonraki `facts` ile silinir (kartın insan alanları hariç).

Adım biçimi (testin neyi kontrol edeceği buradan okunur). Her adım tek satırdır ve kodun sırasını izler:

| Alan | Anlamı |
|---|---|
| `call` | çağrılan metot(lar) (`Sınıf.metot`) |
| `check` + `raises` | koşul ve sağlanmazsa atılan hata kodu (bir dal) |
| `uses` | adımın gittiği paket[:veri] |
| `in` | adım bir yardımcının içindeyse o yardımcı |
| `out` | sonucun atandığı ad |
| `writes`, `do`, `note` | insan açıklaması (yazılan veri, ne yaptığı); doğrulanmaz |
| akışta `summary`, dalda `summary` | akışın ya da dalın insan dilinde tek cümlesi (`/nightshift:describe` yazar); `do`, `note` ve bunlar gözden geçirmeyi bayatlatmaz, `nightshift layout flow-diff` bir değişikliğin yalnız bunlara dokunduğunu doğrular |

`verify` yazılı adımların kodda aynı sırayla bulunduğunu denetler (satır `sıra`; eşleşme: hata kodu, çağrı adı — kısa ad `Sınıf.metot`'un sonu sayılır — ve paket; `out` ve `in` adlandırmadır). Kodun ek adımları (commit, alan doğrulaması, yardımcı) sırayı bozmaz, sayısı bilgi olarak yazılır: yeni bağımlılığı `adımlar`, yeni hata dalını `dallar` satırı yakalar.

Üç aşama (var olan projede de, sıfırdan projede de aynı sıra: önce kullanılan, sonra kullanan):
0. **İskelet (script):** `nightshift discover finalize` ya da `nightshift layout init` + `nightshift layout facts` `arch/`'ı üretir. Buraya kadar insan okuması gerekmez.
1. **Okuma (paket paket):** `nightshift layout packages` sırayı verir (infra → lib → feature'lar, bağımlılık önce). Her pakette kart kodla karşılaştırılır, `contracts` ve `notes` yazılır, insan onaylayınca `nightshift layout review <katman/paket>` kartı o günkü kaynak özetiyle damgalar. Kaynak değişince kart `bayat` olur (`check` uyarısı PK).
2. **Geliştirme (aynı sırayla):** karar (`decisions.yaml`, onayla) → niyet (`flows/`, onayla) → kod alttan üste → testler (her dal bir test) → `verify --run`.

Akışlar girişten aşağı çıkarılır: giriş → çağırdığı servis metodu → adımlar → dallar. Girişi olmayan servis metodu akış değildir (başka bir akışın adımıdır); taslak başlığında sayılır. Türetilmiş dosyalar (paket kartları dahil) görev dallarında yazılmaz (paralel dallar aynı dosyayı yazar, birleşmede çakışır): ana dalda birleşmeden sonra `nightshift layout facts` ile yenilenir; `check` uyuşmazlığı AR uyarısı olarak gösterir. `facts`, `review`, `baseline` ve `init` alt ajanlara kapalıdır.

Denetimler:
- `check` (her zaman, kapıda): D1/D2 paket amacı ve yüzeyi; F0 akış şeması; F2 gizli bağımlılık (kod, adımlarda olmayan bir pakete gidiyor); F4 akışı olmayan giriş; F7 tanımsız dal (kod, outcomes'ta olmayan bir hata kodu atıyor); F8 HTTP'den giren akışın hata kodu `interface/http/errors.py` `STATUS`'ta yok; O1 başka feature'ın verisine doğrudan erişim. Kod henüz yoksa çelişki sayılmaz (sıfırdan projede eksikleri `plan` verir).
- `verify` (işin akışları için, kapanışta): yukarıdakilere ek olarak her adım kodda, adımlar kodla aynı sırada, her dal kodda, her dalın testi var (`--run` ile koşar). Çıktı yalnız eksik akışları ve eksik satırları basar; `--all` her satırı.
- Bağımlılıklar tip ek açıklamalarından çözülür (kurucu parametreleri, alanlar, yerel atamalar), paket `__init__` yeniden dışa aktarımları izlenir. Tipsiz bağımlılık görünmez.
- `impact`: değişen paketin `__all__` imzaları tabana göre değiştiyse kullananlar da etkilenir; değişen paketi adım olarak kullanan akışların dal testleri her durumda koşar.
- Okuma araçları (dosya açmadan; ajanlar ve guard izinli; çıktı bütçeli): `anchor [<paket> [<kavram>]]` harita ve paket kartı (12'den çok akışı olan feature'da akışlar kavram başına tek satır, ayrıntı kavram adıyla); Dal testi adla bağlanır; aynı ad birden çok dosyadaysa akışa en yakın olan seçilir (servisin alt paketinin test klasörü, sonra feature'ın test ağacı, sonra feature'ı import eden test; smoke gibi canlı gruplar en son), eşit yakınlıkta birden çoksa (ör. `unit/` ve `integration/` aynası) `verify --run` hepsini koşar ve dal ancak hepsi geçerse yeşildir; `audit` bunu "belirsiz bağ" diye gösterir. `audit [<feature>] [--details]` harita denetimi, tek raporda: yapı (check), kapsam (her giriş bir akışta mı), niyet = kod (verify'ın test dışı satırları), test bağı (dal var olan teste bağlı mı; bağsız dalda dalı sınayan test var mı: servisin paketinin testi ya da sınıfı anan test, servis metodunu çağırıyor ve dalın hata kodunu söylüyor; bağlı test metodu ve ucu hiç anmıyorsa şüpheli, test adı birden çok dosyadaysa belirsiz) ve kart durumu; `--write-tests` yalnız tek kanıtlı adayı `test: eksik` yerine yazar (ajanlara kapalı; keşif kendi yazdığı dosyalarda bunu kendisi yapar); `flow-diff [--base REF]` akış dosyası değişikliğinin türü: yalnız açıklama, adımlar koda eşitlendi (giriş, dallar, hata kodları, testler, adımların paketleri aynı) ya da niyet (1 ile çıkar; yalnız bu tür kapanışta onay ister, onaylı risk sınıfında her değişiklik gerekçede görünür); `draft --sync <kimlik>` tek akışın adımlarını koddan yeniden yazar (do/note/writes korunur; yalnız yazar); `flow <kimlik> [--part intent|entry|steps|outcomes]` tek akış (önce özet, her adımda önce `do` cümlesi): niyet, giriş ve servis (kodda dosya:satır), adımlar, dallar ve testleri (dosya:satır); kısa ad tek akışa denk gelirse yeter, dosya adı verilirse içindeki akışlar; `api <paket> [<Ad>]` dışa açık yüzey imzalarıyla (kurucu, açık metotlar, alanlar, enum üyeleri; dosya:satır; 40 satırı aşan yüzeyde yalnız adlar, imza ad verilerek); `packages` kartların okuma sırası ve durumu; `find <ad>` sınıf, fonksiyon, `Sınıf.metot`, uç yolu, akış, hata kodu, kayıt anahtarı ya da test nerede (en çok 20 satır); `errors <feature>` her hata kodu için değer → HTTP durumu → atıldığı satır → akış dalı → test.
- Taban listesi (`arch/baseline.json`): var olan projede eski ihlaller dondurulur; liste yalnız küçülür, büyütmek `--accept-growth` ve kapanışta onay ister. Writer bu komutu çalıştıramaz.

Akış girişleri, her biri kendi kayıt tablosunda doğrulanır (kayıt var ve servisin metodunu çağırıyor):

| Giriş | Yer | Tablo |
|---|---|---|
| `METOT /yol` | `interface/api/routes/<feature>.py` (ya da `admin`); yol = yüzey `PREFIX` + router `prefix` + uç | — (rota) |
| `webhook <sağlayıcı> <olay>` | `interface/webhooks/providers/<sağlayıcı>.py` | `EVENTS` |
| `ws <kanal>` | `interface/realtime/channels/*.py` | `CHANNELS` |
| `tool <ad>` | `interface/mcp/handlers/*.py` | `TOOLS` |
| `event <konu>` | `interface/events/topics/*.py` | `TOPICS` |
| `cli <komut>` | `interface/cli/commands/*.py` | `COMMANDS` |
| `job <tür>` / `schedule <ad>` | `worker/kinds.py` / `worker/schedules.py` | `KINDS` / `SCHEDULES` |
| `call` | başka feature'ın çağırdığı servis | sınıf paketin `__all__`'ında |

Hata kodu taşımayan dallar (aynı yanıtı dönen, sessizce atlayan) `returns` ile yazılır.

Giriş yüzeyleri kararı (ayrıntı `standards/backend/README.md`): `interface/http` taşıma çekirdeğidir, rota taşımaz; `api`, `admin`, `webhooks`, `realtime`, `mcp` onun yanında ayrı paketlerdir ve birbirini import etmez. Küçük projede `main.py` hepsini tek süreçte bağlar; büyüyünce aynı kod yüzey başına ayrı süreçte koşar. Ara katman üç seviyededir: çekirdek (her istek), yüzey (o yüzeyin kimliği), uç (`deps.py`). Hata → HTTP durumu tek tabloda. Şablonlar `standards/backend/surfaces/<ad>/`.

Benimseme (var olan proje):
0. `/nightshift:discover` becerisi aşağıdaki adımları yürütür: sonucu düz dille özetler, her soruda önce dosyaya ya da tablonun yazarlarına bakıp önerir (birden çok özelliğin konusunu taşıyan dosya ya da birden çok özelliğin yazdığı tablo ortaktır), cevabı kullanıcı onaylar, `finalize` öncesi onay alır, sonra `tests.run` komutunu ve `nightshift layout check`'i doğrular.
1. `nightshift discover run` (önerilen; `scripts/discover.py`): projeyi standarda uyduğunu varsaymadan script'le okur. S0 kök (monorepo'da backend'i manifest ve çatıdan bulur), S1 envanter (her dosya bir kez `ast` ile; içerik özetiyle önbellek), S2 graf (yeniden dışa aktarım izlenir; uç → işleyici parametresinin tipi → servis metodu), S3 kanıtlı rol, S4 alanlar (alan klasörü varsa ondan, yoksa katman klasörlerinde tekrar eden adlardan; diğer dosyalar ad, klasör, tablo ve import oylarıyla; oylar çelişirse tahmin yerine soru), S5 mevcut mimari (katman yönü, alan bağları ve döngüleri, veri sızıntısı), S6 standarda eşleme ve taslak `arch/architecture.yaml` ile `nightshift layout check`. Notlar geçicidir (`.claude/discover/`); `nightshift discover report` insan için markdown klasörü üretir; LLM yalnız `nightshift discover questions` satırlarını görür ve `nightshift discover answer` ile cevaplar. `nightshift discover finalize` açık soru kalmadıysa projenin bugünkü mimarisini `arch/` altına döker ve notları siler: `architecture.yaml` (katmanlar, envanter, veri sahipliği), `decisions.yaml` (cevaplar gerekçeleriyle), her feature için `flows/<feature>/<kavram>.yaml` (kavram başına bir dosya, girişten aşağı, `nightshift layout draft` ile; bulunamayan test `test: eksik`, uydurulmaz), türetilen `entries`, `auth`, `tests`, `runtime` dosyaları ve taban listesi (bugünkü ihlaller donar, yenileri engellenir). Standarda uymayan proje taşınmadan anlatılır: `layout: mapped` ve `map:` satırları (`<gerçek kalıp> <mantıksal yer>`, `{name}` bir yol parçası, `-` yok say) gerçek dosyaları nightshift'in katman/paket yerlerine bağlar; araçlar (check, anchor, api, find, errors, verify, plan, impact) mantıksal yerle çalışır, çıktıda gerçek yolu gösterir. Akışlar her yerleşimde `arch/flows/<feature>/<kavram>.yaml`'dadır; bağımlılık ve sahiplik kuralları işler, paket şekli kuralları (zorunlu `__init__`, paket kökünden import, kayıt listeleri) işlemez ve `check` uyum sayısını uyarı olarak verir (UY). Yeni dosya map'teki bir kalıba uymalı; `nightshift layout scaffold` bu yerleşimde yalnız envantere yazar. Eski kısa yol: `nightshift layout init backend --discover` (yalnız zaten standart yerleşimli projeler).
2. `nightshift layout check` → `nightshift layout baseline`: eski ihlaller donar.
3. Akışlar tembel eklenir: bir feature'a dokunan iş önce `nightshift layout draft <feature>` alır. Taslak girişleri, adımları ve hata dallarını koddan, hata dalı testlerini test gövdesindeki kod adından/değerinden bulur. "ok" dalında birden çok aday kalırsa biri büyük olasılıkla sessiz daldır. TODO kalan taslak şemadan geçmez.

## Şekillendirme (`/nightshift:shape`)

Plandan önceki adım: istek, kod yazılmadan önce kullanıcıyla konuşularak ürün ya da özellik tanımına, fazlara ve onaya çevrilir. İki göz vardır: ana oturum (kodu, `arch/`'ı ve eski kararları bilir, kullanıcıyla konuşan tek taraftır) ve `outsider` (her seferinde sıfırdan başlar, yalnız verilen tek belgeyi görür). Bağlamı bilen göz, belgede yazmayanı kafasından tamamlar; bilmeyen göz tamamlayamaz ve boşluğu gösterir.

- **Yeni ürün:** özet ve onay → iki gözün ayrı ayrı çıkardığı sorular → en çok 4 tur, tur başına en çok 4 soru (sorun ve ölçü → özellik kartları → taslak onayı → ilk sürümün davranışı; giriş, platform, hesap yapısı, roller ve gelir soru değil sonucuyla anlatılan öneridir) → `arch/product.md` → taze göz bir kez okur, ana oturum ayıklar → kullanıcı onayı → iskelet ve etkin fazın planı.
- **Keşifle bağlanan proje (bir kez):** `nightshift discover finalize` risk alanları taslağını da yazar (`.claude/ownership.yaml`; `nightshift layout ownership [--write]`: veri modeli, kimlik, yetki ve para paketleri ad ve katmandan tahmin edilip inceleme + onay sınıfına konur, mimari haritası onay ister, kalan kod incelemeden geçer). Ardından şekillendirme özellik haritasını koddan çıkarır, amaçları kullanıcıya doğrulatır ve `arch/product.md`'yi geriye dönük yazar. Taslak tahmindir; kullanıcı onaylar.
- **Var olan ürün:** özet ve etki (`anchor`, `impact`, eski kararlar) → risk sürecin ağırlığını belirler: düşük işte soru yok, ortada tek tur ve akışın `intent`'i, yüksekte iki göz, teknik tasarım, geri dönüş planı ve kod öncesi açık onay. Risk önce tahmin edilir, iş açılınca gerçek dosyalardan yeniden hesaplanır.
- **Soru biçimi:** tek karar, 2–4 seçenek, öneri başta ve gerekçesi, sonradan değiştirmenin bedeli; "bilmiyorum, sen karar ver" her zaman geçerlidir ve varsayım olarak kaydedilir. Geri alınır belirsizlik varsayılır ve onayda listelenir; geri alınmaz olan (veri görünürlüğü, giriş, para, silme, yasal yükümlülük, dış sözleşme) sorulur. Çerçeve, veritabanı, şema ve süre tahmini kullanıcıya sorulmaz.
- **Genişlik başta, derinlik sırası gelince:** bütün özellikler başta kart olarak geçilir (amaç, kullanan, veri, dış servis, bağlılık); ortak altyapı, kütüphane ve veri sahipliği bu kartlardan çıkar ve onaylatılır. Her özelliğin davranışı (dallar, hatalar, testler) fazı etkinleşince, yazımdan hemen önce tasarlanır; yeni özellik bu adımı riski düşük görünse de atlamaz.
- **Planlı paket (`planned:`):** `arch/architecture.yaml`'da tasarımda öngörülen, kodu açılmamış paket. Kodsuz olması hata ya da uyarı değildir; `anchor` "(planlı: kodu yok)" diye gösterir; veri sahipliği ve akış adımı planlı paketi anabilir. Planlı pakete elle dosya yazmak A1 hatasıdır; `nightshift layout scaffold` paketi envantere taşır. Bir ad hem `inventory` hem `planned` içinde olamaz.
- **Fazlar:** Faz 0 yürüyen iskelettir (Faz 1 akışının en ince uçtan uca hâli; gerçek giriş, veri ayrımı, test ve dağıtım hattı), Faz 1 ilk kullanılabilir sürümdür, sonrakiler yalnız başlık ve amaçtır.
- **Sıra kapısı (`scripts/plan.py`):** arşivlenmemiş bir faz varken başka faz etkinleşmez. Sonraki fazlara görev önceden eklenebilir (dağıtılmaz; yalnız etkin faz dağıtılır); paketi önceki bir fazın arch görevi açıyorsa `plan check` bunu kabul eder. Biten faza görev eklenmez. Vazgeçilen fazın görevleri düşürülür, faz arşivlenir.
- **Kayıt:** `arch/product.md` (ürün tanımı, insan onaylı; guard alt ajanların yazmasını engeller), `arch/decisions.yaml` (gerekçe, reddedilen seçenek, `reversible`, `assumption`), akışın `intent` alanı (`problem`, `who`, `success`, `out_of_scope`; şema denetler, koda karşı doğrulanmaz).

## Sağlık gözden geçirmesi (`/nightshift:health`)

Var olan akışlar için üç soru ayrı yerden cevaplanır: "tamam mı" ve "testler geçiyor mu" `nightshift layout verify --run` ile, "doğru mu" yalnız kullanıcıyla. Keşifle gelen akış koddan çıkarıldığı için doğrulaması her zaman tutar; bu yüzden her akış düz dille anlatılıp kullanıcıya onaylatılır. Her akışın sonunda kullanıcının cevabı (`doğru`, `yanlış`, `bilmiyorum`) ve kararları `nightshift layout review <akış> --state … --note …` ile `arch/reviews.yaml`'a yazılır; kayıt akışın niyet ve kod özetini taşır, biri değişince akış `bayat` olur ve yeniden sorulur, `nightshift layout reviews` akış akış durumu verir. Bakılmış akış yeniden sorulmaz. Onaylanan özelliğin paket kartı `nightshift layout review` ile işaretlenir; feature kartının özeti koda ek olarak akış dosyasını da kapsar, ikisinden biri değişince kart bayatlar. Yanlış ya da eksik çıkan akış düzeltme görevi olarak önerilir; beceri kod ya da akış dosyası yazmaz.

## Plan: fazlar ve görevler (`nightshift plan`, `scripts/plan.py`)

Fazlı işin tek yeri `.claude/plan/`: `index.yaml` (faz başına tek satır), `P<n>.yaml` (amaç, çıkış akışları, görev başına tek satır), `backlog.yaml` (birikim: paket + konu başına tek madde), `archive/` (biten fazlar). Görev kimliği `P<faz>-<katman kodu><sıra>` (ör. `P1-I01`); katman kodu ve sırası standardın `plan:` bloğundadır.

- **Durum tek kaynaktan:** görev satırındaki `status`, `work`, `on` alanlarını yalnız nightshift yazar; kaynak iş kaydıdır (`take` → taken, `block` → blocked, `flag` → waiting, `close` → done, iptal → failed). Faz, görevleri bitip çıkış akışlarının hepsi tamamlanmış görevlerce verify edilince kendiliğinden `done` olur.
- **Katman sırası:** fazda alt sıra (core/config → lib, infra → features → interface, worker) bitmeden üst sıranın görevi başlamaz; aynı sıradaki farklı paketler paralel yürür. Aynı pakete iki görev aynı anda dokunmaz; `after` açık bağımlılıktır. `nightshift next` başlatılabilecekleri ve bekleyenleri gerekçesiyle verir.
- **Katmanlı akış ve erteleme:** bir akış birden çok katmanın görevine bölünebilir (servis + dal testleri feature görevinde, uç üst katmanda, ayrı bir dal testi ayrı görevde). Alt katman görevinin kartı, üst görevin yazacağı eksikleri "→ P1-E01 yazar, sen yazma" diye işaretler; giriş dosyası ve `interface/` kayıtları o görevin dosyalarına girmez. `nightshift close` bu eksikleri (giriş, HTTP durumu, adıyla başka göreve verilmiş dal testi) teslim edecek açık görev varsa bekletmez, iş kaydına `deferred` olarak yazar. O görevlerin kapanışı akışı tam ister; teslim edecek görev düşürülürse faz `done` olmaz ve `nightshift plan check` hata verir. Erteleme için iki görev de akışı taşır (`--flow`); akışı yalnız alttaki taşıyor ve girişi henüz kodda olmayan akışta aynı fazda girişin paketine dokunan başka görev varsa `plan check` (ve `plan approve`) bunu uyarıyla söyler.
- **Paket yüzeyi:** kullanan görev başka paketin köküne yazamaz; aynı fazdaki akışın çağıracağı adı üreten görev paket kökünden açar (kartta `açmalı`, kapanışta `yüzey:`; kural [plan show](../commands/plan.md#nightshift-plan-show)).
- **Ortak kayıt dosyaları** (`HANDLERS`, `STATUS`, `KINDS`, `Container`, `SURFACES`): birçok görev aynı anda açabilir; her girdi kendi satırındadır, iş yalnız satır ekler (`nightshift close` değişen ya da silinen satırı reddeder), `.gitattributes` `merge=union` iki dalın eklemelerini yan yana birleştirir.
- **Bağımlılık dalları:** `nightshift take` tamamlanmış görevlerin dallarını yeni worktree'ye birleştirir ve tabanı oraya taşır; `nightshift claim` bekleyen işe beklediği görevin dalını birleştirir.
- **Bayrak:** writer kendi paketinin dışındaki değişikliği yazmaz; `nightshift flag W-xxxx <paket|akış> "<neden>"` önerilmiş bir görev açar (ya da fazdaki açık göreve bağlar) ve işi bekletir. Öneri ancak insan onayıyla (`nightshift plan approve`) dağıtıma girer. Bayrak yalnız aynı ya da alt katmana açılır: üst katman beklenmez (bekleyen iş girişin kilidini tutar, karşılıklı kilit olur); üst katman için `--backlog`. Reviewer `--backlog` ile birikime yazar.
- **Düşürme:** `nightshift plan drop` üzerinde iş olan görevi ve açık bir görevin `after` ile beklediği görevi düşürmez; düşürülen görev iş kaydından geri dirilmez. `nightshift next` aynı turda dosyaları kesişen görevleri birlikte önermez (paket adı farklı olsa da).
- **Okuma araçları (kısa çıktı):** `nightshift plan`, `nightshift plan tasks [P] [--layer] [--kind] [--status] [--flow]`, `nightshift plan show <görev>` (görev kartı: paketin amacı ve yüzeyi, bağımlılık durumu, akış ve eksikleri, dosyalar, kayıt dosyaları, bitme ölçütü; en fazla 40 satır), `nightshift plan check`, `nightshift next`.
- **Yetki:** okuma herkese; `plan init|phase|add|approve|drop|advance|accept-skip|triage`, `take`, `close`, `archive` ana oturumun; `flag` writer'ın ve deployer'ın (reviewer yalnız `--backlog`); guard zorlar.
- **Plan onayı (`nightshift plan approve P<n> --why`):** faz dosyasına `approved` (kullanıcının sözü, kapsanan görevler, riskli olanlar) yazar; `plan check` hatası varken reddeder; fazdaki önerilmiş görevleri `todo` yapar. Riskli görev = arch türü ya da sınıfı `requires.approval` isteyen görev; `plan check` bunları `onay` satırıyla önceden gösterir. Kapanışta (`close_problems`) onay gereken işin görevi onaylı planın kapsamındaysa plan onayı insan onayının yerine geçer; reviewer raporu (uygun, güncel commit) yine şarttır, kapanış olayına `approval: plan P<n>` yazılır. Kapsamaz: onayda riskli olarak listelenmemiş görev, onaydan sonra eklenen görev (onaylı fazda kullanıcı onaylayana kadar dağıtılmaz), insanın son sözü ret ise, arch olmayan görevde mimari bildirimi, karar ya da akış sözleşmesi değişikliği.
- **Yerel birleştirme (`nightshift close --merge`):** kapanan işin dalı ana çalışma dizininin o anki dalına `--no-ff` birleşir (push yok). Çakışmada yalnız kendi başlattığı birleştirme geri alınır (kullanıcının yarım birleştirmesine dokunmaz), iş kapalı kalır, olay `merge_failed` yazılır; birleşemeyen iş ana dala girene kadar `nightshift next` yeni görev vermez. Plan onayı onay anındaki dalı kaydeder; ana dizin başka daldaysa birleştirmez. Klasör olarak verilen görev dosyalarında (ör. `src/app/infra/store/`) sınıf, klasörün içindeki daha dar ve sıkı alanı da sayar.
- **Faz geçişi (`nightshift plan advance`):** etkin faz bitmişse (çıkış 3 değilse) biten fazın görev dallarını yerelde birleştirir (çakışmada çıkış 5, arşivlemez), birikimde karar bekleyen `security`/`data` maddesi varsa durur (çıkış 3, `plan triage`), bütün test takımını ana dalda bir kez koşar (kalan test ya da `plan accept-skip` ile kabul edilmemiş atlanan test çıkış 3, arşivlemez), fazı arşivler, sıradaki planlı fazı yalnız onaylıysa, onaydan sonra eklenen görevi yoksa ve `plan check` temizse etkinleştirir; değilse çıkış 3; etkin faz hâlâ sürüyorsa çıkış 1. `nightshift next` faz bittiğinde bu komutu söyler.
- **Sabah raporu (`nightshift digest [--hours N]`):** plan tahtası, son plan onayından ya da 24 saatten beri (hangisi daha eskiyse; `--hours` ile sabitlenir) biten işler (birleşme durumu, onay türü), kenara alınan işler ve soruları, bekleyen görevler ve nedenleri, onay bekleyen öneriler, sıradaki fazın onay durumu ve sonunda numaralı "senden beklenen" listesi. Yalnız okur.
- **Arşiv:** `nightshift archive [--days N]` biten fazı `archive/` altına (yanında `<faz>.summary.md`: iş başına durum, commit, risk, hüküm, inceleme sayısı, onay nedeni), kapanmış iş kayıtlarını olaylarıyla `.claude/work/archive/<faz>.jsonl`'e (bakım şeridi ve plansız iş `<yıl>.jsonl`'e) taşır; kimlikler yeniden kullanılmaz.
- **Bakım şeridi (`M`):** plan dizininde kalıcı, fazsız şerit (`M.yaml`, durum `lane`). Görevleri tek tek onaylanır, faz bitişini, geçişi ve arşivi tutmaz; `next` onları faz görevlerinden sonra dağıtır; `plan triage <B> plan` `--task`'sız buraya onaylı (`todo`) `fix` görevi açar. Ayrıntı: [plan.md](../commands/plan.md).

## Dağıtım standardı

`deploy/` kapalı yerleşimdir ve senaryosu `arch/architecture.yaml` içindeki `deploy:` bloğundadır (`single`, `local-prod`, `staged`; ortamlar, kenar: nginx/cloudflare, izleme, uygulamalar). Dosya adları her senaryoda aynıdır; senaryo hangilerinin zorunlu olduğunu söyler. `scripts/deploymap.py` zorunlu dosyaları, izinli yerleri, taşıma önerilerini ve doğrulama komutlarını türetir; `nightshift layout check` P0–P11 kodlarıyla denetler (taban listesine girmez), `nightshift layout deploy` haritayı basar, `nightshift layout deploy-init` bloğu ve eksik iskeletleri yazar (var olan ve taşınınca gelecek dosyaya dokunmaz). Senaryo bir mimari karardır: `/nightshift:shape` sorar, `arch/decisions.yaml`'a yazılır. Ayrıntı: `standards/deploy/README.md`.

## Testler

Testler yalnız standart kütüphane ve geçici git depoları kullanır; ağ ve ücretli servis gerekmez. Testlerin geçici depo açabilmesi için git kimliği tanımlı olmalıdır (CI bunu `git config --global` ile ayarlar).

```bash
python3 -m unittest discover -s tests          # bütün birim testleri
python3 -m unittest tests.test_session_context # tek modül
python3 scripts/guard_bash.py --self-test      # Bash koruması öz-testi
python3 scripts/guard_scope.py --self-test     # yazma kapsamı öz-testi
python3 scripts/guard_read.py --self-test      # okuma sınırı öz-testi
claude plugin validate .                       # eklenti bildirimi
```

| Dosya | Neyi sınar |
|---|---|
| `tests/test_nightshift.py` | `bin/nightshift`: iş yaşam döngüsü, kilit, kapanış kapıları, guard'lar, şemalar, örnek sahiplik dosyası, bağımsızlık denetimi |
| `tests/test_plan.py` | `nightshift plan`, `next`, `take`, `flag`, `digest`, `archive` |
| `tests/test_layout.py` | `nightshift layout`: yerleşim ve ad kuralları |
| `tests/test_archmap.py` | Proje haritası, akış doğrulaması, giriş yüzeyleri (yüzey şablonları FastAPI yoksa atlanır) |
| `tests/test_flow_standard.py` | Akış dosyası standardı uçtan uca; ayrıca beceri, ajan, belge ve örneklerin eski akış düzenini öğretmediğini denetler |
| `tests/test_discover.py` | `nightshift discover` |
| `tests/test_docs.py` | Belgeler kodla eşit: her komut ve kural kodu anlatılmış, her göreli bağlantı var |
| `tests/test_deploy.py` | Dağıtım standardı (P kodları) |
| `tests/test_uimap.py` | Frontend sözleşmesi (U kodları) |
| `tests/test_env.py` | `nightshift env` |
| `tests/test_issue.py` | `nightshift issue` ve temizleyici |
| `tests/test_session_context.py` | SessionStart izin tablosu ve beceri ayarlarıyla tutarlılığı |
| `tests/surface_smoke.py` | Yüzey şablonlarının gerçek FastAPI ile davranışı; `python tests/surface_smoke.py <init edilmiş projenin src kökü>` ile elle koşulur |

CI (`.github/workflows/tests.yml`) Python 3.11 ve 3.13'te `python3 -m unittest discover tests` ile üç koruma öz-testini (`guard_bash.py`, `guard_scope.py`, `guard_read.py`) koşar.

Ölçüm düzeneği (`benchmarks/`): aynı isteği nightshift'li ve nightshift'siz kollara verip sonucu gizli kabul testleriyle karşılaştırır. Ayrıntı ve görev listesi: [`benchmarks/tasks.md`](../../benchmarks/tasks.md). Düzeneğin kendi sağlamlık testi: `python3 benchmarks/run.py --selftest`.

Eklentiyi düzenledikten sonra açık Claude Code oturumunda `/reload-plugins` çalıştır.

### Bağımsızlık kuralı

Paket hiçbir projeye bağlı değildir. Depoda izlenen dosyalarda projeye özgü ad ya da ev klasörü yolu bırakılmaz; `tests/test_nightshift.py` içindeki `IndependenceTests` bunu yasaklı sözcük listesiyle denetler. Örnek alan adı olarak `example.com` kullanılır.

## Sürüm ve CHANGELOG düzeni

- Sürüm `.claude-plugin/plugin.json` içindeki `version` alanındadır; `nightshift --version` onu okur. Katalog `marketplace.json`'dadır.
- [`CHANGELOG.md`](../../CHANGELOG.md) en yeni sürüm üstte olacak biçimde tutulur. Sürüm yayımlanana kadar değişiklikler en üstteki "Yayımlanmadı" başlığında toplanır; sürüm çıkınca bu başlık sürüm numarasını alır.
- Her sürüm bir giriş paragrafıyla (neyin ürünü olduğu, neyin bilerek alınmadığı) başlar, sonra madde madde değişiklikler gelir. Kullanıcıyı etkileyen davranış değişikliği ve yükseltme notu açıkça yazılır.
- Bir değişikliğin dayanağı (test, deney, saha koşusu) maddede belirtilir.
- Değişiklik yapan herkes: davranış değiştiyse ilgili belgeyi ([../README.md](../README.md)) ve rol dosyasını ya da beceriyi aynı değişiklikte günceller; kural varsa onu zorlayan script ya da test de aynı değişiklikte gelir (bkz. ilkeler).
