#!/usr/bin/env python3
"""nightshift layout: kapalı yerleşim ve katman denetçisi (backend ve frontend için tek motor).

Projenin arch/architecture.yaml dosyası + standards/<standart>/core.yaml (+ profil) okunur.
  check              yerleşim, ad ve import kurallarını denetler (hata varsa çıkış 1)
  scaffold K A       K katmanında A paketini doğru yerde ve doğru dosyalarla açar, envantere yazar
  init STANDART      architecture.yaml ve (varsa) çalışma zamanı dosyalarını kurar
Yalnız stdlib. Test: --self-test
"""
from __future__ import annotations

import argparse
import ast
import copy
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
STANDARDS = PKG / "standards"
MANIFEST = "arch/architecture.yaml"   # kalıcı mimari: arch/ (architecture.yaml, flows/, decisions.yaml, baseline.json)
LEGACY_MANIFEST = "architecture.yaml"  # eski konum: yalnız okunur
FLOWS_DIR = "arch/flows"


def manifest_path(project: Path) -> Path:
    new, old = project / MANIFEST, project / LEGACY_MANIFEST
    return old if not new.exists() and old.exists() else new


def has_manifest(project: Path) -> bool:
    return (project / MANIFEST).exists() or (project / LEGACY_MANIFEST).exists()


class LayoutError(Exception):
    pass


