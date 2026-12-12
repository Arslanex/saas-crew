"""nightshift deploy standardı: deploy/ klasörünün kapalı yerleşimi, senaryoya göre zorunlu dosyalar ve taşıma önerileri.

Senaryo arch/architecture.yaml içindeki deploy: bloğundan okunur (insan kararı; /nightshift:shape sorar):
  deploy:
    scenario: staged            # single | local-prod | staged
    environments: [development, staging, production]   # isteğe bağlı; staged'de qa eklenebilir
    edge: [nginx, cloudflare]   # isteğe bağlı
    monitoring: true            # isteğe bağlı
    apps: [backend, frontend]   # Dockerfile'ı olan uygulama klasörleri
Dosya adları her senaryoda aynıdır; senaryo yalnız hangilerinin var olacağını söyler. Yalnız stdlib.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
from pathlib import Path

ROOT = "deploy"
SCENARIOS = {
    "single": ("development", "production"),         # tek compose.yaml: yerelde ve sunucuda aynı dosya
    "local-prod": ("development", "production"),     # yerelde uygulama doğrudan, docker yalnız servisler
    "staged": ("development", "staging", "production"),
}
OPTIONAL_ENVS = {"staged": ("qa",)}
KNOWN_ENVS = ("development", "qa", "staging", "production")
EDGES = ("nginx", "cloudflare")
SCRIPT_GROUPS = ("dev", "ci", "server", "setup", "checks", "load", "lib", "monitoring")
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+)*$")
JUNK = {".DS_Store", ".gitkeep", "Thumbs.db"}
SECRET = re.compile(r"^\.env(\..+)?$")
SECRET_OK = (".example", ".sample", ".template")
TODO = "nightshift:todo"
TODO_OLD = "crew:todo"   # 1.1 öncesi iskeletler
SKIP_PARTS = {"__pycache__", "node_modules", ".pytest_cache"}

# Zorunlu dosyaların amacı: iskelet bu cümleyle açılır, nightshift layout deploy haritada gösterir.
PURPOSE = {
    "README.md": "Bu projenin ortamları, nasıl başlatıldığı ve nasıl kurulduğu",
    "docker/compose.yaml": "Bütün servisler tek dosyada; yerelde ve sunucuda aynı, fark yalnız .env değerlerinde",
    "docker/compose.base.yaml": "Ortak servis tanımları; ortam dosyaları servisleri extends ile buradan alır",
    "docker/compose.development.yaml": "Yerel geliştirme ve testlerin servisleri (veritabanı, önbellek)",
    "docker/compose.qa.yaml": "QA ortamı: servisler extends ile base'ten, yalnız QA farkları burada",
    "docker/compose.staging.yaml": "Staging: servisler extends ile base'ten; canlının kopyası, sahte ödeme kipinde",
    "docker/compose.production.yaml": "Canlı ortamın servisleri ve ayarları",
    "docker/compose.monitoring.yaml": "İzleme servisleri (metrik, log, panolar)",
    "scripts/dev/start-services.sh": "Yerel geliştirme ve testlerin bağımlı servislerini docker'la başlatır",
    "scripts/dev/start-dev.sh": "Uygulamayı yerelde çalıştırır",
    "scripts/server/deploy-release.sh": "Sunucuda yeni sürümü kurar ve servisleri yeniden başlatır",
    "edge/nginx/nginx.conf": "nginx ana yapılandırması; site dosyaları conf.d/ altında",
    "edge/nginx/conf.d/{env}.conf": "{env} sitesinin nginx yapılandırması",
    "edge/cloudflare/tunnel.{env}.yaml": "{env} için Cloudflare Tunnel giriş kuralları",
    ".github/workflows/test.yml": "Her push'ta lint ve testler",
    ".github/workflows/deploy.yml": "Ortak kurulum adımları (ortam workflow'ları çağırır)",
    ".github/workflows/{env}.yml": "Elle tetiklenir: {env} ortamına kurar",
    "{app}/Dockerfile": "{app} imajının tarifi (ortam farkı build target ile)",
}

# SQL projesinde iki veritabanı rolü (standards/deploy "Veritabanı rolleri"): konteynerin ilk açılışında bir kez koşar.
ROLES = f"{ROOT}/data/postgres/initdb/01-roles.sh"
ROLES_SCRIPT = """#!/usr/bin/env bash
# İki veritabanı rolü. Göç rolü tabloların sahibidir; yalnız göç adımı kullanır (MIGRATION_DATABASE_URL).
# Uygulama rolü yalnız veri yetkisi alır (DATABASE_URL): sahip, superuser ya da BYPASSRLS değildir.
# Postgres konteyneri ilk açılışta (boş veri klasöründe) bir kez koşar: compose'da bu klasörü /docker-entrypoint-initdb.d'ye
# bağla. Yeniden koşturulabilir: var olan veritabanında bir kez elle koş (docker compose exec db bash /docker-entrypoint-initdb.d/01-roles.sh);
# public'teki var olan tablolar, görünümler, bağımsız diziler ve enum tipleri göç rolüne geçer (alembic_version dahil);
# uygulama rolü tablolarda da veri yetkisi alır.
# Ad ve parolalar .env'den gelir: MIGRATION_DB_USER, MIGRATION_DB_PASSWORD, APP_DB_USER, APP_DB_PASSWORD.
# Sonraki göçlerin açtığı tablolar da uygulama rolüne varsayılan yetkiyle açılır (ALTER DEFAULT PRIVILEGES).
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \\
  -v db="$POSTGRES_DB" \\
  -v owner="$MIGRATION_DB_USER" -v owner_pw="$MIGRATION_DB_PASSWORD" \\
  -v app="$APP_DB_USER" -v app_pw="$APP_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS', :'owner', :'owner_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'owner') \\gexec
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE', :'app', :'app_pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app') \\gexec
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO :"owner", :"app";
GRANT CREATE ON DATABASE :"db" TO :"owner";
ALTER SCHEMA public OWNER TO :"owner";
SELECT format('ALTER %s %I.%I OWNER TO %I', CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW'
    WHEN 'f' THEN 'FOREIGN TABLE' WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, n.nspname, c.relname, :'owner')
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') AND pg_get_userbyid(c.relowner) <> :'owner'
    AND NOT (c.relkind = 'S' AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('a', 'i'))) \\gexec
SELECT format('ALTER TYPE %I.%I OWNER TO %I', n.nspname, t.typname, :'owner')
  FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
  WHERE n.nspname = 'public' AND t.typtype = 'e' AND pg_get_userbyid(t.typowner) <> :'owner' \\gexec
