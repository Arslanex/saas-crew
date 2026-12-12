"""Dış kaynak kaydı (issue #15): arch/resources.yaml niyettir ve insan onaylıdır. Kaynak başına bir satır yazılır
(veritabanı, önbellek, e-posta sağlayıcısı, ödeme, telemetri gibi): türü, onu kullanan infra paketi (`via`) ve bağlantı
ortam anahtarları. Servis ve kütüphane eşlemesi yazılmaz, koddan türetilir (paket kartları). Dosya yoksa hiçbir şey
denetlenmez; varsa nightshift layout check RS uyarılarıyla kodla karşılaştırır, nightshift layout system zinciri gösterir."""
import ast
import re
from pathlib import Path

FILE = "arch/resources.yaml"
KEYS = {"kind", "via", "env", "endpoint", "direction", "critical", "envs", "inbound", "status", "decision", "note"}
STATUSES = ("active", "removed")
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
SETTINGS = "config/settings.py"
PROCESS = {"telemetry"}   # süreç kurulumu (kayıt yapılandırması); dışarıya veri gönderiyorsa kaynak olarak yazılabilir


def read(project: Path, parse) -> tuple[dict | None, str | None]:
    """Kayıt ve okunamadıysa nedeni. Dosya yoksa (None, None): kayıt isteğe bağlıdır."""
    path = project / FILE
    if not path.is_file():
        return None, None
    try:
        data = parse(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        return None, f"okunamadı: {exc}"
    rows = data.get("resources") if isinstance(data, dict) else None
    if rows is None:
        return {}, None
    if not isinstance(rows, dict):
        return None, "resources bir eşleme olmalı (ad: {kind, via, env})"
    return rows, None


def settings_keys(text: str) -> set[str]:
    """config/settings.py'deki Settings alanları: ortam anahtarı alan adının büyük harfli hâlidir."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    return {n.target.id.upper() for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "Settings"
            for n in c.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}


def code_env(files: dict[str, str], env_reads) -> dict[str, str]:
    """Kodun bildiği ortam anahtarları -> ilk geçtiği dosya (Settings alanları ve doğrudan okumalar)."""
    out: dict[str, str] = {}
    if SETTINGS in files:
        for k in sorted(settings_keys(files[SETTINGS])):
            out.setdefault(k, SETTINGS)
    for rel, text in sorted(files.items()):
        for k in sorted(env_reads(text)):
            out.setdefault(k, rel)
    return out


def example_env(project: Path, env_files: list[Path]) -> set[str]:
    return {m for p in env_files for m in re.findall(r"(?m)^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=",
                                                      p.read_text(encoding="utf-8", errors="replace"))}


def _envs(spec: dict) -> list:
    env = spec.get("env")
    return env if isinstance(env, list) else [] if env is None else [env]


def warnings(rows: dict, infra: list[str], code: dict[str, str], example: set[str], has_example: bool,
             decisions: set[str]) -> list[tuple[str, str, str]]:
    """RS (uyarı): kayıt ile kod, örnek ortam dosyası ve karar kaydı uyuşmuyor."""
    out: list[tuple[str, str, str]] = []

    def warn(msg: str) -> None:
        out.append(("RS", FILE, msg + " (uyarı)"))
    bound = set()
    for name, spec in rows.items():
        if not isinstance(spec, dict):
            warn(f"{name}: kaynak bir eşleme olmalı ({{kind, via, env}})")
            continue
        extra = sorted(set(spec) - KEYS)
        if extra:
            warn(f"{name}: bilinmeyen alan {', '.join(extra)}; alanlar: {', '.join(sorted(KEYS))}")
        status = str(spec.get("status") or "active")
        if status not in STATUSES:
            warn(f"{name}: status {status!r} geçersiz; {' ya da '.join(STATUSES)}")
            continue
        envs = _envs(spec)
        bad = [str(e) for e in envs if not ENV_NAME.fullmatch(str(e))]
        if bad:
            warn(f"{name}: env büyük harfli ortam anahtarları listesi olmalı: {', '.join(bad)}")
        envs = [e for e in envs if ENV_NAME.fullmatch(str(e))]
        via = str(spec.get("via") or "")
        bound.add(via)
        if status == "removed":
            if via in infra:
                warn(f"{name} kaldırıldı ama infra/{via} paketi duruyor: paketi ve kullanımlarını sil")
            left = [e for e in envs if e in code]
            if left:
                warn(f"{name} kaldırıldı ama kod hâlâ okuyor: {', '.join(f'{e} ({code[e]})' for e in left)}")
            left = [e for e in envs if e in example]
            if left:
                warn(f"{name} kaldırıldı ama örnek ortam dosyasında duruyor: {', '.join(left)}")
            subject = str(spec.get("decision") or "")
            if not subject:
                warn(f"{name} kaldırıldı ama kararı bağlı değil: decision: <arch/decisions.yaml'daki konu>")
            elif subject not in decisions:
                warn(f"{name}: kararı arch/decisions.yaml'da yok: {subject}")
            continue
        if not via:
            warn(f"{name}: via yok; kaynağı kullanan infra paketinin adını yaz")
        elif via not in infra:
            warn(f"{name}: via infra/{via} envanterde yok; paketi aç (nightshift layout scaffold infra {via}) ya da adı düzelt")
        missing = [e for e in envs if e not in code]
        if missing:
            warn(f"{name}: kayıttaki ortam anahtarını kod okumuyor: {', '.join(missing)}; Settings'e alan ekle ya da kayıttan çıkar")
        missing = [e for e in envs if e not in example]
        if missing:
            where = "örnek ortam dosyasında" if has_example else "örnek ortam dosyası (.env.example) yok;"
            warn(f"{name}: bağlantı anahtarı {where} yok: {', '.join(missing)}")
    for pkg in infra:
        if pkg not in bound and pkg not in PROCESS:
            out.append(("RS", f"infra/{pkg}", f"hiçbir kaynağa bağlı değil: {FILE}'a kaynağını yaz (via: {pkg}) (uyarı)"))
    return out


def _image(img: str) -> str:
    return img.split("@")[0].split(":")[0].rsplit("/", 1)[-1]


def compose_match(name: str, spec: dict, services: list[tuple[str, dict]]) -> list[str]:
    """Kaynağa denk gelen compose servisleri: adı kaynak ya da paket adı, ya da imajı kaynak türüyle başlıyor."""
    kind, via = str(spec.get("kind") or ""), str(spec.get("via") or "")
    out = []
    for rel, sv in services:
        img = _image(str(sv.get("image") or ""))
        if sv["name"] in (name, via) or (kind and img and (img.startswith(kind) or kind.startswith(img))):
            ports = ", ".join(f"{p[0]}:{p[1]}" for p in sv.get("ports") or [] if p)   # dış:iç
            out.append(f"{sv['name']} ({rel}{': ' + ports if ports else ''})")
    return out


def view(rows: dict | None, only: str | None, infra: list[str], used: dict[str, set[str]], externals,
         code: dict[str, str], example: set[str], services: list[tuple[str, dict]], warns: list) -> list[str]:
    """nightshift layout system: kaynak → infra paketi → kullanan paketler → ortam anahtarı → compose servisi; sapmalar."""
    if rows is None:
        lines = [f"{FILE} yok. Infra paketlerinden taslak (türü, anahtarları ve kaldırılanları sen yaz):", "resources:"]
        for pkg in infra:
            ext = externals(f"infra/{pkg}")
            if pkg in PROCESS and not ext:
                continue
            lines.append(f"  {pkg}: {{kind: \"{ext[0].split()[0] if ext else '?'}\", via: {pkg}, env: []}}"
                         + (f"   # dış kütüphane: {', '.join(ext)}" if ext else ""))
        if code:
            lines.append(f"# koddaki ortam anahtarları: {', '.join(sorted(code))}")
        return lines
    if only and only not in rows:
        raise ValueError(f"kaynak yok: {only} (kayıtta: {', '.join(rows) or 'boş'})")
    lines = []
    claimed = set()
    for name, spec in rows.items():
        if not isinstance(spec, dict):
            continue
        claimed |= set(_envs(spec))
        if only and name != only:
            continue
        status = str(spec.get("status") or "active")
        head = f"{name}  {spec.get('kind') or '?'}"
        if status == "removed":
            head += f"  KALDIRILDI (karar: {spec.get('decision') or '?'})"
        elif spec.get("critical"):
            head += "  kritik"
        lines.append(head)
        via = str(spec.get("via") or "")
        if via:
            ext = externals(f"infra/{via}") if via in infra else []
            lines.append(f"  paket    infra/{via}" + ("" if via in infra else " (envanterde yok)")
                         + (f"; dış kütüphane: {', '.join(ext)}" if ext else ""))
            users = sorted(used.get(f"infra/{via}", ()))
            if users:
                lines.append(f"  kullanan {', '.join(users)}")
        for e in _envs(spec):
            lines.append(f"  ortam    {e}: kod {code.get(e, 'okumuyor')}; örnek ortam {'var' if e in example else 'yok'}")
        for key in ("endpoint", "direction", "inbound", "note"):
            if spec.get(key):
                lines.append(f"  {key:8} {spec[key]}")
        if isinstance(spec.get("envs"), dict):
            lines.append("  ortamlar " + "; ".join(f"{k}: {v}" for k, v in spec["envs"].items()))
        for c in compose_match(name, spec, services):
            lines.append(f"  compose  {c}")
    if not only:
        loose = sorted(set(code) - claimed)
        if loose:
            lines.append(f"kaynağa bağlı olmayan ortam anahtarları (ayar olabilir): {', '.join(loose)}")
    mine = [w for w in warns if not only or w[2].startswith(f"{only}:") or w[2].startswith(f"{only} ")]
    lines.append(f"sapma: {len(mine)}" if mine else "sapma yok")
    lines += [f"  [{r}] {where}: {msg}" for r, where, msg in mine]
    return lines