def load_nightshift():
    loader = importlib.machinery.SourceFileLoader("nightshift_lib", str(PKG / "bin" / "nightshift"))
    spec = importlib.util.spec_from_loader("nightshift_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


NIGHTSHIFT = load_nightshift()
glob_match = NIGHTSHIFT.glob_match


def read_yaml(path: Path) -> dict:
    try:
        return NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as exc:
        raise LayoutError(f"{path}: okunamadı: {exc}")


# ── Yapılandırma ─────────────────────────────────────────────────────────────────────────────
class Cfg:
    def __init__(self, project: Path, manifest: dict, core: dict, profile: dict):
        self.project, self.manifest, self.core, self.profile = project, manifest, core, profile
        self.std = manifest["standard"]
        self.src = project / manifest["root"]
        self.pkgname = self.src.name
        self.layers = core.get("layers") or {}
        self.inventory = {k: list(v or []) for k, v in (manifest.get("inventory") or {}).items()}
        # planlı paket: tasarımda öngörülen, kodu henüz açılmamış (tahmin; scaffold envantere taşır)
        self.planned = {k: list(v or []) for k, v in (manifest.get("planned") or {}).items()}
        self.confine = {**(core.get("confine") or {}), **(profile.get("confine") or {}), **(manifest.get("confine") or {})}
        self.units = core.get("units") or {}
        self.shapes = {**unit_shapes(self.units), **(core.get("shapes") or {}), **(profile.get("shapes") or {})}
        self.forbid_paths = list(core.get("forbid_paths") or []) + list(profile.get("forbid_paths") or [])
        self.allow_files = list(manifest.get("allow_files") or [])
        self.exceptions = list(manifest.get("exceptions") or [])
        self.exts = tuple(core.get("exts") or [])
        self.ts = core.get("language") == "ts"
        self.parse_yaml = NIGHTSHIFT.parse_yaml
        self.view = View(manifest.get("map"), manifest.get("layout"))
        self.mapped = self.view.mapped
        self.clashes: list[str] = []

    def real(self, rel: str) -> str:
        """Mantıksal yol -> diskteki yol (standart yerleşimde aynı)."""
        return self.view.real(rel)

    def show(self, text: str) -> str:
        """Çıktıdaki mantıksal dosya yollarını gerçek yollara çevirir (ajan doğru dosyayı açsın)."""
        return self.view.show(text, self.src.relative_to(self.project).as_posix())


class View:
    """Eşlemeli yerleşim (layout: mapped): projenin gerçek dosyaları nightshift'in mantıksal katman/paket yollarına bağlanır.
    map satırı: '<gerçek kalıp> <mantıksal kalıp>'; {name} bir yol parçasını yakalar, mantıksal '-' dosyayı yok sayar.
    İlk eşleşen satır kazanır; hiçbir satıra uymayan dosya gerçek yoluyla kalır (A1 olarak görünür)."""

    def __init__(self, rules, layout):
        self.mapped = layout == "mapped"
        if layout not in (None, "standard", "mapped"):
            raise LayoutError(f"{MANIFEST}: layout 'standard' ya da 'mapped' olmalı: {layout!r}")
        self.rules: list[tuple[re.Pattern, str, str]] = []
        for line in rules or []:
            bits = str(line).split()
            if len(bits) != 2:
                raise LayoutError(f"{MANIFEST}: map satırı '<gerçek> <mantıksal>' olmalı: {line!r}")
            src, dst = bits
            pat = "^" + re.escape(src).replace(r"\{name\}", r"(?P<name>[^/]+?)") + "$"
            self.rules.append((re.compile(pat), dst, src))
        self.to_real: dict[str, str] = {}
        self.to_logical: dict[str, str | None] = {}

    def logical(self, real: str) -> str | None:
        """Gerçek yol -> mantıksal yol; None: yok sayılan dosya."""
        if not self.mapped:
            return real
        if real in self.to_logical:
            return self.to_logical[real]
        for pat, dst, _ in self.rules:
            m = pat.match(real)
            if m:
                return None if dst == "-" else dst.replace("{name}", m.groupdict().get("name") or "")
        return real

    def real(self, rel: str) -> str:
        return self.to_real.get(rel, rel)

    def bind(self, reals: list[str]) -> tuple[list[str], list[str]]:
        """Var olan dosyaları eşler; (mantıksal yollar, çakışma notları)."""
        self.to_real.clear()
        self.to_logical.clear()
        out, clashes = [], []
        for real in reals:
            rel = self.logical(real)
            if rel is not None and rel in self.to_real and self.to_real[rel] != real:
                clashes.append(f"{real} ve {self.to_real[rel]} aynı yere eşleniyor: {rel}")
                rel = real
            self.to_logical[real] = rel
            if rel is not None:
                self.to_real[rel] = real
                out.append(rel)
        return out, clashes

    def module(self, path: str) -> str:
        """Gerçek modül yolu (services/orders) -> mantıksal modül yolu (features/order/service)."""
        if not self.mapped:
            return path
        for real, suffix in ((path + ".py", ".py"), (path + "/__init__.py", "/__init__.py")):
            rel = self.to_logical.get(real)
            if rel:
                return rel[: -len(suffix)] if rel.endswith(suffix) else rel.removesuffix(".py")
        return path

    def show(self, text: str, root: str) -> str:
        pairs = {k: v for k, v in self.to_real.items() if k != v}
        if not self.mapped or not pairs:
            return text
        alt = "|".join(re.escape(k) for k in sorted(pairs, key=len, reverse=True))
        return re.sub(rf"(?<![\w/])({re.escape(root)}/)?({alt})(?![\w.])", lambda m: (m.group(1) or "") + pairs[m.group(2)], text)


def unit_shapes(units: dict) -> dict:
    """Giriş birimlerinin (yüzeyler, worker) kapalı şekli: tek giriş dosyası + sabit klasörler, tek seviye."""
    out = {}
    for d, u in units.items():
        files = ["__init__.py", u["entry"], *(u.get("files") or [])]
        files += [f"{u[k]}/*.py" for k in ("chain", "handlers") if u.get(k)]
        out[d] = {"files": files, "required": [u["entry"], *(u.get("required") or [])]}
    return out


def chain_names(text: str, var: str) -> set[str] | None:
    """Giriş dosyasındaki VAR = [...] listesinde geçen adlar (request_id, request_id.middleware, "request_id"); liste yoksa None."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == var for t in targets) and n.value is not None:
            names = set()
            for x in ast.walk(n.value):
                if isinstance(x, ast.Name):
                    names.add(x.id)
                elif isinstance(x, ast.Constant) and isinstance(x.value, str):
                    names.add(x.value)
            return names
    return None


def unit_violations(cfg: "Cfg", files: dict[str, str]) -> list[Violation]:
    """S1 işleyici dosyası feature adı taşımalı; S2 zincir dosyası giriş dosyasındaki listede kayıtlı olmalı;
    S3 işleyici dosyası HANDLERS listesinde kayıtlı olmalı."""
    out: list[Violation] = []
    feats = set(cfg.inventory.get("features", []))
    for d, u in cfg.units.items():
        mine = {r[len(d) + 1:]: t for r, t in files.items() if r.startswith(d + "/")}
        if not mine:
            continue
        entry = mine.get(u["entry"])
        for kind, var in (("chain", "RUNTIME" if d == "worker" else "MIDDLEWARE"), ("handlers", "HANDLERS")):
            sub = u.get(kind)
            if not sub:
                continue
            if cfg.mapped and entry is None:  # projenin kendi kayıt düzeni var; yalnız ad kuralı (S1) işler
                stems = sorted(strip_ext(k.split("/")[1]) for k in mine if kind == "handlers" and k.startswith(sub + "/") and k.count("/") == 1)
                out += [("S1", f"{d}/{sub}/{st}.py", f"işleyici dosyası bir feature adı taşımalı (envanter: {', '.join(sorted(feats)) or '-'})")
                        for st in stems if st not in feats and st != "__init__" and u.get("named") != "provider"]
                continue
            stems = sorted(strip_ext(k.split("/")[1]) for k in mine if k.startswith(sub + "/") and k.count("/") == 1 and not k.endswith("/__init__.py"))
            if not stems:
                continue
            got = chain_names(entry or "", var)
            for stem in stems:
                if got is None or stem not in got:
                    rule = "S2" if kind == "chain" else "S3"
                    out.append((rule, f"{d}/{sub}/{stem}.py", f"{d}/{u['entry']} içindeki {var} listesinde kayıtlı değil "
                                + ("(sıra orada görünür; kayıtsız dosya ölü koddur)" if kind == "chain" else "(yüzeyin açtığı her şey orada listelenir)")))
            if kind == "handlers" and u.get("named") != "provider":
                for stem in stems:
                    if stem not in feats:
                        out.append(("S1", f"{d}/{sub}/{stem}.py", f"işleyici dosyası bir feature adı taşımalı (envanter: {', '.join(sorted(feats)) or '-'})"))
    return out


def thin_rules(cfg: "Cfg") -> list[dict]:
    return [{"glob": f"{d}/{u['handlers']}/*.py", "forbid": r"(?m)^\s*try\s*:",
             "why": "işleyici incedir: girdi -> servis -> çıktı; hata eşlemesi çekirdekte (interface/http/errors.py)"}
            for d, u in cfg.units.items() if u.get("handlers")]


_ARCHMAP = None


def archmap():
    """Kod zekâsı modülü (yalnız Python backend için)."""
    global _ARCHMAP
    if _ARCHMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archmap", str(PKG / "scripts" / "archmap.py"))
        spec = importlib.util.spec_from_loader("nightshift_archmap", loader)
        _ARCHMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHMAP)
    return _ARCHMAP


_ARCHFACTS = None
_ARCHAUDIT = None
_LIBMAP = None


def libmap():
    """lib katmanı analizi (saflık, motor katmanı, döngü, tip yolu)."""
    global _LIBMAP
    if _LIBMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_libmap", str(PKG / "scripts" / "libmap.py"))
        spec = importlib.util.spec_from_loader("nightshift_libmap", loader)
        _LIBMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_LIBMAP)
    return _LIBMAP


def archaudit():
    """Harita denetimi (yapı, kapsam, niyet = kod, test bağı, kartlar)."""
    global _ARCHAUDIT
    if _ARCHAUDIT is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archaudit", str(PKG / "scripts" / "archaudit.py"))
        spec = importlib.util.spec_from_loader("nightshift_archaudit", loader)
        _ARCHAUDIT = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHAUDIT)
    return _ARCHAUDIT


_DEPLOY = None


def deploymap():
    """Dağıtım standardı (deploy/ yerleşimi, senaryo, taşıma önerileri)."""
    global _DEPLOY
    if _DEPLOY is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_deploymap", str(PKG / "scripts" / "deploymap.py"))
        spec = importlib.util.spec_from_loader("nightshift_deploymap", loader)
        _DEPLOY = importlib.util.module_from_spec(spec)
        loader.exec_module(_DEPLOY)
    return _DEPLOY


def archfacts():
    """arch/ altındaki türetilmiş dosyalar (entries, auth, tests, runtime)."""
    global _ARCHFACTS
    if _ARCHFACTS is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_archfacts", str(PKG / "scripts" / "archfacts.py"))
        spec = importlib.util.spec_from_loader("nightshift_archfacts", loader)
        _ARCHFACTS = importlib.util.module_from_spec(spec)
        loader.exec_module(_ARCHFACTS)
    return _ARCHFACTS


_RESOURCES = None


def resources():
    """Dış kaynak kaydı (arch/resources.yaml, issue #15)."""
    global _RESOURCES
    if _RESOURCES is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_resources", str(PKG / "scripts" / "resources.py"))
        spec = importlib.util.spec_from_loader("nightshift_resources", loader)
        _RESOURCES = importlib.util.module_from_spec(spec)
        loader.exec_module(_RESOURCES)
    return _RESOURCES


def resource_inputs(cfg: Cfg, files: dict[str, str]):
    """Kayıt ve karşılaştırılacak kanıt: (kayıt, okuma hatası, kodun ortam anahtarları, örnek ortam anahtarları, örnek var mı)."""
    rs, dm = resources(), deploymap()
    rows, bad = rs.read(cfg.project, NIGHTSHIFT.parse_yaml)
    env_files = dm._walk(cfg.project)["env"]
    return rows, bad, rs.code_env(files, dm.env_reads), dm.example_keys(env_files), bool(env_files)


def resource_warnings(cfg: Cfg, files: dict[str, str], inputs=None) -> list[Violation]:
    """RS (issue #15, uyarı): arch/resources.yaml varsa kodla, örnek ortam dosyasıyla ve karar kaydıyla karşılaştırılır."""
    rs = resources()
    if inputs is None and not (cfg.project / rs.FILE).is_file():
        return []
    rows, bad, code, example, has_example = inputs or resource_inputs(cfg, files)
    if bad:
        return [("RS", rs.FILE, f"{bad} (uyarı)")]
    if rows is None:
        return []
    decisions, dbad = NIGHTSHIFT.read_decisions_file(cfg.project / "arch/decisions.yaml")
    live = None if dbad else {str(d.get("subject")) for d in decisions if str(d.get("status") or "").strip().lower() not in ("superseded", "open")}
    return rs.warnings(rows, cfg.inventory.get("infra", []), code, example, has_example, live)


def compose_services(project: Path) -> list[tuple[str, dict]]:
    dm = deploymap()
    paths = sorted((project / dm.ROOT / "docker").glob("compose*.y*ml")) + sorted(project.glob("*compose*.y*ml"))
    return [(p.relative_to(project).as_posix(), sv) for p in paths for sv in dm.services_in(p.read_text(encoding="utf-8", errors="replace"))]


_UIMAP = None


def uimap():
    """Frontend sözleşme haritası (widget states.yaml <-> api.ts <-> backend akışları <-> testler)."""
    global _UIMAP
    if _UIMAP is None:
        loader = importlib.machinery.SourceFileLoader("nightshift_uimap", str(PKG / "scripts" / "uimap.py"))
        spec = importlib.util.spec_from_loader("nightshift_uimap", loader)
        _UIMAP = importlib.util.module_from_spec(spec)
        loader.exec_module(_UIMAP)
    return _UIMAP


def ui_project(cfg: "Cfg"):
    from types import SimpleNamespace
    lay = SimpleNamespace(load=load, list_files=list_files, archmap=archmap, LayoutError=LayoutError)
    return uimap().UiProject(lay, cfg)


def load(project: Path) -> Cfg:
    path = manifest_path(project)
    if not path.exists():
        raise LayoutError(f"{MANIFEST} yok ({project}); nightshift layout init <backend|frontend> ile kur")
    manifest = read_yaml(path)
    std = manifest.get("standard")
    if not std or not (STANDARDS / str(std) / "core.yaml").exists():
        raise LayoutError(f"{MANIFEST}: standard geçersiz: {std!r} (olanlar: {', '.join(sorted(p.name for p in STANDARDS.iterdir() if (p / 'core.yaml').exists()))})")
    if not manifest.get("root"):
        raise LayoutError(f"{MANIFEST}: root yok")
    core = read_yaml(STANDARDS / std / "core.yaml")
    profile: dict = {}
    if manifest.get("profile"):
        ppath = STANDARDS / std / "profiles" / f"{manifest['profile']}.yaml"
        if not ppath.exists():
            raise LayoutError(f"{MANIFEST}: profil yok: {manifest['profile']}")
        profile = read_yaml(ppath)
    cfg = Cfg(project, manifest, core, profile)
    cfg.manifest_file = path
    for layer in cfg.inventory:
        if not (cfg.layers.get(layer) or {}).get("inventory"):
            raise LayoutError(f"{MANIFEST}: inventory.{layer} geçersiz; envanteri olan katmanlar: {', '.join(k for k, v in cfg.layers.items() if v.get('inventory'))}")
    for layer, names in cfg.planned.items():
        if not (cfg.layers.get(layer) or {}).get("inventory"):
            raise LayoutError(f"{MANIFEST}: planned.{layer} geçersiz; envanteri olan katmanlar: {', '.join(k for k, v in cfg.layers.items() if v.get('inventory'))}")
        both = sorted(set(names) & set(cfg.inventory.get(layer, [])))
        if both:
            raise LayoutError(f"{MANIFEST}: {layer}/{both[0]} hem inventory hem planned içinde; kodu açılan paket planned'dan çıkar")
    owns = manifest.get("owns") or {}
    if not isinstance(owns, dict):
        raise LayoutError(f"{MANIFEST}: owns 'feature: [veri, ...]' eşlemesi olmalı")
    seen: dict[str, str] = {}
    for feat, tables in owns.items():
        if feat != "shared" and feat not in cfg.inventory.get("features", []) + cfg.planned.get("features", []):
            raise LayoutError(f"{MANIFEST}: owns.{feat} envanterde yok")
        for tbl in tables or []:
            if tbl in seen:
                raise LayoutError(f"{MANIFEST}: '{tbl}' iki sahipli: {seen[tbl]} ve {feat} (tek sahip ya da shared)")
            seen[tbl] = feat
    tests = manifest.get("tests") or {}
    if not isinstance(tests, dict) or set(tests) - {"root", "groups", "mirror", "run", "env"}:
        raise LayoutError(f"{MANIFEST}: tests yalnız root, groups, mirror, run, env alanlarını taşır")
    env = tests.get("env")
    if env is not None:
        if not isinstance(env, dict) or set(env) - {"up", "migrate", "run", "down"} or not env.get("up") \
                or not all(isinstance(v, str) and v.strip() for v in env.values()):
            raise LayoutError(f"{MANIFEST}: tests.env faz çıkışı ortam kapısıdır: up (zorunlu), migrate, run, down; her biri kabuk komutu")
        if not tests.get("run"):
            raise LayoutError(f"{MANIFEST}: tests.env tests.run ister (kapı test takımını koşar)")
        if env.get("run") and "{ids}" not in env["run"]:
            raise LayoutError(f"{MANIFEST}: tests.env.run komutu {{ids}} yer tutucusunu içermeli")
    if tests.get("run") and "{ids}" not in str(tests["run"]):
        raise LayoutError(f"{MANIFEST}: tests.run komutu {{ids}} yer tutucusunu içermeli")
    lib = manifest.get("lib") or {}
    if not isinstance(lib, dict) or set(lib) - {"external"}:
        raise LayoutError(f"{MANIFEST}: lib yalnız external alanını taşır")
    for e in lib.get("external") or []:
        if not isinstance(e, dict) or not e.get("module") or not e.get("why"):
            raise LayoutError(f"{MANIFEST}: lib.external her satırı module ve why ister: {e!r}")
    for exc in cfg.exceptions:
        if not isinstance(exc, dict) or not exc.get("from") or not exc.get("to") or not exc.get("why"):
            raise LayoutError(f"{MANIFEST}: her istisna from, to ve why ister: {exc!r}")
    return cfg


# ── Yol çözümü ───────────────────────────────────────────────────────────────────────────────
def strip_ext(name: str) -> str:
    return os.path.splitext(name)[0]


def layer_of(cfg: Cfg, rel: str) -> str | None:
    parts = rel.split("/")
    first = strip_ext(parts[0]) if len(parts) == 1 else parts[0]
    return first if first in cfg.layers else None


def pkg_of(rel: str) -> str | None:
    parts = rel.split("/")
    if len(parts) < 2:
        return None
    name = strip_ext(parts[1]) if len(parts) == 2 else parts[1]
    return None if name in ("__init__", "index") else name


def prefix_match(prefix: str, rel: str) -> bool:
    prefix = prefix.rstrip("/")
    bare = strip_ext(rel)
    return rel == prefix or bare == prefix or rel.startswith(prefix + "/") or bare.startswith(prefix + "/")


def list_files(cfg: Cfg) -> list[str]:
    out = []
    if not cfg.src.is_dir():
        raise LayoutError(f"kaynak kökü yok: {cfg.src}")
    for dirpath, dirnames, filenames in os.walk(cfg.src):
        dirnames[:] = sorted(d for d in dirnames if d not in ("node_modules", ".git", "__pycache__", ".venv"))
        for name in sorted(filenames):
            if not name.endswith(cfg.exts) or (cfg.ts and name.endswith(".d.ts")):
                continue
            rel = Path(dirpath, name).relative_to(cfg.src).as_posix()
            if not any(glob_match(g, rel) for g in cfg.core.get("ignore") or []):
                out.append(rel)
    if cfg.mapped:  # araçlar mantıksal yollarla çalışır; okuma cfg.real ile gerçek dosyaya gider
        out, cfg.clashes = cfg.view.bind(out)
    return out


Violation = tuple[str, str, str]  # (kural, yol, ileti)


# ── A: yerleşim ve adlar ─────────────────────────────────────────────────────────────────────
def name_violations(cfg: Cfg, rel: str) -> list[Violation]:
    names = cfg.core.get("names") or {}
    parts = rel.split("/")
    out: list[Violation] = []
    for d in parts[:-1]:
        if d in (names.get("banned_dirs") or []):
            out.append(("A2", rel, f"yasak klasör adı '{d}': işini söyleyen bir ad ver"))
    stem = strip_ext(parts[-1])
    stem = stem[:-5] if stem.endswith(".test") else stem
    layer = layer_of(cfg, rel)
    if stem in (names.get("banned_files") or []) or stem in ((names.get("layer_banned_files") or {}).get(layer) or []):
        out.append(("A2", rel, f"yasak dosya adı '{stem}': torba ad"))
    for pat in names.get("banned_patterns") or []:
        if glob_match(pat, stem):
            out.append(("A2", rel, f"yasak ad kalıbı '{pat}': tek kavram, tek ad"))
    if stem in (names.get("category_files") or []) and not any(glob_match(g, rel) for g in names.get("category_exempt") or []):
        out.append(("A2", rel, f"dosya kategori adı taşıyamaz '{stem}': paket adı olabilir, dosya adı olamaz"))
    return out


def placement_violations(cfg: Cfg, rels: list[str], whole: bool = True) -> list[Violation]:
    out: list[Violation] = []
    files_spec = cfg.core.get("files") or {}
    root_files = cfg.core.get("root_files") or []
    for rel in rels:
        out += name_violations(cfg, rel)
        for pat in cfg.forbid_paths:
            if glob_match(pat, rel):
                out.append(("A4", rel, f"bu profilde yasak yol: {pat}"))
        if any(glob_match(g, rel) for g in cfg.allow_files):
            continue
        parts = rel.split("/")
        layer = layer_of(cfg, rel)
        if layer is None:
            if len(parts) == 1:
                if parts[0] not in root_files:
                    out.append(("A1", rel, f"kökte yalnız {', '.join(root_files)} olabilir"))
            else:
                out.append(("A1", rel, f"'{parts[0]}' bir katman değil (katmanlar: {', '.join(cfg.layers)})"))
            continue
        spec = cfg.layers[layer] or {}
        pkg = pkg_of(rel)
        if pkg is not None:
            if spec.get("inventory") and pkg in cfg.planned.get(layer, []):
                out.append(("A1", rel, f"'{layer}/{pkg}' planlı paket, kodu henüz açılmadı: nightshift layout scaffold {layer} {pkg} envantere taşır"))
            elif spec.get("inventory") and pkg not in cfg.inventory.get(layer, []):
                out.append(("A1", rel, f"'{layer}/{pkg}' envanterde yok: önce nightshift layout scaffold {layer} {pkg}, yapısal değişiklik insan onayı ister"))
            if spec.get("children") and pkg not in spec["children"]:
                out.append(("A1", rel, f"'{layer}/{pkg}' izinli değil (izinliler: {', '.join(spec['children'])})"))
        if layer in (cfg.core.get("packages") or []) and len(parts) == 2 and pkg is not None:
            out.append(("A3", rel, f"{layer} altında tek dosya olmaz, '{pkg}' bir paket (klasör) olmalı"))
        fs = files_spec.get(layer) or {}
        if len(parts) == 3 and fs.get("root"):
            if not any(glob_match(g, parts[2]) for g in fs["root"]):
                out.append(("A3", rel, f"{layer}/{pkg} kökünde bu dosya olmaz (izinliler: {', '.join(fs['root'])})"))
        elif len(parts) > 3:
            inner = "/".join(parts[2:])
            if fs.get("dirs") and parts[2] not in fs["dirs"]:
                out.append(("A3", rel, f"{layer}/{pkg} altında '{parts[2]}' klasörü olmaz (izinliler: {', '.join(fs['dirs'])})"))
            elif fs.get("sub") and not any(glob_match(g, parts[-1]) or glob_match(g, inner) for g in fs["sub"]):
                out.append(("A3", rel, f"alt pakette bu dosya olmaz (izinliler: {', '.join(fs['sub'])})"))
        for shape_dir, shape in cfg.shapes.items():
            if rel.startswith(shape_dir.rstrip("/") + "/"):
                sub = rel[len(shape_dir.rstrip("/")) + 1:]
                if not any(glob_match(g, sub) for g in shape.get("files") or []):
                    out.append(("A4", rel, f"{shape_dir} yalnız şunları taşır: {', '.join(shape.get('files') or [])}"))
    if not whole:
        return out
    present = set(rels)
    for layer, spec in cfg.layers.items():
        for pkg in cfg.inventory.get(layer, []) if (spec or {}).get("inventory") else []:
            if not any(r.startswith(f"{layer}/{pkg}/") or strip_ext(r) == f"{layer}/{pkg}" for r in rels):
                out.append(("A1", f"{layer}/{pkg}", "envanterde var ama klasör yok (uyarı)"))
        fs = (cfg.core.get("files") or {}).get(layer) or {}
        if fs.get("required") and not cfg.mapped:  # eşlemeli yerleşimde paket dosyaları gerçekte yok: uyum sayısında görünür
            pkgs = sorted({pkg_of(r) for r in rels if layer_of(cfg, r) == layer and pkg_of(r)})
            for pkg in pkgs:
                for need in fs["required"]:
                    if f"{layer}/{pkg}/{need}" not in present:
                        out.append(("A3", f"{layer}/{pkg}", f"zorunlu dosya yok: {need}"))
    for shape_dir, shape in ({} if cfg.mapped else cfg.shapes).items():
        if any(r.startswith(shape_dir.rstrip("/") + "/") for r in rels):
            for need in shape.get("required") or []:
                if f"{shape_dir.rstrip('/')}/{need}" not in present:
                    out.append(("A4", shape_dir, f"zorunlu dosya yok: {need}"))
    required = {**(cfg.core.get("require_inventory") or {}), **(cfg.profile.get("require_inventory") or {})}
    for layer, names in required.items():
        for n in names:
            if n not in cfg.inventory.get(layer, []):
                out.append(("A1", MANIFEST, f"inventory.{layer} içinde '{n}' olmalı (profil {cfg.manifest.get('profile')} ister)"))
    return out


# ── B: import kuralları ──────────────────────────────────────────────────────────────────────
def exact_exists(path: Path) -> bool:
    """Büyük/küçük harf duyarlı varlık (macOS dosya sistemi Entitlements ile entitlements'ı aynı sayar)."""
    return path.exists() and path.name in os.listdir(path.parent)


def _root_all(cfg: Cfg, pkg: str) -> set[str]:
    """lib paket kökünün __all__ adları: kökün bilerek açtığı alt modül (`from app.lib.x import evals`) L3 değildir."""
    cache = cfg.__dict__.setdefault("_root_all", {})
    if pkg not in cache:
        names: set[str] = set()
        try:
            tree = ast.parse((cfg.src / "lib" / pkg / "__init__.py").read_text(encoding="utf-8"))
            for n in tree.body:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and any(isinstance(x, ast.Name) and x.id == "__all__"
                                                                      for x in (n.targets if isinstance(n, ast.Assign) else [n.target])):
                    if isinstance(n.value, (ast.List, ast.Tuple)):
                        names |= {e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
        except (OSError, SyntaxError):
            pass
        cache[pkg] = names
    return cache[pkg]


def py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    """İç importlar mantıksal yollarla döner (eşlemeli yerleşimde gerçek modül yolu çevrilir)."""
    found = _py_imports(cfg, cfg.real(rel), text)
    return [(k, cfg.view.module(t)) if k == "int" else (k, t) for k, t in found] if cfg.mapped else found


def _py_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    tree = ast.parse(text)
    here = strip_ext(rel).split("/")
    pkg_parts = here[:-1]
    out: list[tuple[str, str]] = []

    def absolute(mod: str) -> tuple[str, str]:
        parts = mod.split(".")
        return ("int", "/".join(parts[1:])) if parts[0] == cfg.pkgname else ("ext", parts[0])

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [absolute(a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg_parts[: max(len(pkg_parts) - (node.level - 1), 0)]
                kind, mod = "int", "/".join(base + (node.module.split(".") if node.module else []))
            else:
                kind, mod = absolute(node.module or "")
            if kind == "ext":
                out.append((kind, mod))
                continue
            subs = [f"{mod}/{a.name}".strip("/") for a in node.names if a.name != "*"]
            real = [s for s in subs if exact_exists(cfg.src / s) or exact_exists(cfg.src / (s + ".py"))]
            if len(real) < len(node.names) or not node.names:
                out.append((kind, mod))
            out += [("int", s) for s in real]
    return out


_TS_FROM = re.compile(r"""(?:import|export)\s+(?:type\s+)?(?:[^'";]*?\sfrom\s+)?['"]([^'"]+)['"]""")
_TS_DYN = re.compile(r"""(?:import|require)\(\s*['"]([^'"]+)['"]\s*\)""")


def ts_imports(cfg: Cfg, rel: str, text: str) -> list[tuple[str, str]]:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    specs = _TS_FROM.findall(text) + _TS_DYN.findall(text)
    out = []
    for spec in specs:
        if spec.startswith("@/"):
            path = spec[2:]
        elif spec.startswith("."):
            path = os.path.normpath(os.path.join(os.path.dirname(rel), spec)).replace(os.sep, "/")
            if path.startswith(".."):
                continue
        else:
            bits = spec.split("/")
            out.append(("ext", "/".join(bits[:2]) if spec.startswith("@") else bits[0]))
            continue
        path = re.sub(r"\.(tsx?|jsx?)$", "", path.split("?")[0])
        path = re.sub(r"/index$", "", path)
        out.append(("int", path))
    return out


def excepted(cfg: Cfg, rel: str, target: str) -> bool:
    return any(prefix_match(str(e["from"]), rel) and prefix_match(str(e["to"]), target) for e in cfg.exceptions)


def import_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    errors: list[Violation] = []
    warns: list[Violation] = []
    core = cfg.core
    ignore = core.get("import_ignore") or []
    isolated, ordered = core.get("isolated") or [], core.get("ordered") or []
    users: dict[tuple[str, str], set[str]] = {}
    for rel, text in files.items():
        if any(glob_match(g, rel) for g in ignore):
            continue
        s_layer, s_pkg = layer_of(cfg, rel), pkg_of(rel)
        if s_layer is None:
            continue
        try:
            found = ts_imports(cfg, rel, text) if cfg.ts else py_imports(cfg, rel, text)
        except SyntaxError as exc:
            errors.append(("B0", rel, f"ayrıştırılamadı: {exc.msg} (satır {exc.lineno})"))
            continue
        for kind, target in dict.fromkeys(found):
            if kind == "ext":
                allowed = cfg.confine.get(target)
                if allowed is not None and not any(prefix_match(p, rel) for p in allowed):
                    msg = f"'{target}' yalnız {', '.join(allowed)} içinde import edilir" if allowed else f"'{target}' bu standartta yasak"
                    errors.append(("B4", rel, msg))
                continue
            t_layer, t_pkg = layer_of(cfg, target), pkg_of(target)
            if t_layer is None:
                continue
            if (t_layer, t_pkg) != (s_layer, s_pkg) and t_pkg:
                users.setdefault((t_layer, t_pkg), set()).add(s_layer)
            # LK ve L3 import YÖNÜ değil biçim kuralıdır: exceptions (izin verilen yön) onları susturmaz
            if t_layer == "lib" and core.get("lib_rules") and t_pkg:
                own = rel.startswith(f"lib/{t_pkg}/testing.py") or rel.startswith(f"lib/{t_pkg}/testing/")
                if target.split("/")[2:3] == ["testing"] and not own:
                    errors.append(("LK", rel, f"testing.py yalnız testlerindir; üretim kodu import etmez: {target}"))
                    continue
                if s_layer != "lib" and target.count("/") > 1 and not cfg.mapped \
                        and not (target.count("/") == 2 and target.split("/")[2] in _root_all(cfg, t_pkg)):
                    errors.append(("L3", rel, f"lib/{t_pkg} yalnız paket kökünden import edilir: {target}"))
            if excepted(cfg, rel, target):
                continue
            if t_layer != s_layer:
                if t_layer not in ((cfg.layers[s_layer] or {}).get("imports") or []):
                    errors.append(("B1", rel, f"{s_layer} -> {t_layer} import edemez: {target}"))
                elif t_layer == "features" and s_pkg and s_pkg == (core.get("kernel") or {}).get(s_layer):   # issue #11
                    warns.append(("B2", rel, f"çekirdek {s_layer}/{s_pkg} feature bilmez: {target}. Feature'a bağlı "
                                             f"bağımlılığı (caller gibi) yüzeyin deps.py'sine taşı (ör. {s_layer}/api/deps.py); "
                                             f"teknik parça {s_layer}/{s_pkg}/security/'de (uyarı)"))
                continue
            if t_pkg is None or t_pkg == s_pkg:
                continue
            kernel = (core.get("kernel") or {}).get(s_layer)
            if s_layer in isolated and kernel and t_pkg == kernel and s_pkg != kernel:
                continue  # yüzey çekirdeği kullanabilir
            if s_layer in isolated and kernel and s_pkg == kernel:
                errors.append(("B2", rel, f"çekirdek {kernel} yüzeyleri bilmez: {t_pkg} (birleştirme main.py'de)"))
                continue
            if s_layer in isolated:
                errors.append(("B2", rel, f"{s_layer} paketleri birbirini import etmez: {s_pkg} -> {t_pkg}"))
            elif s_layer in ordered:
                inv = cfg.inventory.get(s_layer, [])
                if s_pkg in inv and t_pkg in inv:
                    if inv.index(t_pkg) < inv.index(s_pkg):
                        errors.append(("B3", rel, f"{s_pkg} solundaki {t_pkg}'i import edemez (envanter sırası)"))
                    elif target.count("/") > 1 and not cfg.mapped:  # eşlemede paket kökü yok
                        errors.append(("B3", rel, f"{t_pkg} yalnız paket kökünden import edilir: {target}"))
    present = {layer_of(cfg, r) for r in files}
    for layer, allowed_layers in (core.get("needs_user") or {}).items():
        if not any(l in present for l in allowed_layers if l != layer):
            continue  # kullanıcı katmanı henüz yok: kural erken
        for pkg in sorted({pkg_of(r) for r in files if layer_of(cfg, r) == layer and pkg_of(r)}):
            got = users.get((layer, pkg), set())
            if f"{layer}/{pkg}" in (core.get("process_setup") or []):
                continue   # süreç başında bir kez kurulan paket (kayıt yapılandırması): kullanıcısı bootstrap; çağrılmıyorsa CR der
            if not got:
                warns.append(("B5", f"{layer}/{pkg}", "kullanıcısı yok (silinebilir mi?)"))
            elif not got & set(allowed_layers):
                hint = (" (yüzeyin ihtiyacıysa, ör. belge/jeton doğrulama: bir features servisi bu paketi sarar,"
                        " bootstrap o servisi kurar, ara katman yalnız servisi çağırır; standards/backend/README.md"
                        " \"Yüzeyin dış sisteme ihtiyacı\")") if got <= {"bootstrap", "main"} else ""
                errors.append(("B5", f"{layer}/{pkg}", f"yalnız {', '.join(sorted(got))} kullanıyor; yeri o katman olmalı ya da {'/'.join(allowed_layers)} kullanmalı" + hint))
    return errors, warns


_NAME = r'(?:"[^"]+"|(?:\w|\{[^}]*\})+)'
_TABLE = rf"((?:{_NAME}\.)?{_NAME})"
ALTER_RLS = re.compile(rf"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{_TABLE}([^;\"']*)", re.I)
POLICY_ON = re.compile(rf"\bCREATE\s+POLICY\s+{_NAME}\s+ON\s+{_TABLE}", re.I)


def _table_key(name: str) -> str:
    """'"public"."Notes"' -> 'notes'; 'audit.notes' -> 'audit.notes' (public şeması düşer, başka şema kalır)."""
    schema, _, table = name.replace('"', "").lower().rpartition(".")
    return table if schema in ("", "public") else f"{schema}.{table}"


def _upgrade_sql(text: str) -> str:
    """Göç dosyası downgrade() gövdesi olmadan (modül sabitleri ve yardımcılar dahil); yorum ve docstring'siz, Python
    kaçışlı tırnağı (\\") düz. Geri almadaki ENABLE sayılmaz."""
    code = code_only(text)
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code.replace('\\"', '"')
    fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "downgrade"), None)
    if fn:
        lines = code.splitlines()
        code = "\n".join(lines[:fn.lineno - 1] + lines[fn.end_lineno:])
    return code.replace('\\"', '"')


def migration_root(cfg: Cfg) -> str | None:
    """Kaynak kökü dışındaki göç kökü: alembic.ini'nin script_location'ı (ör. migrations). alembic.ini kaynak kökünden
    proje köküne doğru aranır (monorepo'da backend/alembic.ini); yol dosyanın klasörüne göre çözülür. Göç kökü
    çalışma zamanı paketinin dışında olabilir: göç tablo sahibi rolle dağıtım adımında koşar, uygulama göçü içe almaz."""
    import configparser
    project, src = cfg.project.resolve(), cfg.src.resolve()
    d, ini = src, None
    while True:
        if (d / "alembic.ini").is_file():
            ini = d / "alembic.ini"
            break
        if d == project or project not in d.parents:
            break
        d = d.parent
    if ini is None:
        return None
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read(ini, encoding="utf-8")
        loc = parser.get("alembic", "script_location", fallback="").strip()
    except (configparser.Error, UnicodeDecodeError):
        return None
    loc = re.sub(r"^%\(here\)s[/\\]?", "", loc).strip()
    if not loc or ":" in loc:   # paket kaynağı (paket:yol) kaynak kökünün içindedir
        return None
    path = (ini.parent / loc).resolve()
    if path == src or src in path.parents or not path.is_dir():
        return None   # kaynak kökünün içinde: varsayılan yer
    try:
        return path.relative_to(project).as_posix()
    except ValueError:
        return None


def outside_migrations(cfg: Cfg) -> dict[str, str]:
    """Kaynak kökü dışındaki göç kökünün sürüm dosyaları (proje köküne göre yol)."""
    root = migration_root(cfg)
    if not root:
        return {}
    return {f"{root}/versions/{p.name}": p.read_text(encoding="utf-8", errors="replace")
            for p in sorted((cfg.project / root / "versions").glob("*.py")) if p.name != "__init__.py"}


def tenancy(project: Path) -> tuple[str | None, str | None]:
    """Kiracı modeli kararı (arch/decisions.yaml'da subject: tenancy, choice: single|multi; yerine geçen sayılmaz).
    Dönüş: (single|multi|None, sorun)."""
    rows, bad = NIGHTSHIFT.read_decisions_file(project / "arch/decisions.yaml")
    if bad:
        return None, f"arch/decisions.yaml okunamadı ({bad}): kiracı modeli kararı okunamadı, RLS kuralları kararsız denetlenir"
    rows = [d for d in rows if str(d.get("subject") or "").strip().lower() == "tenancy"
            and str(d.get("status") or "").strip().lower() not in ("superseded", "open")]
    choices = [str(d.get("choice") or "").strip().lower() for d in rows]
    if not choices:
        return None, None
    if len(set(choices)) > 1:
        return None, f"iki etkin tenancy kararı çelişiyor ({', '.join(choices)}): eskisini status: superseded yap"
    return (choices[-1], None) if choices[-1] in ("single", "multi") else \
        (None, f"tenancy kararının seçimi single ya da multi olmalı: {choices[-1] or '-'}")


OWNER_ONLY = re.compile(r"(?m)#[ \t]*rls-owner-only:[ \t]*([\w.\"]+)[ \t]+\S[^\n]{2,}")   # gerekçe aynı satırda   # bilerek politikasız tablo: "# rls-owner-only: <tablo> <gerekçe>"


def migration_warnings(files: dict[str, str], outside: dict[str, str] | None = None, tenancy_choice: str | None = None,
                       roles: bool = False) -> tuple[list[Violation], list[Violation]]:
    """MG: göç sürümünde geri alma (downgrade) yok ya da boş. Sütun silme gibi tek yönlü göç bile gerekçesini
    downgrade gövdesinde yazar (raise NotImplementedError("...") boş sayılmaz).
    RLS: göçler downgrade() gövdesi olmadan okunur; bir göçte DISABLE edilen tablo sayılmaz (alembic dosya adları
    sırayı vermez). Politikası olan
    RLS tablosu FORCE ister (yoksa sahip aşar); politikası hiç olmayan RLS tablosunu sahibi olmayan uygulama rolü hiç
    göremez: hata vermeden boş sonuç (Postgres'te denendi). Bu durumda FORCE önerilmez, sahibi de kilitler. Tablo adı
    koddan gelirse ({t}) ad bilinmez: politika denetlenmez, FORCE sayıyla denetlenir.
    Kiracı modeli (issue #12): tek kiracılıda FORCE istenmez (RLS açılırsa uygulama rolüne politika yeter). Karar yazılıysa
    ve iki rol kuruluyorsa politikasız RLS tablosu hatadır: uygulama rolü o tabloyu hiç okuyamaz. Dönüş: (hatalar, uyarılar)."""
    out: list[Violation] = []
    errs: list[Violation] = []
    versions = {rel: text for rel, text in sorted(files.items())
                if glob_match("infra/*/migrations/versions/*.py", rel) and not rel.endswith("__init__.py")}
    versions.update(outside or {})   # paket dışı göç kökü (alembic.ini script_location)
    enabled: dict[str, str] = {}      # tablo -> RLS'yi açan göç
    disabled: set[str] = set()
    forced: set[str] = set()
    policies: set[str] = set()
    dynamic = {"enable": [], "force": 0, "policy": 0}
    unforced_later: set[str] = set()
    owner_only = {_table_key(m.group(1)) for text in versions.values() for m in OWNER_ONLY.finditer(text)}
    roles = roles or any(deploymap().app_role(_upgrade_sql(text)) for text in versions.values())   # yorum ve docstring'siz   # rolü göçle kuran proje
    for rel, text in versions.items():
        sql = _upgrade_sql(text)
        state: dict[str, str] = {}   # dosya içinde sıra bilinir: tablonun son ENABLE/DISABLE'ı
        force: dict[str, bool] = {}  # ve son FORCE/NO FORCE'u
        for m in ALTER_RLS.finditer(sql):
            key, clause = _table_key(m.group(1)), m.group(2).upper()
            for act in re.finditer(r"\b(ENABLE|DISABLE|(NO\s+)?FORCE)\s+ROW\s+LEVEL", clause):
                word = act.group(1).split()[0]
                if "{" in key:
                    if word == "ENABLE":
                        dynamic["enable"].append(rel)
                    elif word == "FORCE":
                        dynamic["force"] += 1
                elif word in ("ENABLE", "DISABLE"):
                    state[key] = word
                else:
                    force[key] = word == "FORCE"
        for key, word in state.items():   # dosyalar arası sıra bilinmez (alembic adları): son durumu DISABLE olan sayılmaz
            if word == "DISABLE":
                disabled.add(key)
            else:
                enabled[key] = rel
        for key, on in force.items():
            (forced if on else unforced_later).add(key)
        for m in POLICY_ON.finditer(sql):
            key = _table_key(m.group(1))
            if "{" in key:
                dynamic["policy"] += 1
            else:
                policies.add(key)
    by_file: dict[str, list[str]] = {}
    forced -= unforced_later   # bir göçte NO FORCE ile biten tablo FORCE'suz sayılır
    for t, rel in enabled.items():
        if t in disabled:
            continue
        by_file.setdefault(rel, []).append(t)
    for rel, tables in sorted(by_file.items()):
        bare = sorted(t for t in tables if t not in policies and t not in owner_only) if not dynamic["policy"] else []
        if bare and tenancy_choice and roles:
            errs.append(("MG", rel, f"uygulama bu tabloları okuyamaz: {', '.join(bare)} RLS açık, politikası yok ve uygulama "
                                    "sahibi olmayan rolle bağlanıyor (iki rol kurulu): hata vermeden boş sonuç. "
                                    + ("Tek kiracılı projede RLS'yi açma (koruma rol yetkileriyle) ya da uygulama rolüne politika yaz"
                                       if tenancy_choice == "single" else "Kiracı politikasını yaz (ENABLE + politika + FORCE)")
                                    + "; bilerek yalnız sahibin kullandığı tabloysa göçe '# rls-owner-only: <tablo> <gerekçe>' yaz"))
        elif bare:
            out.append(("MG", rel, f"RLS açılıyor ama politikası yok: {', '.join(bare)}. Sahibi olmayan uygulama rolü bu tabloda "
                                   "hiçbir satır görmez (hata vermeden). Uygulama rolüne politika yaz ya da RLS'yi açma; "
                                   "tek kiracılı projede koruma rol yetkileriyledir (uyarı)"))
        unforced = sorted(t for t in tables if t in policies and t not in forced) if not dynamic["force"] and tenancy_choice != "single" else []
        if unforced:
            out.append(("MG", rel, f"RLS politikalı tabloda FORCE ROW LEVEL SECURITY yok: {', '.join(unforced)}. "
                                   "FORCE olmadan tablo sahibi RLS'yi aşar (uyarı)"))
    if len(dynamic["enable"]) > dynamic["force"] and tenancy_choice != "single":
        out.append(("MG", dynamic["enable"][0], "RLS koddan gelen tablo adıyla açılıyor ({...}) ama aynı biçimde FORCE ROW LEVEL "
                                                "SECURITY yok: politikalı tabloda tablo sahibi RLS'yi aşar (uyarı)"))
    for rel, text in versions.items():
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "downgrade"), None)
        body = [b for b in (fn.body if fn else []) if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))]
        if fn is None or all(isinstance(b, ast.Pass) for b in body):
            out.append(("MG", rel, "downgrade yok ya da boş: göç geri alınabilmeli; geri alınamıyorsa nedenini "
                                   "raise NotImplementedError(\"...\") ile yaz (uyarı)"))
    if enabled and tenancy_choice is None:
        out.append(("MG", next(iter(enabled.values())), "göçler RLS açıyor ama kiracı modeli kararı yok: arch/decisions.yaml'a "
                                                        "{subject: tenancy, choice: single|multi} yaz; RLS kuralları ona göre "
                                                        "denetlenir (uyarı)"))
    return errs, out