GRANT USAGE ON SCHEMA public TO :"app";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO :"app";
SQL
"""
MIGRATE = re.compile(r"\balembic\b[^\n]*\b(upgrade|downgrade)\b")


DEP_SKIP = {".venv", "venv", "node_modules", "site-packages", ".git", "__pycache__", "build", "dist", ".tox"}
PLATFORM_ENV = {"HOME", "PATH", "USER", "PWD", "SHELL", "TERM", "LANG", "TZ", "TMPDIR", "HOSTNAME", "CI", "DEBUG",
                "VIRTUAL_ENV", "PYTHONPATH", "PYTHONUNBUFFERED"}
PLATFORM_PREFIX = ("PYTEST_", "GITHUB_", "RUNNER_", "XDG_", "LC_")


def _walk(project: Path) -> dict[str, list[Path]]:
    """Projenin dosyaları, bağımlılık ve yapı klasörlerine inmeden: kod (.py; testler ve kökteki deploy/ hariç),
    örnek ortam dosyaları (deploy/ dahil), arch/runtime.yaml ve göç dosyaları."""
    out: dict[str, list[Path]] = {"code": [], "env": [], "runtime": [], "migrations": []}
    for d, dirs, names in os.walk(project):
        dirs[:] = sorted(x for x in dirs if x not in DEP_SKIP and not (x.startswith(".") and x != ".github"))
        rel = Path(d).relative_to(project).parts
        test_dir = "tests" in rel
        for n in sorted(names):
            path = Path(d) / n
            if n == ".env.example":
                out["env"].append(path)
            elif n == "runtime.yaml" and rel[-1:] == ("arch",):
                out["runtime"].append(path)
            elif n.endswith(".py"):
                if "migrations" in rel:
                    out["migrations"].append(path)
                if not (test_dir or rel[:1] == (ROOT,) or n == "conftest.py" or n.startswith("test_") or n.endswith("_test.py")):
                    out["code"].append(path)
    return out


ROLE_LINE = re.compile(r"(?im)^(?![ \t]*(#|--)).*\bCREATE\s+(ROLE|USER)\b(?!\s+MAPPING\b)")   # yorum satırı sayılmaz
ROLE_STMT = re.compile(r"(?im)^(?![ \t]*(?:#|--))[^\n]*?\bCREATE\s+(?P<kind>ROLE|USER)\b(?!\s+MAPPING\b)(?=(?P<rest>[\s\S]{0,400}))")   # rest ileriye bakar: sonraki deyim ayrıca eşleşir
STMT_END = re.compile(r"""["';]|\n[ \t]*\n|\n[ \t]*(?:#|--)|\n[^\n]*\b(?:psql|CREATE|ALTER|GRANT|COMMENT)\b""", re.I)


def app_role(text: str) -> bool:
    """RLS'yi aşmayan bir giriş rolü kuruluyor mu: CREATE USER ya da LOGIN'li CREATE ROLE deyimi (çok satırlı olabilir,
    sıra serbest; deyim noktalı virgülde, tırnakta, boş satırda, yorumda ya da sonraki deyimde biter), SUPERUSER ve
    BYPASSRLS yazılmamış (NOSUPERUSER ve NOBYPASSRLS Postgres'in varsayılanı). USER MAPPING rol değildir."""
    def stmt(m) -> str:
        rest = re.sub(r"(?i)\bPASSWORD\s+'[^'\n]*'", "PASSWORD x", m["rest"])
        rest = re.sub(r':?\\?"\$?\{?\w+\}?\\?"', "x", rest)   # tırnaklı ad: "app", :"app", \"$APP\"
        end = STMT_END.search(rest)
        return rest[:end.start()] if end else rest
    return any((m["kind"].upper() == "USER" or re.search(r"\bLOGIN\b", s, re.I))
               and not re.search(r"\b(SUPERUSER|BYPASSRLS)\b", s, re.I) for m in ROLE_STMT.finditer(text) for s in [stmt(m)])


def role_scripts(project: Path) -> list[Path]:
    """Dağıtımın veri klasöründe rol kuran betikler (.sh/.sql, 1 MB'a kadar; yedek ve dökümler okunmaz)."""
    data = project / ROOT / "data"
    return [p for p in sorted(data.rglob("*")) if p.is_file() and p.suffix in (".sh", ".sql") and p.stat().st_size <= 1 << 20
            and ROLE_LINE.search(_read(p))] if data.is_dir() else []


def roles_defined(project: Path) -> bool:
    """İki veritabanı rolü kuruluyor mu: betikte superuser olmayan bir giriş rolü (deploy-init'in 01-roles.sh'ı gibi)."""
    return any(app_role(_read(p)) for p in role_scripts(project))


def db_warnings(project: Path, present: list[str], walk: dict[str, list[Path]] | None = None) -> list[tuple[str, str, str]]:
    """P10 (SQL projesi): iki rol kurulmuyor ya da betik postgres servisine bağlanmamış, örnek ortamda göç adresi yok,
    göç adımı göç adresini kullanmıyor."""
    walk = walk or _walk(project)
    out = []
    data = project / ROOT / "data"
    scripts = role_scripts(project)
    if not scripts and not any(ROLE_LINE.search(_read(p)) for p in walk["migrations"]):
        out.append(("P10", ROLES, "veritabanı rolleri kurulmuyor: uygulama kurulum kullanıcısıyla (superuser, tablo sahibi) "
                                  "bağlanır ve RLS hiç uygulanmaz; iskelet: nightshift layout deploy-init (uyarı)"))
    composes = [rel for rel in present if re.search(r"(^|/)compose[\w.-]*\.ya?ml$", rel)]
    pg = [rel for rel in composes if any(re.search(r"postgres|postgis|pgvector", sv["image"]) for sv in services_in(_read(project / rel)))]
    if scripts and pg and not any("docker-entrypoint-initdb.d" in _read(project / rel) for rel in composes):
        out.append(("P10", pg[0], f"rol betiği ({scripts[0].relative_to(project).as_posix()}) postgres servisine bağlanmamış: "
                                  "klasörü /docker-entrypoint-initdb.d'ye bağla ve MIGRATION_DB_*/APP_DB_* değişkenlerini "
                                  "servise ver (uyarı)"))
    for path in walk["env"]:
        text = _read(path)
        if re.search(r"(?m)^\s*DATABASE_URL\s*=", text) and not re.search(r"(?m)^\s*MIGRATION_DATABASE_URL\s*=", text):
            out.append(("P10", path.relative_to(project).as_posix(),
                        "DATABASE_URL var, MIGRATION_DATABASE_URL yok: göç uygulamanın adresiyle koşar (uyarı)"))
    env_py = any(p.name == "env.py" and "MIGRATION_DATABASE_URL" in _read(p) for p in walk["migrations"])
    dockerfiles = sorted(p.relative_to(project).as_posix() for p in [*project.glob("Dockerfile*"), *project.glob("*/Dockerfile*")]
                         if p.is_file())
    for rel in [*present, *dockerfiles] if not env_py else []:   # göçün env.py'si göç adresini kendisi okuyorsa komut serbest
        text = _read(project / rel)
        if MIGRATE.search(text) and "MIGRATION_DATABASE_URL" not in text:
            out.append(("P10", rel, "göç adımı MIGRATION_DATABASE_URL kullanmıyor: tablolar uygulama rolüyle açılır, "
                                    "uygulama sahip olur (uyarı)"))
    return out


