# Feature'lar arası olay

Bu belge, bir feature'ın başka bir feature'a "şu oldu" demesinin nightshift'teki tek yolunu anlatır: olay zarfı (`core/events.py` `Event`), outbox üzerinden en az bir kez teslim, tüketicinin tekrarı kendisinin elemesi (`processed_events`), yeniden deneme ve ölü mektup kutusu (DLQ), elle müdahale kaydı (`event_actions`), saklama süreleri ve dış sistemlere giden etkilerde idempotency anahtarı. Bir feature'ın başka bir feature'ı tetiklemesi gerektiğinde (ör. "ödeme bitti, sipariş güncellensin") ya da olay yayımlayan ve tüketen kod yazacak geliştirici okumalıdır. Katman kuralları için [overview.md](overview.md), servis ve runner yazımı için [features.md](features.md), worker için [interface.md](interface.md), kural kodları için [rules.md](rules.md) belgelerine bakın.

Bu belgedeki saklama, yeniden deneme ve tekrar eleme kuralları **tariftir** (standardın önerdiği tek yol): iskelet yalnız `Event` zarfını ve boş `worker/kinds.py`, `worker/schedules.py` dosyalarını getirir; `outbox`, `processed_events` ve `event_actions` tabloları ve bunları yazan kod projenizindir ve `nightshift layout check` bunları denetlemez. Tariften sapmak mimari karardır (`arch/decisions.yaml`, insan onayıyla).

## Neden olay

Feature'lar tek yönde import eder (envanter sırası, B3): soldaki yalnız sağındakini kullanır. "Ödeme tamamlandı" tepkisi ise ters yöne gider (ödeme siparişi güncellemeli, ama sipariş ödemeyi import eder). Ters yönlü tepki import ile değil olayla kurulur: yayımlayan servis olayı kendi transaction'ında yazar, worker onu okur ve dinleyen feature'ın runner'ına verir.

```
features/payments servis        aynı transaction'da OutboxRepo.add(Event("payments.paid", ...))
infra/database/repos/outbox.py  olay tablosu; yalnız ekler ve okur (NoSQL: infra/store/outbox.py)
worker/schedules.py             "outbox" zamanlanmış işi: bekleyen olayları okur, KINDS'a iş olarak koyar, işaretler
worker/kinds.py                 "orders.on_payment_paid" -> container -> OrdersService.on_payment_paid
```

Neden outbox: olayı veritabanı transaction'ının içinde yazmak, "veri yazıldı ama olay kayboldu" ya da "olay gitti ama veri geri alındı" durumlarını önler. Olay, verinin kendisiyle birlikte ya yazılır ya yazılmaz.

## Zarf: core/events.py Event

Zarf iskelette gelir:

```python
@dataclass(frozen=True)
class Event:
    type: str                                   # "<sahip feature>.<geçmiş zaman>": payments.paid
    occurred_at: datetime                       # yayımlayanın saati (servis verir; lib değil)
    payload: dict[str, Scalar] = field(default_factory=dict)   # yalnız kimlik ve düz değer; model değil
    tenant_id: str | None = None                # kiracılı olayda zorunlu: tüketici aynı kiracıyla koşar
    version: int = 1                            # payload'dan alan çıkınca ya da anlamı değişince artar
    correlation_id: str | None = None           # zincirin ilk isteği (istek kimliği)
    causation_id: str | None = None             # bu olayı doğuran olay ya da istek
    id: str = field(default_factory=new_id)    # tüketici bununla tekrarı tanır (core.ids: UUIDv7)
```

| Alan | Anlamı |
|---|---|
| `id` | Olayın benzersiz kimliği. Tüketici tekrarı bununla eler; dış sisteme giden etkide tekrar anahtarıdır. |
| `type` | `<sahip feature>.<geçmiş zaman fiil>`: `payments.paid`, `media.removed`. Sahip, olayı yayımlayan feature'dır. |
| `version` | Sözleşme sürümü (aşağıda). |
| `occurred_at` | Olayın olduğu an. Yayımlayan servis verir (`lib` saat okuyamaz, L1). |
| `tenant_id` | Kiracılı projede zorunludur: worker tüketiciyi aynı kiracıyla koşar ([tenancy.md](tenancy.md)). |
| `correlation_id` | Zincirin başladığı istek kimliği (`X-Request-ID`); loglarda zinciri izler. |
| `causation_id` | Bu olayı doğuran olayın ya da isteğin kimliği. |
| `payload` | Yalnız kimlik ve düz değer (`str`, `int`, `float`, `bool`, `None`). Model ve `*Out` taşımaz: tüketici gerekirse sahibin servisinden okur. |