ENGINE_CALLS = ("create_engine", "create_async_engine", "engine_from_config", "async_engine_from_config")


LOG_SETUP = {"basicConfig", "dictConfig", "fileConfig", "configure_logging"}
CLOCK_CALLS, ID_CALLS = {"now", "utcnow", "today"}, {"uuid4", "uuid1"}


def _leaf(n) -> tuple[str, str]:
    """Çağrı ya da başvuru adı ve sahibi: datetime.now -> (now, datetime); uuid4 -> (uuid4, "")."""
    if isinstance(n, ast.Attribute):
        owner = n.value
        return n.attr, owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", "")
    return getattr(n, "id", ""), ""


def core_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """CR (issue #14, uyarı): core'un küçük standartları atlanıyor. Ortam yalnız config'te (bootstrap ve main hariç)
    okunur; core/clock.py ya da core/ids.py varken başka yerde doğrudan saat ya da uuid4 çağrılmaz ve model varsayılanı
    olarak verilmez; bir süreç girişi varken kayıt hiç yapılandırılmamışsa uyarır. lib L1'dir, burada sayılmaz."""
    out: list[Violation] = []
    has_clock, has_ids = "core/clock.py" in files, "core/ids.py" in files
    env_reads = deploymap().env_reads
    logged = False
    for rel, text in sorted(files.items()):
        layer = layer_of(cfg, rel)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        logged = logged or any(_leaf(c.func)[0] in LOG_SETUP or _leaf(c.func) == ("configure", "structlog") for c in calls)
        if layer == "lib":
            continue
        if layer != "config" and rel not in ("bootstrap.py", "main.py") and env_reads(text):
            out.append(("CR", rel, "ortam değişkeni config dışında okunuyor; Settings'e alan ekle, bootstrap değeri verir (uyarı)"))
        refs = [c.func for c in calls] + [k.value for c in calls for k in c.keywords
                                          if k.arg in ("default", "default_factory", "onupdate")]   # model varsayılanı
        clock = next((r.lineno for r in refs if has_clock and rel != "core/clock.py" and _leaf(r)[0] in CLOCK_CALLS
                      and _leaf(r)[1] in ("datetime", "date")), None)
        ids = next((r.lineno for r in refs if has_ids and rel != "core/ids.py" and _leaf(r)[0] in ID_CALLS), None)
        if clock:
            out.append(("CR", rel, f"satır {clock}: doğrudan sistem saati; zamanı core.clock Clock'tan al (bootstrap verir) (uyarı)"))
        if ids:
            out.append(("CR", rel, f"satır {ids}: rastgele uuid; kimliği core.ids.new_id üretir (zaman sıralı) (uyarı)"))
    entry = next((f for f in ("bootstrap.py", "main.py") if f in files), None)
    if entry and not logged:
        out.append(("CR", entry, "kayıt hiç yapılandırılmıyor (düzey ve bağlam yok); bootstrap süreç başında bir kez "
                    "configure_logging çağırır. Paket yoksa: nightshift layout scaffold infra telemetry --kind telemetry (uyarı)"))
    return out


PLAIN_ERRORS = {"Exception", "BaseException", "RuntimeError", "ValueError", "OSError", "IOError", "ConnectionError",
                "TimeoutError", "PermissionError"}   # LookupError/KeyError değil: önbellek ıskası arıza sayılmaz
# Veri paketi işareti (içerik): depo, göç ya da işlem birimi taşıyan infra paketinde istemci şekli ve boy bakılmaz, CR
# bakılır. DATA_PKGS ise ad: yalnız scaffold'un türsüz açılışta hangi iskeleti seçeceğini söyler.
DATA_MARKERS = {"repos", "migrations", "engine.py", "uow.py"}
HELPER_MIN_STMTS = 3   # bundan kısa özel yardımcı tekrar sayılmaz


def client_roles(cfg: Cfg) -> dict[str, str]:
    """İstemci paketinin dosya rolleri (core.yaml client_shape.files)."""
    return (cfg.core.get("client_shape") or {}).get("files") or {}


def is_client(layer: str, kind: str | None, name: str) -> bool:
    """scaffold: açık --kind client ya da türsüz ve veri adı (store, database…) olmayan infra paketi."""
    return layer == "infra" and (kind == "client" or kind is None and name not in DATA_PKGS)


