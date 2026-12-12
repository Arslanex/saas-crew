# Kiracı ayrımı (çok kiracılık)

Bu belge, tek veritabanında birden çok müşterinin (kiracının) verisini tutan bir SaaS'ta nightshift'in kiracı ayrımını nasıl kurduğunu anlatır: kimlik tipi `Actor`, kiracının istekten değil kimlikten gelmesi, SQL'de transaction'la sınırlı kiracı ayarı, Postgres satır düzeyi güvenliği (RLS), iki veritabanı rolü, `rls_problems()` denetimi ve izolasyonun kanıt testi. Çok kiracılı bir backend yazacak ya da böyle bir projeye görev yazacak geliştirici okumalıdır. Katmanların kendisi için [overview.md](overview.md), `infra/database` paketi için [infra.md](infra.md), servislerin `Actor` kullanımı için [features.md](features.md), kural kodları (C1, MG…) için [rules.md](rules.md) belgelerine bakın.

## Ne zaman gerekir

Önce bir karar verilir ve `arch/decisions.yaml` dosyasına yazılır: proje tek kiracılı mı, çok kiracılı mı? Kararın satırı makinenin okuduğu biçimdedir:

```yaml
  - {subject: tenancy, choice: single, why: "tek şirket kullanır", reversible: false}   # ya da choice: multi
```

