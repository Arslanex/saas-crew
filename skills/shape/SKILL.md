---
name: shape
description: Bir isteği kod yazmadan önce şekillendirir: soruları doğru sırayla sorar, ürünü ya da özelliği tanımlar, fazlara böler, kullanıcının onayını alır. Yeni ürün ve var olan projeye özellik için. İstek metnini argüman olarak alır.
argument-hint: <istek>
disable-model-invocation: true
---
İstek: $ARGUMENTS

Kullanıcıyla konuşan tek sen varsın (bağlama hakim göz). İkinci göz `nightshift:outsider` alt ajanıdır: yalnız ona verdiğin tek belgeyi görür. Bu akışta kod yazılmaz, iskelet kurulmaz, görev açılmaz; çıktı onaylı bir tanım ve etkin fazın planıdır. Yürütme `/nightshift:start` ile yapılır.

## 0. Hangi yol?

- `arch/product.md` yoksa ve proje boşsa: **Yol A (yeni ürün)**.
- Kod var ama `arch/` yoksa: önce `/nightshift:discover` öner; keşif bitmeden şekillendirme yapma.
- `arch/` var ama `arch/product.md` yoksa (keşifle bağlanmış proje): önce **Bağlama** adımı, sonra Yol B.
- İkisi de varsa: **Yol B (var olan ürüne değişiklik)**.

## Kullanıcıyla konuşma kuralları (her iki yolda)

- **Önce anladığını söyle.** İsteği çözüm önermeden tek paragrafta özetle ("Şunu anladım: …; doğru mu?"). Onaylanmadan soru turuna geçme.
- **Soru bir karardır.** Her soru şunu taşır: neye karar veriliyor (tek cümle, günlük dille), 2–4 seçenek, önerdiğin seçenek başta ve tek cümle gerekçesi, sonradan değiştirmenin bedeli ("sonradan değişir" / "sonradan değiştirmesi pahalı"). `AskUserQuestion` kullan; her soruda "bilmiyorum, sen karar ver" geçerli bir cevaptır: önerini uygula ve varsayım olarak kaydet.
- **Tur başına en çok 4 soru, en çok 4 tur.** Özellik turu, özellik sayısı çoksa ikiye bölünebilir. Tur bitince kalan belirsizlikleri sen kapat (varsayım) ve onay anında listele.
- **Teknik terimle sorma, sonucuyla sor.** "Tenant modeli?" değil: "Aynı şirketten birkaç kişi aynı veriyi görecek mi?" "RBAC?" değil: "Herkes her şeyi yapabilir mi, yoksa yönetici ve üye farklı mı?"
- **Şunları asla kullanıcıya sorma:** çerçeve, veritabanı, şema, dosya yapısı; süre ve efor tahmini; kodun ya da `arch/`'ın zaten cevapladığı şey; aynı soruyu ikinci kez; önerisi olmayan açık uçlu soru.
- **Kullanıcının fikrini sorgusuz kabul etme.** Riskini ve bir alternatifini bir kez, kısa söyle; karar onundur. Kararı reddedilen seçenekle birlikte kaydet. Aynı itirazı tekrarlama.
- **Geri alınır belirsizlikte varsay, geri alınmazda sor.** Geri alınmaz: kimin hangi veriyi gördüğü, giriş yöntemi, para ve abonelik, silinen verinin akıbeti, yasal yükümlülük, dışarı açılan sözleşme (API, şema). Bunlarda tahmin yürütme. Yığın ve sağlayıcı önerilerin (veritabanı, barındırma, kimlik sağlayıcı, ödeme ve e-posta gibi dış sağlayıcılar) kullanıcıya teknik soru olarak sorulmaz ama `reversible: false` yazılır ve onay anında tek tek gösterilir. Backend'de "kimin hangi veriyi gördüğü" cevabı kiracı modeli kararıdır ve makinenin okuduğu satırla yazılır: `{subject: tenancy, choice: single|multi, reversible: false}` (RLS denetimi ve iskeletin RLS testi bunu okur).
- **Kararların yeri:** `arch/decisions.yaml`. Her kayıt: karar, gerekçe, reddedilen seçenek, `reversible: true|false`, varsayımsa `assumption: true`. Geri alınmaz karar varsayım kalırsa faz planı onaylanmaz (`nightshift plan approve` reddeder): onu kullanıcıya sor. Karar değişirse eskisini silme: `status: superseded`, `superseded_by` ve bağlı `packages` ile bırak, yenisini ekle (`plan check` temizlik görevi önerir). Yalnız kullanıcının onayladığı ve senin varsayım diye işaretlediğin kararlar yazılır.
- **Sunarken düz konuş.** Plan şu üç satırla anlatılır: fazın amacı, sonunda kullanıcının yapabileceği şey, bilerek dışarıda bırakılan. İç terim (katman, paket, akış dosyası) yalnız kullanıcı sorarsa.