def _helper_key(fn: ast.AST) -> str | None:
    """Özel yardımcının ad bağımsız gövde özeti: parametre ve yerel adlar sıra numarasına çevrilir; self/cls düşer."""
    body = fn.body[1:] if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) else fn.body
    if sum(isinstance(s, ast.stmt) for b in body for s in ast.walk(b)) < HELPER_MIN_STMTS:
        return None
    if any(isinstance(n, ast.Attribute) and getattr(n.value, "id", None) == "self" for b in body for n in ast.walk(b)):
        return None   # nesnenin istemcisini kullanan metot ağ yapar: core'a taşınamaz
    args = [a.arg for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs if a.arg not in ("self", "cls")]
    local = args + [n.id for b in body for n in ast.walk(b) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    names = {v: f"v{i}" for i, v in enumerate(dict.fromkeys(local))}

    class Rename(ast.NodeTransformer):
        def visit_Name(self, n):
            return ast.Name(id=names.get(n.id, n.id), ctx=n.ctx)

    return f"{len(args)}:" + "".join(ast.dump(Rename().visit(copy.deepcopy(b))) for b in body)


def _runtime_text(tree: ast.Module) -> str:
    """if TYPE_CHECKING blokları çıkarılmış kaynak: yalnız tip için yapılan import çalışma anında yön kurmaz."""
    tree = copy.deepcopy(tree)

    class Drop(ast.NodeTransformer):
        def visit_If(self, n):
            t = n.test
            if getattr(t, "id", None) == "TYPE_CHECKING" or getattr(t, "attr", None) == "TYPE_CHECKING":
                return n.orelse or ast.Pass()
            return self.generic_visit(n)

    return ast.unparse(Drop().visit(tree))


def client_warnings(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """İstemci şekli (issue #13, uyarı). Veri paketi (profil şekli ya da depo/model taşıyan paket) ve süreç kurulumu
    dışındaki infra paketi core.yaml client_shape'e uyar: dosya başına tek rol ve paket içi yön (A4; eşlemeli yerleşimde
    bakılmaz), modül boyu (SZ). Sağlayıcı hatası core.errors ailesinden türer, Retry-After core.retry'den okunur (CR).
    Bütün infra'da aynı gövdeli özel yardımcı iki pakette yazılmışsa core'a taşınır (CR)."""
    shape = cfg.core.get("client_shape")
    if not shape:
        return []
    roles, order, limit = client_roles(cfg), list(shape.get("order") or []), int(shape["max_lines"])
    skip = set(cfg.shapes) | set(cfg.core.get("process_setup") or [])
    data = {r.split("/")[1] for r in files if r.startswith("infra/") and r.count("/") >= 2 and r.split("/")[2] in DATA_MARKERS}
    prefix = cfg.src.relative_to(cfg.project).as_posix()
    family = "class ProviderError" in files.get("core/errors.py", "")
    retry_users = {r.split("/")[1] for r, t in files.items() if r.startswith("infra/") and ("core.retry" in t or "core import retry" in t)}
    retry_hint = "" if "core/retry.py" in files else "; projede yok: nightshift layout scaffold infra <ad> yazar ya da şablondan kopyala"
    out: list[Violation] = []
    seen: dict[str, list[tuple[str, str, int]]] = {}
    pkgs: dict[str, set[str]] = {}
    am = archmap()
    for rel, text in sorted(files.items()):
        parts = rel.split("/")
        if parts[0] != "infra" or len(parts) < 3 or not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        pkg = parts[1]
        for fn in ast.walk(tree):   # özel yardımcı (modül fonksiyonu ya da metot): aynı gövde iki pakette
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("_") and not fn.name.startswith("__"):
                key = _helper_key(fn)
                if key:
                    seen.setdefault(key, []).append((pkg, rel, fn.lineno))
        if f"infra/{pkg}" in skip:
            continue
        name = "/".join(parts[2:])
        if pkg not in data:
            pkgs.setdefault(pkg, set()).add(name)
        if name in order and not cfg.mapped and pkg not in data:
            mine = [t for k, t in py_imports(cfg, rel, _runtime_text(tree)) if k == "int" and
                    (t == f"infra/{pkg}" or t.startswith(f"infra/{pkg}/"))]
            hit = {"__init__.py" if t == f"infra/{pkg}" else strip_ext(t.split("/")[2]) + ".py" for t in mine}
            later = [f for f in order[order.index(name) + 1:] if f in hit] + (["__init__.py"] if "__init__.py" in hit else [])
            if later:
                out.append(("A4", rel, f"paket içi yön ters: {name} {', '.join(later)} dosyasını import ediyor "
                                       f"(sıra: {' → '.join(order)}; paket kökü client'ı taşır) (uyarı)"))
        n = am.code_lines(text, tree)
        if n > limit and pkg not in data:
            out.append(("SZ", rel, f"{n} kod satırı (sınır {limit}): rolüne göre böl (hatalar errors, tipler types, "
                                   "yanıt çevirme parse, kimlik doğrulama credentials) (uyarı)"))
        if name != "verify.py":   # gelen webhook imza hatası sağlayıcı hatası değildir
            for c in tree.body:
                if isinstance(c, ast.ClassDef) and not c.name.startswith("_") and _bases(c) & PLAIN_ERRORS:
                    hint = "" if family else "; projede yok: standards/backend/template/src/core/errors.py'den ekle"
                    out.append(("CR", rel, f"{c.name}:{c.lineno} sağlayıcı hatası core.errors ailesinden türer (ProviderError, "
                                           f"RateLimited, Unavailable, Rejected, Misconfigured{hint}); feature tek kuralla karar verir (uyarı)"))
        if any(isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value.strip().lower() == "retry-after"
               for c in ast.walk(tree)) and pkg not in retry_users:
            out.append(("CR", rel, "Retry-After başlığı geçiyor ama paket core.retry kullanmıyor: retry_after(başlık, "
                                   f"clock.now()) sayı, tarih, negatif ve okunamayan değeri tek yerde çözer{retry_hint} (uyarı)"))
    if not cfg.mapped:
        for pkg, names in sorted(pkgs.items()):
            stray = sorted(f for f in names if f not in roles)
            if stray:
                out.append(("A4", f"infra/{pkg}", f"istemci paketinde şekil dışı dosya: {', '.join(stray)}; izinliler: "
                                                  f"{', '.join(roles)} (docs/backend/infra.md \"İstemci şekli\") (uyarı)"))
            for need in shape.get("required") or []:
                if need not in names:
                    out.append(("A4", f"infra/{pkg}", f"istemci paketinde zorunlu dosya yok: {need} (uyarı)"))
    for group in seen.values():
        if len({p for p, _, _ in group}) > 1:
            (_, rel, line), *rest = group
            out.append(("CR", rel, f"satır {line}: aynı gövdeli özel yardımcı şurada da var: "
                                   f"{', '.join(f'{prefix}/{r}:{ln}' for _, r, ln in rest)}; ortak teknik parçayı core'a taşı "
                                   "(Retry-After için core.retry) (uyarı)"))
    return out


def engine_warnings(files: dict[str, str]) -> list[Violation]:
    """DB: infra'da veritabanı motoru hide_parameters=True olmadan kuruluyor. SQLAlchemy hata metnine ve INFO kaydına
    SQL parametrelerini yazar: tekil anahtar çakışması e-posta gibi kişisel veriyi kayda taşır."""
    out: list[Violation] = []
    for rel, text in files.items():
        if not rel.startswith("infra/") or not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id if isinstance(n.func, ast.Name) else ""
            if name not in ENGINE_CALLS:
                continue
            kw = {k.arg: k.value for k in n.keywords}
            hidden = kw.get("hide_parameters")
            if isinstance(hidden, ast.Constant) and hidden.value is True:
                continue
            if hidden is not None or None not in kw:   # **seçenekler (açık anahtar yoksa): içeriği bilinmez, uyarılmaz
                out.append(("DB", rel, f"{name} hide_parameters=True olmadan: hata ve kayıt SQL parametrelerini (kişisel veri) "
                                       f"taşır, satır {n.lineno} (uyarı)"))
    return out


def code_only(text: str) -> str:
    """Python metninden yorumlar ve docstring'ler boşlukla silinir (satırlar ve konumlar korunur): içerik kuralı
    kuralı anlatan yorumu değil, kodu yakalar. Ayrıştırılamayan metin olduğu gibi döner."""
    import io
    import tokenize
    try:
        tree = ast.parse(text)
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (SyntaxError, tokenize.TokenError):
        return text
    doc_lines = {n.body[0].lineno for n in ast.walk(tree)
                 if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                 and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)
                 and isinstance(n.body[0].value.value, str)}
    lines = text.splitlines(keepends=True)
    for t in toks:
        if t.type == tokenize.COMMENT or (t.type == tokenize.STRING and t.start[0] in doc_lines):
            (l1, c1), (l2, c2) = t.start, t.end
            for ln in range(l1, l2 + 1):
                row = lines[ln - 1]
                body = row.rstrip("\r\n")
                a, b = (c1 if ln == l1 else 0), (c2 if ln == l2 else len(body))
                lines[ln - 1] = body[:a] + " " * (b - a) + body[b:] + row[len(body):]
    return "".join(lines)


def content_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    out: list[Violation] = []
    code = {rel: code_only(text) if rel.endswith(".py") else text for rel, text in files.items()}
    for rule in [*(cfg.core.get("content") or []), *(cfg.profile.get("content") or []), *thin_rules(cfg)]:
        for rel, text in code.items():
            if not glob_match(rule["glob"], rel):
                continue
            if rule.get("require") and not re.search(rule["require"], text):
                out.append(("C1", rel, rule["why"]))
            if rule.get("forbid") and re.search(rule["forbid"], text):
                out.append(("C1", rel, rule["why"]))
    return out


def _ann_names(node: ast.AST | None, plain: frozenset = frozenset(), typed_ok: bool = False) -> set[str] | None:
    """Tip notundaki adlar (None = not yok). Literal[...] içi ve düz değerli dict[...] atlanır; tırnaklı not çözülür.
    typed_ok: parametreli dict/Mapping[...] kabın kendisi ham sayılmaz, yalnız içindeki tipler bakılır (C2L)."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            node = ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return {node.value}
    out: set[str] = set()
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name):
            if n.value.id == "Literal":
                continue
            if n.value.id in ("dict", "Dict", "Mapping") and plain and (_ann_names(n.slice, plain, typed_ok) or set()) <= plain:
                continue  # dict[str, int] gibi sayım/özet: ham veri değil
            if typed_ok and n.value.id in ("dict", "Dict", "Mapping", "Sequence", "list", "tuple", "set", "frozenset", "Iterable"):
                stack.append(n.slice)
                continue  # Mapping[str, MeterRights]: kap tipli, içerik bakılır
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
            continue
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            out |= _ann_names(n, plain, typed_ok) or set()
        stack += list(ast.iter_child_nodes(n))
    return out - {"None"}


# Bağlantı açan çağrılar (MetaData(), text() gibi bildirimler değil)
CLIENT_CALL = re.compile(r"(Client|Pool|Redis|Session|Connection|Stripe|OpenAI|Anthropic)$|^(create_(async_)?engine|connect|from_url|(async_)?sessionmaker)$")


def _bases(cls: ast.ClassDef) -> set[str]:
    return set().union(*(_ann_names(b) or set() for b in cls.bases)) if cls.bases else set()


def _callables(tree: ast.AST, only_suffix: str | None = None):
    """Açık yüzey: (ad, fonksiyon, parametreler). Sınıf metotları ve (only_suffix yoksa) modül fonksiyonları."""
    for n in getattr(tree, "body", []):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_") and only_suffix is None:
            yield n.name, n, [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs]
        if not isinstance(n, ast.ClassDef) or n.name.startswith("_") or (only_suffix and not n.name.endswith(only_suffix)):
            continue
        if any(x.endswith(("Exception", "Error", "Enum")) for x in _bases(n)):
            continue
        for fn in n.body:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and not fn.name.startswith("_"):
                args = [a for a in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs] if a.arg not in ("self", "cls")]
                yield f"{n.name}.{fn.name}", fn, args


def contract_violations(cfg: Cfg, files: dict[str, str]) -> tuple[list[Violation], list[Violation]]:
    """C2 servis In alır Out döner; C3 şema yalnız In/Out; C4 depo model alır model döner; C5 feature'da port yok;
    C6 modül düzeyinde istemci ve global durum yok. Uyarı: HP tek kullanıcılı yardımcı, SZ büyüyen servis."""
    c = cfg.core.get("contract") or {}
    if not c:
        return [], []
    errors: list[Violation] = []
    warns: list[Violation] = []
    trees: dict[str, ast.AST] = {}
    for rel, text in files.items():
        try:
            trees[rel] = ast.parse(text)
        except SyntaxError:
            pass  # D0 ayrıca bildirir
    enums = {n.name for tr in trees.values() for n in ast.walk(tr) if isinstance(n, ast.ClassDef) and any(x.endswith("Enum") for x in _bases(n))}
    raw, boxes = set(c.get("raw") or []), set(c.get("containers") or [])
    scalars = frozenset(c.get("scalars") or []) | enums
    sch, svc, repo, hlp = (c.get(k) or {} for k in ("schema", "service", "repo", "helpers"))
    ctx = [*(svc.get("context") or []), *((cfg.profile.get("contract") or {}).get("context") or []), *(cfg.manifest.get("context") or [])]
    sdks = {k.split(".")[0] for k in cfg.confine}
    for rel, tree in sorted(trees.items()):
        text = files[rel]
        if rel.startswith(("features/", "infra/")):
            mine = set()
            for n in tree.body:
                if isinstance(n, ast.Import):
                    mine |= {(a.asname or a.name).split(".")[0] for a in n.names if a.name.split(".")[0] in sdks}
                elif isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in sdks and not n.level:
                    mine |= {a.asname or a.name for a in n.names}
            for n in tree.body:
                val = n.value if isinstance(n, (ast.Assign, ast.AnnAssign)) else None
                root = val.func if isinstance(val, ast.Call) else None
                leaf = getattr(root, "attr", getattr(root, "id", ""))
                while isinstance(root, ast.Attribute):
                    root = root.value
                if isinstance(root, ast.Name) and root.id in mine and CLIENT_CALL.search(leaf):
                    errors.append(("C6", rel, f"satır {n.lineno}: modül düzeyinde istemci kuruluyor; süreç ömürlü nesneyi bootstrap kurar, sınıf constructor'dan alır"))
            for n in ast.walk(tree):
                if isinstance(n, ast.Global):
                    errors.append(("C6", rel, f"satır {n.lineno}: global durum; nesneyi bootstrap kurar, constructor'dan verilir"))
                elif isinstance(n, ast.ClassDef) and "SingletonMeta" in _bases(n) | {getattr(k.value, "id", "") for k in n.keywords}:
                    errors.append(("C6", rel, f"{n.name}:{n.lineno} tekil (singleton) kalıbı; nesneyi bootstrap bir kez kurar"))
        if rel.startswith("features/"):
            for n in ast.walk(tree):
                if isinstance(n, ast.ClassDef) and "Protocol" in _bases(n):
                    errors.append(("C5", rel, f"{n.name}:{n.lineno} feature içinde port (Protocol) tanımlanmaz: port motorundur (lib/<ad>/ports.py), "
                                   "feature onu adapters.py'de uygular; feature içinde soyutlama açılmaz"))
        kinds = [k for k, r in (("schema", sch), ("service", svc), ("repo", repo), ("helpers", hlp)) if r and glob_match(r["glob"], rel)]
        if not kinds:
            continue
        kind = kinds[0]
        if kind == "schema":
            sfx = tuple(sch["suffixes"])
            for n in tree.body:
                if isinstance(n, ast.ClassDef) and not n.name.startswith("_") and not n.name.endswith(sfx) and n.name not in enums:
                    errors.append(("C3", rel, f"{n.name}:{n.lineno} şema sınıfı {' ya da '.join('*' + s for s in sfx)} olmalı (girdi ya da çıktı; ara nesne yok)"))
        elif kind == "service":
            code = svc.get("count") == "code"
            lines = archmap().code_lines(text, tree) if code else text.count("\n")
            if svc.get("max_lines") and lines > svc["max_lines"]:
                warns.append(("SZ", rel, f"{lines} {'kod satırı' if code else 'satır'} (sınır {svc['max_lines']}): saf kararı lib'e taşı, "
                              "dış çağrılı uzun metodu loading.py/saving.py'ye böl ya da kavrama göre alt paket aç; kardeş dosya açma (uyarı)"))
            for name, fn, args in _callables(tree):
                at = f"{name}:{fn.lineno}"
                ret = _ann_names(fn.returns, scalars)
                if ret is None:
                    errors.append(("C2", rel, f"{at} dönüş tipi yazılmamış (servis *Out, düz değer ya da None döner)"))
                else:
                    bad = sorted(n for n in ret if n not in scalars and n not in boxes and not n.endswith("Out"))
                    if bad:
                        errors.append(("C2", rel, f"{at} {', '.join(bad)} dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)"))
                plain = 0
                for a in args:
                    names = _ann_names(a.annotation, scalars)
                    if names is None:
                        errors.append(("C2", rel, f"{at} '{a.arg}' parametresinin tipi yazılmamış"))
                        continue
                    bad = sorted(n for n in names if n not in scalars and n not in boxes and not n.endswith("In")
                                 and not any(glob_match(g, n) for g in ctx))
                    if bad:
                        errors.append(("C2", rel, f"{at} '{a.arg}': {', '.join(bad)} alıyor: servis girdisi *In nesnesidir (ya da düz kimlik, bağlam)"))
                    elif names <= scalars | boxes:
                        plain += 1
                if fn.args.vararg or fn.args.kwarg:
                    errors.append(("C2", rel, f"{at} *args/**kwargs alıyor: girdi bir *In nesnesinde adlandırılır"))
                if plain > svc.get("max_scalars", 99):
                    errors.append(("C2", rel, f"{at} {plain} düz değer alıyor (en çok {svc['max_scalars']}): bunları bir *In nesnesinde topla"))
        elif kind == "repo":
            for name, fn, args in _callables(tree, repo["class_suffix"]):
                at = f"{name}:{fn.lineno}"
                notes = [_ann_names(fn.returns, scalars), *(_ann_names(a.annotation, scalars) for a in args)]
                if any(n is None for n in notes):
                    errors.append(("C4", rel, f"{at} tipleri eksik (depo imzası tam yazılır: model alır, model döner)"))
                    continue
                bad = sorted(set().union(*notes) & raw)
                if bad or fn.args.kwarg or fn.args.vararg:
                    errors.append(("C4", rel, f"{at} {', '.join(bad) or '**kwargs'} kullanıyor: depo dict değil model alır ve model döner"))
                elif any(fn.name == w or fn.name.startswith(w + "_") for w in repo.get("writes") or []):
                    if len(args) != 1 or not (notes[1] - scalars - boxes):
                        errors.append(("C4", rel, f"{at} yazma metodu tek bir model alır (servis modeli kurar, depo yalnız kaydeder)"))
        elif kind == "helpers":
            pkg = rel.rsplit("/", 1)[0] + "/"
            others = [t for r, t in files.items() if r.startswith(pkg) and r != rel and not r.endswith("__init__.py")]
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"):
                    users = sum(1 for t in others if re.search(rf"\b{re.escape(n.name)}\b", t))
                    if users < hlp.get("min_users", 2):
                        warns.append(("HP", rel, f"{n.name}: {users} kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)"))
    return errors, warns


def lib_violations(cfg: Cfg, idx) -> tuple[list[Violation], list[Violation]]:
    """lib katmanı: L1 somut I/O, L2 dış paket, L4 motor katmanı (hata); LY iç döngü, LT tip yolu, SZ boyut, C2L açık imza (uyarı).
    L3 ve LK import_violations içindedir."""
    r = cfg.core.get("lib_rules")
    if not r:
        return [], []
    lm, am = libmap(), archmap()
    errors: list[Violation] = []
    warns: list[Violation] = []
    c = cfg.core.get("contract") or {}
    raw = set(c.get("raw") or [])
    scalars = frozenset(c.get("scalars") or [])
    limit = int(r.get("max_lines") or 400)
    for pkg in lm.packages(idx):
        for m in lm._mods(idx, pkg):
            for qual, kind, line in lm.impurities(cfg, m):
                errors.append(("L1", m.rel, f"{qual}:{line} ({kind}): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al "
                               "(gerekçeli istisna: architecture.yaml exceptions)"))
            for top, line in lm.foreign(cfg, m):
                errors.append(("L2", m.rel, f"{top}:{line}: lib'in izin listesinde değil; saf bir paketse architecture.yaml "
                               "lib.external'a gerekçesiyle ekle, değilse kullanımı feature ya da infra'ya taşı"))
            n = am.code_lines(m.text, m.tree)
            if n > limit:
                warns.append(("SZ", m.rel, f"{n} kod satırı (sınır {limit}): konu modülüne ya da aşamaya böl (uyarı)"))
        for rel, target, why in lm.layering(idx, am, pkg):
            errors.append(("L4", rel, f"{target}: {why}"))
        for container, path in lm.cycles(idx, am, pkg):
            first = idx.by_path.get(f"{container}/{path[0]}")
            warns.append(("LY", first.rel if first else container, f"döngü ({container}): {' → '.join(path)}; ortak kısım alta (köke) "
                          "iner, bağımlılık tek yönde olmalı (uyarı)"))
        root = idx.by_path.get(pkg)
        for name in (root.all or []) if root else []:
            path, sym = idx.resolve(pkg, name)
            mod = idx.by_path.get(path)
            node = (mod.classes.get(sym) or mod.funcs.get(sym)) if mod and sym else None
            if node is None:
                continue
            fns = [(name, node, [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs])] \
                if not isinstance(node, ast.ClassDef) else [
                    (f"{name}.{f.name}", f, [a for a in [*f.args.posonlyargs, *f.args.args, *f.args.kwonlyargs] if a.arg not in ("self", "cls")])
                    for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and not f.name.startswith("_")
                    and not any("validator" in ast.unparse(d) or "computed_field" in ast.unparse(d) for d in f.decorator_list)]
            if isinstance(node, ast.ClassDef) and any(x.endswith(("Exception", "Error", "Enum")) for x in _bases(node)):
                continue
            for fname, fn, args in fns:
                bad = []
                for label, ann in [*((a.arg, a.annotation) for a in args), ("dönüş", fn.returns)]:
                    names = _ann_names(ann, scalars, typed_ok=True)
                    if names is None:
                        bad.append(f"{label} tipsiz")
                    elif names & raw:
                        bad.append(f"{label}: {', '.join(sorted(names & raw))}")
                if bad:
                    warns.append(("C2L", mod.rel, f"{fname}:{fn.lineno} açık imza tipli olmalı ({'; '.join(bad)}): lib tipi kullan (uyarı)"))
    for x in lm.crossings(idx, am):
        names = ", ".join(x["names"][:6]) + (" …" if len(x["names"]) > 6 else "")
        if x["kind"] == "interface":
            msg = f"{x['lib']} tipi interface'e ulaşıyor ({names}, {x['via']} üzerinden): dış sözleşme feature'ın *Out'udur (uyarı)"
        elif x["kind"] == "reexport":
            msg = f"{x['lib']} tiplerini yeniden dışa açıyor ({names}): kanonik yol lib'in paket köküdür; kullananlar oradan alır (uyarı)"
        else:
            msg = f"{x['lib']} tipleri {x['via']} üzerinden alınıyor ({names}): kanonik yol from app.{x['lib'].replace('/', '.')} import ... (uyarı)"
        warns.append(("LT", x["rel"], msg))
    return errors, warns


def package_violations(cfg: Cfg, files: dict[str, str]) -> list[Violation]:
    """Paket __init__.py: ilk satır amaç, __all__ dışa açık yüzey (çapa bunları okur)."""
    rule = cfg.core.get("package_init") or {}
    out: list[Violation] = []
    for rel, text in files.items():
        parts = rel.split("/")
        if len(parts) != 3 or parts[2] != "__init__.py" or parts[0] not in (rule.get("layers") or []):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            out.append(("D0", rel, f"sözdizimi hatası: {exc.msg}"))
            continue
        doc = (ast.get_docstring(tree) or "").strip()
        if rule.get("docstring") and (not doc or doc.startswith("<amaç")):
            out.append(("D1", rel, "paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)"))
        if rule.get("all") and not any(
                isinstance(n, (ast.Assign, ast.AnnAssign)) and any(
                    isinstance(x, ast.Name) and x.id == "__all__" for x in (n.targets if isinstance(n, ast.Assign) else [n.target]))
                for n in tree.body):
            out.append(("D2", rel, "dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)"))
    return out


# ── Denetim ──────────────────────────────────────────────────────────────────────────────────
def norm(v: Violation) -> Violation:
    """Taban listesi anahtarı (archmap.baseline_key: kapanıştaki büyüme denetimi de aynı anahtarı kullanır)."""
    return archmap().baseline_key(v)


def raw_check(project: Path) -> tuple[Cfg, list[Violation], list[Violation]]:
    cfg = load(project)
    rels = list_files(cfg)
    placement = placement_violations(cfg, rels)
    warns = [v for v in placement if v[2].endswith("(uyarı)")]
    errors = [v for v in placement if v not in warns]
    files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in rels}
    e2, w2 = import_violations(cfg, files)
    if cfg.mapped:
        moved = sum(1 for r in rels if cfg.real(r) != r)
        loose = sum(1 for r in rels if cfg.real(r) == r and layer_of(cfg, r) is None and "/" in r)
        w2 = w2 + [("UY", MANIFEST, f"eşlemeli yerleşim: {moved} dosya standart dışı konumda, {loose} dosya eşlenmemiş (uyarı)")]
        w2 += [("UY", MANIFEST, f"{c} (uyarı)") for c in cfg.clashes]
    errors += e2 + content_violations(cfg, files)
    if cfg.ts:
        ui = ui_project(cfg)
        errors += ui.violations()
        warns = warns + ui.warnings()
    else:
        errors += package_violations(cfg, files) + unit_violations(cfg, files)
        ce, cw = contract_violations(cfg, files)
        errors += ce
        ten, ten_bad = tenancy(cfg.project)
        me, mw = migration_warnings(files, outside_migrations(cfg), ten, deploymap().roles_defined(cfg.project))
        errors += me
        w2 = w2 + cw + mw + engine_warnings(files) + core_warnings(cfg, files) + client_warnings(cfg, files) + resource_warnings(cfg, files) + ([("MG", "arch/decisions.yaml", f"{ten_bad} (uyarı)")] if ten_bad else [])
        am = archmap()
        proj = am.Project(cfg, rels)
        errors += proj.contradictions() + am.owns_violations(cfg, proj.idx)
        le, lw = lib_violations(cfg, proj.idx)
        errors += le
        w2 = w2 + lw
        w2 = w2 + am.flow_file_warnings(proj.flows) + am.flow_place_warnings(proj)
        cy = (cfg.core.get("contract") or {}).get("cycles")
        for feat in cfg.inventory.get("features", []) if cy else []:   # CY: feature içindeki servisler döngü kurmaz
            for path in am.service_cycles(proj.idx, feat):
                short = " → ".join(r[len(f"features/{feat}/"):] for r in path)
                w2.append(("CY", path[0], f"servis döngüsü: {short}; bağımlılık tek yönde olmalı (uyarı)"))
        # uyarı: türetilmiş dosyalar görev dallarında yazılmaz (birleşmede çakışır). İş worktree'sinde bayatlık (AR) uyarı
        # değildir: kapanış ana dalda yeniler; her test raporunda aynı satırı tekrarlamak gerçek uyarıları gölgeler.
        in_wt = work_worktree(cfg)
        w2 = w2 + [w for w in archfacts().drift(proj, am) if not (in_wt and w[0] == "AR")]
    return cfg, errors, warns + w2


def test_tree_warnings(cfg: Cfg) -> list[Violation]:
    """Aynalı test ağacında aynı adlı dosyalar (test_service.py) olur; pytest ancak her klasörde __init__.py varsa toplar."""
    root = cfg.project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
    out: list[Violation] = []
    if not root.is_dir():
        return out
    for d in sorted({p.parent for p in root.rglob("test_*.py") if "__pycache__" not in p.parts}):
        for q in [d, *d.parents]:
            if q == root.parent:
                break
            if not (q / "__init__.py").exists():
                out.append(("T1", q.relative_to(cfg.project).as_posix(), "__init__.py yok: aynı adlı test dosyaları pytest'te çakışır (uyarı)"))
    return sorted(set(out))


def main_checkout(cfg: Cfg) -> Path | None:
    """İş worktree'sindeyse ana checkout'taki aynı proje klasörü; değilse None."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    lines = proc.stdout.split("\n")
    if proc.returncode != 0 or len(lines) < 2:
        return None
    main, here = Path(lines[0]).parent, Path(lines[1])
    if main.resolve() == here.resolve():
        return None
    return main / cfg.project.resolve().relative_to(here.resolve())


def work_worktree(cfg: Cfg) -> bool:
    """nightshift'in iş worktree'si mi (<proje>-wt/W-xxxx)? Kullanıcının kendi worktree'si, submodule ya da ayrı git
    dizinli klon değildir: oralarda türetilen dosyalar yazılır ve bayatlık uyarılır."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    return proc.returncode == 0 and re.search(r"-wt/W-\d{4}$", proc.stdout.strip()) is not None and main_checkout(cfg) is not None


def main_tests_run(cfg: Cfg) -> str | None:
    """tests.run ortam ayarıdır (yorumlayıcı, veritabanı adresi), kod değil: insan onu ana dizinde düzeltir ve açık işin
    eski dalı da bugünkü komutla koşar (kapı komutlarının sahiplik dosyasından gelmesi gibi)."""
    root = main_checkout(cfg)
    if not root:
        return None
    try:
        man = NIGHTSHIFT.parse_yaml((root / MANIFEST).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return None
    run = (man.get("tests") or {}).get("run") if isinstance(man, dict) else None
    return str(run) if run else None


def main_baseline(cfg: Cfg) -> set[Violation]:
    """İş worktree'sindeyken ana checkout'un taban listesi de geçerlidir: tabanı büyütmek insan kararıdır ve ana
    dizinde verilir; iş dalındaki eski kopya onu görmezden gelmesin. Yazar ana dizine yazamaz (guard)."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
                          cwd=cfg.project, capture_output=True, text=True)
    lines = proc.stdout.split("\n")
    if proc.returncode != 0 or len(lines) < 2:
        return set()
    main, here = Path(lines[0]).parent, Path(lines[1])
    if main.resolve() == here.resolve():
        return set()
    path = main / cfg.project.resolve().relative_to(here.resolve()) / archmap().BASELINE
    try:
        return {norm(tuple(x)) for x in json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return set()


def check(project: Path) -> tuple[list[Violation], list[Violation]]:
    """Taban listesindeki (bilinen, eski) ihlaller düşülür; yenileri hata."""
    check.hidden = 0   # taban listesinin gizlediği, hâlâ duran eski hata sayısı (özet satırı için)
    cfg, errors, warns = raw_check(project)
    d_errors, d_warns = deploymap().check(cfg.project, cfg.manifest.get("deploy"), str(cfg.manifest.get("profile") or "") == "sql")  # taban listesine girmez: blok bir tercihtir
    check.deploy_codes = {r for r, _, _ in d_errors}
    if cfg.ts:
        return errors + d_errors, warns + d_warns
    warns += test_tree_warnings(cfg)
    base = {norm(x) for x in archmap().load_baseline(cfg)} | main_baseline(cfg)
    if base:
        now = {norm(e) for e in errors}
        check.hidden = len(base & now)
        errors = [e for e in errors if norm(e) not in base]
        gone = len(base - now)
        if gone:
            warns.append(("BL", archmap().BASELINE, f"{gone} eski ihlal düzelmiş: nightshift layout baseline ile listeyi küçült (uyarı)"))
    return errors + d_errors, warns + d_warns


def baseline(project: Path, accept_growth: bool) -> str:
    cfg, errors, _ = raw_check(project)
    if cfg.ts:
        raise LayoutError("taban listesi yalnız backend için")
    am = archmap()
    old = {norm(x) for x in am.load_baseline(cfg)}
    now = {norm(e) for e in errors}
    grown = now - old
    if old and grown and not accept_growth:
        raise LayoutError(f"taban listesi yalnız küçülür; {len(grown)} yeni ihlal var (önce düzelt). Büyütmek insan kararıdır: --accept-growth")
    path = am.write_baseline(cfg, sorted(now))
    return f"{path.relative_to(cfg.project)}: {len(now)} ihlal (önce {len(old)})"


def baseline_list(project: Path, details: bool = False) -> list[str]:
    """Taban listesini yazmadan gösterir: check'in saymadığı eski hatalar nerede toplanıyor."""
    cfg = load(project)
    base = sorted(archmap().load_baseline(cfg))
    if not base:
        return ["taban listesi boş"]
    out = [f"{archmap().BASELINE}: {len(base)} eski hata (check bunları saymaz; düzeldikçe liste küçülür)"]
    rules: dict[str, int] = {}
    pkgs: dict[str, int] = {}
    for rule, path, _ in base:
        rules[rule] = rules.get(rule, 0) + 1
        key = "/".join(path.split("/")[:2]) if "/" in path else path
        pkgs[key] = pkgs.get(key, 0) + 1
    out.append("  kural: " + ", ".join(f"{r} {n}" for r, n in sorted(rules.items(), key=lambda x: (-x[1], x[0]))))
    out.append("  paket:")
    out += [f"    {k:32} {n}" for k, n in sorted(pkgs.items(), key=lambda x: (-x[1], x[0]))]
    if details:
        out.append("  kayıtlar:")
        out += [f"    [{r}] {repo_path(cfg, cfg.show(p))}: {cfg.show(m)}" for r, p, m in base]
    return out


def path_problems(project: Path, abs_path: Path) -> list[str]:
    """Tek bir (henüz var olmayabilen) dosya yolunun yerleşim ve ad kuralları; guard_scope kullanır."""
    cfg = load(project)
    try:
        top = abs_path.relative_to(cfg.project).as_posix()
    except ValueError:
        top = ""
    dm = deploymap()
    if top.startswith(dm.ROOT + "/"):   # dağıtım dosyası: deploy standardının kapalı yerleşimi
        block = cfg.manifest.get("deploy")
        try:
            spec = dm.parse_spec(block) if block is not None else None
        except ValueError as exc:
            return [f"[P9] deploy bloğu geçersiz: {exc}"]
        return [f"[{c}] {top}: {m}" for c, m in dm.classify(top, spec)]
    try:
        rel = abs_path.relative_to(cfg.src).as_posix()
    except ValueError:
        return []
    if not rel.endswith(cfg.exts):
        return []
    if cfg.mapped:  # yeni dosya projenin kendi düzenine (map) uymalı
        logical = cfg.view.logical(rel)
        if logical is None:
            return []
        if logical == rel and layer_of(cfg, rel) is None:
            return [f"[A1] {rel}: architecture.yaml map'indeki hiçbir kalıba uymuyor; projenin kendi düzeninde bir yere koy"]
        rel = logical
    found = placement_violations(cfg, [rel], whole=False)
    if found and abs_path.exists():   # tabandaki (kabul edilmiş) eski ihlalin dosyası düzenlenebilir; yeni yanlış yer yine kapalı
        base = {(str(b[0]), str(b[1])) for b in archmap().load_baseline(cfg)}
        found = [v for v in found if not any(r == v[0] and (bp == v[1] or bp.endswith("/" + v[1]) or v[1].endswith("/" + bp)) for r, bp in base)]
    return [f"[{r}] {m}" for r, _, m in found]


# ── Scaffold ─────────────────────────────────────────────────────────────────────────────────
def camel(name: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"[_-]", name))


PURPOSE = "<amaç: bu paket ne yapar, tek cümle>"
FLOWS_TEMPLATE = """\
# Bu feature'ın akışları (niyet). Kod yazılmadan önce doldurulur; nightshift layout verify kodla karşılaştırır.
# Feature başına tek klasör; dosya adı koddaki alt paketi izler: düz feature arch/flows/<feature>/<feature>.yaml,
# alt paket <feature>/<kavram>/ ise <kavram>.yaml, iç içe <feature>/<kavram>/<alt>/ ise <kavram>.<alt>.yaml (alt klasör yok).
# Bir dosyada en çok 12 akış. Kimlik = feature.dosya adı.ad (ör. billing.catalog.admin.create_plan ->
# arch/flows/billing/catalog.admin.yaml#create_plan). Ad noktasızdır. Okumak için: nightshift layout flow <kimlik>.
# <ad>:
#   entry: POST /yol              # ya da: cli <ad> | job <ad> | schedule <ad> | ws <ad>
#   service: Sınıf.metot
#   steps:                        # sırayla; uses: infra|lib|features/<paket>[:veri]
#     - {do: "e-postayı ara", uses: "infra/store:users"}
#   outcomes:                     # ok zorunlu; diğer dallar error kodu ya da (sessiz dal) returns taşır; her dalın testi var
#     ok:     {returns: Out, writes: [users], test: test_x_ok}
#     taken:  {error: email_taken, test: test_x_taken}
"""


RLS_TEMPLATE = (STANDARDS / "backend" / "profiles" / "sql" / "rls.py").read_text(encoding="utf-8")   # iskelet infra/database/rls.py


