# SaaS kalıpları

Bu belge, gerçek bir SaaS'ın ilk haftalarında çıkan konuların her biri için nightshift'in backend standardındaki tek tarifi toplar: kimlik ve yetki, kimlik doğrulamanın yüzeye bağlanışı, arka plan işi ve bildirim, dosya yükleme, önbellek, ödeme, e-posta ve SMS sağlayıcıları, LLM kullanımı, model sınırı, hata kodunun yüzeylere dağılışı ve "bu giriş hangi yüzeyde" tablosu. Hepsi katman ve yerleşim kurallarına uyar, yeni klasör türü açmaz. Yeni bir SaaS özelliğinin nereye ve nasıl yazılacağını arayan geliştirici ve ajan okumalıdır. Kaynak metin `standards/backend/README.md` dosyasındaki "SaaS kalıpları" bölümüdür; bu belge onu açıklar ve örnekler, yeni kural koymaz.

Çok kiracılık, olaylar, sağlık ve göçler, API sözleşmesi ayrı belgelerdedir: [tenancy.md](tenancy.md), [events.md](events.md), [health-and-ops.md](health-and-ops.md), [contracts.md](contracts.md). Katmanların kendisi için [overview.md](overview.md), [core.md](core.md), [lib.md](lib.md), [infra.md](infra.md), [features.md](features.md), [interface.md](interface.md); kural kodları (B4, C1, O1…) için [rules.md](rules.md).

Her kalıp bir **tariftir**: standardın önerdiği tek yol. Tarifin dışına çıkmak mimari karardır (`arch/decisions.yaml`, insan onayıyla). Tarifin çoğu `nightshift layout check` ile denetlenmez; denetlenen yerler belgede açıkça kod ve ad ile söylenir (B4, C1 gibi), kalanı inceleyici ajan diff'te arar.

## Kimlik ve yetki

