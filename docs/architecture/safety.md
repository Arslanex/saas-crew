# Güvenlik: hook'lar, guard'lar ve insanın sözü

Bu belge nightshift'in kuralları metinde bırakmayıp nasıl zorladığını anlatır: hangi hook neyi neden engeller, ret mesajları nasıl görünür, `.env` nasıl korunur, push, PR ve dağıtım neden her zaman insan işidir, issue temizleyicisi ne yapar ve gizlilik politikasının özeti. Ajanlara gece iş bırakmadan önce neye güvenebileceğini bilmek isteyen herkes ve guard kodunu değiştirecek katkıcı için.

## Temel fikir

Kural metinde yazılı kalırsa ajan unutur ya da yanlış yorumlar. nightshift kuralı script ya da CI ile zorlar. Koruma katmanları şunlardır: iş kaydındaki dosya kapsamı, rol başına komut izin listesi, kapanış kapıları ve ana oturumun izin tablosu. Hepsi şüphede engeller.

## Hook'lar

`hooks/hooks.json` dört hook tanımlar. Eklentiler ajan dosyasının içinde hook tanımlayamaz; bu yüzden korumalar eklentinin ortak hook dosyasındadır. Hook girdisi alt ajan çağrısında `agent_type` taşır (`nightshift:tester` gibi) ve script buna göre süzer. Bash ve okuma korumaları alt ajan olmayan çağrıya (ana oturuma) karışmaz; tek Bash istisnası nightshift deposuna elle issue açmaktır. **`guard_scope` istisnadır:** ana oturum da bir iş worktree'sinin (`<proje>-wt/W-xxxx`) içine yazıyorsa o işin kaydına ve yerleşim kurallarına bağlanır; worktree dışına yazarken karışmaz.

| Hook | Tetiklenir | Script | Hata olursa |
|---|---|---|---|
| PreToolUse `Bash` | her Bash çağrısından önce | `scripts/guard_bash.py` | engeller (`onFailure: block`, 10 sn) |
| PreToolUse `Edit\|Write\|NotebookEdit` | her dosya yazımından önce | `scripts/guard_scope.py` | engeller (10 sn) |
| PreToolUse `Read\|Grep\|Glob` | her okumadan önce | `scripts/guard_read.py` | engeller (10 sn) |
| SessionStart | oturum başında, devamda, sıkıştırmadan sonra | `scripts/session_context.py` | oturumu durdurmaz (5 sn) |

Koruma hook'ları şüphede engeller: girdiyi ayrıştıramazsa çıkış kodu 2 ile reddeder. SessionStart hook'u hata verirse sessiz kalır.

### guard_bash.py: komut izin listesi

**Ne denetler.** Rol başına Bash komutunu.