def templates(cfg: Cfg, layer: str, kind: str, name: str, traits: tuple[str, ...] = ()) -> dict[str, str]:
    N, C = name, camel(name)
    optional = [f[:-3] for f in client_roles(cfg) if f not in ("__init__.py", "client.py")]
    if traits and not is_client(layer, kind, name):
        raise LayoutError("--traits yalnız infra istemci paketinde" + (" (veri adı: --kind client ver)" if layer == "infra" and kind is None else ""))
    if set(traits) - set(optional):
        raise LayoutError(f"bilinmeyen özellik: {', '.join(sorted(set(traits) - set(optional)))} (olanlar: {', '.join(optional)})")
    if cfg.std == "backend" and layer == "infra" and kind == "telemetry":   # kayıt yapılandırması (issue #14)
        base = STANDARDS / "backend" / "kinds" / "telemetry"
        return {f.name: f.read_text(encoding="utf-8") for f in sorted(base.glob("*.py"))}
    if cfg.std == "backend" and layer == "interface":  # yüzey adları kapalı; şablon standards/backend/surfaces/<ad>/
        base = STANDARDS / "backend" / "surfaces" / name
        if not base.is_dir():
            raise LayoutError(f"yüzey yok: {name} (olanlar: {', '.join(sorted(d.name for d in base.parent.iterdir() if d.is_dir()))})")
        return {f.relative_to(base).as_posix(): f.read_text(encoding="utf-8")
                for f in sorted(base.rglob("*.py")) if "__pycache__" not in f.parts}
    if cfg.std == "backend":
        table = {
            ("features", "flat"): {
                "__init__.py": f'"""{PURPOSE}"""\nfrom .service import {C}Service\n\n__all__ = ["{C}Service"]\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    not_found = \"{N}_not_found\"\n",
                "schema.py": f"from pydantic import BaseModel\n\n\nclass {C}In(BaseModel):\n    pass\n\n\nclass {C}Out(BaseModel):\n    id: str\n",
                "service.py": f"class {C}Service:\n    \"\"\"Açık metot *In alır, *Out döner. Akış tek metotta: yükle, karar ver, modeli kur, depoya ver, Out dön.\"\"\"\n",
            },
            ("features", "engine"): {
                "__init__.py": f'"""{PURPOSE}"""\n__all__: list[str] = []\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    unavailable = \"{N}_unavailable\"\n",
                "wiring.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Deps:\n    \"\"\"Süreç ömürlü istemciler (bootstrap kurar).\"\"\"\n",
                "adapters.py": "# Motor portlarının gerçek uygulamaları\n",
                f"{N}/__init__.py": "",
                f"{N}/service.py": f"class {C}Service:\n    \"\"\"kilit, UoW-1 yükle, motor, UoW-2 kaydet: akış bu metotta görünür.\"\"\"\n",
                f"{N}/schema.py": "from pydantic import BaseModel\n",
            },
            ("lib", "engine"): {
                "__init__.py": f'"""{PURPOSE}"""\nfrom .config import {C}Config\nfrom .engine import {C}Engine\n\n__all__ = ["{C}Config", "{C}Engine"]\n',
                "engine.py": f"class {C}Engine:\n    \"\"\"Cephe: tek orkestratör; aşamaları (alt paketler) kapılarından sırayla çağırır. Durumsuz: çağrının verisi alanda "
                             f"saklanmaz.\n    Süreç ömürlü bağımlılıklar (LLM, saat, config) kurucudan, işe özgü port (ilerleme) metot argümanından gelir.\"\"\"\n",
                "ports.py": "from typing import Protocol\n\n# Yalnız çalışmanın ortasındaki dış iş için (LLM, arama, ilerleme, saat). Önceden yüklenebilen veri argümanla gelir.\n",
                "config.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Config:\n    pass\n",
                "types.py": "from pydantic import BaseModel\n",
                "testing.py": "# Port test çiftleri (FixedClock gibi). Yalnız testler kullanır: üretim kodu import etmez, __all__'da yer almaz (LK).\n",
            },
            ("lib", "pure"): {
                "__init__.py": f'"""{PURPOSE} (saf kurallar, I/O yok)"""\n# Konu başına bir modül (refunds.py, windows.py…); ortak tipler types.py. Port, alt paket, saat, rastgelelik yok.\n__all__: list[str] = []\n',
                "types.py": "from pydantic import BaseModel\n",
            },
            ("infra", "client"): {   # şekil core.yaml client_shape; --traits rol dosyalarını açar (issue #13)
                "__init__.py": f'"""{PURPOSE}"""\nfrom .client import {C}Client\n\n__all__ = ["{C}Client"]\n',
                "client.py": (f"class {C}Client:\n    \"\"\"İş kuralı yok: yalnız dış sisteme açılan istemci; sağlayıcı ucu başına bir metot.\n"
                              "    Hata: sağlayıcı yanıtı core.errors ailesine çevrilir (RateLimited, Unavailable, Rejected, Misconfigured);\n"
                              "    hız sınırında RateLimited(PROVIDER, retry_after=retry_after(başlık, clock.now())) (core.retry).\n"
                              "    SDK istemcisi kurucuda kurulur (SDK yalnız infra'da import edilir, B4); ayar ve saat kurucudan\n"
                              "    gelir, bootstrap bu sınıfı bir kez kurar (C6).\"\"\"\n\n"
                              f"    PROVIDER = \"{N}\"\n"),
                **{f: f'"""{role[0].upper()}{role[1:]}."""\n' for f, role in client_roles(cfg).items()
                   if f[:-3] in traits},
            },
            ("infra", "database"): {   # sql profili: bağlantı, oturum (unit of work), tablo tabanı, modeller, depolar, göçler
                "__init__.py": '"""İlişkisel veritabanı: bağlantı, işlem sınırı, tablo tabanı, modeller ve depolar."""\nfrom .engine import make_engine\nfrom .rls import rls_problems\nfrom .uow import UnitOfWork\n\n__all__ = ["UnitOfWork", "make_engine", "rls_problems"]\n',
                "rls.py": RLS_TEMPLATE,
                "engine.py": ("from sqlalchemy import Engine, create_engine\n\n\ndef make_engine(url: str, **options) -> Engine:\n"
                              "    \"\"\"Veritabanı bağlantısı (URL ortamdan gelir); iş kuralı yok.\n"
                              "    hide_parameters: SQL parametreleri (e-posta gibi kişisel veri) hata metnine ve kayda yazılmaz.\n"
                              "    pool_pre_ping: kopmuş bağlantı havuzdan verilmeden önce yenilenir.\n"
                              "    Sürücüye özgü bağlantı zaman aşımı options ile verilir (psycopg: connect_args={\"connect_timeout\": 5}).\"\"\"\n"
                              "    return create_engine(url, hide_parameters=True, pool_pre_ping=True, **options)\n"),
                "uow.py": ("from typing import Self\n\nfrom sqlalchemy import event, text\n\n\nclass UnitOfWork:\n"
                           "    \"\"\"Tek işlem sınırı: depolar aynı oturumu paylaşır, commit burada.\n"
                           "    Her depo alanı tipiyle kurulur (self.users: UsersRepo = UsersRepo(self.session)); akış analizi\n"
                           "    `with UnitOfWork(...) as uow: uow.users.find(...)` çağrısını bu tiplerden çözer. Tipsiz alan akışta görünmez.\n"
                           "    Kiracı her transaction başında set_config(..., true) ile kurulur: transaction bitince düşer, havuzdaki\n"
                           "    bağlantıyla sonraki isteğe sızmaz (oturum düzeyi SET sızar; nightshift layout check C1 yasaklar).\"\"\"\n\n"
                           "    def __init__(self, session_factory, tenant_id: str | None = None) -> None:\n"
                           "        self._factory = session_factory\n        self._tenant = tenant_id\n\n"
                           "    def __enter__(self) -> Self:\n        self.session = self._factory()\n"
                           "        event.listen(self.session, \"after_begin\", self._scope)\n"
                           "        # self.users: UsersRepo = UsersRepo(self.session)\n        return self\n\n"
                           "    def _scope(self, session, transaction, connection) -> None:\n"
                           "        connection.execute(text(\"select set_config('app.tenant_id', :t, true)\"), {\"t\": self._tenant or \"\"})\n\n"
                           "    def __exit__(self, *exc) -> None:\n        if exc[0] is not None:\n            self.session.rollback()\n"
                           "        self.session.close()\n\n"
                           "    def commit(self) -> None:\n        self.session.commit()\n"),
                "base.py": "# Tablo tabanı (declarative base) ve ortak sütunlar\n",
                "models/__init__.py": "",
                "repos/__init__.py": "",
                "migrations/__init__.py": "",
            },
            ("infra", "store"): {
                "__init__.py": '"""Tek belge deposu: bağlantı, indeks kaydı, kiracı tabanı."""\nfrom .client import StoreClient\nfrom .tenant import TenantRepo\n\n__all__ = ["StoreClient", "TenantRepo"]\n',
                "client.py": "class StoreClient:\n    \"\"\"Veritabanı bağlantısı; iş kuralı yok.\"\"\"\n",
                "indexes.py": "# Bütün indeksler burada tek kayıttır (göç yerine)\nINDEXES: dict[str, list[dict]] = {}\n",
                "tenant.py": "class TenantRepo:\n    \"\"\"Her sorguya kiracı anahtarını zorlayan taban sınıf. Depo model alır, model döner (collections/).\"\"\"\n",
                "collections/__init__.py": "",
                "repos/__init__.py": "",
            },
        }
    else:
        table = {
            ("widgets", "widget"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "View.tsx": f"export default function {C}(props: Record<string, unknown>) {{\n  return <section data-widget=\"{N}\" {{...props}} />\n}}\n",
            },
            ("widgets", "data"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "api.ts": "// Bu widget'ın backend çağrıları; yalnız shared/api yardımcıları. Her çağrı states.yaml calls'ta bildirilir.\nimport { get } from '@/shared/api'\n\nexport const load = () => get<unknown>('/TODO')\n",
                "labels.ts": "// Kullanıcıya görünen metinler; hata kodları anahtar olarak burada karşılanır.\nexport const labels: Record<string, string> = {\n  error: 'Bir şeyler ters gitti',\n}\n",
                "states.yaml": (
                    "# Widget sözleşmesi: çağırdığı uçlar, gösterdiği hâller, karşıladığı hata kodları. Her madde bir teste bağlı.\n"
                    "calls:\n"
                    "  load:\n"
                    "    endpoint: GET /TODO        # backend akışının entry'si (nightshift layout anchor backend'de görünür)\n"
                    "    errors: {}                 # backend bu uç için kod bildiriyorsa: <kod>: {label: <labels.ts anahtarı>, test: \"<test başlığı>\"}\n"
                    "states:\n"
                    "  loading: {test: TODO}\n"
                    "  ok:      {test: TODO}\n"
                    "  error:   {test: TODO}\n"),
                "View.tsx": f"import {{ useLoad }} from '@/shared/hooks/useLoad'\nimport {{ errorText }} from '@/shared/api'\nimport {{ load }} from './api'\nimport {{ labels }} from './labels'\n\nexport default function {C}() {{\n  const res = useLoad(load, [])\n  if (res.state === 'loading') return <section data-widget=\"{N}\" aria-busy=\"true\" />\n  if (res.state === 'error') return <section data-widget=\"{N}\" role=\"alert\">{{errorText(res.error, labels)}}</section>\n  return <section data-widget=\"{N}\">{{JSON.stringify(res.data)}}</section>\n}}\n",
            },
            ("templates", "template"): {
                "meta.ts": "import { defineTemplate } from '@/shared/page'\n\nexport default defineTemplate({ slots: ['main'] })\n",
                "Template.tsx": f"import type {{ ReactNode }} from 'react'\n\nexport default function {C}({{ slots }}: {{ slots: Record<string, ReactNode> }}) {{\n  return <main>{{slots.main}}</main>\n}}\n",
            },
            ("pages", "page"): {
                "page.ts": f"import {{ definePage }} from '@/shared/page'\n\nexport default definePage({{\n  route: '/{N}',\n  template: 'app-shell',\n  slots: {{ main: [] }},\n}})\n",
            },
        }
    kinds = {k: v for (la, k), v in table.items() if la == layer}
    if not kinds:
        raise LayoutError(f"{layer} katmanında scaffold yok (olanlar: {', '.join(sorted({la for la, _ in table}))})")
    sql = str(cfg.manifest.get("profile") or "") == "sql"
    if cfg.std == "backend" and layer == "infra":
        if kind == "store" and sql:
            raise LayoutError("store belge deposu (nosql) iskeletidir; sql profilinde --kind database")
        if kind == "database" and not sql:
            raise LayoutError("database sql iskeletidir; bu proje sql profilinde değil (--kind store ya da client)")
        if kind is None and name in DATA_PKGS:
            kind = "database" if sql else "store"   # veri paketi adı: profilin veri iskeleti
        if kind is None:
            kind = "client"
    kind = kind or next(iter(kinds))
    if kind not in kinds:
        raise LayoutError(f"{layer} için tür geçersiz: {kind} (olanlar: {', '.join(kinds)})")
    return kinds[kind]


def unplan(cfg: Cfg, layer: str, name: str) -> bool:
    """Kodu açılan paketi planned bloğundan çıkarır."""
    if name not in cfg.planned.get(layer, []):
        return False
    path = getattr(cfg, "manifest_file", None) or manifest_path(cfg.project)
    text = path.read_text(encoding="utf-8")
    start = re.search(r"(?m)^planned:", text)
    m = start and re.compile(rf"(?m)^(\s+{re.escape(layer)}:\s*)\[(.*)\](\s*(?:#.*)?)$").search(text, start.end())
    if not m:
        raise LayoutError(f"{MANIFEST} içinde 'planned.{layer}: [...]' satırı bulunamadı; {name} adını elle çıkar")
    items = [i.strip() for i in m.group(2).split(",") if i.strip() and i.strip() != name]
    path.write_text(text[:m.start()] + f"{m.group(1)}[{', '.join(items)}]{m.group(3)}" + text[m.end():], encoding="utf-8")
    cfg.planned[layer].remove(name)
    return True


def register(cfg: Cfg, layer: str, name: str, position: str) -> bool:
    path = getattr(cfg, "manifest_file", None) or manifest_path(cfg.project)
    text = path.read_text(encoding="utf-8")
    pat = re.compile(rf"(?m)^(\s+{re.escape(layer)}:\s*)\[(.*)\](\s*(?:#.*)?)$")
    start = re.search(r"(?m)^inventory:", text)
    m = pat.search(text, start.end() if start else 0)
    if not m:
        raise LayoutError(f"{MANIFEST} içinde 'inventory.{layer}: [...]' satırı bulunamadı; adı elle ekle")
    items = [i.strip() for i in m.group(2).split(",") if i.strip()]
    if name in items:
        return False
    items = [name, *items] if position == "first" else [*items, name]
    path.write_text(text[: m.start()] + f"{m.group(1)}[{', '.join(items)}]{m.group(3)}" + text[m.end():], encoding="utf-8")
    return True


# ── Test komutu ──────────────────────────────────────────────────────────────────────────────
def test_command(project: Path, src: str | None = None) -> str:
    """Projenin test komutu. Araç kilit dosyasından çıkar; kaynak kökünden proje köküne doğru aranır
    (monorepo'da backend/uv.lock gibi). Komut proje kökünden koşar; {ids} proje köküne göre yollardır."""
    d = project / src if src and (project / src).is_dir() else project
    while True:
        rel = d.relative_to(project).as_posix()
        if (d / "uv.lock").exists():
            return "uv run" + ("" if rel == "." else f" --project {rel}") + " pytest -q {ids}"
        if (d / "poetry.lock").exists() and rel == ".":
            return "poetry run pytest -q {ids}"
        if d == project:
            break
        d = d.parent
    return ("python" if shutil.which("python") else "python3") + " -m pytest -q {ids}"


def check_test_command(cfg: "Cfg", template: str) -> None:
    """Komutun ilk programı yoksa testler 'kaldı' diye görünür ve kod suçlanır; koşmadan önce söyle."""
    import shlex
    try:
        words = [w for w in shlex.split(template) if "=" not in w.split("/")[0] or w.startswith("{")]
    except ValueError:
        words = []
    first = words[0] if words else ""
    if not first or "/" in first or first in ("cd", "env", "exec", "sh", "bash"):
        return
    if not shutil.which(first):
        hint = test_command(cfg.project, cfg.manifest.get("root"))
        raise LayoutError(f"test komutu çalışmıyor: '{first}' bu makinede yok. {MANIFEST} içindeki tests.run satırını düzelt"
                          + (f' (öneri: "{hint}")' if hint != template else ""))


# ── Sahiplik taslağı (.claude/ownership.yaml) ────────────────────────────────────────────────
OWNERSHIP = ".claude/ownership.yaml"
RULES_FILE = ".claude/rules/project.md"
SENSITIVE = re.compile(r"(auth|identity|session|permission|role|tenant|billing|payment|subscription|invoice|"
                       r"user|account|admin|secret|token|crypt|password|credential)", re.I)
DATA_PKGS = {"store", "database", "db", "storage"}


def ownership_draft(project: Path) -> tuple[str, list[str], str]:
    """Haritadan risk alanları taslağı: (ownership.yaml metni, hassas paketler ve nedenleri, kural dosyası metni).
    Tahmindir: hassas sayılan paketler ad ve katmandan çıkar; insan gözden geçirir."""
    cfg = load(project)
    files = list_files(cfg)
    src = cfg.src.relative_to(project).as_posix()
    why: dict[str, str] = {}
    for layer, names in cfg.inventory.items():
        for pkg in names:
            if layer == "infra" and pkg in DATA_PKGS:
                why[f"{layer}/{pkg}"] = "veri modeli"
            elif SENSITIVE.search(pkg):
                why[f"{layer}/{pkg}"] = "kimlik, yetki ya da para"
    paths: list[str] = []
    for key in why:
        if not cfg.mapped:
            paths.append(f"{src}/{key}/**")
            continue
        mine = {cfg.real(r) for r in files if r.startswith(key + "/") or strip_ext(r) == key}
        rest = {cfg.real(r) for r in files} - mine
        for d in sorted({os.path.dirname(r) for r in mine}):   # klasörün tamamı bu paketinse klasörü, değilse dosyaları yaz
            inside = {r for r in mine if os.path.dirname(r) == d}
            shared = any(r.startswith(d + "/") for r in rest)
            paths += [f"{src}/{d}/**"] if d and not shared else sorted(f"{src}/{r}" for r in inside)
    locks = []
    for name in ("migrations", "alembic"):
        if any(name in dirs for _, dirs, _ in os.walk(project) if ".git" not in _ and "node_modules" not in _):
            paths.append(f"**/{name}/**")
            locks = ["migrations"]
    paths = list(dict.fromkeys(paths))
    tests = cfg.manifest.get("tests") or {}
    troot = tests.get("root") or (src if cfg.ts else "tests")   # frontend testleri widget klasöründe (kaynak ağacında)
    run = None
    if tests.get("run"):   # kapı komutu: {ids} test kökü olur; {report} yalnız verify --run'ındır, rapor seçenekleri düşer
        toks = shlex.split(str(tests["run"]).replace("{ids}", troot))
        if any("{report}" in t for t in toks):
            toks = [t for t in toks if "{report}" not in t and not t.startswith("--reporter")]
        run = " ".join(toks)
    top = src.split("/")[0]
    q = lambda xs: "[" + ", ".join(f'"{x}"' for x in xs) + "]"
    common = [f"    rules: {RULES_FILE}", '    lint: ["nightshift layout check"]'] + ([f"    test: {q([run])}"] if run else [])
    out = ["# nightshift layout ownership ile haritadan üretilen taslak. Hassas alan ad ve katmandan tahmin edildi: gözden geçir.",
           "version: 1", "max_rounds: 2", "budget_minutes: 60", "gate_timeout_minutes: 20", "areas:"]
    if paths:
        out += ["  sensitive:            # " + "; ".join(f"{k}: {v}" for k, v in why.items()),
                f"    paths: {q(paths)}", "    risk: C3", *common] + ([f"    locks: {q(locks)}"] if locks else [])
    out += ["  arch:                 # mimari haritası, kurallar ve bu dosya: yapısal değişiklik",
            '    paths: ["arch/**", ".claude/ownership.yaml", ".claude/rules/**"]', "    risk: C3", f"    rules: {RULES_FILE}",
            "  code:", f"    paths: {q(list(dict.fromkeys([top + '/**', troot + '/**'])))}"]
    if paths:
        out.append(f"    exclude: {q(paths)}")
    out += ["    risk: C2", *common,
            "  deploy:               # dağıtım dosyaları (nightshift:deployer yazar); container ve nginx -t kullanıcının ya da test komutunun",
            '    paths: ["deploy/**", ".github/**", "**/Dockerfile*", "**/.dockerignore", "**/.env.example"]', "    risk: C3", f"    rules: {RULES_FILE}",
            '    lint: ["nightshift layout check"]',
            *_side_areas(project, {top, troot.split("/")[0]}, q),
            "  config:               # kök yapılandırma: bağımlılık ve araç ayarı",
            '    paths: ["pyproject.toml", "*.lock", "requirements*.txt", "alembic.ini", "package.json", "tsconfig*.json", ".gitignore", "seed/**"]', "    risk: C3", f"    rules: {RULES_FILE}",
            "  docs:", '    paths: ["docs/**", "*.md"]', '    exclude: ["arch/**", ".claude/**"]', "    risk: C0", f"    rules: {RULES_FILE}",
            "# Hiçbir alana girmeyen dosyalar: nightshift unowned listeler; alana ekle ya da buraya yaz.",
            "unowned: []",
            "risk:",
            '  C0: {review: false, approval: false, note: "belge, yorum"}',
            '  C2: {review: true, approval: false, note: "uygulama kodu"}',
            '  C3: {review: true, approval: true, note: "veri modeli, kimlik, yetki, para, mimari"}', ""]
    rules = "\n".join([
        "# Proje kuralları", "",
        f"- Yerleşim ve import yönü: `nightshift layout check` (standart: {cfg.std}" + (f", profil: {cfg.manifest['profile']}" if cfg.manifest.get("profile") else "") + "). Temiz olmadan teslim yok.",
        "- Mimari haritası `arch/` altındadır; türetilen dosyalar elle düzenlenmez.",
        "- Akışın niyeti `arch/flows/<feature>/<kavram>.yaml`'dadır; kod ona uyar, her dalın testi vardır (`nightshift layout verify`). Akışı dosyayı açmadan oku: `nightshift layout flow <kimlik>`.",
        *([f"- Test: `{run}`"] if run else ["- Test komutu `arch/architecture.yaml` `tests.run` alanına yazılmalı."]),
        "- Para, yetki, silme ve veri bütünlüğü mantığı aynı işte test alır.", ""])
    return "\n".join(out), [f"{k}: {v}" for k, v in why.items()], rules


def _side_areas(project: Path, taken: set[str], q) -> list[str]:
    """Haritanın dışındaki kök klasörler (ör. aynı depodaki frontend/): kendi package.json'u olan her klasör bir alan olur.
    Alansız dosyanın işi kapısız açılır; burada test ve lint komutu package.json betiklerinden okunur."""
    out: list[str] = []
    for d in sorted(p for p in project.iterdir() if p.is_dir() and not p.name.startswith(".")):
        pkg = d / "package.json"
        if d.name in taken or d.name in {"deploy", "docs", "arch", "seed", "node_modules"} or not pkg.is_file():
            continue
        try:
            scripts = (json.loads(pkg.read_text(encoding="utf-8")) or {}).get("scripts") or {}
        except (OSError, ValueError):
            scripts = {}
        out += [f"  {d.name}:" + " " * max(1, 21 - len(d.name)) + "# haritanın dışında (nightshift layout check bakmaz); komutlar package.json betiklerinden",
                f'    paths: ["{d.name}/**"]',
                "    risk: C2", f"    rules: {RULES_FILE}"]
        if scripts.get("lint"):
            out.append(f"    lint: {q([f'cd {d.name} && npm run lint'])}")
        if scripts.get("test"):
            out.append(f"    test: {q([f'cd {d.name} && npm test'])}")
    return out


def write_ownership(project: Path) -> list[str]:
    dest = project / OWNERSHIP
    if dest.exists():
        raise LayoutError(f"{OWNERSHIP} zaten var; taslağı görmek için: nightshift layout ownership")
    text, why, rules = ownership_draft(project)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [OWNERSHIP]
    rf = project / RULES_FILE
    if not rf.exists():
        rf.parent.mkdir(parents=True, exist_ok=True)
        rf.write_text(rules, encoding="utf-8")
        made.append(RULES_FILE)
    return made + [f"hassas (inceleme + onay): {', '.join(why) or 'yok: elle işaretle'}"]