## Yol A: yeni ürün

1. **Özetle ve onaylat** (yukarıdaki kural).
2. **İki göz ayrı ayrı soru üretir.** Sen alan bilgisinden ve bilinen tuzaklardan soru listesi çıkar. Aynı anda `nightshift:outsider`'a yalnız onaylı özet paragrafını ver. İki listeyi birleştir, tekrarları at, geri alınır olanları varsayıma çevir.
3. **Soru turları, bu sırayla:**
   - Tur 1, sorun ve ölçü: kim, hangi sorunu yaşıyor, bugün nasıl çözüyor; işe yaradığını neyden anlayacağız (tek ölçü); ne kadar zaman ayırmaya değer (iştah: gün, hafta, ay).
   - Tur 2, özellikler (genişlik): ürünün bütün özelliklerini say; her biri için bir **özellik kartı** doldur: ne işe yarar, kim kullanır, hangi veriyi tutar, hangi dış servisi ister, hangi özelliğe bağlı. Kartın çoğunu kullanıcının anlattığından sen doldur; yalnız boş kalanı sor (özellik başına en çok bir iki soru). İlk kullanılabilir sürümde olmazsa olmaz tek iş hangisi, hangileri bilerek sonraya: bu turda kesinleşir. Bu turda davranış ayrıntısı (dal, hata, sınır) sorma.
   - Taslak onayı (soru turu değil): kartlardan ortak altyapıyı, ortak kütüphaneyi ve veri sahipliğini çıkar; düz dille göster ("Üç özellik de e-posta gönderiyor: tek e-posta paketi. Mentor profili iki özelliğe lazım: ortak veri mi, profilin mi?"). Yalnız geri alınmaz olanı sor. Bu bir tahmindir; kullanıcıya öyle söyle.
   - Tur 3, davranış ve temel (derinlik): yalnız ilk sürümün akışı için: nasıl başlar, kullanıcı ne alır, boşken, hata olunca, sınır aşılınca ne olur. Temel kararlar (giriş yöntemi, platform, hesap ve ekip yapısı, roller, gelir) soru değil **önerdir**: kapsamdan çıkar, sonucuyla anlat, onaylat. Kimlik, ödeme, e-posta gibi ürünü farklılaştırmayan parçalar için hazır servis öner.
4. **`arch/product.md` yaz** (Türkçe, düz dil, bir sayfayı geçmesin). Başlıklar sabit:
   `Ürün` (tek paragraf) · `Kim için, hangi sorun` · `Başarı ölçüsü` · `İştah` · `Kapsam dışı` · `Özellikler` (özellik başına kart: amaç, kullanan, veri, dış servis, bağlı olduğu özellik, faz) · `Temel kararlar` (giriş, platform, hesap yapısı, roller, gelir; her biri "geri alınmaz/geri alınır") · `En riskli varsayım` · `Neden başarısız olabilir` (üç madde) · `Fazlar` · `Varsayımlar` · `Sözlük`.
   - **Faz 0, yürüyen iskelet:** Faz 1 akışının en ince uçtan uca hâli; gerçek giriş, gerçek veri ayrımı, test ve dağıtım hattıyla. Servisi olan projede (veritabanı, kuyruk) Faz 0 faz çıkışının ortam kapısını da kurar: `arch/architecture.yaml` `tests.env` (`--kind arch` görevi, servis betiği yazıldıktan sonra); Faz 0 bu kapı geçerek kapanır. Yatay "önce bütün altyapı" fazı kurma. Çıkış ölçütü: "bir kullanıcı çalışan sistemde şunu yapabiliyor".
   - **Faz 1, ilk kullanılabilir sürüm:** tek kullanıcı tipinin tek sorununu uçtan uca çözen en dar akış. En riskli varsayımı bu faz sınar.
   - **Sonraki fazlar:** yalnız başlık ve amaç. Ayrıntı, sırası gelince ve önceki fazdan öğrenilenle yazılır.