- **Kimliğin sahibi tek feature'dır:** hesap, kişi ya da `identity` (proje hangisini seçtiyse; ad kararı `decisions.yaml`'a yazılır). Kayıt, giriş, parola, OAuth ve oturum/jeton doğrulama orada. Başka feature kullanıcı tablosuna dokunmaz (O1).
- **Aktör tipi `core`'dadır** (`core/actor.py`): `Actor(id, tenant_id, roles)`. Feature'lar onu bağlam olarak alır (`*Actor`); kimlik feature'ının `*Out`'u değil bu tip dolaşır. Alan eklemek (ör. `scopes`) mimari karardır. Ayrıntı: [tenancy.md](tenancy.md).
- **Yetki iki yerde:** yüzey kaba kapıyı tutar (`deps.py`'de `require_role("admin")`), servis metodu kesin kuralı bağlamdan doğrular (sahiplik, rol). Servis worker'dan ya da başka feature'dan çağrıldığında da kural geçerlidir; yetkisiz çağrının testi servis akışının bir dalıdır.

✗ Kötü: yetki yalnız rotada; aynı servis worker'dan çağrılınca denetim yok.

```python
# interface/api/routes/orders.py
@router.delete("/orders/{order_id}")
async def delete_order(order_id: str, actor: Actor = Depends(require_role("admin")), c: Container = Depends(container)):
    await c.orders.delete(order_id)             # servis kimseye bakmıyor
```

✓ İyi: rota kaba kapıyı tutar, servis kuralı doğrular.

```python
# features/orders/service.py
async def delete(self, order_id: str, actor: Actor) -> None:
    row = await self.orders.get(order_id)
    if row is None or not (actor.has("admin") or row.owner_id == actor.id):
        raise OrdersError(Code.forbidden)
    await self.orders.delete(order_id)
```

### Kimlik doğrulama yüzeye nasıl bağlanır

Bir ara katman ya da uç (`interface/*`) dış bir sisteme gitmek zorunda kalırsa (jeton ya da belge doğrulama, imza kontrolü, hız sınırı sayacı) `infra`'yı doğrudan import edemez (B1). Kalıp hep aynıdır:

```
infra/<sağlayıcı>          belgeyi doğrular, ham sonucu döner (iş kuralı yok)
features/<ad>/service.py   XService.authenticate(token) -> kimlik (*Out) ya da hata kodu; kuralı burada (rol, durum)
bootstrap.py               servisi bir kez kurar, yüzeye verir
interface/<yüzey>/deps.py  (api, admin) yalnız servisi çağırır (FastAPI Depends); hata kodunu tek tablodan HTTP durumuna çevirir
```

Paketi yalnız `bootstrap` kurup yüzeye verirse B5 hatası çıkar: sağlayıcı iş kuralını atlayıp yüzeye sızmış olur. `deps.py` ortak kayıt dosyasıdır: her görev kendi bağımlılığını sona ekler, var olan satırı değiştirmez. Kimlik doğrulamanın dalları (geçersiz, süresi dolmuş, askıda) o servisin akışında yazılır ve testlenir; her uç tekrar yazmaz. Hangi feature'a konacağı: kimliğin sahibi olan (kişiler, hesaplar); yoksa küçük bir `features/auth` açılır.

## Arka plan işi ve kullanıcıya bildirim

- Uzun iş kuyruğa konur (`job <tür>`, `worker/kinds.py`); uçtan hemen `202` + iş kimliği döner.
- İlerleme ve sonuç işin sahibi feature'ın tablosuna yazılır; istemci ya okur (`GET .../{id}`) ya da `interface/realtime` kanalına abone olur.
- **Gerçek zamanlı itme:** worker sonucu yazar ve `infra/database/notify.py` (pg-notify; NoSQL'de pub/sub istemcisi) ile duyurur; `realtime` kanal işleyicisi feature servisinin abonelik metodunu çağırır. Feature `interface`'i bilmez.
- **E-posta, SMS, push:** `infra/<sağlayıcı>` istemcisi; gönderim **her zaman** worker işidir (outbox'tan), transaction içinde dış çağrı yapılmaz. Şablon metni bildirimi gönderen feature'dadır, istemcide değil.

```python
# worker/kinds.py
KINDS: dict = {
    "download": lambda c, ref: c.downloads.run(ref),
}
```

```python
# features/downloads/service.py: istek sırasında iş kuyruğa konur, uç hemen döner
async def request(self, data: DownloadIn) -> DownloadOut:
    row = await self.downloads.add(Download(url=data.url))
    await self.queue.push("download", row.id)
    return DownloadOut(id=row.id, status="queued")
```

(Gerçek bir örnek: `examples/projects/downloader`, akış `downloads.downloads.request` ve `job download`.)

## Dosya yükleme

- Dosya uygulama sürecinden geçmez: `infra/objects` istemcisi imzalı yükleme adresi üretir; feature servisi kaydı (`pending`) açıp adresi döner; istemci doğrudan nesne deposuna yükler; onay ucu (`POST .../{id}/complete`) servisi çağırır, servis nesneyi doğrular ve kaydı tamamlar.
- Küçük dosya zorunlu olarak uçtan geçecekse işleyici baytları `*In` alanında servise verir; boyut sınırı çekirdek ara katmandadır.
- Virüs taraması, küçük resim üretme gibi işler worker işidir (olay: `files.uploaded`, bkz. [events.md](events.md)).

## Önbellek

- İstemci `infra/cache`'tedir; yalnız feature servisi kullanır. `lib` önbellek bilmez; `interface` kullanmaz (HTTP önbellek başlıkları hariç).
- Anahtar sahibi feature adıyla başlar (`orders:{id}`). Başka feature'ın anahtarını okumak O1 ilkesine (veri sahipliği) aykırıdır; makine denetlemez, inceleyici arar (O1 kuralı yalnız infra veri modülü import'una bakar).
- Önbellek doğruluk kaynağı değildir: yazma önce veritabanına, sonra anahtar silinir.
- Her anahtarın süre sınırı (TTL) vardır; süresiz anahtar yazılmaz. Süre, verinin ne kadar bayat kalabileceğine göre servis metodunda seçilir.

✗ Kötü: süresiz anahtar, başka feature'ın anahtarı.

```python
await self.cache.set(f"user:{user_id}", payload)            # sahip adı yok, TTL yok
```

✓ İyi:

```python
await self.cache.set(f"orders:{order_id}", payload, ttl=300)   # sahip "orders" ile başlıyor, 5 dakika
```

## Ödeme

README'de ayrı bir "ödeme" bölümü yoktur; ödeme sağlayıcısı ile çalışırken standardın şu kuralları birlikte uygulanır:

- **SDK yalnız `infra`'da (B4).** `stripe` paketi yalnız `infra/` altında import edilebilir; başka yerde import edince `nightshift layout check` hata verir:

  ```
  HATA   [B4] src/app/interface/http/deps.py: 'stripe' yalnız infra içinde import edilir
  ```

  İstemciyi `nightshift layout scaffold infra stripe --purpose "..."` açar. İstemci iş kuralı taşımaz: ücretlendir, iade et, abonelik oku gibi çağrılar yapar.
- **Sağlayıcının bildirimi `webhooks` yüzeyine gelir:** `interface/webhooks/providers/stripe.py`. Dosya adı sağlayıcıdır (S1), `HANDLERS`'ta kayıtlıdır (S3) ve `EVENTS = {"olay": lambda c, yük: c.<feature>.<metot>(yük)}` tablosuyla olayı feature servisine bağlar. Akış girişi `webhook stripe <olay>` olarak yazılır. Kimlik doğrulaması oturum değil imzadır; ara katmanda replay (zaman damgası penceresi) ve dedupe (olay kimliği) durur. İmza doğrulaması SDK gerektiriyorsa yukarıdaki "Kimlik doğrulama yüzeye nasıl bağlanır" kalıbı uygulanır. Yanıt hızlı `2xx` döner, ağır iş kuyruğa bırakılır.
- **Ödemenin sonucu olaydır:** "ödeme bitti → sipariş güncellensin" olay ile kurulur (`payments.paid`, [events.md](events.md)).
- **Dışarı giden çağrı tekrar anahtarıyla:** sağlayıcıya yapılan ücretlendirme gibi çağrılar `idempotency_key=event.id` ile yapılır; aksi hâlde yeniden işlenen olay iki kez ücretlendirir.
- **Para, hassas alandır:** `nightshift layout ownership` para, kimlik ve yetki paketlerini ad ve katmandan tahmin eden bir taslak basar (`--write` olmadan dosyaya yazmaz; insan gözden geçirir) ve onaylanan taslak bu paketleri inceleme + insan onayı sınıfına koyar; bu paketlerdeki her değişiklik onay ister.
- **Plan ve fiyat** `billing`/`usage` gibi sahibi feature'dadır (LLM bölümünde aynı ilke).

## E-posta ve SMS sağlayıcıları

`sendgrid`, `postmarker`, `resend` ve `twilio` paketleri (ve `httpx`, `requests`, `aiohttp`, `openai`, `anthropic`, `stripe`) yalnız `infra`'da import edilebilir (B4). Sağlayıcıyı `infra/<ad>` istemcisi sarar; iş kuralı (kime, ne zaman, hangi şablon) onu kullanan feature'dadır.

✗ Kötü: feature sağlayıcı SDK'sını doğrudan çağırıyor, istek içinde.

```python
# features/notifications/service.py
import sendgrid                                       # B4: yalnız infra içinde
sg.send(message)                                      # transaction içinde dış çağrı
```

```
HATA   [B4] src/app/features/notifications/service.py: 'sendgrid' yalnız infra içinde import edilir
```

✓ İyi: gönderim worker işidir, istemci `infra/email`'de, şablon feature'da.

```python
# features/notifications/service.py (worker işi içinde)
body = _welcome_text(user.name)                       # şablon metni feature'da
await self.email.send(to=user.email, subject="Hoş geldiniz", body=body, idempotency_key=event.id)
```

Sağlayıcı yokken sistemin çalışmaya devam etmesi isteniyorsa e-posta `Container.OPTIONAL`'a konur ([health-and-ops.md](health-and-ops.md)): `/health/ready` onu raporlar ama `503` vermez; onu kullanan iş kendi hatasını döner ya da kuyrukta bekler.

## LLM kullanımı

İki sorumluluk ayrıdır: **ölçmek infra'nın, hak vermek iş kuralının işidir.**

- **İstemci `infra/llm`'dedir.** Sağlayıcı seçimi, model adı, zaman aşımı, yeniden deneme, hız sınırı ve token/maliyet kaydı istemcinin işidir. Model adları ve fiyatlar `config`'tedir.
- **Her çağrı kullanım kaydı bırakır:** `feature, model, input_tokens, output_tokens, cost, tenant_id, correlation_id`. Ölçmek infra'nın işidir: token ve maliyet hesabı, sağlayıcı hız sınırı ve teknik kota (`RateLimited` istisnası).
- **Kullanım hakkı iş kuralıdır.** "Bu kiracının planı bu işleme yetiyor mu" kararını sahibi feature verir (ör. `billing` ya da `usage`): çağrıdan önce kalan hakkı sorar, çağrıdan sonra gerçekleşen maliyeti düşer. Plan ve fiyat tablosu o feature'ındır; `infra/llm` plan bilmez.
- **Rezervasyon:** eşzamanlı çağrılarda hak, çağrıdan önce tahmini maliyetle ayrılır ve sonra gerçek maliyetle düzeltilir. Aşım payı plan kararıdır (`decisions.yaml`).
- **lib motoru LLM'i yalnız kendi portundan görür** (`lib/<ad>/ports.py`); hangi modelin kullanılacağını bilmez. İstem (prompt) metni motorun kararıdır ve `lib`'de durur; istemci yalnız taşır.
- **LLM çağrısı transaction dışında yapılır:** kilit → yükle → motor (LLM) → kaydet.

Akış, bir feature servisinde şöyle okunur:

```python
# features/assistant/service.py
async def answer(self, data: AskIn, actor: Actor) -> AnswerOut:
    hold = await self.usage.reserve(actor, estimate=self._estimate(data))   # hak: usage feature'ının kararı
    thread = await self._load(data.thread_id, actor)                        # UoW-1: yükle
    result = await self.engine.reply(thread, data.text)                     # motor + LLM portu: transaction dışı
    await self._save(thread, result)                                        # UoW-2: kaydet
    await self.usage.settle(hold, actual=result.cost)                       # gerçek maliyetle düzelt
    return AnswerOut(text=result.text)
```

(Bu örnek kalıbı gösterir; `usage`, `engine` ve `_estimate` projenizin kendi adlarıdır.) `infra/llm`'e plan bilgisi sızarsa (ör. "ücretsiz planda şu modeli kullanma") kural yanlış katmandadır: plana göre model seçimi feature'ın kararıdır, istemciye argüman olarak gelir.

## Model sınırı (ORM modeli ve dış sözleşme)

ORM modeli (ya da NoSQL belgesi) yalnız kalıcılık modelidir; ayrı bir domain modeli katmanı açılmaz. Sınır şöyle çizilir:

- **Model servisten dışarı çıkmaz.** Yüzeye, worker'a ve başka feature'a `*Out` ya da düz değer gider (C2); `lib`'e girmez (L1).
- **Dış sözleşme modelden türetilmez.** `XOut` elle yazılır; `from_orm`/`model_validate(model)` ile modelin bütün alanlarını açan genel çeviri yapılmaz. Sütun eklemek API'yi kendiliğinden değiştirmemelidir.
- **İş kararı modelin ORM davranışına dayanmaz.** Tembel yükleme (lazy load), `expire`, olay dinleyicisi ya da hibrit özellik karar vermez; karar yüklenen değerlerle `lib`'de ya da `_özel` fonksiyonda verilir.
- **Başka bir kalıcılık teknolojisi mimari karardır** (ör. bir feature için belge deposu): `decisions.yaml`. Servis kodu yine depo ve `*Out` üzerinden konuştuğu için değişiklik depo ve modelle sınırlı kalır.

✗ Kötü: model, `*Out` olarak dışarı çıkıyor; yeni sütun API'ye kendiliğinden giriyor.

```python
async def get(self, order_id: str) -> OrderOut:
    row = await self.orders.get(order_id)
    return OrderOut.model_validate(row)          # tablo ne tutuyorsa (iç alanlar dahil) dışarı çıkar
```

✓ İyi: `Out` elle kurulur.

```python
async def get(self, order_id: str) -> OrderOut:
    row = await self.orders.get(order_id)
    return OrderOut(id=row.id, total=row.total, status=row.status)
```

Dış sözleşmenin kırıcı değişikliklerini `nightshift close` onaya bağlar: [contracts.md](contracts.md).

## Hata kodu yüzeyler arasında

Hata kodu feature'ın `errors.py` dosyasındaki enum'dur ve HTTP durumu taşımaz. Çevirisi yüzeye göre değişir:

| Yüzey | Hata kodu nereye çevrilir |
|---|---|
| api, admin, webhooks, realtime, mcp | `interface/http/errors.py` `STATUS` (HTTP durumu; ws ve mcp gövdesinde `{"error": kod}`) |
| cli | `interface/cli/app.py`: kod → çıkış kodu |
| events, worker | Kendi `app.py`/`RUNTIME`'ı: geçici hata yeniden denenir, kalıcı iş hatası denenmez ve işaretlenir |

HTTP'den giren her akışın hata kodu `STATUS` tablosunda olmalıdır (F8). İstek doğrulama hataları da aynı gövde biçimini kullanır: `{"error": "validation", "fields": [...]}`; çatının varsayılan `{"detail": [...]}` biçimi çekirdek hata işleyicisinde çevrilir ve gelen değer gövdeye konmaz.

## Hangi yüzey? (örnekler)

| Giriş | Yüzey |
|---|---|
| Stripe HTTP ile ödeme olayı gönderiyor | `webhooks` (`providers/stripe.py`) |
| Başka iç servisimiz Kafka/SQS'e olay bırakıyor | `events` (`topics/<feature>.py`) |
| Kendi feature'ımızın olayı | `worker` (outbox → `kinds.py`), yüzey değil |
| Her gece rapor | `worker` (`schedules.py`) |
| Operatör elle yeniden gönderim | `cli` (`commands/<feature>.py`) |
| Yapay zekâ ajanı veri istiyor | `mcp` (`handlers/<feature>.py`) |

Genel ölçüt: **başlatan kim?** Dışarıdan biri başlatıyorsa `interface`, biz başlatıyorsak `worker`. Ayrıntı için [interface.md](interface.md).

## İlgili

- [tenancy.md](tenancy.md), [events.md](events.md), [health-and-ops.md](health-and-ops.md), [contracts.md](contracts.md)
- [walkthrough.md](walkthrough.md): bir özelliğin baştan sona yazılışı
- [../arch-files.md](../arch-files.md): `decisions.yaml` ve `arch/` klasörünün geri kalanı