def scaffold(project: Path, layer: str, name: str, kind: str, position: str, purpose: str | None = None,
             traits: tuple[str, ...] = ()) -> list[str]:
    cfg = load(project)
    spec = cfg.layers.get(layer)
    if spec is None:
        raise LayoutError(f"katman yok: {layer} (katmanlar: {', '.join(cfg.layers)})")
    pattern = r"[a-z][a-z0-9-]*" if cfg.ts else r"[a-z][a-z0-9_]*"
    if not re.fullmatch(pattern, name):
        raise LayoutError(f"ad geçersiz: {name!r} (kalıp {pattern})")
    bad = name_violations(cfg, f"{layer}/{name}{cfg.exts[0]}") + name_violations(cfg, f"{layer}/{name}/__init__{cfg.exts[0]}")
    if bad:
        raise LayoutError(f"'{name}' yasak ad: {bad[0][2]}")
    if cfg.mapped:  # dosyalar projenin kendi düzeninde açılır; burada yalnız envantere yazılır
        if traits:
            raise LayoutError("eşlemeli yerleşimde --traits yok: rol dosyalarını projenin düzeninde aç (docs/backend/infra.md \"İstemci şekli\")")
        if name in cfg.inventory.get(layer, []):
            raise LayoutError(f"zaten envanterde: {layer}/{name}")
        if not spec.get("inventory"):
            raise LayoutError(f"{layer} envanter taşımaz")
        register(cfg, layer, name, position if layer in (cfg.core.get("ordered") or []) else "last")
        unplan(cfg, layer, name)
        where = sorted({r.split()[0] for r in cfg.manifest.get("map") or [] if f"{layer}/{{name}}" in str(r)})
        return [f"{MANIFEST} (envanter: {layer}/{name}; yapısal değişiklik, insan onayı ister)",
                "eşlemeli yerleşim: dosyaları projenin düzeninde aç" + (f" ({', '.join(w.replace('{name}', name) for w in where)})" if where else "")]
    target = cfg.src / layer / name
    if target.exists():
        raise LayoutError(f"zaten var: {target.relative_to(project)}")
    files = templates(cfg, layer, kind, name, traits)
    if layer not in (cfg.core.get("ordered") or []):
        position = "last"  # sırasız katmanda ekleme sırası korunur
    changed = register(cfg, layer, name, position) if spec.get("inventory") else False
    unplan(cfg, layer, name)
    made = []
    for rel, body in files.items():
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if purpose:
            body = body.replace(PURPOSE, " ".join(purpose.split()).replace('"' * 3, "'" * 3))
        out.write_text(body, encoding="utf-8")
        made.append(out.relative_to(project).as_posix())
    ctx = cfg.src / "core" / "context.py"
    if kind == "telemetry" and not ctx.exists():   # kayıt filtresi bağlamı okur; eski projede core/context.py yok
        ctx.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STANDARDS / "backend" / "template" / "src" / "core" / "context.py", ctx)
        made.append(ctx.relative_to(project).as_posix())
    client = cfg.std == "backend" and is_client(layer, kind, name)
    retry = cfg.src / "core" / "retry.py"
    if client and not retry.exists():   # istemci Retry-After'ı core'dan okur; eski projede core/retry.py yok
        retry.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STANDARDS / "backend" / "template" / "src" / "core" / "retry.py", retry)
        made.append(retry.relative_to(project).as_posix())
    errs = cfg.src / "core" / "errors.py"
    if client and "class ProviderError" not in (errs.read_text(encoding="utf-8") if errs.exists() else ""):
        made.append("not: core/errors.py'de sağlayıcı hata ailesi (ProviderError) yok; standards/backend/template/src/core/errors.py'den ekle (docs/backend/core.md \"Sağlayıcı hata ailesi\")")
    if kind == "telemetry":
        made.append("sonra: bootstrap'ta süreç başında bir kez configure_logging() çağır; düzey ayardan gelecekse Settings'e "
                    "log_level ekle (docs/backend/core.md \"Kayıt\")")
    if not purpose and any(PURPOSE in b for b in files.values()):
        made.append(f"not: {layer}/{name}/__init__ amaç satırı yer tutucu; doldurulana kadar check D1 der (--purpose \"<tek cümle>\")")
    flows = project / FLOWS_DIR / name / f"{name}.yaml"
    if layer == "features" and not cfg.ts and not flows.parent.exists():  # akışlar arch/flows/<feature>/<kavram>.yaml'da
        flows.parent.mkdir(parents=True, exist_ok=True)
        flows.write_text(FLOWS_TEMPLATE, encoding="utf-8")
        made.append(flows.relative_to(project).as_posix())
    if changed:
        made.append(f"{MANIFEST} (envanter güncellendi: yapısal değişiklik, insan onayı ister)")
    return made


def init(project: Path, std: str, profile: str | None, root: str | None) -> list[str]:
    base = STANDARDS / std
    if not (base / "core.yaml").exists():
        raise LayoutError(f"standart yok: {std}")
    dest = project / MANIFEST
    if has_manifest(project):
        raise LayoutError(f"{MANIFEST} zaten var: proje zaten bağlı, init hiçbir şey yazmadı. "
                          "Haritayı denetlemek için: nightshift layout check; özellik tasarlamak için: /nightshift:shape")
    text = (base / "template" / "architecture.yaml").read_text(encoding="utf-8")
    want_root = root or re.search(r"(?m)^root:\s*(\S+)", text).group(1)
    code = existing_code(project / want_root)
    where = f"{want_root} altında"
    if not code:   # kök başka yerde verilmemiş olabilir: projede kaynak kodu varsa (monorepo: backend/src/app) yine dur
        code = existing_code(project, exts=(".py",) if std == "backend" else (".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte"))
        where = "projede"
    if code:
        raise LayoutError(
            f"{where} kod var ({', '.join(code[:3])}{' …' if len(code) > 3 else ''}): init yalnız boş proje içindir "
            "(çalışsaydı kodun yanına ikinci bir şablon açardı); hiçbir şey yazılmadı. Kodu olan proje keşifle bağlanır: /nightshift:discover")
    profiles = sorted(p.stem for p in (base / "profiles").glob("*.yaml")) if (base / "profiles").is_dir() else []
    if profiles and not profile:
        raise LayoutError(f"profil seçilmeli: --profile {' | '.join(profiles)} (veri katmanı; sonradan değiştirmek pahalıdır)")
    if profile and profiles and profile not in profiles:
        raise LayoutError(f"bilinmeyen profil: {profile} ({', '.join(profiles)})")
    if profile:
        text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
        need = (read_yaml(base / "profiles" / f"{profile}.yaml").get("require_inventory") or {}) if profiles else {}
        for layer, names in need.items():   # profilin istediği paket envantere girer (sql: infra/database, nosql: infra/store)
            keep = ["telemetry"] if layer == "infra" else []   # süreç kurulumu her projede kalır (issue #14)
            text = re.sub(rf"(?m)^(  {layer}:\s*)\[[^\]]*\]", lambda m: m.group(1) + "[" + ", ".join(keep + list(names)) + "]", text)
    if root:
        text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    if std == "backend":
        text = text.replace('run: "python -m pytest -q {ids}"', f'run: "{test_command(project, root)}"')
        app_dir = app_folder(root)
        if app_dir:   # monorepo: backend/src/app -> testler backend/tests; services/api/src/app -> services/api/tests
            text = re.sub(r"(?m)^(tests:\n  root:)\s*\S+", rf"\1 {app_dir}/tests", text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [MANIFEST]
    src_root = project / (root or read_yaml(dest)["root"])
    runtime = base / "template" / "src"
    if runtime.is_dir():
        for f in sorted(p for p in runtime.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")):
            out = src_root / f.relative_to(runtime)
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, out)
                made.append(out.relative_to(project).as_posix())
    cfg = load(project)
    if std == "backend":  # envanterin varsayılan paketleri de açılır; check boş projede temiz başlar
        defaults = {("infra", "store"): "store", ("infra", "database"): "database" if str(cfg.manifest.get("profile") or "") == "sql" else None,
                    ("infra", "telemetry"): "telemetry"}
        for layer, names in cfg.inventory.items():
            for name in names:
                target = cfg.src / layer / name
                if target.exists():
                    continue
                kinds = {k for (la, k) in TEMPLATE_KINDS.get(cfg.std, ()) if la == layer}
                kind = defaults.get((layer, name)) if (layer, name) in defaults else None
                if kind is None and (layer, name) in defaults or not kinds:
                    continue
                for rel, body in templates(cfg, layer, kind, name).items():
                    out = target / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(body, encoding="utf-8")
                    made.append(out.relative_to(project).as_posix())
        tests = project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
        if not tests.exists():
            tests.mkdir(parents=True)
            (tests / "__init__.py").write_text("", encoding="utf-8")
            src_parent = os.path.relpath(cfg.src.parent, tests.parent)   # tests/ yanındaki klasöre göre (monorepo: src)
            (tests / "conftest.py").write_text(
                f"import sys\nfrom pathlib import Path\n\nsys.path.insert(0, str(Path(__file__).resolve().parent.parent / {Path(src_parent).as_posix()!r}))\n",
                encoding="utf-8")
            tr = tests.relative_to(project).as_posix()
            made.append(f"{tr}/conftest.py (testler kaynak ağacının aynası: {tr}/<grup>/<katman>/<paket>/)")
        rls_test = tests / "integration/infra/database/test_rls.py"
        if (cfg.src / "infra/database/rls.py").exists() and not rls_test.exists():   # sql profili: RLS ön koşulları uygulama rolüyle
            for d in (tests / "integration", tests / "integration/infra", rls_test.parent):   # T1: ayna klasörleri paket
                d.mkdir(parents=True, exist_ok=True)
                (d / "__init__.py").touch()
            rls_test.write_text((STANDARDS / "backend/profiles/sql/test_rls.py").read_text(encoding="utf-8")
                                .replace("__PKG__", cfg.src.name), encoding="utf-8")
            made.append(rls_test.relative_to(project).as_posix() + " (uygulama rolüyle RLS ön koşulları; adresi ortam kapısı verir)")
        made += arch_skeleton(project, cfg)
        for layer, names in cfg.inventory.items():
            for name in names:
                if not (cfg.src / layer / name).exists():
                    made.append(f"not: {layer}/{name} envanterde, klasörü yok (şablonu yok; ilk veri görevi açar, o zamana dek check uyarır)")
    if std == "backend":
        home = project / (app_folder(root) or ".")
        if not any((home / f).exists() for f in ("pyproject.toml", "requirements.txt", "setup.cfg")):
            made.append(f"not: bağımlılık dosyası yok ({(Path(app_folder(root) or '.') / 'pyproject.toml').as_posix()}): onaylanan yığını ve test "
                        "aracını (pytest) yaz, kurulumu kullanıcı onayıyla yap, tests.run'ı o araçla düzelt; yoksa hiçbir görevin testi koşmaz")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (sanal ortam, önbellek ve .env dışarıda kalmalı)")
    else:
        home = project / (app_folder(root) or ".")
        missing = [f for f in ("package.json", "tsconfig.json") if not (home / f).exists()]
        if missing:
            made.append(f"not: {', '.join(missing)} yok: onaylanan yığını (React, test aracı vitest, tip denetimi tsc), "
                        "lint ve test betiklerini yaz; kurulum kullanıcı onayıyla; sahiplik dosyasının lint/test komutları bunlara bağlanır")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (node_modules, dist ve .env dışarıda kalmalı)")
    made.append("sonra: nightshift layout check; özellikleri tasarlamak için /nightshift:shape")
    return made


def app_folder(root: str | None) -> str:
    """Kaynak kökünün uygulama klasörü: 'backend/src/app' -> 'backend', 'services/api/src/app' -> 'services/api';
    kök projenin kendisindeyse ('src/app', './src/app') boş."""
    parts = [x for x in (root or "").strip("/").split("/") if x not in ("", ".")]
    if "src" in parts:
        parts = parts[:parts.index("src")]
    elif parts:
        parts = parts[:-1]
    return "/".join(parts)


def repo_path(cfg: Cfg, path: str) -> str:
    """Bulgu yolu proje köküne göre: kaynak köküne göre yazılmış kod yolu (api/routes.py) kök önekini alır
    (backend/src/app/api/routes.py); öbür bulgular zaten proje köküne göredir. Yalnız gösterim; taban listesi değişmez."""
    src = cfg.src.relative_to(cfg.project).as_posix()
    in_src = (cfg.src / path).exists() or (path.split("/")[0] in cfg.layers and not (cfg.project / path).exists())
    if not path or src in ("", ".") or path == src or path.startswith(src + "/") or not in_src:
        return path
    return f"{src}/{path}"


def existing_code(src_root: Path, exts=(".py", ".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte")) -> list[str]:
    """Kökte zaten duran kaynak dosyaları (init'in şablonu bunların yanına açılmamalı). Proje kökü verilince
    yardımcı klasörler (testler, betikler, dağıtım, sanal ortamlar) sayılmaz."""
    if not src_root.is_dir():
        return []
    skip = {"__pycache__", "node_modules", ".venv", "venv", "env", ".git", ".claude", "dist", "build",
            "tests", "test", "scripts", "deploy", "docs", "arch", "seed"}
    return sorted(p.relative_to(src_root).as_posix() for p in src_root.rglob("*")
                  if p.is_file() and p.suffix in exts
                  and not skip & set(p.relative_to(src_root).parts) and p.name not in ("__init__.py", "conftest.py"))


def arch_skeleton(project: Path, cfg: Cfg) -> list[str]:
    """Sıfırdan kurulan proje de keşfedilen projeyle aynı arch/ yapısını alır: kararlar dosyası, akış klasörü, türetilenler."""
    made = []
    dec = project / "arch/decisions.yaml"
    if not dec.exists():
        dec.write_text("# Mimari kararlar: her satır insan onayıyla yazılır (konu, seçim, gerekçe).\n"
                       "# Mimari değişiklik önce burada karar olur, sonra architecture.yaml değişir.\n"
                       "decisions: []\n", encoding="utf-8")
        made.append("arch/decisions.yaml")
    (project / FLOWS_DIR).mkdir(parents=True, exist_ok=True)
    am = archmap()
    made += archfacts().write(am.Project(cfg, list_files(cfg)), am)
    return made


def discover(project: Path, root: str | None) -> list[str]:
    """Var olan backend: envanteri, feature sırasını, profili ve veri sahipliğini koddan çıkar, architecture.yaml yaz."""
    dest = project / MANIFEST
    if has_manifest(project):
        raise LayoutError(f"{MANIFEST} zaten var")
    core = read_yaml(STANDARDS / "backend" / "core.yaml")
    layers = core.get("layers") or {}
    if root is None:
        found = [p.parent for p in sorted(project.glob("*/*/__init__.py")) + sorted(project.glob("*/__init__.py"))
                 if any((p.parent / layer).is_dir() for layer in ("features", "infra", "interface"))]
        if not found:
            raise LayoutError("kaynak kökü bulunamadı (features/, infra/ ya da interface/ taşıyan paket); --root ver")
        root = found[0].relative_to(project).as_posix()
    src = project / root
    inventory: dict[str, list[str]] = {}
    for layer, spec in layers.items():
        if not (spec or {}).get("inventory") or not (src / layer).is_dir():
            continue
        dirs = sorted(d.name for d in (src / layer).iterdir() if d.is_dir() and d.name != "__pycache__" and any(d.rglob("*.py")))
        files = sorted(f.stem for f in (src / layer).glob("*.py") if f.stem != "__init__")
        inventory[layer] = dirs + [f for f in files if f not in dirs]
    texts = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in src.rglob("*.py") if "__pycache__" not in f.parts)
    sql = (project / "alembic.ini").exists() or any(project.rglob("migrations")) or re.search(r"(?m)^\s*(from|import) (sqlalchemy|asyncpg|psycopg)", texts)
    profile = "sql" if sql else "nosql"
    manifest = {"standard": "backend", "profile": profile, "root": root, "inventory": inventory}
    cfg = Cfg(project, manifest, core, read_yaml(STANDARDS / "backend" / "profiles" / f"{profile}.yaml"))
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    uses, _ = proj.graph()
    feats = inventory.get("features", [])
    edges = {f: {k.split("/")[1] for k in uses.get(f"features/{f}", ()) if k.startswith("features/")} & set(feats) for f in feats}
    order, rest, notes = [], set(feats), []
    while rest:
        free = sorted(f for f in rest if not any(f in edges[g] for g in rest if g != f))
        if not free:
            notes.append(f"feature döngüsü (sıra kurulamadı): {', '.join(sorted(rest))}")
            order += sorted(rest)
            break
        order += free
        rest -= set(free)
    inventory["features"] = order
    data: dict[str, set[str]] = {}
    for mod in proj.idx.mods.values():
        parts = mod.path.split("/")
        if parts[0] != "features" or len(parts) < 2:
            continue
        for tpath, tname in mod.imports.values():
            key = am.dep_key(proj.idx.resolve(tpath, tname)[0])
            if key and ":" in key:
                data.setdefault(key.split(":")[1], set()).add(parts[1])
    owns: dict[str, list[str]] = {}
    for table, users in sorted(data.items()):
        named = [f for f in feats if table == f or table.startswith(f + "_") or f.startswith(table)]
        owner = next(iter(users)) if len(users) == 1 else (named[0] if len(named) == 1 else None)
        if owner is None:
            notes.append(f"'{table}' birden çok feature'ın verisi, adından sahip çıkmıyor: {', '.join(sorted(users))} "
                         "(ortak altyapıysa shared kalsın, değilse sahibini seç)")
            owns.setdefault("shared", []).append(table)
            continue
        owns.setdefault(owner, []).append(table)
        others = sorted(users - {owner})
        if others:
            notes.append(f"'{table}' sahibi {owner}; doğrudan kullanan diğerleri: {', '.join(others)} (O1 olarak görünür; baseline dondurur)")
    text = (STANDARDS / "backend" / "template" / "architecture.yaml").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
    text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    text = text.replace('run: "python -m pytest -q {ids}"', f'run: "{test_command(project, root)}"')
    inv = "inventory:\n" + "".join(f"  {layer}: [{', '.join(names)}]\n" for layer, names in inventory.items())
    text = re.sub(r"(?m)^inventory:\n(?:  .*\n)+", lambda _: inv, text)
    own = "owns:\n" + "".join(f"  {f}: [{', '.join(tables)}]\n" for f, tables in owns.items()) if owns else "owns: {}\n"
    text = re.sub(r"(?m)^owns: \{\}\n", lambda _: own, text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return [f"{MANIFEST} yazıldı (profil {profile}, kök {root}): gözden geçir, insan onayıyla commit'le",
            *[f"not: {n}" for n in notes],
            "sonra: nightshift layout check, ardından nightshift layout baseline (eski ihlaller donar, yenileri engellenir)"]


TEMPLATE_KINDS = {"backend": [("features", "flat"), ("features", "engine"), ("lib", "engine"), ("lib", "pure"),
                              ("infra", "client"), ("infra", "store"), ("infra", "database"), ("infra", "telemetry"),
                              ("interface", "surface")]}


def _flow_problems_at(cfg: Cfg, base: str, idents: list[str], run: str | None = None) -> set[tuple[str, str, str]]:
    """Akışların base commit'teki eksikleri: geçici, ayrık bir worktree'de değerlendirilir, sonra silinir.
    run verilirse dal testleri de orada koşulur (yalnız çağıranın verdiği akışlar için)."""
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="nightshift-base-"))
    root = cfg.project
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True).stdout.strip()
    sub = root.resolve().relative_to(Path(top).resolve()) if top else Path(".")
    out: set[tuple[str, str, str]] = set()
    try:
        if subprocess.run(["git", "worktree", "add", "--detach", "-q", str(tmp / "b"), base], cwd=root, capture_output=True).returncode != 0:
            return out
        bcfg = load(tmp / "b" / sub)
        bproj = archmap().Project(bcfg, list_files(bcfg))
        for ident in idents:
            f = bproj.flow(ident)
            if f is None:
                continue
            for label, ok, detail in bproj.evaluate(f, run):
                if ok is False:
                    out.add((ident, label, re.sub(r":\d+\b", "", detail)))
    except (LayoutError, OSError, ValueError):
        pass
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tmp / "b")], cwd=root, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def job_gate(project: Path, flows: list[str], base: str | None, defer: dict[str, str] | None = None,
             strict: bool = False) -> tuple[list[str], list[str]]:
    """nightshift close için: işin akışları tam mı (niyet = kod = test), hangi sözleşme değişiklikleri onay ister."""
    cfg = load(project)
    if cfg.ts:
        return ui_gate(cfg, flows, base)
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    problems = []
    affected: list[str] = []
    if base:  # işin değiştirdiği paketleri adım olarak kullanan her akış da tam olmalı (başka feature'ın akışı bozulmasın)
        try:
            affected = am.impact(proj, am.changed_files(cfg, base), base)["flows"]
        except ValueError as exc:
            problems.append(str(exc))
    others: list[tuple[str, str, str]] = []   # etkilenen (işin olmayan) akışların eksikleri: base'de de varsa bu iş kırmadı
    for ident in [*flows, *[a for a in affected if a not in flows]]:
        f = proj.flow(ident)
        if f is None:
            problems.append(f"akış yok: {ident} (arch/flows/<feature>/<kavram>.yaml)")
            continue
        for label, ok, detail in proj.evaluate(f):
            if ok is False and defer and (label == "giriş" and f"giriş:{ident}" in defer
                                          or label.startswith("dal ") and f"dal:{ident}#{label[4:]}" in defer):
                continue
            if ok is False and ident not in flows and label.startswith("dal ") and detail == "testi yazılmamış":
                continue  # başkasının akışında beyan edilmiş test borcu: bu iş kırmadı (test silmek contract_changes'te onay ister)
            if ok is False and ident not in flows:
                others.append((ident, label, detail))
            elif ok is False:
                problems.append(f"akış {ident} [{label}] {detail}")
    if others and base:
        before = _flow_problems_at(cfg, base, sorted({i for i, _, _ in others}))
        key = lambda i, lb, d: (i, lb, re.sub(r":\d+\b", "", d))
        others = [x for x in others if key(*x) not in before]
    problems += [f"akış {i} (değişiklikten etkilenen akış) [{lb}] {d}" for i, lb, d in others]
    try:
        reasons = am.contract_changes(cfg, proj, base, strict) if base else []
    except ValueError as exc:
        problems.append(str(exc))
        reasons = []
    return problems, reasons