Olay adları sahip feature'ın `schema.py` dosyasında bir `Enum`'dur (`schema.py`'de Enum serbesttir, C3):

```python
# features/payments/schema.py
class PaymentsEvent(str, Enum):
    PAID = "payments.paid"
    REFUNDED = "payments.refunded"
```

### Sürüm

- Payload'a alan eklemek serbesttir; eski tüketici fazla alanı görmezden gelir.
- Alan çıkarmak ya da bir alanın anlamını değiştirmek `version`'ı artırır.
- Geçiş süresince ya yayımlayan eski sürümü de yazar, ya da tüketici iki sürümü de okur. Eski sürüm bütün tüketiciler geçince kalkar. Karar `arch/decisions.yaml`'a yazılır.

## Yayımlamak

Yayımlayan servis olayı verisini yazdığı transaction'da outbox'a ekler. Sahibi `payments` olan örnek (SQL profili; `UnitOfWork` için bkz. [infra.md](infra.md)):

```python
# features/payments/service.py
def mark_paid(self, payment_id: str, actor: Actor) -> None:
    with UnitOfWork(self._factory, actor.tenant_id) as uow:
        uow.payments.set_status(payment_id, "paid")
        uow.outbox.add(Event(
            type=PaymentsEvent.PAID.value,
            occurred_at=self._clock.now(),
            tenant_id=actor.tenant_id,
            payload={"payment_id": payment_id},
        ))
        uow.commit()                       # veri ve olay birlikte yazılır ya da hiç
```

Outbox deposu (`infra/database/repos/outbox.py`) yalnız ekler ve okur; iş kuralı taşımaz. Satırın durumu `pending → done | failed`'dür ve yeniden deneme için `attempts`, `next_at`, `last_error` alanlarını taşır. Örnek tablo (kendi şemanıza uyarlayın):

```sql
create table outbox (
    id         text primary key,            -- Event.id
    type       text not null,
    version    int  not null default 1,
    payload    jsonb not null,
    tenant_id  uuid,
    status     text not null default 'pending',     -- pending | done | failed
    attempts   int  not null default 0,
    next_at    timestamptz not null default now(),
    last_error text,
    created_at timestamptz not null default now()
);
```

**Kiracılı projede outbox ve RLS (standart çözmez, projenin kararıdır).** Yukarıdaki tabloda `tenant_id` sütunu var ve tabloda RLS yok; kiracılı projede `rls_problems()` bunu "kiracı sütunu var ama RLS kapalı: outbox" diye bildirir ([tenancy.md](tenancy.md)). RLS ve `FORCE` açılırsa bu kez kiracı bağlamı kurmayan bir yayımcı (`Actor.system()` ile koşan outbox zamanlanmış işi) hiç satır göremez. Standart bunun için tek bir yol dayatmaz (tarif, denetlenmez); seçim bir mimari karardır ve maliyetleri şunlardır:

- **Sütunu başka adla tutmak** (ör. `event_tenant_id`): `rls_problems(conn, tenant_column="tenant_id")` yalnız verilen adı arar; varsayılan çağrıda bu sütun "kiracı sütunu" sayılmaz ve outbox için 3. denetim uyarmaz. Maliyet: outbox'ta RLS yoktur, yani uygulama rolü başka kiracının olayını da okuyabilir; tabloya yalnız worker'ın eriştiğini belgelemeniz ve bunu kendi testinizle sağlamanız gerekir. Aynı çağrıyı `tenant_column="event_tenant_id"` ile yaparsanız `rls_problems` yine uyarır.
- **Yayımcıya ayrı, belgelenmiş rol ya da yol vermek**: outbox'ı RLS altında tutup okuyucuya yalnız o tabloda politikayı aşan ayrı bir rol (ya da her kiracıyı sırayla bağlama kurarak gezen bir yol) vermek. Maliyet: ikinci bir veritabanı rolü, onun yetkisi, parolası ve izlenmesi; sırayla gezmek ise yayım gecikmesini kiracı sayısıyla büyütür.

Hangisini seçerseniz `arch/decisions.yaml`'a yazın; `check` bu seçimi denetlemez.

Worker tarafında `outbox` zamanlanmış işi `pending` olayları (`next_at <= now()`) okur, her biri için `KINDS`'a bir iş koyar ve işaretler. İşi koşturan `KINDS` satırı container üzerinden dinleyen feature'ın servisini doğrudan çağırır (iskeletin `kinds.py` yorumundaki örnek de böyledir):

```python
# worker/kinds.py
KINDS: dict = {
    "orders.on_payment_paid": lambda c, ref: c.orders.on_payment_paid(ref["tenant_id"], ref["event_id"], ref["order_id"]),
}
```

Dinleyen akışın girişi `job orders.on_payment_paid` olarak yazılır ve `verify` bunu `KINDS` tablosunda arar ([contracts.md](contracts.md)).

Dış servise olay yayımlamak (mesaj aracına) aynı outbox'tan bir worker işiyle yapılır; dışarıdan gelen olay ise `interface/events` yüzeyinden girer (kayıt tablosu `TOPICS`). İkisini karıştırmayın: kendi feature'ınızın olayı `worker`'dan geçer, yüzeyden değil.

## Idempotency: tüketici tekrarı kendisi eler

Teslim **en az bir kezdir**: worker işi koştu, etki yazıldı ama onay (outbox satırını `done` işaretleme) yitti ise olay ikinci kez gelir. Bu yüzden tüketici tekrarı kendisi eler: etkisini yazdığı transaction'da `processed_events(event_id, consumer)` satırını da yazar. Bu satırın tekil anahtarı vardır; ikinci teslim ona çarpar ve hiçbir şey yapmaz.

```sql
create table processed_events (
    event_id     text not null,
    consumer     text not null,                -- tüketici adı: "orders.on_payment_paid"
    processed_at timestamptz not null default now(),
    primary key (event_id, consumer)
);
```

```python
# features/orders/service.py
def on_payment_paid(self, tenant_id: str, event_id: str, order_id: str) -> None:
    with UnitOfWork(self._factory, tenant_id) as uow:
        if not uow.processed.try_add(event_id, "orders.on_payment_paid"):
            return                                       # daha önce işlendi: hiçbir şey yapma
        uow.orders.set_status(order_id, "paid")
        uow.commit()                                     # etki + işlendi kaydı aynı transaction'da
```

Servis metodu `Event` almaz, düz değerler alır (servis girdisi `*In` ya da basit tiplerdir, C2); `KINDS` satırı olay zarfından gereken alanları açıp verir. Örnek `layout check` ile bir kopyada koşuldu: düz değerli imza C2 hatası vermedi. (`try_add`, tekil anahtara çarpınca `False` dönen bir depo metodudur; adı projenizindir.) Kural: etki ve `processed_events` satırı **aynı** veritabanı transaction'ındadır. Etkiyi bir transaction'da, kaydı ayrı bir transaction'da yazarsanız garanti yoktur.

NoSQL profilinde çoklu belge transaction'ı olmadığı için aynı fikir idempotency anahtarı ve `infra/store/outbox.py` ile kurulur.

## Tekrar denemesi

Bir olayın işlenmesi hata verirse outbox satırı yeniden denenir:

| Konu | Kural |
|---|---|
| Deneme sayısı | Varsayılan 5. |
| Bekleme | Üstel: 1, 2, 4, 8, 16 dakika (`next_at` güncellenir, `attempts` artar, `last_error` yazılır). |
| Geçici hata | (ağ, zaman aşımı) yeniden denenir. |
| Kalıcı iş hatası | Hiç yeniden denenmez; doğrudan `failed` olur. Standart bunu `ErrorKind` iş hatası diye anar; iskelet bu tipi henüz taşımaz, ayrımı projenin worker zinciri (`worker/runtime/`) yapar. |
| Denemeler tükenince | `failed`: ölü mektup kutusu. |

## Ölü mektup (DLQ) ve elle müdahale

`failed` satırlar ölü mektup kutusudur. Kendiliğinden silinmez ve yeniden denenmez; bir insan bakar. Müdahale `cli` yüzeyindeki bir komutla yapılır (`interface/cli/commands/<feature>.py`, `COMMANDS` tablosu): listele, yeniden kuyruğa koy ya da olayı at. Komutun adı projenizindir (ör. `events.failed`, `events.requeue`, `events.discard`).

Her müdahale `event_actions` tablosuna bir satır yazar ve **neden zorunludur**:

```sql
create table event_actions (
    event_id text not null,
    action   text not null,                  -- requeue | discard
    actor    text not null,                  -- kim yaptı
    reason   text not null,                  -- neden (boş olamaz)
    at       timestamptz not null default now()
);
```

Neden: bir olayı elle yeniden oynatmak etkiyi ikinci kez üretebilir (idempotency sizi korur ama dış sistem korumayabilir); kimin neden yaptığı denetimde okunur olmalıdır.

## Saklama

| Veri | Ne kadar | Kim siler |
|---|---|---|
| `done` outbox satırları | 7 gün | Zamanlanmış iş (`SCHEDULES`) |
| `failed` outbox satırları | Elle çözülene kadar | Elle müdahale |
| `processed_events` | Olayın yeniden oynatılabileceği en uzun süreden daha uzun; varsayılan 30 gün | Zamanlanmış iş |
| `event_actions` | Denetim kaydıdır; silme politikası projenin kararıdır | — |

`processed_events` neden uzun tutulur: eleme kaydı silinirse, yeniden oynatılan eski bir olay "ilk kez görülüyor" sanılır ve etki iki kez uygulanır. Bu yüzden saklama süresi, olayın yeniden oynatılabileceği en uzun süreyi (ölü mektuptan yeniden kuyruğa alma ve elle yeniden oynatma dahil) aşmalıdır. Varsayılan 30 gündür ve bu süreden eski bir olay yeniden kuyruğa alınamaz: yeniden kuyruğa alma komutu reddeder (bu reddi komutunuz yazar).

Temizlik zamanlanmış bir iştir:

```python
# worker/schedules.py
SCHEDULES: dict = {
    "outbox_cleanup": ("0 3 * * *", lambda c: c.events.cleanup()),
}
```

## Dış sistemlere giden etki

`processed_events` garantisi etkiyle aynı **veritabanı** transaction'ında olmaya dayanır. Etki başka bir sisteme gidiyorsa (e-posta, ödeme sağlayıcısı, bir dış API) bu garanti yoktur: çağrı başarılı olur, işlem çökerse olay yeniden işlenir ve çağrı ikinci kez yapılır. Çare, olay kimliğini dış çağrının tekrar anahtarı (`idempotency key`) olarak vermektir; sağlayıcı aynı anahtarla gelen ikinci isteği yeni iş saymaz.

✗ Kötü: aynı olay iki kez işlenirse müşteri iki kez ücretlendirilir.

```python
client.charge(amount=event.payload["amount"], customer=event.payload["customer_id"])
```

✓ İyi: olay kimliği tekrar anahtarıdır.

```python
client.charge(
    amount=event.payload["amount"],
    customer=event.payload["customer_id"],
    idempotency_key=event.id,
)
```

Dış çağrı `infra/<sağlayıcı>` istemcisindedir (sağlayıcı SDK'ları yalnız `infra`'da import edilebilir, B4); istemci tekrar anahtarını sağlayıcının beklediği başlığa ya da parametreye çevirir. E-posta, SMS ve push gönderimi her zaman outbox'tan bir worker işidir; transaction içinde dış çağrı yapılmaz.

## Kontrol listesi

- [ ] Olay adı `<sahip>.<geçmiş zaman>` ve sahibin `schema.py` Enum'unda.
- [ ] Payload yalnız kimlik ve düz değer; kiracılı projede `tenant_id` dolu.
- [ ] Yayımlayan, olayı verisiyle aynı transaction'da outbox'a yazıyor.
- [ ] Tüketici etkisiyle `processed_events` satırını aynı transaction'da yazıyor.
- [ ] Dış sisteme giden etkide `idempotency_key=event.id`.
- [ ] `done` temizliği (7 gün) ve `processed_events` temizliği (30 gün) zamanlanmış.
- [ ] Ölü mektup müdahalesi `event_actions` satırı ve neden yazıyor.
- [ ] Alan çıkaran değişiklik `version`'ı artırıyor; karar `decisions.yaml`'da.

İlgili: [saas-patterns.md](saas-patterns.md) (arka plan işi, e-posta), [tenancy.md](tenancy.md), [health-and-ops.md](health-and-ops.md), [contracts.md](contracts.md).