def env_reads(text: str) -> set[str]:
    """Kodun okuduğu ortam değişkeni adları: os.environ["X"] (atama değil), environ.get / getenv("X"), "X" in os.environ.
    Yorum ve docstring sayılmaz (AST)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()

    from_os = {a.asname or a.name: a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "os"
               for a in n.names}   # yerel ad -> os'taki ad (from os import environ as env)
    os_names = {"os"} | {a.asname for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
                         if a.name == "os" and a.asname}

    def os_attr(n, attr: str) -> bool:   # os.environ / os.getenv ya da os'tan içe aktarılan ad (request.environ değil)
        return (isinstance(n, ast.Attribute) and n.attr == attr and isinstance(n.value, ast.Name) and n.value.id in os_names) or \
               (isinstance(n, ast.Name) and from_os.get(n.id) == attr)

    def env_obj(n) -> bool:
        return os_attr(n, "environ")

    def name(n) -> str | None:
        return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", n.value) else None

    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and env_obj(n.value):
            out.add(name(n.slice))
        elif isinstance(n, ast.Call) and n.args:
            f = n.func
            if (isinstance(f, ast.Attribute) and f.attr in ("get", "pop") and env_obj(f.value)) or os_attr(f, "getenv"):
                out.add(name(n.args[0]))
        elif isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], (ast.In, ast.NotIn)) and env_obj(n.comparators[0]):
            out.add(name(n.left))
    return {x for x in out if x and x not in PLATFORM_ENV and not x.startswith(PLATFORM_PREFIX)}


WORKER = re.compile(r"(?<![-\w])worker(?![-\w])")   # app.main worker, app.worker; --worker-class değil


def example_keys(paths: list[Path]) -> set[str]:
    """Örnek ortam dosyalarındaki anahtar adları (değer okunmaz)."""
    return {m for p in paths for m in re.findall(r"(?m)^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", _read(p))}


def drift_warnings(project: Path, walk: dict[str, list[Path]] | None = None) -> list[tuple[str, str, str]]:
    """P11: kodda okunan ortam değişkeni hiçbir .env.example'da yok; kodda iş ya da zamanlanmış iş var (arch/runtime.yaml)
    ama dağıtımın compose dosyalarında worker süreci yok. Kod görevleri bunları ekler, dağıtım geride kalır."""
    walk = walk or _walk(project)
    out = []
    read: dict[str, str] = {}
    for path in walk["code"]:
        for n in sorted(env_reads(_read(path))):
            read.setdefault(n, path.relative_to(project).as_posix())
    known = example_keys(walk["env"])
    missing = sorted(set(read) - known)
    if missing:
        where = walk["env"][0].relative_to(project).as_posix() if walk["env"] else ".env.example (yok)"
        out.append(("P11", where, f"kodun okuduğu ortam değişkeni örnek ortam dosyasında yok: {', '.join(missing)} "
                                  f"(ilki {read[missing[0]]}); dağıtım bu değeri vermez (uyarı)"))
    has_jobs = any(re.search(r"(?m)^(jobs|schedules):\s*\n\s+- ", _read(p)) for p in walk["runtime"])
    compose = [p for p in sorted((project / ROOT / "docker").glob("compose*.y*ml")) if "development" not in p.name] \
        if (project / ROOT / "docker").is_dir() else []
    if has_jobs and compose and not any(WORKER.search("\n".join(_nocomment(ln) for ln in _read(p).splitlines()))
                                        or any("worker" in sv["name"] for sv in services_in(_read(p))) for p in compose):
        out.append(("P11", compose[0].relative_to(project).as_posix(),
                    "kodda iş ya da zamanlanmış iş var (arch/runtime.yaml) ama dağıtımda worker süreci yok: canlıda "
                    "koşmazlar; compose'a worker servisi ekle (uyarı)"))
    return out


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# Bilinen eski yerler -> standarttaki yeri (deploy/ köküne göre; '../' proje kökü)
MOVES = [
    ("nginx/", "edge/nginx/"),
    ("cloudflare/", "edge/cloudflare/"),
    ("cloudflared/", "edge/cloudflare/"),
    ("postgres/", "data/"),
    ("db/", "data/"),
    ("database/", "data/"),
    ("seed/", "../seed/"),
    ("scripts/deploy/runner/", "scripts/ci/"),
    ("scripts/deploy/server/", "scripts/server/"),
    ("scripts/dev/start-test-services.sh", "scripts/dev/start-services.sh"),
]


class Spec:
    def __init__(self, scenario: str, envs: tuple[str, ...], edge: tuple[str, ...], monitoring: bool, apps: tuple[str, ...]):
        self.scenario, self.envs, self.edge, self.monitoring, self.apps = scenario, envs, edge, monitoring, apps

    @property
    def deployed(self) -> tuple[str, ...]:
        """Sunucuya kurulan ortamlar (development yerelde kalır)."""
        return tuple(e for e in self.envs if e != "development")


def parse_spec(block) -> Spec:
    """deploy: bloğunu doğrular; hata ValueError (check bunu P9 olarak basar)."""
    if not isinstance(block, dict):
        raise ValueError("deploy bir sözlük olmalı (scenario, environments, edge, monitoring, apps)")
    unknown = set(block) - {"scenario", "environments", "edge", "monitoring", "apps"}
    if unknown:
        raise ValueError(f"bilinmeyen alan: {', '.join(sorted(map(str, unknown)))}")
    scenario = block.get("scenario")
    if not isinstance(scenario, str) or scenario not in SCENARIOS:
        raise ValueError(f"scenario şunlardan biri olmalı: {', '.join(SCENARIOS)} (verilen: {scenario!r})")
    base = SCENARIOS[scenario]
    envs = block.get("environments")
    if envs is None:
        envs = list(base)
    if not isinstance(envs, list) or not all(isinstance(e, str) for e in envs):
        raise ValueError("environments bir liste olmalı")
    allowed = set(base) | set(OPTIONAL_ENVS.get(scenario, ()))
    missing, extra = [e for e in base if e not in envs], [e for e in envs if e not in allowed]
    if missing:
        raise ValueError(f"{scenario} senaryosunda şu ortamlar zorunlu: {', '.join(missing)}")
    if extra:
        hint = " (test ayrı ortam değil: testler development servislerini kullanır)" if "test" in extra else ""
        raise ValueError(f"{scenario} senaryosunda olamayan ortam: {', '.join(extra)}{hint}")
    edge = block.get("edge") or []
    if not isinstance(edge, list) or any(e not in EDGES for e in edge):
        raise ValueError(f"edge şunlardan oluşan bir liste olmalı: {', '.join(EDGES)}")
    monitoring = block.get("monitoring") or False
    if not isinstance(monitoring, bool):
        raise ValueError("monitoring true ya da false olmalı")
    apps = block.get("apps") or []
    if not isinstance(apps, list) or any(not isinstance(a, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*", a) or {".", ".."} & set(a.split("/")) or a.split("/")[0] in (ROOT, "arch", "seed") for a in apps):
        raise ValueError("apps proje köküne göre klasör adları listesi olmalı (ör. [backend, frontend])")
    order = [e for e in KNOWN_ENVS if e in envs]
    return Spec(scenario, tuple(order), tuple(e for e in EDGES if e in edge), monitoring, tuple(apps))


# ── Zorunlu ve izinli dosyalar ───────────────────────────────────────────────────────────────
def required(spec: Spec) -> list[str]:
    """Proje köküne göre zorunlu dosyalar, senaryo + ortam + kenar + izleme."""
    d = f"{ROOT}/"
    out = [d + "README.md", d + "scripts/dev/start-services.sh", d + "scripts/dev/start-dev.sh",
           d + "scripts/server/deploy-release.sh", ".github/workflows/test.yml"]
    if spec.scenario == "single":
        out.append(d + "docker/compose.yaml")
    else:
        out += [d + f"docker/compose.{e}.yaml" for e in spec.envs]
        out += [f".github/workflows/{e}.yml" for e in spec.deployed]
    if spec.scenario == "staged":
        out += [d + "docker/compose.base.yaml", ".github/workflows/deploy.yml"]
    if "nginx" in spec.edge:
        out.append(d + "edge/nginx/nginx.conf")
        out += [d + f"edge/nginx/conf.d/{e}.conf" for e in spec.deployed]
    if "cloudflare" in spec.edge:
        out += [d + f"edge/cloudflare/tunnel.{e}.yaml" for e in spec.deployed]
    if spec.monitoring:
        out.append(d + "docker/compose.monitoring.yaml")
    out += [f"{a}/Dockerfile" for a in spec.apps]
    return sorted(dict.fromkeys(out))


def purpose(rel: str) -> str:
    """Zorunlu dosyanın tek cümlelik amacı (bilinmiyorsa boş)."""
    inner = rel[len(ROOT) + 1:] if rel.startswith(ROOT + "/") else rel
    if inner in PURPOSE:
        return PURPOSE[inner]
    for pat, text in PURPOSE.items():
        rx = "^" + re.escape(pat).replace(r"\{env\}", "(?P<env>[a-z]+)").replace(r"\{app\}", "(?P<app>.+)") + "$"
        m = re.match(rx, inner)
        if m:
            return text.format(**m.groupdict())
    return ""


def is_deploy_file(rel: str) -> bool:
    """Deployer ajanının yazabileceği dosya türleri (proje köküne göre yol)."""
    name = rel.rsplit("/", 1)[-1]   # deploy alanının desenleriyle aynı: **/Dockerfile*, **/.dockerignore, **/.env.example
    if SECRET.match(name.lower()) and name != ".env.example":
        return False
    return (rel.startswith(ROOT + "/") or rel.startswith(".github/workflows/") or name == ".dockerignore"
            or name == "Dockerfile" or (name.startswith("Dockerfile.") and name.rpartition(".")[2] not in CODE_EXTS)
            or name == ".env.example")


CODE_EXTS = {"py", "ts", "tsx", "js", "jsx", "mjs", "cjs", "go", "rs", "java", "kt", "rb", "php", "cs", "json", "md"}


def classify(rel: str, spec: Spec | None) -> list[tuple[str, str]]:
    """deploy/ ve .github/workflows/ altındaki tek bir dosyanın kural ihlalleri: [(kod, ileti)]. Yol proje köküne göre.
    Workflow'larda yalnız ortam adlı olanlar denetlenir; projenin başka workflow'ları (codeql, release) serbesttir."""
    if rel.startswith(WF):
        stem = ENV_ALIASES.get(rel[len(WF):].rpartition(".")[0], rel[len(WF):].rpartition(".")[0])
        if spec is None or "/" in rel[len(WF):]:
            return []
        if stem in KNOWN_ENVS and spec.scenario == "single":
            return [("P3", "single senaryosunda ortam workflow'u yok: kurulum sunucuda deploy-release.sh ile")]
        if stem in KNOWN_ENVS and stem not in spec.deployed:
            return [("P3", _not_deployed(stem, spec, "workflow'u"))]
        if stem == "deploy" and spec.scenario != "staged":
            return [("P3", "deploy.yml (ortak kurulum adımları) yalnız staged senaryosunda")]
        return []
    if not rel.startswith(ROOT + "/"):
        return []
    inner = rel[len(ROOT) + 1:]
    parts = inner.split("/")
    name = parts[-1]
    if SECRET.match(name) and not name.endswith(SECRET_OK):
        return [("P4", P4_TEXT)]
    if "seed" in parts[:-1]:
        return [("P5", "seed verisi dağıtım dosyası değil: proje kökündeki seed/ klasörüne taşı")]
    hint = suggest(inner, spec)
    move = f" → {ROOT}/{hint}" if hint and not hint.startswith("../") else (f" → {hint[3:]}" if hint else "")
    if spec is None:
        return []
    envs, top = spec.envs, parts[0]
    if name == "README.md":
        return []
    if top == "docker":
        if len(parts) != 2:
            return [("P2", f"docker/ altında yalnız compose dosyaları durur; servis yapılandırması edge/, data/ ya da monitoring/ altına{move}")]
        m = re.fullmatch(r"compose(?:\.([a-z]+))?\.yaml", name)
        if name.startswith("Dockerfile"):
            return [("P2", "Dockerfile uygulamanın yanında durur (<uygulama>/Dockerfile), deploy/docker/ altında değil")]
        if not m:
            return [("P2", "docker/ altında ad compose.yaml, compose.base.yaml, compose.<ortam>.yaml ya da compose.monitoring.yaml olmalı")]
        kind = m.group(1)
        if kind is None:
            return [] if spec.scenario == "single" else [("P2", f"compose.yaml yalnız single senaryosunda; {spec.scenario}'da compose.<ortam>.yaml dosyalarına böl")]
        if kind == "monitoring":
            return [] if spec.monitoring else [("P3", "izleme bildirilmemiş: deploy bloğunda monitoring: true yok")]
        if spec.scenario == "single":
            return [("P2", "single senaryosunda uygulama servisleri tek dosyadadır: compose.yaml (senaryo değişikliği mimari karardır: deploy bloğunu değiştir)")]
        if kind == "base":
            return [] if spec.scenario == "staged" else [("P2", "compose.base.yaml yalnız staged senaryosunda")]
        if kind in KNOWN_ENVS:
            return [] if kind in envs else [("P3", f"bildirilmemiş ortam: {kind} (deploy.environments: {', '.join(envs)})")]
        extra = " (test ayrı ortam değil: testler development servislerini kullanır)" if kind == "test" else ""
        return [("P2", f"bilinmeyen ortam adı: {kind}; ortamlar {', '.join(KNOWN_ENVS)}{extra}")]
    if top == "edge":
        if len(parts) < 3 or parts[1] not in EDGES:
            return [("P2", f"edge/ altında yalnız {', '.join(EDGES)} klasörleri durur")]
        if parts[1] not in spec.edge:
            return [("P3", f"kenar bildirilmemiş: {parts[1]} (deploy.edge: {', '.join(spec.edge) or 'boş'})")]
        if parts[1] == "nginx":
            if inner == "edge/nginx/nginx.conf":
                return []
            if len(parts) == 4 and parts[2] in ("conf.d", "snippets") and KEBAB.match(name) and name.endswith(".conf"):
                env = name[:-5]
                if parts[2] == "conf.d" and env in KNOWN_ENVS and env not in spec.deployed:
                    return [("P3", _not_deployed(env, spec, "sitesi"))]
                return []
            return [("P2", f"nginx dosyaları: edge/nginx/nginx.conf, conf.d/<ortam>.conf, snippets/<ad>.conf{move}")]
        m = re.fullmatch(r"tunnel\.([a-z]+)\.yaml", name)
        if len(parts) == 3 and m:
            return [] if m.group(1) in spec.deployed else [("P3", _not_deployed(m.group(1), spec, "tüneli"))]
        return [("P2", "cloudflare dosyaları: edge/cloudflare/tunnel.<ortam>.yaml")]
    if top == "data":
        return []
    if top == "monitoring":
        return [] if spec.monitoring else [("P3", "izleme bildirilmemiş: deploy bloğunda monitoring: true yok")]
    if top == "scripts":
        if len(parts) < 3 or parts[1] not in SCRIPT_GROUPS:
            return [("P2", f"betikler scripts/<grup>/ altında durur; gruplar: {', '.join(SCRIPT_GROUPS)}{move}")]
        bad = [p for p in parts[2:] if p != "README.md" and not (KEBAB.match(p) if p == name else re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p))]
        if bad:
            return [("P6", f"ad küçük harf ve tireyle yazılır (ör. start-services.sh): {bad[0]}{move}")]
        if hint:
            return [("P2", f"standart ad farklı{move}")]
        return []
    if spec.scenario == "single" and re.fullmatch(r"(docker-)?compose[.-][a-z]+\.ya?ml", name):
        return [("P2", "single senaryosunda tek compose dosyası var (docker/compose.yaml): bu dosyanın farkları oraya birleştirilir, "
                       "ortam farkı .env'dedir; ayrı dosya gerekiyorsa senaryo local-prod ya da staged'dir")]
    return [("P2", f"deploy/ altında yalnız README.md, docker/, edge/, data/, monitoring/, scripts/ durur{move}")]


MONITORING_TOOLS = {"alloy", "prometheus", "grafana", "loki", "promtail", "tempo", "otel", "otel-collector", "cadvisor", "alertmanager"}
ENV_ALIASES = {"dev": "development", "prod": "production", "stage": "staging"}


SCRIPT_HINTS = (("server", ("deploy", "release", "backup", "restore", "rollback", "migrate")),
                ("dev", ("start", "dev", "seed", "local")),
                ("ci", ("ci", "test", "lint", "build")),
                ("setup", ("setup", "install", "bootstrap")),
                ("checks", ("check", "health", "smoke")),
                ("load", ("load", "bench", "stress")))


def kebab(name: str) -> str:
    """Deploy_Prod.sh -> deploy-prod.sh"""
    stem, dot, ext = name.rpartition(".") if "." in name else (name, "", "")
    stem = stem.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    stem = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", stem)
    stem = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    return stem + dot + ext.lower()


def suggest(inner: str, spec: "Spec | None" = None) -> str | None:
    """deploy/ köküne göre bir yolun standarttaki yeri (bilinen eski yerlerden); yoksa None. Doğru yerdeki dosyaya
    öneri yapılmaz; ad değişikliği (site-staging.conf -> staging.conf) yalnız eski yerden taşınırken önerilir.
    spec verilirse compose adı senaryoya göre seçilir (single: compose.yaml; öbürleri: compose.<ortam>.yaml)."""
    new, moved = inner, False
    for old, dst in MOVES:
        if old.endswith("/") and new.startswith(old):
            new, moved = dst + new[len(old):], True
            break
        if new == old:
            new, moved = dst, True
            break
    parts = new.split("/")
    if parts[0] == "docker" and len(parts) > 2:
        if parts[1] in MONITORING_TOOLS:
            new, moved = "monitoring/" + "/".join(parts[1:]), True
        elif parts[1] in ("postgres", "db", "database"):
            new, moved = "data/" + "/".join(parts[2:]), True
        elif parts[1] in ("nginx", "cloudflare", "cloudflared"):
            new, moved = "edge/" + ("nginx" if parts[1] == "nginx" else "cloudflare") + "/" + "/".join(parts[2:]), True
    m = re.fullmatch(r"(?:docker/)?(docker-)?compose(?:[.-]([a-z]+))?\.(ya?ml)", new)
    if m:
        env = ENV_ALIASES.get(m.group(2) or "", m.group(2))
        legacy = bool(m.group(1)) or not new.startswith("docker/")
        if env is None:
            # eski tek dosya: single'da compose.yaml; öbür senaryolarda yerel servisler (sunucu dosyası ayrıca yazılır).
            # Yerindeki docker/compose.yaml senaryo büyürken taşınmaz: bölünür (deploy-init söyler).
            target = "docker/compose.yaml" if spec is None or spec.scenario == "single" else (
                "docker/compose.development.yaml" if legacy else new)
        elif spec is not None and spec.scenario == "single" and env not in ("monitoring",):
            target = new   # single'da ortam dosyası olmaz: compose.yaml'a birleştirilir (insan kararı)
        else:
            target = f"docker/compose.{env}.yaml"
        new = target
    parts = new.split("/")
    if parts[0] == "scripts" and parts[-1] != "README.md":
        if len(parts) == 2:
            group = next((g for g, keys in SCRIPT_HINTS if any(k in kebab(parts[1]).split("-") or kebab(parts[1]).startswith(k) for k in keys)), None)
            if group and not kebab(parts[1]).startswith("."):
                new, moved = f"scripts/{group}/{kebab(parts[1])}", True
        elif parts[1] in SCRIPT_GROUPS and not KEBAB.match(parts[-1]) and KEBAB.match(kebab(parts[-1])):
            new, moved = "/".join(parts[:-1] + [kebab(parts[-1])]), True
    m = re.fullmatch(r"edge/nginx/conf\.d/[a-z0-9-]*?-(staging|production|qa)\.conf", new)
    if m and moved:
        new = f"edge/nginx/conf.d/{m.group(1)}.conf"
    return new if new != inner else None


WF = ".github/workflows/"


def suggest_workflow(name: str) -> str | None:
    """Eski workflow adı -> standart adı (ci.yml -> test.yml, prod.yaml -> production.yml); yoksa None."""
    stem, _, ext = name.rpartition(".")
    if ext not in ("yml", "yaml"):
        return None
    stem = ENV_ALIASES.get(stem, stem)
    if stem in ("ci", "tests", "test"):
        stem = "test"
    elif stem not in KNOWN_ENVS and stem != "deploy":
        return None
    target = f"{stem}.yml"
    return target if target != name else None


# ── Proje okuma ──────────────────────────────────────────────────────────────────────────────
def files(project: Path) -> list[str]:
    """deploy/ ve .github/workflows/ altındaki dosyalar (git'in yok saydıkları hariç), proje köküne göre."""
    base = project / ROOT
    if not base.is_dir() and not (project / WF).is_dir():
        return []
    try:
        out = subprocess.run(["git", "-C", str(project), "ls-files", "-z", "-co", "--exclude-standard", "--", ROOT, WF],
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            rows = [r for r in out.stdout.split("\0") if r and (project / r).is_file()]
            return sorted(r for r in rows if not SKIP_PARTS & set(r.split("/")) and r.rsplit("/", 1)[-1] not in JUNK)
    except (OSError, subprocess.SubprocessError):
        pass
    wf = project / WF
    extra = [p for p in wf.iterdir() if p.is_file()] if wf.is_dir() else []
    return sorted(p.relative_to(project).as_posix() for p in [*base.rglob("*"), *extra]
                  if p.is_file() and not SKIP_PARTS & set(p.relative_to(project).parts) and not p.name.endswith(".pyc")
                  and p.name not in JUNK)


def guess(project: Path) -> str | None:
    """deploy bloğu yokken var olan dosyalardan senaryo tahmini (yalnız öneri)."""
    names = {Path(suggest(r[len(ROOT) + 1:]) or r).name for r in files(project) if r.startswith(ROOT + "/")}
    if "compose.staging.yaml" in names or "compose.staging.yml" in names:
        return "staged"
    if {"compose.production.yaml", "compose.production.yml"} & names:
        return "local-prod"
    if {"compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"} & names:
        return "single"
    return None


def tracked(project: Path) -> set[str]:
    try:
        out = subprocess.run(["git", "-C", str(project), "ls-files", "-z"], capture_output=True, text=True, timeout=30)
        return set(out.stdout.split("\0")) if out.returncode == 0 else set()
    except (OSError, subprocess.SubprocessError):
        return set()


def p4_text(rel: str, kept: set[str]) -> str:
    if rel in kept:
        return ("sır dosyası depoya kayıtlı: git rm --cached " + rel + " ve .gitignore'a ekle; sır git geçmişinde kalır, "
                "değerleri değiştir (rotate)")
    return P4_TEXT


def secret_files(project: Path) -> list[str]:
    """Depoya girebilecek sır dosyaları (.env, .env.<ad>; örnekler hariç): git'in yok saymadığı her yerde."""
    try:
        out = subprocess.run(["git", "-C", str(project), "ls-files", "-z", "-co", "--exclude-standard"],
                             capture_output=True, text=True, timeout=30)
        rows = out.stdout.split("\0") if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        rows = None
    if rows is None:
        rows = [p.name for p in project.glob(".env*")]
    return sorted(r for r in rows if r and SECRET.match(r.rsplit("/", 1)[-1]) and not r.endswith(SECRET_OK)
                  and not SKIP_PARTS & set(r.split("/")))


P4_TEXT = "sır dosyası depoda: gerçek .env sunucuda ya da CI sırlarında durur; depoda yalnız .env.example (.gitignore'a ekle)"


def check(project: Path, block, sql: bool = False) -> tuple[list, list]:
    """(hatalar, uyarılar): her biri (kod, yol, ileti). Blok yoksa yalnız P0 uyarısı ve P4 hatası.
    sql: projenin profili sql; blok varsa veritabanı rolleri de denetlenir (P10). Blok varsa kodla uyum da (P11)."""
    kept = tracked(project)
    errors, warns = [("P4", r, p4_text(r, kept)) for r in secret_files(project)], []
    present = files(project)
    if block is None:
        if any(r.startswith(ROOT + "/") for r in present):
            g = guess(project)
            warns.append(("P0", ROOT, "deploy/ var ama arch/architecture.yaml'da deploy: bloğu yok; senaryo kullanıcıyla seçilir "
                          f"(/nightshift:shape){f', dosyalardan tahmin: {g}' if g else ''}; taşıma önerileri: nightshift layout deploy (uyarı)"))
        for rel in present:   # bloksuz: sır dosyası hata; yanlış yerdeki seed yalnız uyarı (blok seçilince hata)
            for c, m in classify(rel, None):
                (errors if c == "P4" else warns).append((c, rel, m if c == "P4" else m + " (uyarı)"))
        return sorted(set(errors)), sorted(set(collapse_seed(warns)))
    try:
        spec = parse_spec(block)
    except ValueError as exc:
        return [("P9", "arch/architecture.yaml", f"deploy bloğu geçersiz: {exc}")], warns
    for rel in present:
        errors += [(c, rel, m) for c, m in classify(rel, spec)]
    errors = collapse_seed(errors)
    for rel in required(spec):
        p = project / rel
        if not p.is_file():
            why = purpose(rel)
            errors.append(("P1", rel, f"zorunlu dosya yok{': ' + why if why else ''} (iskelet: nightshift layout deploy-init)"))
        elif TODO in _head(p) or TODO_OLD in _head(p):
            warns.append(("P8", rel, "iskelet doldurulmamış (nightshift:todo işareti duruyor) (uyarı)"))
    for app in spec.apps:
        for p in sorted((project / app).glob("Dockerfile.*")) if (project / app).is_dir() else []:
            warns.append(("P7", p.relative_to(project).as_posix(), "tek Dockerfile kullan; ortam farkı build target ile (uyarı)"))
    walk = _walk(project)
    if sql:
        warns += db_warnings(project, present, walk)
    warns += drift_warnings(project, walk)
    return sorted(set(errors)), sorted(set(warns))


def collapse_seed(rows: list) -> list:
    """Yanlış yerdeki seed klasörü dosya dosya değil, klasör başına tek satır."""
    out, seen = [], {}
    for c, rel, m in rows:
        if c != "P5":
            out.append((c, rel, m))
            continue
        parts = rel.split("/")
        key = "/".join(parts[:parts.index("seed") + 1])
        seen[key] = (seen.get(key, (0, m))[0] + 1, m)
    tail = " (uyarı)"
    out += [("P5", key, (m[:-len(tail)] + f" ({n} dosya)" + tail) if m.endswith(tail) else f"{m} ({n} dosya)")
            for key, (n, m) in seen.items()]
    return out


def group_moves(rows: list[tuple[str, str]], present: list[str] | None = None,
                project: Path | None = None) -> list[tuple[str, str, int]]:
    """Taşımaları klasör başına toplar: (eski, yeni, dosya sayısı); tek dosyalık ad değişikliği kendi satırında.
    Klasör satırı yalnız o klasörün bütün dosyaları aynı yere gidiyorsa yazılır (present: deploy/ dosyaları)."""
    moved = dict(rows)
    present = present if present is not None else list(moved)
    groups: dict[tuple[str, str], int] = {}
    for old, new in rows:
        o, n = old.split("/"), new.split("/")
        while len(o) > 1 and len(n) > 1 and o[-1] == n[-1]:
            o2, n2 = o[:-1], n[:-1]
            if o2 == n2[:len(o2)] or n2 == o2[:len(n2)]:
                break
            po, pn = "/".join(o2) + "/", "/".join(n2) + "/"
            if any(r.startswith(po) and moved.get(r) != pn + r[len(po):] for r in present):
                break   # klasörde yerinde kalan ya da başka yere giden dosya var
            if project is not None and (project / pn).exists():
                break   # hedef klasör var: 'git mv eski yeni' eskiyi yeninin içine koyar; dosya dosya taşınır
            o, n = o2, n2
        whole = "/".join(o) == old
        key = ("/".join(o) + ("" if whole else "/"), "/".join(n) + ("" if whole else "/"))
        groups[key] = groups.get(key, 0) + 1
    return [(o, n, c) for (o, n), c in sorted(groups.items())]


def _not_deployed(env: str, spec: Spec, what: str) -> str:
    if env == "development":
        return f"development yerelde çalışır, sunucuya kurulmaz: {env} {what} gerekmez"
    return f"bildirilmemiş ortamın {what}: {env} (deploy.environments: {', '.join(spec.envs)})"


def _head(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            return fh.read(4000)
    except OSError:
        return ""


def _hints(project: Path, spec: Spec | None) -> list[tuple[str, str]]:
    out = []
    for rel in files(project):
        if rel.startswith(WF):
            hint = suggest_workflow(rel[len(WF):]) if "/" not in rel[len(WF):] else None
            if hint and spec is not None and classify(WF + hint, spec):
                hint = None   # taşınınca da kurala uymaz (ör. bildirilmemiş ortam): öneri yok, check söyler
            if hint:
                out.append((rel, WF + hint))
            continue
        hint = suggest(rel[len(ROOT) + 1:], spec)
        if hint:
            out.append((rel, hint[3:] if hint.startswith("../") else f"{ROOT}/{hint}"))
    return _name_lone_site(project, spec, out)


def _name_lone_site(project: Path, spec: Spec | None, out: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """<ad>.conf yanında <ad>-staging.conf varsa ek almayan dosya ortamı yazılmamış site dosyasıdır: eksik tek ortamın
    (blok yoksa production) adını alır. Yoksa deploy-init boş bir <ortam>.conf iskeleti açar, asıl yapılandırma eski adla kalır."""
    site = f"{ROOT}/edge/nginx/conf.d/"
    pairs: dict[str, set[str]] = {}
    for old, _ in out:
        m = re.fullmatch(r".*/conf\.d/([a-z0-9-]+)-(staging|production|qa)\.conf", old)
        if m:
            pairs.setdefault(m.group(1), set()).add(m.group(2))
    envs = list(spec.deployed) if spec is not None else ["staging", "production"]
    taken = {n[len(site):-5] for _, n in out if n.startswith(site)} | {r[len(site):-5] for r in files(project) if r.startswith(site)}
    for i, (old, new) in enumerate(out):
        stem = Path(old).stem
        if new.startswith(site) and "/conf.d/" in old and stem in pairs:
            missing = [e for e in envs if e not in taken and e not in pairs[stem]]
            if len(missing) == 1:
                out[i] = (old, f"{site}{missing[0]}.conf")
                taken.add(missing[0])
    return out


def moves(project: Path, spec: Spec | None = None) -> list[tuple[str, str]]:
    """Var olan deploy/ ve workflow dosyalarından taşıma önerileri: (eski yol, yeni yol), proje köküne göre."""
    out = _hints(project, spec)
    targets: dict[str, int] = {}
    for _, new in out:
        targets[new] = targets.get(new, 0) + 1
    return [(o, n) for o, n in out if targets[n] == 1 and not (project / n).exists()]


def move_conflicts(project: Path, spec: Spec | None = None) -> list[str]:
    """Önerilemeyen taşımalar: hedef zaten var ya da iki dosya aynı hedefe gidiyor (insan karar verir)."""
    out, seen = [], {}
    for rel, new in _hints(project, spec):
        seen.setdefault(new, []).append(rel)
    for new, olds in sorted(seen.items()):
        if len(olds) > 1:
            out.append(f"{', '.join(olds)} -> {new}: aynı hedef, birini seç")
        elif (project / new).exists():
            out.append(f"{olds[0]} -> {new}: hedef zaten var, birleştir")
    return out


def commands(spec: Spec) -> list[tuple[str, str]]:
    """Ortam başına nasıl çalışır ve nasıl doğrulanır (ajan ve insan için)."""
    d = f"{ROOT}/docker"
    out = [("test servisleri", f"bash {ROOT}/scripts/dev/start-services.sh"),
           ("yerelde uygulama", f"bash {ROOT}/scripts/dev/start-dev.sh")]
    if spec.scenario == "single":
        out.append(("doğrula", f"docker compose --env-file .env.example -f {d}/compose.yaml config --quiet"))
        if spec.monitoring:
            out.append(("doğrula (izleme)", f"docker compose --env-file .env.example -f {d}/compose.monitoring.yaml config --quiet"))
        return out
    for e in spec.envs:   # ortam dosyası tek başına çalışır; staged'de servisleri extends ile base'ten alır (örnek değerlerle)
        out.append((f"doğrula ({e})", f"docker compose --env-file .env.example -f {d}/compose.{e}.yaml config --quiet"))
    if "nginx" in spec.edge:   # deployer koşmaz: yapılandırma include ile başka dosya okutabilir; tester ya da kullanıcı koşar
        out.append(("doğrula (nginx, tester ya da kullanıcı)", f'nginx -t -c "$PWD/{ROOT}/edge/nginx/nginx.conf"'))
    if spec.monitoring:
        out.append(("doğrula (izleme)", f"docker compose --env-file .env.example -f {d}/compose.monitoring.yaml config --quiet"))
    if "cloudflare" in spec.edge:
        out += [(f"doğrula (tünel {e})", f"cloudflared tunnel --config {ROOT}/edge/cloudflare/tunnel.{e}.yaml ingress validate") for e in spec.deployed]
    out.append(("betikler", f"shellcheck {ROOT}/scripts/<grup>/<betik>.sh; bash -n <betik>"))
    return out


# ── İskelet ──────────────────────────────────────────────────────────────────────────────────
def skeleton(rel: str, spec: Spec) -> str:
    """Zorunlu dosyanın iskeleti: amaç cümlesi ve nightshift:todo işareti (check doldurulana dek P8 uyarır)."""
    why = purpose(rel) or "Bu dosyanın amacı"
    name = rel.rsplit("/", 1)[-1]
    if rel.endswith(".sh"):
        return f"#!/usr/bin/env bash\n# {why}.\n# {TODO}: içeriği yaz; ortam değerleri .env'den okunur, sır yazılmaz.\nset -euo pipefail\n"
    if rel.endswith("README.md"):
        rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in commands(spec))
        envs = ", ".join(spec.envs)
        return (f"# Dağıtım\n\n<!-- {TODO}: her ortamın adresini ve kurulum adımlarını yaz -->\n\n"
                f"Senaryo: **{spec.scenario}** · ortamlar: {envs}\n\n| Ne | Komut |\n|---|---|\n{rows}\n")
    if name == "Dockerfile":
        return f"# {why}.\n# {TODO}: tek Dockerfile; geliştirme ve canlı farkı build target ile (FROM ... AS dev / AS prod).\n"
    if re.search(r"/compose(\.[a-z]+)?\.yaml$", rel):
        return f"# {why}.\n# {TODO}: servisleri yaz; doğrula: nightshift layout deploy doğrulama komutları.\nservices: {{}}\n"
    if rel.startswith(WF):
        trigger = "workflow_call" if name == "deploy.yml" else "workflow_dispatch"
        return (f"# {why}.\n# {TODO}: işi yaz. İskelet yalnız elle tetiklenir ve bilerek kalır.\nname: {name[:-4]}\non: {trigger}\n"
                "jobs:\n  todo:\n    runs-on: ubuntu-latest\n    steps:\n"
                f"      - run: \"echo '{TODO} - bu workflow henüz yazılmadı' && exit 1\"\n")
    if "/edge/cloudflare/" in rel:
        return (f"# {why}.\n# {TODO}: tunnel kimliği ve giriş kurallarını yaz; doğrula: cloudflared tunnel --config <bu dosya> ingress validate\n"
                "ingress:\n  - service: http_status:404\n")
    if rel.endswith(".conf"):
        return f"# {why}.\n# {TODO}: yapılandırmayı yaz; doğrula: nginx -t\n"
    return f"# {why}.\n# {TODO}: içeriği yaz; resmi dokümana göre doğrula (nightshift layout deploy doğrulama komutlarını verir).\n"


def block_text(spec: Spec) -> str:
    lines = ["deploy:                       # dağıtım senaryosu (insan kararı; standart: nightshift standards/deploy)",
             f"  scenario: {spec.scenario}",
             f"  environments: [{', '.join(spec.envs)}]"]
    if spec.edge:
        lines.append(f"  edge: [{', '.join(spec.edge)}]")
    if spec.monitoring:
        lines.append("  monitoring: true")
    if spec.apps:
        lines.append(f"  apps: [{', '.join(spec.apps)}]")
    return "\n".join(lines) + "\n"


def set_block(text: str, spec: Spec) -> tuple[str, str | None]:
    """architecture.yaml metninde deploy: bloğunu yazar ya da değiştirir. (yeni metin, eski blok ya da None)."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, ln in enumerate(lines) if re.match(r"^[\"']?deploy[\"']?:(\s|$)", ln)), None)
    new = block_text(spec)
    if start is None:
        sep = "" if not text or text.endswith("\n") else "\n"
        return text + sep + new, None
    end = start + 1
    while end < len(lines):
        ln = lines[end]
        if ln.startswith((" ", "\t")) or not ln.strip():
            end += 1
            continue
        if ln.startswith("#"):   # sütun 0'daki yorum: ardından bloğun girintili satırı geliyorsa bloğun içindedir
            nxt = next((x for x in lines[end + 1:] if x.strip() and not x.startswith("#")), "")
            if nxt.startswith((" ", "\t")):
                end += 1
                continue
        break
    while end > start + 1 and not lines[end - 1].strip():   # bloğun ardındaki boş satırlar yerinde kalır
        end -= 1
    old = "".join(lines[start:end])
    return "".join(lines[:start]) + new + "".join(lines[end:]), old


def detect_apps(project: Path) -> list[str]:
    """Kökteki uygulama klasörleri: Dockerfile'ı (ya da Dockerfile.<x>) olanlar. Tahmindir; deploy-init gösterir."""
    return sorted(d.name for d in project.iterdir()
                  if d.is_dir() and not d.name.startswith(".") and d.name not in (ROOT, "arch", "seed", "node_modules")
                  and ((d / "Dockerfile").is_file() or any(d.glob("Dockerfile.*"))))


# ── Test ve geliştirme servisleri (nightshift layout facts -> arch/runtime.yaml; verify --run ortam notu) ──
SERVICE_SOURCES = ("deploy/docker/compose.development.yaml", "deploy/docker/compose.yaml",
                   "compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
_VAR = re.compile(r"\$\{\w+:?-([^}]*)\}")


def _port(item: str) -> tuple[str, str] | None:
    """'127.0.0.1:${PORT:-55442}:5432' -> ('55442', '5432'); '5432' -> ('5432', '5432'); okunamazsa (aralık) None."""
    item = _VAR.sub(lambda m: m.group(1), _nocomment(item).strip().strip("'\"")).split("/")[0]
    parts = item.split(":")
    if not all(p.isdigit() for p in parts[-2:]) or not parts[-1].isdigit():
        return None
    return (parts[-2], parts[-1]) if len(parts) >= 2 and parts[-2].isdigit() else (parts[-1], parts[-1])


def _nocomment(s: str) -> str:
    """YAML satır sonu yorumu (' #') çıkar; tırnak içindeki # korunur."""
    quote = None
    for i, ch in enumerate(s):
        if ch in "'\"" and quote in (None, ch):
            quote = None if quote else ch
        elif ch == "#" and quote is None and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s


def services_in(text: str) -> list[dict]:
    """YAML metnindeki her 'services:' bloğunun servisleri: ad, imaj, portlar, satır. Tam YAML okumaz; compose
    dosyası ve GitHub Actions iş servisleri için yeter (services: altındaki ilk girinti servis adlarıdır)."""
    lines = text.splitlines()
    out: list[dict] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\s*)services:\s*(#.*)?$", lines[i])
        i += 1
        if not m:
            continue
        base, child, cur, in_ports = len(m.group(1)), None, None, None
        while i < len(lines):
            line = lines[i]
            if not line.strip() or line.lstrip().startswith("#"):
                i += 1
                continue
            ind = len(line) - len(line.lstrip())
            if ind <= base:
                break
            child = child or ind
            s = line.strip()
            s = _nocomment(s)
            if ind == child:
                n = re.match(r"^([\w.-]+):\s*(\{.*\})?\s*$", s)
                cur = {"name": n.group(1), "image": "", "ports": [], "line": i + 1} if n else None
                if cur:
                    out.append(cur)
                    m = re.search(r"\bimage:\s*([^,}]+)", n.group(2) or "")
                    cur["image"] = m.group(1).strip().strip("'\"").split("@")[0] if m else ""
                    m = re.search(r"\bports:\s*\[([^\]]*)\]", n.group(2) or "")
                    cur["ports"] = [x for x in (_port(v) for v in (m.group(1).split(",") if m else [])) if x]
                in_ports = None
            elif cur is not None:
                if in_ports is not None and ind >= in_ports and (s.startswith("-") or ind > in_ports):
                    item = s[1:].strip() if s.startswith("-") else s
                    long = re.match(r"^(published|target):\s*[\"']?(\d+)", item)
                    if long:   # uzun biçim: - target: 5432 / published: 55442 (sıra serbest)
                        if s.startswith("-") or not cur.get("_long"):
                            cur["_long"] = {}
                            cur["ports"].append(None)
                        cur["_long"][long.group(1)] = long.group(2)
                        tgt = cur["_long"].get("target")
                        cur["ports"][-1] = (cur["_long"].get("published", tgt), tgt) if tgt else None
                    elif s.startswith("-"):
                        cur.pop("_long", None)
                        p = _port(item)
                        if p and p not in cur["ports"]:
                            cur["ports"].append(p)
                    i += 1
                    continue
                in_ports = None
                key, _, val = s.partition(":")
                if key == "image":
                    cur["image"] = val.strip().strip("'\"").split("@")[0]
                elif key == "ports":
                    val = val.split("#")[0].strip()
                    if val.startswith("["):
                        for x in val.strip("[]").split(","):
                            p = _port(x)
                            if p and p not in cur["ports"]:
                                cur["ports"].append(p)
                    else:
                        in_ports = ind
            i += 1
    for s in out:
        s.pop("_long", None)
        s["ports"] = list(dict.fromkeys(x for x in s["ports"] if x))
    return out


def test_services(project: Path) -> tuple[list[dict], list[dict]]:
    """(servisler, başlatma betikleri). Servis: {name, image, ports: [(makine, container)], sources: [dosya:satır]};
    kaynaklar CI iş servisleri, development compose dosyası ve proje kökündeki compose dosyası. Betik:
    deploy/scripts/dev/ altında adında 'service' geçen betik ve 'up -d' ile başlattığı servisler."""
    found: dict[str, dict] = {}
    wf = project / ".github" / "workflows"
    paths = sorted(wf.glob("*.y*ml")) if wf.is_dir() else []
    paths += [project / r for r in SERVICE_SOURCES if (project / r).is_file()]
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        rel = path.relative_to(project).as_posix()
        for s in services_in(text):
            if rel.startswith(".github/") and not s["image"]:
                continue  # workflow'da 'services:' başka bir anlamda (ör. input) geçebilir
            d = found.setdefault(s["name"], {"name": s["name"], "image": "", "ports": [], "sources": []})
            d["image"] = d["image"] or s["image"]
            d["ports"] += [p for p in s["ports"] if p not in d["ports"]]
            d["sources"].append(f"{rel}:{s['line']}")
    scripts = []
    dev = project / ROOT / "scripts" / "dev"
    for path in sorted(dev.glob("*service*")) if dev.is_dir() else []:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        starts = []
        for m in re.finditer(r"\bup\s+(?:-\S+\s+)*([\w .-]+)", text):
            starts += [w for w in m.group(1).split() if w in found and w not in starts]
        scripts.append({"script": path.relative_to(project).as_posix(), "starts": starts})
    return sorted(found.values(), key=lambda d: d["name"]), scripts


def services_for_port(services: list[dict], port: str) -> list[dict]:
    """Makinede bu portu yayımlayan servisler (önce makine portu; yayın yoksa container portu)."""
    hit = [s for s in services if any(h == port for h, _ in s["ports"])]
    return hit or [s for s in services if any(c == port and h == c for h, c in s["ports"])]