def ui_gate(cfg: Cfg, flows: list[str], base: str | None) -> tuple[list[str], list[str]]:
    """Frontend işi: widgets.<ad> kimlikleri; sözleşme tam mı, sözleşme değişti mi."""
    ui = ui_project(cfg)
    problems = []
    for ident in flows:
        kind, _, name = ident.partition(".")
        if kind != "widgets" or name not in ui.widgets:
            problems.append(f"widget yok: {ident} (widgets.<ad>)")
            continue
        for r in ui.evaluate([name], run=False)[0]["rows"]:
            if r["ok"] is False:
                problems.append(f"{ident} [{r['check']}] {r['detail']}")
    reasons = []
    if base:
        def git(args):
            return subprocess.run(["git", *args], cwd=cfg.project, capture_output=True, text=True).stdout
        reasons = uimap().contract_changes(cfg, base, git)
    return problems, reasons


def ui_command(cfg: Cfg, args) -> int:
    ui = ui_project(cfg)
    if args.cmd == "anchor":
        print("\n".join(ui.anchor()))
        return 0
    if args.cmd != "verify":
        raise LayoutError(f"{args.cmd} frontend için yok; anchor ve verify var")
    names = []
    for t in args.target or ui.widgets:
        name = t.split(".", 1)[1] if t.startswith("widgets.") else t
        if name not in ui.widgets:
            raise LayoutError(f"widget yok: {t}")
        names.append(name)
    report = [r for r in ui.evaluate(names, args.run) if r["rows"]]
    for pg in ui.pages:
        bad = ui.page_rows(pg)
        if bad:
            report.append({"widget": f"(sayfa {pg})", "ok": False, "rows": [{"check": r, "rule": r, "ok": False, "detail": m} for r, _, m in bad]})
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            if r["ok"] and not args.all:
                continue
            print(f"{'✓' if r['ok'] else '✗'} {r['widget']}")
            for row in r["rows"]:
                if args.all or row["ok"] is not True:
                    print(f"   {MARK[row['ok']]} {row['check']:24} {row['detail']}")
        print(f"verify: {sum(r['ok'] for r in report)}/{len(report)} widget tam")
    return 0 if all(r["ok"] for r in report) else 1


# ── Kod zekâsı komutları ───────────────────────────────────────────────────────────────────────
MARK = {True: "✓", False: "✗", None: "?"}