- **tester ve reviewer:** yalnız okuyan komutlar (`cat`, `ls`, `grep`, `rg`, `find`, `head`, `tail`, `wc`, `git` okuma, `sed -n 'A,Bp'`), `nightshift` okuma komutları ve projenin `ownership.yaml`'daki test ve lint komutları.
- **writer:** serbest komut, ama `nightshift` yaşam döngüsü komutları (`open`, `claim`, `round`, `approve`, `reject`, `close`, `cancel`, `take`, `archive`, `rescope`) sarmalayıcıyla da kapalıdır (`/yol/nightshift`, `python3 .../nightshift`, `env`, `command`, `xargs`, `bash -c`). `git push`, `remote`, `tag`, `switch`, `fetch`, `pull`, `merge`, `rebase` (yalnız tek başına `--abort`/`--continue`/`--skip`/`--quit` açık), `cherry-pick`, `am`, `read-tree`, `update-ref`, `commit-tree`, başka dalın içeriğini alan `checkout <dal> <yol>`, `restore --source <dal>`, `reset <dal>` (HEAD'e göre, `ORIG_HEAD` ya da commit kimliğiyle açık; bu bir ret listesidir, `git diff … | git apply` gibi yolları kapatmaz: asıl güvence kapanışın kapsam ve türetilen dosya denetimidir), dal açma, `gh` ve iş kayıtlarına, plana, `arch/decisions.yaml` ile `arch/baseline.json`'a Bash ile yazmak kapalıdır. `git -C` yalnız iş worktree'sine gider. Olağan satır içi kod yazımları da yazarda reddedilir: `python3 -c`, `uv run python -c`, `node -e`, `npx tsx -e`, `perl -e`, `ruby -e`, `php -r`, `fish -c`, `awk` içinde `system()`, yorumlayıcıya stdin'den kod (`echo … | python3`), `python3 -m timeit`/`pdb` gibi kod alan modüller; `timeout`, `find -exec`, `xargs`, `env -S` ardındaki kabuk ve yorumlayıcı metni de denetlenir. git'te komut koşturabilen ayarlar kapalıdır: `-c` yalnız güvenli anahtarlarla (`user.*`, `color.*`, `core.quotepath` …), `git config` yazma, `GIT_*`/`PAGER`/`EDITOR` ataması ve `xargs git` reddedilir. Amaç kodun kapsamdaki bir dosyaya yazılıp koşulması, böylece diff'te görünmesidir. Bu bir ret listesidir ve kod çalıştırabilen her aracı kapsamaz; yazarın kapsamına yazıp koşturduğu bir betiğin içini de guard görmez. Böyle bir aşma diff'te kalır; asıl güvence yazarın değişikliğinin inceleyiciden ve kapıdan geçmesi, `git push` ile yayının ana oturumda kalmasıdır.
- **deployer:** yalnız izin listesi ve yalnız iş worktree'sinin içi: `docker compose ... config --quiet`, `cloudflared tunnel ... ingress validate`, `bash -n`, seçeneksiz `shellcheck`/`actionlint`/`hadolint`/`yamllint`, `git -C <worktree>` ile okuma, `add`, `commit`, `mv`.
- **Bütün alt ajan rollerinde (writer dahil):** kabuğun koruma satırından farklı okuyabileceği her yazım tümden engellenir: `#` yorumu, `$'...'`, komut değiştirme (`` ` ``, `$(`), `${}`, yönlendirme (`>`, `<`, heredoc), arka plan (`&`). Güvenli yönlendirmeler (`2>&1`, `> /dev/null`) serbesttir.
- **ana oturum:** tek kural: nightshift deposuna issue elle açılmaz (aşağıda).

**Neden.** Rol ayrımı, bir ajanın kendi işini onaylamasını önler. Tester dosya değiştirirse "kanıt" anlamsızlaşır.

Ret örnekleri (gerçek çıktılar):

```text
guard_bash: nightshift:tester: izin listesinde olmayan komut: rm
guard_bash: nightshift:tester: yönlendirme, heredoc ve süreç değiştirme engelli — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi nightshift gate W-xxxx test -- <yol> ile koş
guard_bash: nightshift:writer: yönlendirme, heredoc ve süreç değiştirme engelli — dosya değiştirmek için Edit/Write aracını kullan; çok satırlı commit mesajı için birden çok -m ver; testi nightshift gate W-xxxx test -- <yol> ile koş
guard_bash: nightshift:reviewer: komut değiştirme ya da değişken genişletme engelli — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi nightshift gate W-xxxx test -- <yol> ile koş
guard_bash: nightshift:writer: git push yazara kapalı; dışa açık işlem ana oturumun ve kullanıcının
guard_bash: nightshift:writer: nightshift close yazara kapalı; işi ana oturum yürütür
guard_bash: nightshift:deployer: docker compose yalnız 'config --quiet' (doğrulama); container başlatmak, kurmak ve çekmek kullanıcının ya da tester'ın
```

Mesajın sonundaki ipucu role göredir: yazan roller (writer, deployer) için Edit/Write, okuyan roller (tester, reviewer) için Read/Grep ya da `sed -n`.

**Nasıl düzeltilir.** Komut gerçekten gerekiyorsa ajan `nightshift block W-xxxx yetki-yok "<ne gerekiyor>"` yazar ve bu sana sorulur; ya da komutu sen çalıştırırsın. Kapı komutu `ownership.yaml`'da yazılı hâliyle koşulur: araya bayrak eklenirse "kapı komutu olduğu gibi koşulur" der.

**Öz-test:** `python3 scripts/guard_bash.py --self-test`.

### guard_scope.py: yazma kapsamı

**Ne denetler.** Yazılan yolun iş worktree'sinde (`<proje>-wt/W-xxxx`) ve iş kaydındaki dosyalardan biri olması. Writer yalnız bir iş worktree'sine yazar; deployer ayrıca yalnız dağıtım dosyalarına (`deploy/`, `.github/workflows/`, `Dockerfile`, `.dockerignore`, `.env.example`) yazar; tester ve reviewer hiç yazamaz. Worktree'de `arch/architecture.yaml` varsa yeni ya da değişen dosyanın yerleşimi ve adı kapalı yerleşime uymalıdır (yasak adlar: `utils`, `helpers`, `common` …). Kapalı işe yazım reddedilir. **Ana oturum da** bir iş worktree'sinin içine yazarsa aynı iş kaydı ve yerleşim denetimine tabidir (kapsamdaki dosya dışına, kapalı işe ya da yasak ada yazamaz); worktree dışında karışılmaz.

**Neden.** İşin kapsamı kilidin dayanağıdır; kapsam dışı yazım başka işin kilidini çiğner.

```text
guard_scope: src/app/features/identity/service.py W-0002 iş kaydında yok (izinli: src/app/lib/passwords/, tests/unit/lib/passwords/); nightshift block yetki-yok ile dur
guard_scope: nightshift:writer yalnız iş worktree'sine yazar (.../<repo>-wt/W-xxxx), bu yol dışında: <proje>/src/app/lib/passwords/hashing.py
guard_scope: nightshift:tester dosya değiştiremez
guard_scope: src/app/lib/passwords/utils.py kapalı yerleşime uymuyor: [A2] yasak dosya adı 'utils': torba ad; yeri nightshift layout scaffold ile aç, olmuyorsa nightshift block yetki-yok ile dur
```

**Nasıl düzeltilir.** Dosya gerçekten gerekiyorsa `nightshift block W-xxxx yetki-yok` (ya da plan görevinde `nightshift flag`) ile bildir; kapsam görevin bugünkü dosyalarına uymuyorsa sen `nightshift rescope W-xxxx` çalıştırırsın. Yeni paketi elle değil `nightshift layout scaffold` ile aç. **İstisna:** Bash ile yazılan dosyayı hook görmez; `nightshift close` ve CI (`nightshift scope`) yakalar.

**Öz-test:** `python3 scripts/guard_scope.py --self-test`.

### guard_read.py: okuma sınırı

**Ne denetler.** `Read`, `Grep` ve `Glob` çağrılarını. Deployer yalnız iş worktree'sinin içini okur. Writer, tester ve reviewer `.env` dosyalarını (`.env`, `.env.production`; `.env.example` hariç) okuyamaz. Sınır: Read için `file_path`, Grep ve Glob için yalnız `path` alanına bakılır; klasör yoluyla yapılan arama ya da yalnız desende geçen `.env` engellenmez.

**Neden.** Worktree yalnız depoya kayıtlı dosyaları taşır; `.env` ve ev klasöründeki kimlik dosyaları orada yoktur. Deployer'ın okuması sır içerebilecek yerlere değmez.

```text
guard_read: nightshift:writer: .env değeri okunmaz; anahtar adları, dolu/boş ve eksikler için nightshift env keys | nightshift env check
guard_read: /etc/hosts: iş worktree'sinin (<worktree>) dışında; deployer yalnız iş worktree'sinin içini okur
```

**Öz-test:** `python3 scripts/guard_read.py --self-test`.

### session_context.py: ana oturumun izin tablosu

SessionStart hook'u, `arch/architecture.yaml` olan bir projede ana oturuma izin tablosunu verir (aşağıda). Proje dışında ve hata durumunda sessizdir; bekleyen issue taslağı varsa onu da hatırlatır.

## `.env` koruması

Üç katman vardır:

1. **Writer, tester ve reviewer `.env` okuyamaz.** Tester ve reviewer için bu kesin bir sınırdır (yalnız okuyan komutlar, `bash -c` yok); writer'da açık komutları ve satır içi kodu keser; yazarın kapsamına yazıp koşturduğu bir betiği ya da kabuk değişkeniyle kurulmuş bir adı değil (bunlar diff'te ya da komut satırında görünür kalır). Bash'te `.env` adını ya da noktayla başlayıp `.env`'e açılabilecek bir glob'u (`.env*`, `.en?`, `.[e]nv`, `.*`, `.{env,x}` gibi) içeren komut reddedilir; kabukta `*` baştaki noktayla eşleşmediği için `ls src/*`, `cat *` serbesttir; Read/Grep/Glob'ta `.env` yolu reddedilir. Deployer ise yalnız iş worktree'sinin içini okuyabilir ve worktree `.env` taşımaz; `nightshift env` komutu deployer'a tümden kapalıdır.
2. **`nightshift env` değer basmaz.** `nightshift env keys` anahtar adını, dolu/boş bilgisini ve `.env.example`'daki açıklamayı verir; `nightshift env check` eksik ve fazla anahtarları verir. Writer, tester ve reviewer yalnız bu iki alt komutu çalıştırabilir; `set` ve `unset` ana oturumundur.
3. **Sır değeri sohbete girmez.** Bir sırrı yazmak için kendi terminalinde `nightshift env set ANAHTAR --stdin --file <dosya>` koşarsın.

`.env` depoya girmemelidir. Girerse `nightshift layout check` `P4` hatası verir (sır dosyası depoda); dosyayı silmek yetmez, sır git geçmişinde kalır ve değiştirilmesi gerekir. Klasör taraması da kapalıdır ve denetim beyaz listedir: güvenli olduğu gösterilemeyen tarama reddedilir. `grep` için bilinen güvenli bayraklar (`-n -i -l -c -w -v -A -B -C -e -f` ve eşleri) dışındaki her bayrak ve dosya olmayan her yol (`.`, `src`, `*`; `cd` sonrası her göreli yol) özyineleme sayılır, çünkü Claude Code'un `grep`'i dizinleri `-r` olmadan da gizli dosyalarla tarar. Özyinelemeli `grep` ancak bitişik `--exclude='.env*'` ya da yalnız `*.<kod uzantısı>` biçiminde `--include` ile geçer (`grep -rn KEY --include='*.py' .`); `grep -n KEY src/a.py` gibi dosya adıyla arama serbesttir. `rg` varsayılanda gizli dosyalara girmez; `--hidden`, `-.`, `-uu`, `*.<kod uzantısı>` dışında bir pozitif `-g`, `--iglob` ya da `--type-add` varsa son glob `-g '!.env*'` olmalı. `git grep --untracked`/`--no-index`, tırnak dışı parantez (zsh `*(D)`) reddedilir; `bash -c`/`sh -c` metni (`-ec`, `-c --` biçimleri dahil) de aynı denetimden geçer; kabuğa stdin'den betik vermek (`echo … | bash`, `bash -s`) reddedilir. Sınır: guard komut satırını denetler, koşulan betiğin ya da testin içeriğini görmez. Yazar iş dosyalarına yazdığı bir betikle `.env`'i okuyabilir; bu koruma kazara okumayı ve açık komutları keser, kasıtlı bir aşmaya karşı tek başına yeterli değildir. Bu yüzden yazarın diff'i inceleyiciden geçer. Kod uzantılı `--include`/`-g` (`*.yaml`) `.env.yaml` gibi kod uzantılı bir sır dosyasını kapsar; böyle bir dosya varsa `-g '!.env*'` ya da `--exclude='.env*'` ekleyin. `git diff --no-index` de reddedilir. **Sınırlar:** Ana oturum guard dışıdır; izin tablosu ona `.env` okumamayı söyler ama teknik kilit yoktur. Yazma, değer göstermeyen `nightshift env` ile yapılır.

## Push, PR ve dağıtım insan işidir

Hiçbir ajan şunları yapamaz: `git push`, PR açmak (`gh pr`), sürüm yayımlamak (`gh release`), workflow tetiklemek, sunucuya bağlanmak, container başlatmak, production'a dokunmak. Writer ve deployer için guard bunları engeller. Ana oturum için üç şey birlikte çalışır: izin tablosu (push her zaman sana sorulur), senin `.claude/settings.json` `deny` kuralların ([../before-you-start.md](../before-you-start.md#claude-code-izin-ayarı)) ve nightshift'in hiçbir komutunun push yapmaması. `nightshift close --merge` yalnız yerelde birleştirir. Sebep: bunlar geri alınamaz ve dış dünyayı etkiler. Gece yürütmede de değişmez ([../execution/overnight.md](../execution/overnight.md)). `nightshift cancel` yalnız insan içindir; guard writer, tester ve reviewer için engeller.

## Ana oturumun izin tablosu

Ana oturum da aynı çizgide durur. nightshift projesinde her oturumun başında eklenti bir izin tablosu verir. Tablo eklentiyle geldiği için eklenti güncellenince her projede kendiliğinden güncellenir. Dört bölümden oluşur:

**Sormadan yapılır (okuma ve ölçme):** `nightshift layout check`, `audit`, `verify`, `flow`, `anchor`, `api`, `find`, `errors`, `plan`, `impact`, `packages`, `reviews`, `flow-diff`, `deploy`, `system`; `nightshift plan` (görüntüleme), `nightshift next`, `nightshift digest`; `git status`, `diff`, `log`; kod ve test dosyalarını okumak; testleri koşmak; `nightshift env keys` ve `nightshift env check`.

**Senin açık onayını ister (her biri ayrı sorulur, bir onay sonrakine geçmez):**

- `arch/flows/` ve `arch/product.md` değişikliği (kodun bugünkü davranışını kayda yazmak da);
- `arch/decisions.yaml`'a karar yazmak;
- `nightshift layout deploy-init` (önce `--dry-run`);
- `nightshift layout audit --write-tests`, `nightshift layout review`, `nightshift layout baseline --accept-growth`;
- planı değiştiren `nightshift plan` komutları (`phase`, `add`, `approve` …);
- ana çalışma dalında commit (iş dalındaki commit nightshift akışının parçasıdır) ve her push; isteğinin dışında kalan her dosya değişikliği;
- `nightshift issue send`;
- `nightshift env set` ve `unset`;
- `nightshift approve`, `nightshift reject`, `nightshift plan approve`: yalnız senin bu oturumdaki sözünle, `--why` senin sözündür; model kendiliğinden onaylamaz.

**Yalnız sen başlatırsın:** `/nightshift:describe`, `/nightshift:discover`, `/nightshift:health`, `/nightshift:shape`, `/nightshift:start` ve `/nightshift:work`. Model bunları çağıramaz; gerektiğinde sana yazacağın komutu söyler. `/nightshift:issue` bu listede değildir: model çağırabilir, ama issue'yu yalnız `nightshift issue send` ve senin o taslak için verdiğin evet gönderir.

**Sessizlik onay değildir.** Onay sorusu bir kez sorulur ve cevap beklenir. Kayıt (`arch/`) ile kod çelişirse kayıt kendiliğinden koda uydurulmaz; hangisinin doğru olduğu sana ürün kararı olarak sorulur.

### Onaylı plan istisnası

Onaylı plan tek istisnadır: planı (onay isteyen görevleri ayrıca listelenmiş hâliyle) `nightshift plan approve` ile onayladıysan `/nightshift:start planı yürüt` sana sormadan yazar, test eder, inceletir, kapatır, yerel dala birleştirir ve sıradaki onaylı faza geçer. Takılan işi kenara alıp bağımsız işlere devam eder; sabah `nightshift digest` raporu kararlarını tek listede toplar. **Push, PR, deploy, plan değişikliği, mimari karar ve dışa açık işlemler yine sana sorulur** (tam liste: [../execution/overnight.md](../execution/overnight.md#ajanın-kendi-yaptıkları-ve-sabaha-bıraktıkları)). Plan onayı reviewer incelemesinin yerine geçmez.

## Kapanış kapıları

`nightshift close` ajanların atlayamayacağı son kapıdır. Şu durumlarda kapanmaz: kanıt commit'i HEAD ile aynı değil, tester raporu kirli ağaçta alındı, gereken inceleme ya da onay yok, iş branch'inin taban commit'ine göre değişen dosyalardan biri iş kaydının dışında, kayıtta taban yok, `arch/architecture.yaml` silindi, kapı geçmedi, mimari ihlal var. Hassas değişiklikte onay şarttır: `arch/architecture.yaml` ya da `arch/decisions.yaml` değişti, akış niyeti değişti, kırıcı API değişikliği (`*Out`'tan alan çıkması, `*In`'e zorunlu alan eklenmesi gibi).

## Issue temizleyicisi

nightshift'in kendi kuralı ya da aracı işi engellerse ajan taslak yazar (`nightshift issue draft`); alt ajanlar yalnız taslak yazabilir, gönderemez. Ana oturum sana tam metni gösterir (`nightshift issue show`) ve **yalnız o taslak için verdiğin "evet" ile** `nightshift issue send` çalışır. Gönderilen metin gösterilenle aynı olmalıdır; gösterildikten sonra değişirse gönderim reddedilir. Hedef nightshift'in herkese açık deposudur, hesap olarak makinendeki `gh` girişi kullanılır.

Gönderilmeden önce temizleyici metinden şunları çıkarır: proje yolu ve adı, ev dizini, git uzak adresi, e-postalar, gizli anahtar biçimleri (token, `SECRET=...` atamaları, bearer), IP adresleri, alan adları, nightshift'te geçmeyen kod adları ve proje dosya yolları. Temizleyici bir güvenlik ağıdır; metni gönderilmeden önce yine de oku. Projenin kendi hataları, kod parçaları ve veriler gitmez. Ana oturumda nightshift deposuna `gh issue create` ile doğrudan issue açmayı guard engeller:

```text
guard_bash: nightshift deposuna issue yalnız nightshift issue send ile açılır (metin temizlenir ve önce kullanıcıya gösterilir): nightshift issue draft → nightshift issue show → kullanıcı onayı → nightshift issue send
```

Başvuru: [commands/issue.md](../commands/issue.md).

## Gizlilik

Özet (tam metin: [`PRIVACY.md`](../../PRIVACY.md)):

- nightshift bir Claude Code eklentisidir ve senin makinende çalışır. Kendi sunucusu yoktur; kullanım verisi ya da telemetri toplamaz ve kendiliğinden hata raporu göndermez.
- Bütün durum projenin klasöründe, düz dosyalarda durur (`arch/`, `.claude/ownership.yaml`, `.claude/rules/`, `.claude/work/`, `.claude/plan/`, `.claude/discover/`, `.claude/nightshift/issues/`). Bunları depoya ekleyip eklememek senin kararındır.
- Dışarı giden iki yol var. **Context7:** Kullanan ajanlar writer ve deployer'dır: writer yalnız kurulu paketten doğrulayamadığı bir kütüphane API'si için, deployer araç sözdizimini (compose, nginx, Actions) yazmadan önce sorgular; giden veri kütüphane adı ve ajanın yazdığı soru metnidir, anahtar ya da hesap bilgisi gitmez. Kapatmak için `claude` içinde `/mcp` ya da eklentinin `.mcp.json` dosyasındaki `context7` girdisini sil; kapalıyken writer kurulu paketten doğrulamaya devam eder. **nightshift issue:** yalnız senin onayınla, temizlenmiş metinle.
- Model çağrıları Claude Code üzerinden yapılır; orada Anthropic'in koşulları geçerlidir.

## İlgili

[agents.md](agents.md), [troubleshooting.md](../troubleshooting.md), [internals.md](internals.md).