5. **Taze göz, bir kez.** `nightshift:outsider`'a yalnız `arch/product.md` yolunu ver. Bulguları sen ayıkla: belgede düzeltilecek olanı düzelt; geri alınır olanı varsayım yap; yalnız `[geri alınmaz]` olanları (en çok 4) kullanıcıya soru olarak götür. İkinci tur yok.
6. **Onay.** Kullanıcıya şunu göster: ürün paragrafı, fazlar (amaç / sonunda yapabileceğin / dışarıda kalan), senin yerine verdiğim varsayımlar listesi. "Onaylıyor musun?" Geri alınmaz (`reversible: false`) varsayımları ve yığın önerilerini ayrıca tek tek göster; onaylananın kaydından `assumption` alanını kaldır, onaylanmayanı `status: open` bırak (açık geri alınmaz karar varken `nightshift plan approve` reddeder). Karar kaydının alanları: `subject`, `choice`, `why`, `rejected`, `reversible`, gerekirse `assumption: true`, `status: open|superseded`, `superseded_by`, `packages: ["features/<ad>"]`. Onaydan önce hiçbir komut dosya yazmaz (belge ve karar kaydı dışında).
7. **Onaydan sonra:** `nightshift layout init backend --profile <sql|nosql>` (profil, onaylanan veri kararından gelir; verilmezse komut durur) ya da `nightshift layout init frontend`; kodu olan projede init çalışmaz, o proje `/nightshift:discover` ile bağlanır; `arch/architecture.yaml`'da `inventory` yalnız Faz 0–1'in paketlerini taşır, sonraki fazların paketleri `planned:` bloğuna yazılır (`planned: {infra: [mail], features: [calendar]}`); veri sahipliği (`owns`) planlı özellikler için de baştan yazılır. Planlı paketin kodu ve klasörü açılmaz: görevi gelince `nightshift layout scaffold` onu envantere taşır. Planlı paket söz değil tahmindir; sonraki özellik tasarlanırken yanlış çıkarsa satırı değiştir ve kullanıcıya tek karar olarak götür.
   Kartların dış servis sütunundan `arch/resources.yaml` yaz: kaynak başına `{kind, via: <infra paketi>, env: [<bağlantı anahtarları>]}` ([arch-files.md](../../docs/arch-files.md#archresourcesyaml)); kullanıcıya yalnız geri alınmaz olanı sor (kimlik sağlayıcı, verinin durduğu yer). Kaynağı kullanan servisi ve kütüphaneyi yazma, koddan türetilir.
   Init bağımlılık dosyası ya da `.gitignore` yok derse görev açmadan önce araç zincirini kur: onaylanan yığınla `pyproject.toml` (test aracı dahil) ve `.gitignore` yaz, kurulumu (ör. `uv sync`) kullanıcının onayıyla yap, `arch/architecture.yaml` `tests.run`'ı o araçla düzelt; boş projede `nightshift layout verify --run` ya da test komutu koşmuyorsa tester hiçbir kapıyı geçiremez.
   Sonra `nightshift layout ownership --write` (alanlar, kural dosyası, lint ve test kapıları; çıktıyı kullanıcıya göster), sonra `nightshift plan init`; `nightshift plan phase P0 --title … --goal "<düz cümleyle çıkış ölçütü>" --activate`; `--exit` yalnız akış kimliği alır (`teams.teams.create`): akış dosyası yazıldıkça `nightshift plan phase P0 --exit <kimlik>` ile ekle. Sonraki fazları yalnız `--title --goal` ile aç. Yalnız etkin fazın görevlerini çıkar (tek oturumluk, alttan üste, her biri tek pakete dokunur) ve kullanıcıya görev başına tek satırla göster. Akış dosyası her özelliğin görevinden hemen önce yazılır, hepsi baştan değil; görev akışı sonradan `nightshift plan edit <görev> --flow <kimlik>` ile alır (düşürüp yeniden ekleme).

## Dağıtım senaryosu

Nerede ve nasıl çalışacağı bir temel karardır; Yol A'da Tur 3'ün temel kararlarına, Bağlama'da 4. adıma girer, Yol B'de yalnız istek dağıtıma dokunuyorsa sorulur. `nightshift layout deploy` bloğun durumunu, var olan dosyalardan tahmini ve taşıma önerilerini verir; standart eklentinin `standards/deploy/README.md` dosyasındadır.

- **Soru (sonucuyla):** "Canlıya çıkmadan önce değişiklikleri deneyeceğin ayrı bir ortam olacak mı?" Seçenekler: tek ortam, her yerde aynı docker dosyası (`single`); bilgisayarında doğrudan çalışır, sunucuda docker (`local-prod`); canlıdan önce bir deneme sunucusu, staging (`staged`). Öneri: ilk sürüm ve tek geliştiricide `local-prod`; ödeme, müşteri verisi ya da birden çok kişi canlıya çıkarıyorsa `staged`. Var olan projede tahmini öner.
- **Önden ne var:** "Site doğrudan sunucudan mı açılacak (nginx), Cloudflare tüneli arkasında mı, ikisi birden mi?" ve izleme (metrik, log panoları) isteniyor mu. Bilinmiyorsa nginx'i öner, tüneli ve izlemeyi sonraya bırak (sonradan eklenir).
- **Sonradan değişir mi:** büyümek (single → local-prod → staged, QA eklemek) dosya eklemektir, geri alınabilir; yalnız single'dan çıkarken tek docker dosyası ikiye bölünür.
- **Onaydan sonra:** `nightshift layout deploy-init <senaryo> [--edge ...] [--monitoring] --dry-run` ile ne yazılacağını göster, onayla yaz. Kararı `arch/decisions.yaml`'a kaydet (senaryo, gerekçe, reddedilen seçenek, `reversible: true`). Var olan projede taşıma önerileri ve doldurulacak iskeletler (`…`) `nightshift:deployer` görevleridir; taşımalar ilk görev olur, çünkü blok yazılınca yerinde olmayan dosya `nightshift layout check` hatasıdır (P2). Ortam kapısının biçimi: [plan advance](../../docs/commands/plan.md#nightshift-plan-advance).
- Senaryoyu büyütmek de aynı karardır: yeniden sor, `deploy-init` ile yaz, kaydet. Deployer senaryoyu değiştirmez.

## Bağlama: keşifle gelen projede bir kez

Keşif yapıyı çıkarır, ürünü çıkarmaz. İlk istekten önce bu adım bir kez yapılır; amaç var olanı yeniden tasarlamak değil, yazıya dökmektir. İsteği bekletme: adım kısa tutulur, istek hemen ardından Yol B'den geçer.

1. **Risk alanları.** `.claude/ownership.yaml` yoksa `nightshift layout ownership --write` taslağı yazar (keşif bunu kendisi yapar). Taslak, hassas paketleri ad ve katmandan tahmin eder. Kullanıcıya düz dille göster: "Şu bölümlere dokunan iş senin onayını ister: …; şunlar yalnız incelemeden geçer: …. Eksik ya da fazla var mı?" Düzeltmeyi dosyaya yaz. `nightshift unowned` hiçbir alana girmeyen dosyaları verir; kök yapılandırma, CI ve dağıtım dosyalarını hangi alana koyacağını sor.
2. **Özellik haritası.** `nightshift layout anchor` özellikleri, verilerini ve bağlantılarını verir. Her özellik için kartı koddan sen doldur (amaç, kullanan, veri, dış servis, bağlı olduğu özellik); kullanıcıya yalnız amaç satırlarını toplu göster ve yanlışı düzelttir. Özellik başına soru sorma.
3. **Ürün belgesi.** `arch/product.md`'yi aynı başlıklarla yaz. Koddan çıkmayanı tek turda sor (en çok 4 soru): kim için ve hangi sorun, başarı ölçüsü, bilerek yapılmayanlar, sıradaki yön. `Fazlar` bölümüne geçmişi yazma: "bugünkü durum" tek satır, ardından sıradaki faz.
4. **Dış kaynaklar.** `arch/resources.yaml` yoksa `nightshift layout system` kaynak olabilecek infra paketlerini ve koddaki ortam anahtarlarını listeler; kaydı bundan yaz, türü ve hangi anahtarın hangi kaynağa ait olduğunu koddan çıkar, kullanıcıya "proje şunlarla konuşuyor: …; eksik ya da artık kullanılmayan var mı?" diye tek soruda göster, onaylananı yaz. Kullanılmayan kaynağı `status: removed` ve kararıyla yaz; `RS` uyarısı temizlik görevini gösterir.
5. **Dağıtım.** `nightshift layout check` P0 uyarısı veriyorsa (deploy/ var, senaryo yazılı değil) "Dağıtım senaryosu" adımını yap; tahmini ve taşıma önerilerini düz dille göster ("Dosyaların çoğu yerinde; nginx ayarları ve veritabanı betikleri başka klasöre taşınacak, seed verisi kök klasöre çıkacak").
6. **Eski kararlar.** `arch/decisions.yaml` keşiften yalnız keşif cevaplarıyla gelir. Koddan görünen geri alınmaz kararları (giriş yöntemi, veriyi kim görür, hesap ve ekip yapısı, para) birer cümleyle listele: "Kod şunu yapıyor: …; bu bilinçli bir karar mı?" Kullanıcının onayladığını gerekçesiyle kaydet; "bilmiyorum" denen yazılmaz.
7. **Onay.** Belgeyi ve risk alanlarını kullanıcı onaylar. Var olan akışların doğruluğu burada sorulmaz: `/nightshift:health` özellik özellik geçer. Taze göz bu adımda çağrılmaz; ilk yüksek riskli özellikte çağrılır.

## Özellik tasarımı: sırası gelen her özellik için

Bir faz etkinleşince, o fazın her özelliği yazılmadan önce bu adımdan geçer. Yeni özellik, riski düşük görünse de bu adımı atlamaz.

1. **Kartı tazele.** `arch/product.md`'deki özellik kartını ve önceki fazda öğrenileni oku; kart bayatladıysa düzelt ve kullanıcıya söyle.
2. **Davranış turu** (tek tur, en çok 4 soru): nasıl başlar, kullanıcı ne alır, boşken, hata olunca, sınır aşılınca, yetkisi olmayan denerse ne olur.
3. **"Şu durumda şu olur" listesi.** Cevaplardan dalları çıkar, düz dille göster, onaylat. YAML gösterme.
4. **Akışı yaz:** `arch/flows/<özellik>/<kavram>.yaml` (kavram = servisin yazılacağı alt paket; tek servisli özellikte `<özellik>/<özellik>.yaml`; iç içe alt pakette klasör açılmaz, ad noktayla birleşir: `<özellik>/<kavram>.<alt>.yaml`; dosyada noktasız kısa ad, en çok 12 akış; kimlik `<özellik>.<kavram>.<ad>`, görev `--flow` satırları bu kimliği kullanır) (her akışta `intent`, giriş, adımlar, dallar, her dalın testi).
5. **Yapıyı sen çıkar:** hangi planlı paket şimdi açılacak, taslak hâlâ doğru mu, yeni paket gerekiyor mu. Yeni dış kaynak (sağlayıcı, veri deposu) gerekiyorsa görevden önce `arch/resources.yaml`'a girer ve kullanıcıya tek karar olarak gider; kaynağı kaldıran değişiklik satırı `status: removed` yapar ve kararını bağlar. Kullanıcıya yalnız geri alınmaz olanı sor (veriyi kim görür, silinince ne olur). Taslaktan sapma varsa `planned` ve `owns` satırlarını güncelle.
6. **Risk yüksekse** (müşteri verisi, ödeme, yetki, şema): özellik tanımını `nightshift:outsider`'a ver, geri dönüş planını yaz, kod öncesi açık onay al.
7. **Görevler:** alttan üste; planlı paketi açan görev önce gelir ve `--kind arch` olur (scaffold `arch/architecture.yaml`'ı değiştirir).

## Yol B: var olan ürüne değişiklik

1. **Özetle ve etkiyi çıkar.** `arch/product.md`'deki özellik kartlarından isteğin hangi özelliğe ait ya da hangisine bağlı olduğunu bul. `nightshift layout anchor`, `nightshift layout impact <dosyalar>` ve `arch/decisions.yaml` ile etkilenen paketleri, akışları, veriyi ve eski kararları bul. Kullanıcıya düz dille söyle: "Bu değişiklik şuralara dokunuyor: …".
2. **Riski tahmin et, sürecin ağırlığını ona göre seç.** `nightshift area <dosyalar>` risk sınıfını verir; iş açılınca nightshift gerçek dosyalardan yeniden hesaplar ve yükseltir.

   | İş | Örnek | Süreç |
   |---|---|---|
   | Düşük | metin, görsel, küçük arayüz, var olan davranışta düzeltme | Soru turu ve taze göz yok. Doğrudan `/nightshift:start`. Yeni özellik düşük sayılmaz. |
   | Orta | var olan yapıya yeni özellik, ekran ya da akış | "Özellik tasarımı" adımı (yukarıda). Ürün belgesi varsa özellik kartı eklenir. |
   | Yüksek | müşteri verisi, ödeme, yetki, veri şeması, hesaplar arası ayrım | Tam süreç: iki göz, davranış soruları, teknik tasarım (akışlar + kararlar), geri dönüş planı, kod öncesi açık onay. Taze göze yalnız özellik tanımını ver. |

3. **Özellik tanımı** (orta ve yüksekte), akışın `intent` alanında: `problem`, `who`, `success`, `out_of_scope` (her biri tek cümle; `arch/flows/<feature>/<kavram>.yaml` içinde akışın altında). Başarı ölçüsü yazılamıyorsa özellik hazır değildir; bunu söyle.
4. **Onay**, sonra plan: etkin faza görev ekle ya da tek iş olarak `/nightshift:start`.

## Faz kuralları

- **Sıra kapısı.** Bir faz bitip arşivlenmeden sonraki faz etkinleşmez (`nightshift plan` reddeder). Sonraki fazlar önceden planlanabilir ve onaylanabilir; kullanıcı bütün planı bir kerede onaylarsa yürütme fazdan faza sormadan geçer (`nightshift plan advance`).
- **Plan onayı.** Önce dal kararını al (`/nightshift:start` 3. adım; onay o dala bağlanır). Planı gösterirken `nightshift plan check` çıktısındaki `onay` satırlarını (mimari görevler, ödeme, kimlik, yetki, şema gibi onay isteyen sınıflar) açıkça göster; kullanıcı onaylarsa `nightshift plan approve P<n> --why "<kullanıcının sözü>"`. Bu onay o görevlerin kapanıştaki insan onayının yerine geçer; reviewer yine inceler. Onaydan sonra eklenen görev ve plan dışı mimari değişiklik yeniden sorulur.
- **Faz bitişi.** Onaylı planda `/nightshift:start` döngüsü fazı birleştirir, arşivler ve sıradaki onaylı faza geçer; sonunda `nightshift digest` ile özet verir. Elle yürütülen fazda çıkış ölçütünü çalışan sistemde doğrula, kullanıcıya özet ver (ne bitti, ne öğrenildi, hangi varsayım yanlış çıktı), dalların birleştirilmesini ve `nightshift archive`'ı öner.
- **Yön değişirse dur.** Faz ortasında `arch/product.md`'yi yalanlayan bir şey çıkarsa görev açmayı bırak, kullanıcıya tek karar olarak götür, belgeyi ve kararı güncelle. Vazgeçilen fazın görevleri `nightshift plan drop` ile düşürülür, faz arşivlenir.
- **Bitti demek.** Görev, tester ve reviewer kabulü doğrulayınca biter; faz, çıkış ölçütü doğrulanınca; özellik, başarı ölçüsüne bakılınca.

## nightshift'in kendi engeli

nightshift'in kuralı, yapısı ya da aracı kullanıcının istediği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa (projenin kendi hatası değil): işi kurallara uygun yoldan sürdür, sonra `/nightshift:issue` becerisini izle; kullanıcıya "bunu nightshift deposunda issue olarak açayım mı?" diye sor, yalnız evet derse gönder. Kapanışta `nightshift issue list --pending` boş değilse (alt ajanların taslakları) her biri için sor.