def code_command(project: Path, args) -> int:
    cfg = load(project)
    if cfg.ts:
        return ui_command(cfg, args)
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))

    def say(text="", end="\n"):
        print(cfg.show(str(text)), end=end)
    try:
        if args.cmd == "anchor":
            say("\n".join(am.anchor(proj, args.target, args.concept, args.files)))
            return 0
        if args.cmd == "flow":
            say("\n".join(am.flow_view(proj, args.target, args.part)))
            return 0
        if args.cmd == "system":   # issue #15: dış kaynaklar
            files = {r: (cfg.src / cfg.real(r)).read_text(encoding="utf-8", errors="replace") for r in list_files(cfg)}
            inputs = resource_inputs(cfg, files)
            rows, bad, code, example, _ = inputs
            if bad:
                raise LayoutError(f"{resources().FILE}: {bad}")
            af, used = archfacts(), proj.graph()[1]
            try:
                say("\n".join(resources().view(rows, args.resource, cfg.inventory.get("infra", []), used,
                                                lambda pkg: [af.with_version(proj, e) for e in af._externals(proj, pkg)],
                                                code, example, compose_services(cfg.project), resource_warnings(cfg, files, inputs))))
            except ValueError as exc:
                raise LayoutError(str(exc)) from None
            return 0
        if args.cmd in ("api", "find", "errors"):
            feats = cfg.inventory.get("features", [])
            if args.cmd == "errors" and args.target.removeprefix("features/") not in feats:
                raise LayoutError(f"feature envanterde yok: {args.target} (envanter: {', '.join(feats) or 'boş'})")
            fn = {"api": am.api, "find": am.find, "errors": am.errors_of}[args.cmd]
            say("\n".join(fn(proj, args.target, args.name) if args.cmd == "api" else fn(proj, args.target)))
            return 0
        if args.cmd == "plan":
            if args.target and not proj.select(args.target):
                raise LayoutError(f"akış ya da feature yok: {args.target} (akışlar: nightshift layout anchor; ad: nightshift layout find <ad>)")
            rows = am.plan(proj, args.target)
            if not rows:
                say("plan: eksik yok (akışlar kodda ve testte karşılıklı)")
            for i, (_, kind, what, flows) in enumerate(rows, 1):
                say(f"{i:2}. [{kind}] {what}  ← {flows}")
            return 0
        if args.cmd == "impact":
            files = args.files or am.changed_files(cfg, args.base or "HEAD")
            res = am.impact(proj, files, args.base)
            if args.json:
                say(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                for key, label in (("changed", "değişen"), ("surface_changed", "yüzeyi değişen"), ("affected", "etkilenen"),
                                   ("flows", "akışlar"), ("tests", "koşulacak testler")):
                    say(f"{label}: {', '.join(res[key]) or '-'}")
                for n in res["notes"]:
                    say(f"not: {n}")
            return 0
        flows = []
        named: set[str] = set()   # açıkça istenen akışlar: --base'in eklediği etkilenen akışlardan ayrı tutulur
        for target in args.target or ([] if args.base else [None]):
            got = proj.select(target)
            if not got:
                raise LayoutError(f"akış yok: {target or '(proje)'}; arch/flows/<feature>/<kavram>.yaml yaz")
            flows += [f for f in got if f not in flows]
            named |= {f["id"] for f in got}
        if args.base:
            for ident in am.impact(proj, am.changed_files(cfg, args.base), args.base)["flows"]:
                f = proj.flow(ident)
                if f and f not in flows:
                    flows.append(f)
        run = None
        if args.run:
            here = (cfg.manifest.get("tests") or {}).get("run")
            main_run = main_tests_run(cfg)
            run = str(main_run or here or test_command(project, cfg.manifest.get("root")))
            if main_run and here and str(here) != main_run:
                say("not: tests.run ana dizindeki güncel hâliyle koşuluyor (iş dalındaki kopya eski)")
            check_test_command(cfg, run)
        evaluated = [(f, proj.evaluate(f, run)) for f in flows]
        # --base'in eklediği (istenmemiş) akışta base'de de aynı biçimde olan eksik bu değişikliğin değil: kapıyı kırmaz,
        # "önceden" diye ayrı gösterilir. İstenen akışlar her zaman tam olmalı. Karşılaştırma base'in ayrık worktree'sinde
        # (run varsa yalnız eksiği olan akışların testleri orada da koşulur).
        old: set[tuple[str, str, str]] = set()
        suspects = sorted({f["id"] for f, rows in evaluated if f["id"] not in named and any(r[1] is False for r in rows)})
        if args.base and suspects:
            old = _flow_problems_at(cfg, args.base, suspects, run)
        key = lambda ident, label, detail: (ident, label, re.sub(r":\d+\b", "", detail))
        report, failed, blocked, preexisting = [], 0, 0, 0
        for f, rows in evaluated:
            if f["id"] not in named and old:
                marked = [(a, "önceden" if b is False and key(f["id"], a, c) in old else b, c) for a, b, c in rows]
                preexisting += any(b == "önceden" for _, b, _ in marked) and not any(b is False for _, b, _ in marked)
                rows = [(a, None if b == "önceden" else b, f"önceden de böyleydi ({args.base[:10]}): {c}" if b == "önceden" else c)
                        for a, b, c in marked]
            bad = any(r[1] is False for r in rows)
            stuck = run is not None and any(r[1] is None and r[0].startswith("dal ") and not r[2].startswith("önceden de böyleydi")
                                            for r in rows)
            failed += bad
            blocked += stuck and not bad
            ok = None if stuck and not bad else not bad
            if ok and any(r[2].startswith("önceden de böyleydi") for r in rows):
                ok = None   # tam değil ama bu değişiklik kırmadı
            report.append({"flow": f["id"], "ok": ok, "rows": [{"check": a, "ok": b, "detail": c} for a, b, c in rows]})
        if args.json:
            say(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            for r in report:  # varsayılan: yalnız eksik akışlar ve eksik satırları (--all: her satır)
                if r["ok"] and not args.all:
                    continue
                say(f"{MARK[r['ok']]} {r['flow']}")
                for row in r["rows"]:
                    if args.all or row["ok"] is not True:
                        say(f"   {MARK[row['ok']]} {row['check']:12} {row['detail']}")
            say(f"verify: {len(flows) - failed - blocked - preexisting}/{len(flows)} akış tam"
                + (f"; {blocked} akışın testi koşulamadı" if blocked else "")
                + (f"; {preexisting} etkilenen akışın eksiği {args.base[:10]}'de de vardı (bu değişikliğin değil, kapıyı kırmaz)"
                   if preexisting else "")
                + ("" if args.all or not flows else "  (her satır: --all)"))
            if proj.run_note:
                say(f"test komutu test koşamadı: {proj.run_note}. Kod değil komut ya da ortam (yorumlayıcı, bağımlılık): "
                    f"{MANIFEST} tests.run satırını kapının test komutuyla aynı yorumlayıcıya getir; bu dallar ne geçti ne kaldı.")
            if proj.env_note:
                say("ortam hazır değil: testler bağlanamadı; bu dallar ne geçti ne kaldı, servisleri başlatıp --run'ı yeniden koş.")
                for line in env_hint(project, proj.env_hosts):
                    say(line)
                say(f"  ilk hata: {proj.env_note}")
        return 1 if failed or blocked else 0
    except ValueError as exc:
        raise LayoutError(str(exc))


def env_hint(project: Path, hosts: list[str]) -> list[str]:
    """verify --run ortam notu: bağlanılamayan adresi projenin kendi servisine bağlar (CI iş servisleri,
    development compose), başlatma betiğini söyler. Projede karşılığı yoksa yalnız adres ve bilinen varsayılan port."""
    if not hosts:
        return ["  bağlanılamayan adres: çıktıda adres yok; hangi servis olduğu bilinmiyor"]
    dm = deploymap()
    services, scripts = dm.test_services(project)
    out, names = [], []
    for h in hosts:
        port = re.search(r":(\d+)", h).group(1)
        hit = dm.services_for_port(services, port)
        if hit:
            names += [s["name"] for s in hit if s["name"] not in names]
            out.append(f"  bağlanılamayan adres: {h.split(' ')[0]} -> " + ", ".join(
                f"{s['name']} ({s['sources'][0]})" for s in hit))
        else:
            out.append(f"  bağlanılamayan adres: {h} (projede bu portu yayımlayan servis bulunamadı)")
    starts = [s["script"] for s in scripts if set(names) & set(s["starts"])] or [s["script"] for s in scripts]
    if starts:
        out.append("  başlatmak için: " + " ya da ".join(starts))
    return out


def sync_flow(project: Path, ident: str) -> list[str]:
    """nightshift layout draft --sync: tek akışın adımlarını kodun bugünkü sırasıyla yeniden yazar. Giriş, servis, dallar ve
    testler değişmez; eşleşen adımın do/note/writes alanı korunur. Sonuç flow-diff'te 'koda eşitleme' sayılır."""
    cfg = load(project)
    if cfg.ts:
        raise LayoutError("--sync yalnız backend akışları için")
    am = archmap()
    proj = am.Project(cfg, list_files(cfg))
    f = proj.flow(ident)
    if f is None:
        raise LayoutError(f"akış yok: {ident} (kimlik: <feature>.<kavram>.<ad>; liste: nightshift layout audit)")
    spec = f["spec"]
    mod, cls, fn = am.find_method(proj.idx, f["feature"], spec["service"], am.flow_code_concept(f))
    if fn is None:
        raise LayoutError(f"{ident}: servis metodu kodda yok ({spec['service']}); adımlar eşitlenemez")
    derived = am.Steps(proj.idx, f["feature"]).run(mod, fn, cls)
    old = [s for s in spec.get("steps") or [] if isinstance(s, dict)]
    rows = am.synced_steps(old, derived)
    path = project / f["file"] if not Path(f["file"]).is_absolute() else Path(f["file"])
    text = path.read_text(encoding="utf-8")
    try:
        new = am.sync_flow_text(text, f["key"], rows)
    except ValueError as exc:
        raise LayoutError(str(exc))
    if new == text:
        return [f"{ident}: adımlar zaten kodla aynı"]
    path.write_text(new, encoding="utf-8")
    kept = sum(1 for r in rows if "do" in r)
    return [f"{ident}: {len(old)} adım → {len(rows)} adım (açıklaması korunan {kept}); yazıldı: {f['file']}",
            "dallar, giriş ve testler değişmedi; yeni adımlara 'do' yazmak isteğe bağlı (nightshift layout flow-diff ile denetle)"]


def flow_diff(project: Path, base: str) -> tuple[list[str], bool]:
    """Akış dosyalarını base ile karşılaştırır: her akış için 'yalnız açıklama', 'adımlar koda eşitlendi' ya da 'niyet değişti'.
    /nightshift:describe sonrası denetim: açıklama yazarken niyet değişmemeli."""
    af = archfacts()
    if base.startswith("-") or not re.fullmatch(r"[\w./@^~{}-]+", base):
        raise LayoutError(f"--base bir git ref'i olmalı (ör. HEAD, main, HEAD~1): {base!r}")
    try:
        names = subprocess.run(["git", "-C", str(project), "diff", "--name-only", base, "--", "arch/flows"],
                               capture_output=True, text=True, check=True).stdout.split()
        names += subprocess.run(["git", "-C", str(project), "ls-files", "-o", "--exclude-standard", "--", "arch/flows"],
                                capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise LayoutError(f"git diff okunamadı ({base}): {getattr(exc, 'stderr', '') or exc}")
    lines, changed, synced = [], False, False
    for rel in sorted(set(n for n in names if n.endswith(".yaml"))):
        try:
            old_text = subprocess.run(["git", "-C", str(project), "show", f"{base}:{rel}"], capture_output=True, text=True,
                                      check=True).stdout
            old = NIGHTSHIFT.parse_yaml(old_text) or {}
        except subprocess.CalledProcessError:
            old = {}
        except ValueError as exc:
            raise LayoutError(f"{rel} ({base}) okunamadı: {exc}")
        path = project / rel
        try:
            new = NIGHTSHIFT.parse_yaml(path.read_text(encoding="utf-8")) or {} if path.exists() else {}
        except ValueError as exc:
            lines.append(f"✗ {rel}: okunamadı: {exc}")
            changed = True
            continue
        old, new = (old if isinstance(old, dict) else {}), (new if isinstance(new, dict) else {})
        for key in sorted(set(old) | set(new)):
            if key not in old or key not in new:
                lines.append(f"✗ {rel} {key}: akış {'eklendi' if key in new else 'silindi'}")
                changed = True
            elif old[key] != new[key]:
                kind = af.change_kind(old[key], new[key])
                moved = af.rebound_tests(old[key], new[key]) if kind != "intent" else []
                if moved:
                    lines.append(f"✗ {rel} {key}: test bağı değişti ({'; '.join(moved)})")
                    changed = True
                    continue
                synced = synced or kind == "sync"
                changed = changed or kind == "intent"
                lines.append({"describe": f"✓ {rel} {key}: yalnız açıklama",
                              "sync": f"✓ {rel} {key}: adımlar koda eşitlendi (dallar, testler, paketler aynı; onay gerekmez)",
                              "intent": f"✗ {rel} {key}: niyet değişti"}[kind])
    lines.append("flow-diff: " + ("niyet değişikliği var (dal, hata kodu, giriş, test ya da paket; onay ister)" if changed else
                                  "adımlar koda eşitlendi, niyet aynı" if synced else
                                  "yalnız açıklama değişti" if lines else "akış dosyası değişmedi"))
    return lines, changed


# ── Dağıtım ──────────────────────────────────────────────────────────────────────────────────
def deploy_report(project: Path) -> list[str]:
    """nightshift layout deploy: senaryo, zorunlu dosyaların durumu, komutlar, kurala uymayanlar ve taşıma önerileri."""
    dm = deploymap()
    path = manifest_path(project)
    block = read_yaml(path).get("deploy") if path.exists() else None
    lines: list[str] = []
    spec = None
    if block is None:
        g = dm.guess(project)
        lines.append("deploy: bloğu yok. Senaryo kullanıcıyla seçilir (single | local-prod | staged)"
                     + (f"; var olan dosyalardan tahmin: {g}" if g else "") + "; kurmak: nightshift layout deploy-init <senaryo>")
    else:
        try:
            spec = dm.parse_spec(block)
        except ValueError as exc:
            raise LayoutError(f"deploy bloğu geçersiz: {exc}")
        lines.append(f"deploy: {spec.scenario} · ortamlar: {', '.join(spec.envs)} · kenar: {', '.join(spec.edge) or 'yok'} · "
                     f"izleme: {'var' if spec.monitoring else 'yok'} · uygulamalar: {', '.join(spec.apps) or 'bildirilmemiş'}")
        lines.append("dosyalar (✓ var, ✗ yok, … iskelet doldurulmamış):")
        for rel in dm.required(spec):
            p = project / rel
            mark = "✗" if not p.is_file() else ("…" if dm.TODO in dm._head(p) else "✓")
            why = dm.purpose(rel)
            lines.append(f"  {mark} {rel}" + (f"  {why}" if why else ""))
        lines.append("komutlar:")
        lines += [f"  {k}: {v}" for k, v in dm.commands(spec)]
    errors, _ = dm.check(project, block)
    other = [e for e in errors if e[0] != "P1"]
    if other:
        lines.append(f"kurala uymayan {len(other)} dosya:")
        lines += [f"  [{c}] {rel}: {m}" for c, rel, m in other]
    mv = dm.group_moves(dm.moves(project, spec), dm.files(project), project)
    if mv:
        lines.append("taşıma önerileri (klasör satırında içindeki dosyalar aynı alt yollarla taşınır; betik ve workflow içindeki yol atıfları ayrıca güncellenir):")
        lines += [f"  {o} -> {n}" + (f"  ({c} dosya)" if c > 1 else "") for o, n, c in mv]
        lines.append("uygulamak için (proje kökünde):")
        for o, n, _ in mv:
            parent = str(Path(n.rstrip("/")).parent)
            move = f"git mv {shlex.quote(o.rstrip('/'))} {shlex.quote(n.rstrip('/'))}"
            lines.append(f"  {move}" if parent == "." else f"  mkdir -p {shlex.quote(parent)} && {move}")
    clash = dm.move_conflicts(project, spec)
    if clash:
        lines.append("önerilemeyen taşımalar (insan karar verir):")
        lines += [f"  {c}" for c in clash]
    return lines


def deploy_init(project: Path, scenario: str, envs: list[str], edge: list[str] | None, monitoring: bool | None,
                apps: list[str] | None, dry: bool) -> list[str]:
    """deploy: bloğunu yazar (insan kararı) ve eksik zorunlu dosyaların iskeletini açar; var olan dosyaya dokunmaz."""
    dm = deploymap()
    path = manifest_path(project)
    if not path.exists():
        raise LayoutError(f"{MANIFEST} yok; önce nightshift layout init ya da /nightshift:discover")
    prev = read_yaml(path).get("deploy")
    prev = prev if isinstance(prev, dict) else {}
    # verilmeyen seçenek eski bloktan gelir: yeniden koşmak önceki kararları silmez
    if not envs:
        envs = [e for e in (prev.get("environments") or []) if isinstance(e, str) and e not in dm.SCENARIOS[scenario]
                and e in dm.OPTIONAL_ENVS.get(scenario, ())]
    found_edge, found_mon = deploy_detect(project)
    if edge is None:
        edge = list(prev.get("edge") or []) if prev else found_edge
    if monitoring is None:
        monitoring = bool(prev.get("monitoring")) if prev else found_mon
    if apps is None:
        apps = list(prev.get("apps") or []) or dm.detect_apps(project)
        root_top = str(read_yaml(path).get("root") or "").strip("./").split("/")[0]
        if not prev.get("apps") and root_top and root_top not in apps and (project / root_top).is_dir() and root_top not in ("src", dm.ROOT):
            apps.append(root_top)
    else:
        absent = [a for a in apps if not (project / a).is_dir()]
        if absent:
            raise LayoutError(f"uygulama klasörü yok: {', '.join(absent)} (--app var olan bir klasör olmalı; verilen liste eskisinin yerini alır)")
    try:
        spec = dm.parse_spec({"scenario": scenario, "environments": list(dm.SCENARIOS[scenario]) + envs,
                              "edge": edge, "monitoring": monitoring, "apps": sorted(apps)})
    except ValueError as exc:
        raise LayoutError(str(exc))
    text, old = dm.set_block(path.read_text(encoding="utf-8"), spec)
    planned = dm.moves(project, spec)
    incoming = {new: old_ for old_, new in planned}   # taşınınca gelecek dosyaya iskelet açılmaz
    same = old is not None and old == dm.block_text(spec)
    head = "değişmiyor" if same else ("yazılacak" if dry else "yazıldı")
    out = [f"{path.relative_to(project)}: deploy bloğu {head}" + (" (eski blok değişti)" if old and not same else "")]
    if not same:
        out.append(("yeni blok:\n" if dry else "blok:\n") + "".join("  " + ln for ln in dm.block_text(spec).splitlines(keepends=True)).rstrip("\n"))
    missing = []
    for rel in dm.required(spec):
        if (project / rel).exists():
            continue
        if rel in incoming:
            out.append(f"taşınınca gelir: {incoming[rel]} -> {rel}")
            continue
        variants = sorted((project / rel).parent.glob("Dockerfile.*")) if rel.endswith("/Dockerfile") and (project / rel).parent.is_dir() else []
        if variants:
            out.append(f"iskelet açılmadı: {rel} (var olan {', '.join(v.name for v in variants)} tek Dockerfile'a çevrilir; P7)")
            continue
        missing.append(rel)
    if str(read_yaml(path).get("profile") or "") == "sql" and not (project / dm.ROLES).exists() \
            and not any("CREATE ROLE" in dm._read(project / r) for r in dm.files(project) if r.startswith(f"{dm.ROOT}/data/")):
        out.append(f"veritabanı rolleri{' (yazılacak)' if dry else ''}: {dm.ROLES} (göç rolü ve uygulama rolü; .env'e "
                   "MIGRATION_DB_USER, MIGRATION_DB_PASSWORD, APP_DB_USER, APP_DB_PASSWORD ve MIGRATION_DATABASE_URL ekle)")
        if not dry:
            target = project / dm.ROLES
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(dm.ROLES_SCRIPT, encoding="utf-8")
            target.chmod(0o755)
    for rel in missing:
        out.append(f"iskelet{' (yazılacak)' if dry else ''}: {rel}")
        if not dry:
            target = project / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(dm.skeleton(rel, spec), encoding="utf-8")
            if rel.endswith(".sh"):
                target.chmod(0o755)
    if not dry:
        path.write_text(text, encoding="utf-8")
    out += scenario_notes(project, prev.get("scenario"), spec, planned)
    if old and old != dm.block_text(spec):
        out.append("eski blok:\n" + "".join("  " + ln for ln in old.splitlines(keepends=True)).rstrip("\n"))
    out.append(f"uygulamalar (Dockerfile zorunlu): {', '.join(spec.apps) or 'yok'}; yanlışsa --app ile ver (liste eskisinin yerini alır)")
    left = [a for a in dm.detect_apps(project) if a not in spec.apps]
    if left:
        out.append(f"Dockerfile'ı olup listede olmayan: {', '.join(left)} (dağıtılıyorsa --app ile ekle)")
    out.append("var olan dosyalara dokunulmadı" + (f"; {len(planned)} dosya için taşıma önerisi var: nightshift layout deploy" if planned else ""))
    out.append("sonra: nightshift layout check (P1 eksik, P8 doldurulmamış iskelet); içerik nightshift:deployer işidir")
    return out


def deploy_detect(project: Path) -> tuple[list[str], bool]:
    """Blok ilk kez yazılırken var olan dosyalardan kenar ve izleme (eski yerdekiler önerilen yerleriyle)."""
    dm = deploymap()
    edge, mon = [], False
    for rel in dm.files(project):
        if not rel.startswith(dm.ROOT + "/"):
            continue
        inner = rel[len(dm.ROOT) + 1:]
        target = dm.suggest(inner) or inner
        for e in dm.EDGES:
            if target.startswith(f"edge/{e}/") and e not in edge:
                edge.append(e)
        mon = mon or target.startswith("monitoring/") or target == "docker/compose.monitoring.yaml"
    return [e for e in dm.EDGES if e in edge], mon


def scenario_notes(project: Path, before, spec, planned: list[tuple[str, str]]) -> list[str]:
    """Yeni blokla yerinde kalmayacak dosyalar ve senaryo değişikliğinin elle yapılacak işi (yazmadan önce görünür)."""
    dm = deploymap()
    out = []
    moving = {o for o, _ in planned}
    bad = [(rel, m) for rel in dm.files(project) if rel not in moving
           for c, m in dm.classify(rel, spec) if c in ("P2", "P3")]
    if bad:
        out.append(f"yeni blokla yerinde olmayan {len(bad)} dosya (check hata sayar; taşıma ya da birleştirme deployer görevidir):")
        out += [f"  {rel}: {m}" for rel, m in bad[:12]] + ([f"  … {len(bad) - 12} dosya daha"] if len(bad) > 12 else [])
    single = project / dm.ROOT / "docker" / "compose.yaml"
    if spec.scenario != "single" and single.is_file():
        out.append("compose.yaml bölünecek: yerel servisler compose.development.yaml'a, sunucu servisleri compose.production.yaml'a"
                   + (" (ortak tanımlar compose.base.yaml'a; ortam dosyaları extends ile alır)" if spec.scenario == "staged" else ""))
    if spec.scenario == "staged" and before not in (None, "staged") and (project / dm.ROOT / "docker" / "compose.production.yaml").is_file():
        out.append("staged: var olan compose.production.yaml servisleri compose.base.yaml'dan extends ile alacak biçimde düzenlenir")
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────
def main(argv: list[str], project: Path) -> int:
    p = argparse.ArgumentParser(prog="nightshift layout", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="yerleşim ve import kurallarını denetle")
    c.add_argument("--json", action="store_true")
    c.add_argument("--since", metavar="REF", help="ayrıca bu commit'ten beri değişen dosyalardaki hataları ayrı say (işin payı; çıkış kodu değişmez)")
    s = sub.add_parser("scaffold", help="paketi doğru yerde aç ve envantere yaz")
    s.add_argument("layer")
    s.add_argument("name")
    s.add_argument("--kind")
    s.add_argument("--traits", help="infra istemcisinin rol dosyaları, virgülle: errors,types,parse,credentials,verify (issue #13)")
    s.add_argument("--position", choices=["first", "last"], default="first", help="sıralı katmanda yer (first: diğerlerini kullanabilir)")
    s.add_argument("--purpose", help="paketin amacı, tek cümle (__init__ docstring'i; verilmezse yer tutucu kalır, D1)")
    a = sub.add_parser("anchor", help="çapa: proje haritası; hedef verilirse paketin ayrıntısı")
    a.add_argument("target", nargs="?", help="katman/paket (ör. features/billing)")
    a.add_argument("concept", nargs="?", help="yalnız bu kavramın akışları ayrıntılı (ör. orders); büyük feature'da")
    a.add_argument("--files", action="store_true", help="kavram haritası olan feature'da dosya listesini de göster")
    v = sub.add_parser("verify", help="akış kontrol listesi (niyet = kod = test)")
    v.add_argument("target", nargs="*", help="akış kimlikleri ya da feature'lar (ör. identity.identity.register identity.password billing); boşsa hepsi")
    v.add_argument("--run", action="store_true", help="her dalın testini koş (tests.run)")
    v.add_argument("--base", help="bu git ref'ten bu yana değişen paketleri kullanan akışları da ekle")
    v.add_argument("--json", action="store_true")
    v.add_argument("--all", action="store_true", help="tam akışları ve ✓ satırlarını da göster (varsayılan: yalnız eksikler)")
    fl = sub.add_parser("flow", help="tek akış dosya açmadan: niyet, giriş (kodda nerede), servis, adımlar, dallar ve testleri")
    fl.add_argument("target", help="akış kimliği (ör. billing.catalog.admin.create_plan); sonu ya da başı tek akışa denk gelirse yeter")
    fl.add_argument("--part", choices=["intent", "entry", "steps", "outcomes"], help="yalnız bu bölüm (outcomes: dallar ve testleri)")
    au = sub.add_parser("audit", allow_abbrev=False, help="harita denetimi: yapı, kapsam, niyet = kod, test bağı ve kartlar tek raporda (script; token harcamaz)")
    au.add_argument("target", nargs="?", help="yalnız bu feature (ör. billing)")
    au.add_argument("--details", action="store_true", help="her bulguyu dosya:satır ile listele")
    au.add_argument("--write-tests", action="store_true", help="dalı sınayan tek test bulunan 'test: eksik' satırlarına o testi yaz")
    pl = sub.add_parser("plan", help="akışların kodda eksik kalanları, inşa sırasıyla")
    pl.add_argument("target", nargs="?")
    im = sub.add_parser("impact", help="değişen dosyaların etkilediği paketler, akışlar ve koşulacak testler")
    im.add_argument("files", nargs="*", help="proje-göreli yollar (boşsa git diff)")
    im.add_argument("--base", help="karşılaştırılacak git ref (yüzey değişimi için)")
    im.add_argument("--json", action="store_true")
    o = sub.add_parser("ownership", help="haritadan risk alanları taslağı (.claude/ownership.yaml); --write yoksa yalnız basar")
    o.add_argument("--write", action="store_true", help="dosya yoksa yaz (insan gözden geçirir)")
    b = sub.add_parser("baseline", help="mevcut ihlalleri taban listesine yaz (yalnız küçülür)")
    b.add_argument("--accept-growth", action="store_true", help="listeyi büyüt (insan kararı)")
    b.add_argument("--list", action="store_true", help="yazmadan listele: kural ve pakete göre sayılar")
    b.add_argument("--details", action="store_true", help="--list ile: her kaydı tek tek bas")
    sy = sub.add_parser("system", help="dış kaynaklar (arch/resources.yaml): kaynak → infra paketi → kullananlar → ortam anahtarı → compose; sapmalar. Yazmaz")
    sy.add_argument("--resource", metavar="AD", help="yalnız bu kaynak")
    i = sub.add_parser("init", help="architecture.yaml kur")
    i.add_argument("standard")
    i.add_argument("--profile")
    i.add_argument("--root")
    i.add_argument("--discover", action="store_true", help="var olan projeden envanter, sıra, profil ve sahiplik çıkar")
    for name, helptext in (("api", "paketin dışa açık yüzeyi imzalarıyla (dosya açmadan kullanmak için)"),
                           ("find", "bir ad nerede: sınıf, metot, uç, akış, hata kodu, kayıt anahtarı, test -> dosya:satır"),
                           ("errors", "feature'ın hata kodları: değer, HTTP durumu, atıldığı yer, akış dalı ve testi")):
        x = sub.add_parser(name, help=helptext)
        x.add_argument("target")
        if name == "api":
            x.add_argument("name", nargs="?", help="yalnız bu sınıf ya da fonksiyon (büyük pakette)")
    f = sub.add_parser("facts", help="arch/entries, auth, tests, runtime dosyalarını koddan yeniden üret")
    f.add_argument("--run", nargs="*", metavar="TÜR", help="bu test türlerini koş ve tests.yaml verified'a yaz (boşsa hepsi)")
    sub.add_parser("packages", help="paket kartları okuma sırasıyla: durum (bekliyor, onaylandı, bayat) ve sıradaki")
    rv = sub.add_parser("review", help="paketi ya da akışı gözden geçirildi işaretle (insan kararı; tarih ve kaynak özeti yazılır)")
    rv.add_argument("package", help="katman/paket (ör. lib/auth) ya da akış kimliği (ör. billing.reconcile.run)")
    rv.add_argument("--state", choices=["doğru", "yanlış", "bilmiyorum"], help="akış için: kullanıcının cevabı (akışta zorunlu)")
    rv.add_argument("--note", default="", help="akış için: kullanıcının kararları, kısa (ör. \"rapor her koşuda gider: böyle kalsın\")")
    fd = sub.add_parser("flow-diff", help="akış dosyalarındaki değişiklik yalnız açıklama mı (summary, do, note): "
                                          "niyet değiştiyse (dal, hata kodu, giriş, test, paket) 1 ile çıkar")
    fd.add_argument("--base", default="HEAD", help="karşılaştırılacak git ref (varsayılan HEAD: commit'lenmemiş değişiklik)")
    rs = sub.add_parser("reviews", help="akışların gözden geçirme durumu: bakılmadı, doğru, yanlış, bilmiyorum, bayat")
    rs.add_argument("target", nargs="?", help="feature ya da akış (ör. billing)")
    rs.add_argument("--rehash", action="store_true", help="eski sürümün kayıtlarını yeni özete çevir (açıklama yazmadan önce; "
                                                          "yalnız bakıldığından beri değişmemiş akışlar)")
    sub.add_parser("flows-migrate", help="eski arch/flows/<feature>.yaml dosyalarını <feature>/<kavram>.yaml düzenine böl, "
                                         "iç içe klasörleri noktalı dosya adına (<kavram>.<alt>.yaml) taşı; "
                                         "değişen kimlikleri basar, taban listesini yeni yollara çevirir")
    sub.add_parser("deploy", help="dağıtım haritası: senaryo, ortamlar, dosyaların durumu, komutlar, kurala uymayanlar ve taşıma önerileri (yazmaz)")
    di = sub.add_parser("deploy-init", help="deploy: bloğunu yaz ve eksik zorunlu dosyaların iskeletini aç (insan kararı; var olan dosyaya dokunmaz)")
    di.add_argument("scenario", choices=["single", "local-prod", "staged"])
    di.add_argument("--env", action="append", default=[], help="isteğe bağlı ortam (staged: qa)")
    di.add_argument("--edge", action="append", choices=["nginx", "cloudflare", "none"], help="verilmezse eski bloktaki kalır; none: kenar yok")
    di.add_argument("--monitoring", action=argparse.BooleanOptionalAction, default=None, help="verilmezse eski bloktaki kalır")
    di.add_argument("--app", action="append", help="Dockerfile'ı olan uygulama klasörü (boşsa kökte paket tanımı olan klasörler)")
    di.add_argument("--dry-run", action="store_true", help="yazmadan ne yazılacağını göster")
    d = sub.add_parser("draft", help="var olan koddan akış taslağı (arch/flows/<feature>/<kavram>.yaml) üret; yazmaz, ekrana basar")
    d.add_argument("feature", help="feature adı; --sync ile akış kimliği (<feature>.<kavram>.<ad>)")
    d.add_argument("--sync", action="store_true",
                   help="tek akışın adımlarını koddan yeniden yazar (do/note/writes korunur; giriş, dallar, testler değişmez)")
    args = p.parse_args(argv)
    try:
        if args.cmd == "check":
            errors, warns = check(project)
            if args.json:
                src = load(project).src.relative_to(project).as_posix()   # kod yolları bu köke göredir
                print(json.dumps({"root": src, "errors": errors, "warnings": warns, "baseline": getattr(check, "hidden", 0)}, ensure_ascii=False, indent=2))
            else:
                cfg = load(project)
                if cfg.mapped:
                    list_files(cfg)
                # tek akış (stdout): hatalar önce, sonra uyarılar; '| grep' hiçbirini kaçırmaz
                # eşlemeli yerleşimde önce mantıksal yol gerçeğe çevrilir, sonra proje kökünün öneki eklenir
                for r, path, msg in errors:
                    print(f"HATA   [{r}] {repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                for r, path, msg in warns:
                    print(f"uyarı  [{r}] {repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                base = getattr(check, "hidden", 0) if not cfg.ts else 0
                tail = f" · tabanda {base} eski hata (nightshift layout baseline --list)" if base else ""
                print(f"layout: {len(errors)} hata, {len(warns)} uyarı{tail}")
                if args.since:
                    proc = subprocess.run(["git", "diff", "--name-only", "--no-renames", args.since], cwd=project, capture_output=True, text=True)
                    if proc.returncode != 0:
                        raise LayoutError(f"--since {args.since}: {proc.stderr.strip()[:200]}")
                    extra = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=project, capture_output=True, text=True).stdout
                    changed = set(proc.stdout.split()) | set(extra.split())
                    mine = [e for e in errors if repo_path(cfg, cfg.show(e[1])) in changed]
                    print(f"işin payı (--since {args.since}): değişen {len(changed)} dosyada {len(mine)} hata; kalan {len(errors) - len(mine)} hata bu dosyaların dışında (önceden kalma)")
                    for r, path, msg in mine:
                        print(f"  [{r}] {repo_path(cfg, cfg.show(path))}: {cfg.show(msg)}")
                if base and errors and not cfg.ts:
                    known = {r for r, _, _ in archmap().load_baseline(cfg)}
                    dep = getattr(check, "deploy_codes", set())
                    fresh = sorted({r for r, _, _ in errors} - known - dep)
                    if fresh:   # sürüm yükseltmesi yeni kural getirdiyse kullanıcı ne yapacağını bilsin
                        print(f"not: {', '.join(fresh)} tabanda hiç yok; nightshift sürümü yeni kural getirdiyse bu eski kod demektir. "
                              "Tabana almak insan kararıdır: nightshift layout baseline --accept-growth (ya da önce düzelt)")
                if dep := sorted({r for r, _, _ in errors} & getattr(check, "deploy_codes", set())):
                    print(f"not: dağıtım kuralları ({', '.join(dep)}) tabana girmez (deploy bloğu bir tercihtir). Düzeltmek: "
                          "nightshift layout deploy taşıma önerilerini ayrı bir dağıtım işinde uygula (nightshift:deployer)")
            return 1 if errors else 0
        if args.cmd in ("anchor", "flow", "verify", "plan", "impact", "api", "find", "errors", "system"):
            return code_command(project, args)
        if args.cmd == "audit":
            cfg = load(project)
            if cfg.ts:
                raise LayoutError("audit frontend için yok; nightshift layout verify kullan")
            res_check = check(project)
            am, aud = archmap(), archaudit()
            proj = am.Project(cfg, list_files(cfg))
            try:
                res = aud.audit(proj, am, archfacts(), res_check, args.target)
            except ValueError as exc:
                raise LayoutError(f"audit: {exc}") from None
            if args.write_tests:
                done, skipped = aud.write_tests(proj, res)
                for line in done:
                    print(cfg.show(f"yazıldı  {line}"))
                for line in skipped:
                    print(cfg.show(f"yazılamadı  {line}  (dal satırı bulunamadı ya da test değeri eksik değil: elle yaz)"))
                print(f"audit: {len(done)} dal testine bağlandı (kapsam: {args.target or 'bütün proje'}); git diff ile gözden geçir, sonra nightshift layout facts")
                return 0
            print("\n".join(cfg.show(x) for x in aud.render(res, args.details)))
            return 0
        if args.cmd == "baseline":
            if args.details and not args.list:
                raise LayoutError("--details yalnız --list ile")
            print("\n".join(baseline_list(project, args.details)) if args.list else baseline(project, args.accept_growth))
            return 0
        if args.cmd == "flows-migrate":
            cfg = load(project)
            try:
                moved, renamed, refs = archmap().migrate_flows(cfg)
            except ValueError as exc:
                raise LayoutError(f"flows-migrate: {exc}") from None
            if not moved:
                print("flows-migrate: eski düzende akış dosyası yok")
                return 0
            for old, new in moved:
                print(f"{old} -> {', '.join(new)}")
            if renamed:
                print(f"kimliği değişen {len(renamed)} akış (düz feature: kavram = feature adı):")
                for o, n in renamed.items():
                    print(f"  {o} -> {n}")
            for rel in refs:
                print(f"uyarı: {rel} eski kimlik geçiriyor; elle güncelle")
            print("sonra: nightshift layout facts (türetilen dosyalar yeni kimlikleri alır), nightshift layout check")
            return 0
        if args.cmd == "ownership":
            print("\n".join(write_ownership(project)) if args.write else ownership_draft(project)[0])
            return 0
        if args.cmd == "scaffold":
            traits = tuple(t.strip() for t in (args.traits or "").split(",") if t.strip())
            for line in scaffold(project, args.layer, args.name, args.kind, args.position, args.purpose, traits):
                print(line)
            return 0
        if args.cmd == "facts":
            cfg = load(project)
            am, af = archmap(), archfacts()
            proj = am.Project(cfg, list_files(cfg))
            if work_worktree(cfg):   # iş worktree'si: yazılırsa dal kapsam dışı dosya taşır, kapanış reddeder
                stale = [rel for rel, text in af.build(proj, am).items()
                         if not (project / rel).exists() or (project / rel).read_text(encoding="utf-8") != text]
                print("facts: iş worktree'sinde türetilen dosyalar yazılmaz; kapanışta ana dalda yenilenir"
                      + (f". Değişecekler: {', '.join(stale)}" if stale else ". Değişecek dosya yok"))
                if args.run is not None:
                    print("facts --run: testler koşulmadı (doğrulanmış test sayıları ana dalda yazılır)", file=sys.stderr)
                    return 1
                return 0
            if args.run is not None:
                root = am.tests_root(cfg)
                kinds = args.run or sorted(d.name for d in root.iterdir() if d.is_dir() and any(d.rglob("test_*.py")))
                path = project / "arch/tests.yaml"
                base, verified = af.split_verified(path.read_text(encoding="utf-8")) if path.exists() else ("", "")
                rows = {line.split(":")[0].strip(): line for line in verified.splitlines()[1:] if line.startswith("  ")}
                for k in kinds:
                    rows[k] = af.run_kind(proj, am, k)
                    print(rows[k].strip())
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(af.tests_doc(proj, am, "verified:\n" + "\n".join(rows[k] for k in sorted(rows))), encoding="utf-8")
            changed = af.write(proj, am)
            print("facts: " + (", ".join(changed) + " yenilendi" if changed else "hepsi güncel"))
            return 0
        if args.cmd == "flow-diff":
            lines, changed = flow_diff(project, args.base)
            for line in lines:
                print(line)
            return 1 if changed else 0
        if args.cmd in ("packages", "review", "reviews"):
            cfg = load(project)
            am, af = archmap(), archfacts()
            proj = am.Project(cfg, list_files(cfg))
            if args.cmd == "reviews" and args.rehash:
                try:
                    n = af.rehash_reviews(proj, am, args.target)
                except ValueError as exc:
                    raise LayoutError(str(exc))
                print(f"reviews: {n} kayıt yeni özete çevrildi" if n else "reviews: çevrilecek eski kayıt yok")
                return 0
            if args.cmd == "reviews":
                try:
                    rows = af.flow_review_states(proj, am, args.target)
                except ValueError as exc:
                    raise LayoutError(str(exc))
                if not rows:
                    raise LayoutError(f"akış yok: {args.target or '(proje)'}")
                count = {}
                for _, st, _, _ in rows:
                    count[st] = count.get(st, 0) + 1
                done = count.get("doğru", 0)
                print(f"akışlar: {len(rows)} · doğru {done} · " + " · ".join(
                    f"{k} {count[k]}" for k in ("yanlış", "bilmiyorum", "bayat", "bakılmadı") if count.get(k)))
                for ident, st, at, note in rows:
                    print(f"  {st:10} {ident}" + (f"  {at}" if at else "") + (f"  {note}" if note else ""))
                return 0
            if args.cmd == "review" and proj.flow(args.package):
                from datetime import date
                if not args.state:
                    raise LayoutError("akış için --state doğru|yanlış|bilmiyorum gerekir (kullanıcının cevabı)")
                try:
                    path = af.record_review(proj, am, args.package, args.state, args.note, date.today().isoformat())
                except ValueError as exc:
                    raise LayoutError(str(exc))
                print(f"{args.package}: {args.state} ({path})")
                return 0
            if args.cmd == "review":
                from datetime import date
                if args.state or args.note:
                    raise LayoutError(f"akış yok: {args.package} (--state ve --note yalnız akış içindir)")
                try:
                    print(f"onaylandı: {af.approve(proj, am, args.package.rstrip('/'), date.today().isoformat())}")
                except ValueError as exc:
                    raise LayoutError(str(exc))
                return 0
            states = af.review_states(proj)
            done = sum(1 for _, st, _ in states if st == "onaylandı")
            print(f"paketler: {len(states)} · onaylandı {done} · kalan {len(states) - done} (okuma sırası: infra, lib, feature'lar)")
            nxt = next((pkg for pkg, st, _ in states if st != "onaylandı"), None)
            for pkg, st, at in states:
                print(f"  {'→' if pkg == nxt else ' '} {pkg:32} {st}{' ' + at if at else ''}  {af.card_path(pkg)}")
            return 0
        if args.cmd == "deploy":
            print("\n".join(deploy_report(project)))
            return 0
        if args.cmd == "deploy-init":
            edge = None if args.edge is None else [e for e in args.edge if e != "none"]
            for line in deploy_init(project, args.scenario, args.env, edge, args.monitoring, args.app, args.dry_run):
                print(line)
            return 0
        if args.cmd == "draft" and args.sync:
            for line in sync_flow(project, args.feature):
                print(line)
            return 0
        if args.cmd == "draft":
            cfg = load(project)
            try:
                text = archmap().draft(archmap().Project(cfg, list_files(cfg)), args.feature)
            except ValueError as exc:
                raise LayoutError(f"{exc} (envanter: {', '.join(cfg.inventory.get('features', [])) or 'boş'})") from None
            print(cfg.show(text), end="")
            return 0
        if args.discover:
            if args.standard != "backend":
                raise LayoutError("--discover yalnız backend için")
            for line in discover(project, args.root):
                print(line)
            return 0
        for line in init(project, args.standard, args.profile, args.root):
            print(line)
        return 0
    except LayoutError as exc:
        print(f"nightshift layout: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