`nightshift layout check` RLS kurallarını bu satıra göre denetler (MG, [rules.md](rules.md#mg-göç)); satır yoksa göçler RLS açtığında "kiracı modeli kararı yok" uyarısı çıkar ve kurallar bugünkü (çok kiracılı) biçimiyle yalnız uyarır.

| Karar | Sonuç |
|---|---|
| Tek kiracılı | `Actor.tenant_id` her zaman `None`. Hiçbir tabloda kiracı sütunu açılmaz; RLS açılmaz, koruma iki veritabanı rolüyledir (aşağıdaki iki veritabanı rolü bölümü yine geçerlidir). Bu belgenin geri kalanı gerekmez. |
| Çok kiracılı | Her kiracılı tabloda `tenant_id` sütunu, veri katmanında zorlanan ayrım ve aşağıdaki bütün kurallar. |

Karar ilk gün verilir. Sonradan tek kiracılıdan çok kiracılıya geçmek bir göç fazıdır (bütün tablolara sütun, politika, depolara kiracı bağlamı); bu yüzden belirsizse erken sorulur (`/nightshift:shape` kullanıcıya "aynı şirketten birkaç kişi aynı veriyi görecek mi?" gibi, şuna benzer bir soruyla sorar).

Kiracı ayrımının üç ilkesi vardır:

1. Kiracı istekten değil kimlikten (`Actor`) gelir.
2. Ayrım veri katmanında zorlanır (SQL'de RLS, NoSQL'de taban depo). Servis kiracı süzgecini elle yazmaz (`where tenant_id = ...` yazılmaz); unutulan tek bir süzgeç veri sızıntısıdır.
3. Kiracı ayarı transaction'la sınırlıdır; bağlantı havuzundaki bir sonraki isteğe taşmaz.

## Actor: isteği ya da işi başlatan kimlik

`core/actor.py` iskelette gelir. Servisler onu bağlam olarak alır (`*Actor` kuralı, C2); kimlik feature'ının `*Out`'u değil bu tip dolaşır.

```python
@dataclass(frozen=True)
class Actor:
    id: str
    tenant_id: str | None = None          # tek kiracılı projede her zaman None
    roles: frozenset[str] = field(default_factory=frozenset)

    def has(self, role: str) -> bool:
        return role in self.roles

    @classmethod
    def system(cls, tenant_id: str | None = None) -> "Actor":
        return cls(id="system", tenant_id=tenant_id, roles=frozenset({"system"}))
```

- `Actor`'a alan eklemek (ör. `scopes`) mimari karardır (`arch/decisions.yaml`).
- `Actor.system(tenant_id)` insan olmayan başlatıcı içindir: zamanlanmış iş, olay tüketicisi, göç. Kiracılı veriye dokunan iş kiracıyı açıkça verir (iş verisinden okur). Kiracısız (`tenant_id=None`) bir sistem aktörü kiracı verisini göremez: RLS boş kiracıyı hiçbir satırla eşlemez (aşağıda).

## Kiracı istekten gelmez: x-tenant kuralı

İstemcinin gönderdiği bir başlığa (`X-Tenant-Id`) güvenen sunucu, başlığı değiştiren her istemciye başka kiracının verisini açar. Kiracıyı `caller` bağımlılığı kimliği doğrularken çözer; rota yalnız hazır `Actor` alır.

✗ Kötü: kiracı başlıktan okunuyor.

```python
# interface/api/deps.py
from fastapi import Header

def tenant(x_tenant: str = Header()) -> str:
    return x_tenant
```

`nightshift layout check` bunu C1 hatası olarak yakalar:

```
HATA   [C1] src/app/interface/api/deps.py: kiracı istemcinin başlığından alınmaz; caller kimliği doğrularken aktörden çözer (README: Çok kiracılık)
```

✓ İyi: kiracı doğrulanmış kimlikten gelir.

```python
# interface/api/deps.py
async def caller(request: Request, c: Container = Depends(container)) -> Actor:
    token = bearer(request.headers.get("authorization"))   # interface/http/security/bearer.py
    who = await c.identity.authenticate(token)          # kimlik feature'ı: jeton, askı, süre kuralları
    return Actor(id=who.id, tenant_id=who.tenant_id, roles=frozenset(who.roles))
```

```python
# interface/api/routes/orders.py
@router.get("/orders")
async def list_orders(actor: Actor = Depends(caller), c: Container = Depends(container)):
    return await c.orders.list_mine(actor)
```

Ne denetlenir, ne denetlenmez:

- Denetlenen: `interface` katmanındaki dosyalarda `"x-tenant` dizgesi (büyük küçük harf fark etmez) ya da `x_tenant…: … Header()` parametresi.
- Denetlenmeyen: başka adlı başlık (`X-Org`, `X-Account`). Bunu inceleyici ajan diff'te arar.
- İçerik kuralları Python dosyasında yorum ve docstring'e bakmaz: kuralı anlatan bir yorum hata sayılmaz.

## SQL: kiracı transaction'la sınırlıdır

SQL profilinde (`profile: sql`) kiracı bilgisini Postgres'e `UnitOfWork` (UoW, tek işlem sınırı) verir. UoW her transaction başında `after_begin` olayında `set_config('app.tenant_id', :t, true)` çalıştırır. İskeletin `infra/database/uow.py` dosyası:

```python
class UnitOfWork:
    def __init__(self, session_factory, tenant_id: str | None = None) -> None:
        self._factory = session_factory
        self._tenant = tenant_id

    def __enter__(self) -> Self:
        self.session = self._factory()
        event.listen(self.session, "after_begin", self._scope)
        # self.users: UsersRepo = UsersRepo(self.session)
        return self

    def _scope(self, session, transaction, connection) -> None:
        connection.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": self._tenant or ""})

    def __exit__(self, *exc) -> None:
        if exc[0] is not None:
            self.session.rollback()
        self.session.close()

    def commit(self) -> None:
        self.session.commit()
```

`set_config(ad, değer, true)` üçüncü argümanı `true` olduğu için değer yalnız içinde bulunulan transaction boyunca geçerlidir: commit, rollback ya da hatayla transaction bitince Postgres değeri kendisi düşürür. `after_begin` oturumda her yeni transaction başında yeniden tetiklendiği için aynı UoW içindeki ikinci transaction da kiracıyı yeniden kurar.

Servisten kullanımı:

```python
with UnitOfWork(self._session_factory, actor.tenant_id) as uow:
    orders = uow.orders.list_recent()      # RLS yalnız bu kiracının satırlarını döner
```

### Neden oturum düzeyi SET yasak

`SET app.tenant_id = '...'` (ya da `set_config(..., false)`) değeri bağlantının oturumuna yazar. Uygulama bağlantı havuzu kullanır: bağlantı istek bitince kapanmaz, havuza döner ve sonraki isteğe verilir. İstek A kiracısını `SET` ile kurduysa ve istek B'nin kiracı ayarı yapmadan aynı bağlantıyı alırsa, B A'nın verisini görür. nightshift sürüm 0.9.1'de bunu gerçek Postgres'te denedi (havuzda tek bağlantıyla): oturum düzeyi `SET` sonraki isteğe sızdı; `set_config(..., true)` sızmadı (hata ve rollback sonrasında da).

✗ Kötü:

```python
conn.execute(text("SET app.tenant_id = :t"), {"t": tenant_id})
```

```
HATA   [C1] src/app/infra/database/repos/scope_bad.py: kiracı ve istek ayarı transaction'la sınırlıdır: SET LOCAL ya da set_config(..., true); oturum düzeyi ayar havuzdaki bağlantıyla sonraki isteğe sızar
```

✓ İyi: `set_config(..., true)` ya da `SET LOCAL`. Pratikte bunu elle yazmazsınız, UoW yazar.

Denetimin sınırı: kural koddaki `SET app.…`, `SET SESSION app.…` ve `set_config(..., false)` yazımını yakalar; yorum ve docstring sayılmaz. `false` bir değişkenle verilirse (`set_config(k, v, flag)`) yakalanmaz, bunu inceleyici arar. Kural yalnız SQL profilinde ve bütün kaynak ağacında geçerlidir.

### İş kuyruğu ve worker

Kuyruğa giren her iş kiracıyı taşır: iş verisinde `tenant_id`. Worker işi koşmadan önce aynı bağlamı kurar. **Bu bir tariftir:** iskelet `worker/runtime/tenant.py` kiracı sarmalayıcısını getirmez ve `check` denetlemez; `worker/app.py` içindeki `RUNTIME` zincirine kendiniz bir sarmalayıcı (`wrap(işleyici) -> işleyici`) koyarak işi koşmadan önce bağlamı kurarsınız. Kiracısız çalışan bir iş (`Actor.system()`) kiracı verisini göremez; kiracılı veriye dokunan iş `Actor.system(tenant_id)` ile çalışır ve `tenant_id`'yi iş verisinden alır.

## RLS: veritabanının zorladığı süzgeç

RLS (row level security, satır düzeyi güvenlik) Postgres'in tabloya bağladığı politikadır: sorgu ne yazarsa yazsın veritabanı politikanın izin vermediği satırları göstermez ya da yazdırmaz. Böylece servis ya da depo bir `where` yazmayı unutsa bile veri sızmaz.

Bir kiracılı tablonun göçü (bu dosya `infra/database/migrations/versions/` altında durur; ayrıntı için [health-and-ops.md](health-and-ops.md)):

```python
"""orders tablosu ve kiracı politikası"""
from alembic import op


def upgrade() -> None:
    op.execute("create table orders (id uuid primary key, tenant_id uuid not null, total int not null)")
    op.execute("alter table orders enable row level security")
    op.execute("alter table orders force row level security")
    op.execute(
        "create policy tenant_isolation on orders "
        "using (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.execute("drop table orders")
```

Satırların anlamı:

| İfade | Ne yapar |
|---|---|
| `enable row level security` | Tabloda politikaları etkinleştirir. Tek başına yetmez (aşağıya bakın). |
| `force row level security` | Tablo sahibi de politikaya tabi olur. |
| `using (...)` | Hangi satırların görünür, güncellenebilir ve silinebilir olduğunu söyler. |
| `with check (...)` | Hangi satırların eklenebileceğini ya da güncelleme sonrası kalabileceğini söyler. Yazılmazsa Postgres `using` koşulunu yazmaya da uygular: başka kiracı adına ekleme ve güncelleme reddedilir. Ayrı bir yazma koşulu gerekmedikçe yazılmaz. |
| `current_setting('app.tenant_id', true)` | UoW'un kurduğu ayarı okur. İkinci argüman `true`: ayar hiç kurulmamışsa hata vermez, `NULL` döner. |
| `nullif(..., '')` | UoW kiracısız aktörde boş dize yazar; boş dizeyi `NULL`'a çevirir. `NULL = herhangi bir şey` hiçbir satırı eşlemez: kiracı ayarı yoksa varsayılan davranış reddetmedir (hiçbir satır görünmez). |
| `::uuid` | Sütun `uuid` ise gerekir. Sütun metinse (`text`) yazılmaz. |

Kiracı sütununun adı `tenant_id`'dir; `rls_problems()` varsayılan olarak bu adı arar.

### Kim RLS'yi aşar

RLS'nin ön koşulları Postgres'te denendi (CHANGELOG 0.9.2) ve çoğu yeni başlayanı şaşırtır:

| Bağlanan rol | RLS uygulanır mı |
|---|---|
| Superuser | Hayır. `FORCE` ile bile her zaman aşar. |
| `BYPASSRLS` özniteliği olan rol | Hayır. `FORCE` ile bile her zaman aşar. |
| Tablonun sahibi, `FORCE` yok | Hayır. Sahip RLS'yi aşar. |
| Tablonun sahibi, `FORCE` var | Evet. |
| Sahip olmayan, superuser olmayan, `BYPASSRLS` olmayan rol | Evet. |

Sonuç: uygulamanın bağlandığı rol sahip, superuser ya da `BYPASSRLS` olmamalı, ve her RLS tablosu `ENABLE` ve politikayla birlikte `FORCE` almalı. Politikası olmayan RLS tablosunu sahip olmayan rol hiç göremez: sorgu hata vermez, boş döner (`nightshift layout check` MG ile uyarır). Docker imajlarındaki kurulum kullanıcısı (`POSTGRES_USER`) superuser'dır; uygulama onunla bağlanırsa RLS hiç çalışmaz ve hata vermez.

### İki veritabanı rolü

Bu yüzden iki rol vardır:

| Rol | Bağlantı değişkeni | Ne için | Öznitelik |
|---|---|---|---|
| Göç rolü | `MIGRATION_DATABASE_URL` | Tabloların sahibidir; yalnız göç adımı kullanır. | Tabloların sahibi |
| Uygulama rolü | `DATABASE_URL` | Süreçler (api, worker) bununla bağlanır. | Sahip değil, superuser değil, `BYPASSRLS` değil; yalnız gereken tablolarda `SELECT/INSERT/UPDATE/DELETE` |

Rolleri ilk kurulum betiği ya da ilk göç kurur; parolalar `.env` dosyasındadır (dağıtım ayrıntısı için [../deploy/overview.md](../deploy/overview.md)). Örnek (kendi şema ve rol adlarınıza uyarlayın):

```sql
create role app_migrator login password '...' nosuperuser nobypassrls;
create role app_user     login password '...' nosuperuser nobypassrls;

-- tabloları göç rolü yaratır (sahip odur); uygulama rolü yalnız gereken yetkiyi alır
grant usage on schema public to app_user;
-- PostgreSQL 15 ve sonrasında public şemada CREATE yetkisi varsayılan olarak yoktur; göç rolü tablo yaratacaksa verin:
grant create on schema public to app_migrator;
grant select, insert, update, delete on all tables in schema public to app_user;
-- kimlik (identity) ve serial sütunlar sekans kullanır; sekans yetkisi yoksa insert 'permission denied for sequence' verir
grant usage, select on all sequences in schema public to app_user;
alter default privileges for role app_migrator in schema public
    grant select, insert, update, delete on tables to app_user;
alter default privileges for role app_migrator in schema public
    grant usage, select on sequences to app_user;
```

Bu SQL bir Postgres'te koşulmadı (bu ortamda Postgres yok); kendi sürümünüzde deneyin.

`FORCE` yüzünden göç rolü (sahip) de politikaya tabidir: DDL (tablo yaratma, sütun ekleme) etkilenmez, ama kiracılı tabloya veri yazan bir veri göçü kiracıyı kendisi kurmalıdır (`set_config('app.tenant_id', ..., true)`). Kiracılar arası toplu veri işi için bkz. "Kiracılar arası işlem".

## rls_problems(): ön koşulları denetler

SQL iskeletinin `infra/database/rls.py` dosyası `rls_problems(conn)` fonksiyonunu taşır (kaynağı `standards/backend/profiles/sql/rls.py`). Bağlı rolün veritabanında dört şeye katalogdan bakar ve bulduğu her sorunu bir cümleyle döner; liste boşsa ön koşullar sağlanmıştır:

| # | Neye bakar | Bulursa ne söyler |
|---|---|---|
| 1 | Bağlanan rol `rolsuper` ya da `rolbypassrls` mi | "bağlanan rol superuser ya da BYPASSRLS: RLS hiç uygulanmaz …" |
| 2 | `relrowsecurity` açık ama `relforcerowsecurity` kapalı bir tablonun sahibi (ya da sahip rolün üyesi) bağlanan rol mü | "bağlanan rol bu RLS tablolarının sahibi ve FORCE yok: sahip RLS'yi aşar: <tablolar>" |
| 3 | Arama yolundaki şemalarda (`current_schemas`) RLS'si açık ama hiç politikası (`pg_policy`) olmayan tablo var mı | "RLS açık ama politikası yok: sahibi olmayan uygulama rolü hiçbir satır göremez (hata vermeden): <tablolar>" |
| 4 | `tenant_id` sütunu olan ama RLS'si kapalı tablo var mı (`pg_catalog` ve `information_schema` hariç) | "kiracı sütunu var ama RLS kapalı: <tablolar>" |

İmza: `rls_problems(conn: Connection, tenant_column: str = "tenant_id", ignore: tuple[str, ...] = (), tenancy: str = "multi") -> list[str]`; kiracı sütununuz başka adlıysa ikinci argümanı verin. `tenancy="single"` verilince 2. ve 4. denetim atlanır (tek kiracılıda RLS açılmaz; 1. ve 3. kalır). İskeletin testi bu seçeneği kullanmaz: iki rol doğru kuruluysa 2. ve 4. denetim tek kiracılıda da boş döner; seçenek, tek rolle geçiş dönemindeki projenin kendi testi içindir. Bilerek böyle bırakılan tabloları (yalnız sahibinin yazdığı, politikasız bir kilit tablosu gibi) `ignore` ile verin. Çıktı biçimi (üç denetimin bir şey bulduğu duruma göre):

```
>>> rls_problems(conn)
["bağlanan rol superuser ya da BYPASSRLS: RLS hiç uygulanmaz (uygulama ayrı, yetkisi kısıtlı rolle bağlanır): postgres",
 "bağlanan rol bu RLS tablolarının sahibi ve FORCE yok: sahip RLS'yi aşar: invoices, orders",
 "kiracı sütunu var ama RLS kapalı: audit_log"]
```

Denetlemediği şeyler: politikanın ifadesinin doğruluğu (yanlış sütunu karşılaştıran bir politika boş liste döner), `WITH CHECK` ve rol yetkileri. Bunların kanıtı izolasyon testidir (aşağıda).

Nerede çağrılır: bütünleşik testte, uygulama rolüyle bağlanan bir bağlantıyla; boş liste beklenir. `nightshift layout init` SQL profilinde bu testi yazar: `tests/integration/infra/database/test_rls.py` (`DATABASE_URL` ile bağlanır; adres yoksa atlanır). Test bütün denetimleri koşar: iki rol doğru kuruluysa uygulama rolü tablo sahibi değildir ve tek kiracılıda kiracı sütunu yoktur, yani kiracı modelinden bağımsız boş döner. Var olan projede (init koşmaz) aynı testi eklentinin `standards/backend/profiles/sql/test_rls.py` şablonundan kopyalayın (`__PKG__` yerine paket adı). Faz çıkışında atlanan test hatadır; ortam kapısı (`tests.env`) testleri uygulama rolünün adresiyle koşar, böylece superuser ya da tablo sahibiyle kalkan ortam kapıdan geçmez ([plan advance](../commands/plan.md#nightshift-plan-advance)). İsterseniz süreç açılışında da çağırıp liste doluysa başlamayı reddedebilirsiniz (proje kararı).

## MG uyarısı: ENABLE > FORCE

Göç dosyalarına bakan `nightshift layout check` bir tablo için RLS açıp `FORCE` yazmayı unutmayı uyarır (kod MG, uyarıdır, işi durdurmaz):

```
uyarı  [MG] src/app/infra/database/migrations/versions/0001_orders_create.py: 1 tabloda RLS açılıyor, 0 tanesinde FORCE ROW LEVEL SECURITY var: FORCE olmadan tablo sahibi RLS'yi aşar (uyarı)
```

Denetim her `infra/*/migrations/versions/*.py` dosyasında `ENABLE ROW LEVEL SECURITY` ve `FORCE ROW LEVEL SECURITY` ifadelerini sayar (büyük küçük harf fark etmez, dosya metninde geçen her biri) ve ENABLE sayısı FORCE sayısından büyükse uyarır. Yani sayma dosya başınadır: bir dosyada iki tablo için `ENABLE` ve yalnız biri için `FORCE` varsa uyarı çıkar. Aynı dosya `downgrade` yazılmamışsa ikinci bir MG uyarısı verir (bkz. [health-and-ops.md](health-and-ops.md)).

Düzeltme: her `enable row level security` satırının yanına `force row level security` ekleyin (yukarıdaki göç örneği uyarısız geçer).

## Outbox tablosu ve RLS

Olay outbox'ı `tenant_id` taşırsa iki istek çatışır: `rls_problems()` RLS'siz kiracı sütununu hata sayar (3. denetim); RLS ve `FORCE` açılırsa kiracı bağlamı kurmayan yayımcı (`Actor.system()`) hiç satır göremez. Standart bunu çözmez; tarif denetlenmez, karar projenindir. Seçenekler (sütunu başka adla tutmak, ör. `event_tenant_id`; ya da yayımcıya ayrı, belgelenmiş bir rol ya da yol vermek) ve maliyetleri [events.md](events.md) belgesinde, outbox tablosunun altındadır.

## İzolasyon kanıtı: test nasıl yazılır

`rls_problems()` ön koşulları denetler, ama politikanın gerçekten izole ettiğini yalnız bir test kanıtlar. Her kiracılı tablo için iki şey sınanır:

1. A kiracısıyla yazılan satırı B kiracısı göremez.
2. B kiracısı, A adına satır yazamaz (`WITH CHECK` / `USING` reddeder).

Testler gerçek Postgres ister (SQLite'ta RLS yoktur) ve uygulama rolüyle bağlanır. Yeri: `tests/integration/infra/database/test_rls.py`. Örnek (bağlantı ve tablo adlarını kendi projenize uyarlayın):

```python
import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.infra.database import rls_problems

A, B = str(uuid.uuid4()), str(uuid.uuid4())


@pytest.fixture(scope="module")
def engine():
    return create_engine(os.environ["DATABASE_URL"])      # uygulama rolü, göç rolü değil


def scoped(engine, tenant):
    """Bir transaction açar ve UoW'un yaptığı gibi kiracıyı transaction'a bağlar."""
    conn = engine.connect()
    tx = conn.begin()
    conn.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": tenant})
    return conn, tx


def test_rls_on_kosullari(engine):
    with engine.connect() as conn:
        assert rls_problems(conn) == []


def test_b_kiracisi_a_nin_satirini_goremez(engine):
    conn, tx = scoped(engine, A)
    conn.execute(text("insert into orders (id, tenant_id, total) values (:i, :t, 10)"), {"i": str(uuid.uuid4()), "t": A})
    tx.commit(); conn.close()

    conn, tx = scoped(engine, B)
    assert conn.execute(text("select count(*) from orders")).scalar() == 0
    tx.rollback(); conn.close()


def test_b_kiracisi_a_adina_yazamaz(engine):
    conn, tx = scoped(engine, B)
    with pytest.raises(DBAPIError):                       # "new row violates row-level security policy"
        conn.execute(text("insert into orders (id, tenant_id, total) values (:i, :t, 10)"), {"i": str(uuid.uuid4()), "t": A})
    tx.rollback(); conn.close()


def test_kiracisiz_baglanti_hicbir_sey_gormez(engine):
    conn, tx = scoped(engine, "")
    assert conn.execute(text("select count(*) from orders")).scalar() == 0
    tx.rollback(); conn.close()
```

Testi bir kez yazın, sonra her yeni kiracılı tablo için tablo adını listeye ekleyin (parametreli test). Bu testler `nightshift layout verify` akış dallarına bağlanmaz; izolasyon bir akışın dalı değil, veri katmanının bir özelliğidir. Yine de çalışmaları için bütünleşik test grubunun CI'da veritabanıyla koşması gerekir (`tests.groups` içinde `integration`).

## Kiracılar arası işlem

Destek ekibinin başka kiracıyı görmesi ya da toplu rapor gibi işler ayrı bir yetkidir ve kiracı değiştirme ucu açılmaz:

(Aşağıdaki liste bir tariftir: `cross_tenant` yetkisini, `XAdminService` adını ve denetim kaydını iskelet getirmez, `check` denetlemez.)

- İşlem `XAdminService` metodundadır ve ilk satırda `actor.has("cross_tenant")` denetlenir (yetkisiz çağrının testi servis akışının bir dalıdır).
- Hedef kiracı her çağrıda açıkça verilir; ne bir oturumda ne bir başlıkta saklanır.
- İşlem denetim kaydına yazılır (kim, hangi kiracı, ne).

## NoSQL profilinde

NoSQL profilinde RLS yoktur. Her sorguya kiracı anahtarını `infra/store/tenant.py` taban deposu ekler; bütün depolar ondan türer ve servis kiracı süzgecini yine elle yazmaz. İskelet taban sınıfın yerini açar (`infra/store/tenant.py` içinde `TenantRepo`); örnek bir gerçekleştirme `examples/projects/downloader/src/app/infra/store/tenant.py` dosyasındadır: kiracı kurucudan gelir, okuma kiracıya göre süzer, yazma kiracıyı satıra yazar. `x-tenant` kuralı (C1) bu profilde de geçerlidir; `set_config` kuralları yalnız SQL profilindedir.

## Kontrol listesi

- [ ] `decisions.yaml` kiracı kararını taşıyor.
- [ ] `caller` kiracıyı kimlikten çözüyor; interface'te `x-tenant` yok (C1).
- [ ] Servisler `Actor` alıyor; kiracı süzgeci elle yazılmıyor.
- [ ] UoW `UnitOfWork(factory, actor.tenant_id)` ile açılıyor; `SET app.…` yok (C1).
- [ ] Her kiracılı tabloda `tenant_id`, `enable` + `force row level security`, `using` politikası (MG temiz).
- [ ] Uygulama rolü sahip değil, superuser değil, `BYPASSRLS` değil; göç rolü ayrı.
- [ ] `rls_problems(conn) == []` bütünleşik testte, uygulama rolüyle.
- [ ] `tenant_id` taşıyan outbox tablosu için karar verilmiş ve `arch/decisions.yaml`'a yazılmış (bkz. "Outbox tablosu ve RLS").
- [ ] Her kiracılı tablo için "B göremez" ve "B adına yazamaz" testi.
- [ ] Kuyruktaki işler `tenant_id` taşıyor; worker zinciri bağlamı kuruyor.

İlgili: [saas-patterns.md](saas-patterns.md), [events.md](events.md) (olay zarfında `tenant_id`), [health-and-ops.md](health-and-ops.md), [rules.md](rules.md).
