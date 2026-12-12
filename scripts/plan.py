"""nightshift plan: fazlar ve görevler (.claude/plan/), katman sıralı çakışmasız dağıtım, görev kartı, arşiv.

bin/nightshift yükler ve kendini (`c`) verir: mini YAML, iş kayıtları ve Refuse oradan gelir. Yalnız standart kütüphane.

Dosyalar:
  .claude/plan/index.yaml     fazlar, her biri tek satır
  .claude/plan/P<n>.yaml      faz: başlık, amaç, çıkış akışları, görevler (her görev tek satır)
  .claude/plan/backlog.yaml   birikim: fazsız bulgular, paket + konu başına tek madde (nightshift flag --backlog)
  .claude/plan/M.yaml         bakım şeridi: faz dışı küçük düzeltmeler (görev başına onay; faz geçişini tutmaz)
  .claude/plan/archive/       biten fazlar ve özetleri (P<n>.summary.md)
Görev durumunu (status, work, on) yalnız nightshift yazar; asıl kaynak iş kaydıdır (W-xxxx).
"""
from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path

PHASE = re.compile(r"^P(\d+)$")
LANE = "M"            # bakım şeridi (issue #9): kalıcı, faz değil; durumu hep "lane"
TASK = re.compile(r"^(P\d+|M)-([A-Z])(\d+)$")
KINDS = ("build", "test", "fix", "arch")
FINISHED = {"done", "dropped"}
HELD = {"taken", "blocked", "waiting"}          # paketi tutan görev durumları
SIDE = "side"   # side/<alan>: kaynak kökü dışındaki uygulama ya da dağıtım (ör. frontend, deploy); katman sırasına girmez, sırası --after ile
TASK_KEYS = ("kind", "title", "touches", "flows", "after", "from", "status", "on", "work", "note")
WAIT_STATE = "bagimlilik-bekliyor"
MAX_TASKS = 40
CARD_LINES = 40
UNKNOWN_TIER = 9


# ── Yazım: görev başına tek satır ────────────────────────────────────────────────────────────
YES, NO = {"true", "yes"}, {"false", "no"}


def word(v) -> str:
    """YAML değeri küçük harfli düz söz: True/"True"/yes -> "true"/"yes"; karşılaştırma YES/NO kümeleriyle."""
    return str(v).strip().lower() if v is not None else ""


def emit(c, v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(emit(c, x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {emit(c, x)}" for k, x in v.items() if x not in (None, [], "")) + "}"
    if v is True or v is False:
        return "true" if v else "false"
    return c._emit_scalar(v) if v != "" else '""'


def render_index(c, phases: dict) -> str:
    lines = ["# nightshift plan: fazlar (her faz .claude/plan/<P>.yaml; biten faz archive/ altında).",
             "# Yapıyı yalnız ana oturum nightshift plan komutlarıyla değiştirir; durum alanlarını nightshift yazar."]
    lines.append("phases:" if phases else "phases: {}")
    lines += [f"  {pid}: {emit(c, row)}" for pid, row in phases.items()]
    return "\n".join(lines) + "\n"


def render_phase(c, pid: str, ph: dict) -> str:
    lines = [f"# {pid} fazı. Görev satırlarının status, work ve on alanlarını yalnız nightshift yazar; elle düzenleme."]
    lines.append(f"title: {emit(c, ph.get('title') or '')}")
    lines.append(f"goal: {emit(c, ph.get('goal') or '')}")
    lines.append(f"exit: {emit(c, ph.get('exit') or [])}   # faz ancak bu akışlar tamamlanmış görevlerle verify edilince biter")
    lines.append(f"status: {ph.get('status') or 'planned'}")
    if ph.get("approved"):
        lines.append(f"approved: {emit(c, ph['approved'])}   # plan onayı: kullanıcının sözü, kapsadığı görevler, riskli olanlar")
    if ph.get("accepted_skips"):
        lines.append(f"accepted_skips: {emit(c, ph['accepted_skips'])}   # faz çıkışında kullanıcının sözüyle kabul edilen atlanan testler")
    tasks = ph.get("tasks") or {}
    lines.append("tasks:" if tasks else "tasks: {}")
    for tid, t in tasks.items():
        lines.append(f"  {tid}: {emit(c, {k: t.get(k) for k in TASK_KEYS})}")
    return "\n".join(lines) + "\n"


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def approval(ph: dict) -> dict:
    """Fazın plan onayı; bozuk ya da elle yazılmış (eşleme olmayan) değer onay sayılmaz."""
    ap = ph.get("approved")
    return ap if isinstance(ap, dict) and isinstance(ap.get("tasks"), list) else {}


def phase_no(pid: str) -> int:
    m = PHASE.match(pid)
    return int(m.group(1)) if m else (10 ** 6 if pid == LANE else 0)   # şerit bütün fazlardan sonra gelir


def flow_id(f: str) -> str:
    return f.split("#", 1)[0]


def package_defs(ap, pkg: str) -> dict:
    """Paketin modüllerinde üst düzeyde tanımlı sınıf ve işlevler: ad -> düğüm."""
    return {n: node for m in ap.idx.mods.values() if m.path == pkg or m.path.startswith(pkg + "/")
            for n, node in {**m.classes, **m.funcs}.items()}


def call_names(call: str, found: dict) -> list[str]:
    """Akış adımının (call) kullanan paketten isteyeceği adlar: çağrılan sınıf ya da işlev ve kullananın vermek
    zorunda olduğu parametrelerin bu paketteki tipleri (In şemaları). Kısa metot adı (call: add) ad istemez."""
    head, _, meth = call.split(",")[0].strip().partition(".")
    is_method = any(isinstance(c, ast.ClassDef) and any(getattr(x, "name", None) == head for x in c.body) for c in found.values())
    if not head.isidentifier() or (not meth and head not in found and is_method):
        return []
    node = found.get(head)
    if isinstance(node, ast.ClassDef):
        node = next((n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == meth), None)
    names = [head]
    if node is not None:
        pos = [*node.args.posonlyargs, *node.args.args]
        required = pos[:len(pos) - len(node.args.defaults)] + [a for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is None]
        for a in (x.annotation for x in required if x.annotation):
            if isinstance(a, ast.Constant) and isinstance(a.value, str):   # ileri başvuru: "MediaIn"
                try:
                    a = ast.parse(a.value, mode="eval")
                except SyntaxError:
                    continue
            names += [x.id for x in ast.walk(a) if isinstance(x, ast.Name) and x.id in found and not x.id.startswith("_")]
    return list(dict.fromkeys(names))


def entry_packages(ap, entry: str) -> list[str]:
    """Akış girişinin yazıldığı, projede var olan paketler (interface/api, worker ...); call girişi paket dışına çıkmaz."""
    kind = ap.entry_kind(str(entry))
    if kind in ("job", "schedule"):
        return ["worker"]
    return [d for d, u in (ap.cfg.units or {}).items() if u.get("kind") == kind
            and d.partition("/")[2] in (ap.cfg.inventory.get(d.partition("/")[0]) or [])]


class Plan:
    def __init__(self, c, project, arch_root: Path | None = None):
        self.c, self.project = c, project
        self.dir = project.root / ".claude" / "plan"
        self.arch_root = arch_root or project.root
        self._std = None

    # ── dosyalar ──
    @property
    def index_path(self) -> Path:
        return self.dir / "index.yaml"

    def ready(self) -> bool:
        return self.index_path.exists()

    def require(self) -> None:
        if not self.ready():
            raise self.c.Refuse("plan yok: önce nightshift plan init")

    def index(self) -> dict:
        data = self.c.parse_yaml(self.index_path.read_text(encoding="utf-8")) or {}
        return dict(data.get("phases") or {})

    def write_index(self, phases: dict) -> None:
        write_atomic(self.index_path, render_index(self.c, phases))

    def phase_path(self, pid: str) -> Path:
        row = self.index().get(pid) or {}
        return self.dir / row["archive"] if row.get("archive") else self.dir / f"{pid}.yaml"

    def load(self, pid: str) -> dict:
        path = self.phase_path(pid)
        if not path.exists():
            raise self.c.Refuse(f"faz yok: {pid}")
        ph = self.c.parse_yaml(path.read_text(encoding="utf-8")) or {}
        ph["tasks"] = dict(ph.get("tasks") or {})
        for tid, t in ph["tasks"].items():
            if not isinstance(t, dict):
                raise self.c.Refuse(f"{path.name}: {tid} satırı bozuk (görev bir eşleme olmalı); dosyayı git'ten geri al")
            for key in ("touches", "flows", "after"):
                t[key] = list(t.get(key) or [])
        return ph

    def save(self, pid: str, ph: dict) -> None:
        write_atomic(self.phase_path(pid), render_phase(self.c, pid, ph))

    def live(self) -> dict:
        """Arşivlenmemiş fazlar: pid -> faz."""
        return {pid: self.load(pid) for pid, row in self.index().items() if not row.get("archive")}

    def find(self, tid: str) -> tuple[str, dict, dict]:
        m = TASK.match(tid)
        if not m:
            raise self.c.Refuse(f"geçersiz görev kimliği: {tid} (ör. P1-F01)", 2)
        pid = m.group(1)
        if pid not in self.index():
            raise self.c.Refuse(f"faz yok: {pid}")
        ph = self.load(pid)
        if tid not in ph["tasks"]:
            raise self.c.Refuse(f"görev yok: {tid}")
        return pid, ph, ph["tasks"][tid]

    def status_of(self, tid: str) -> str | None:
        try:
            return self.find(tid)[2].get("status")
        except self.c.Refuse:
            return None

    # ── standart: katman kodu, sırası, kayıt dosyaları ──
    def std(self):
        if self._std is None:
            lay = self.c.layout_module()
            try:
                cfg = lay.load(self.arch_root)
            except lay.LayoutError:
                cfg = None
            self._std = (lay, cfg, ((cfg.core.get("plan") if cfg else None) or {}))
        return self._std

    def manifest_error(self) -> str | None:
        """Mimari bildirimi var ama okunamıyorsa nedeni (yoksa None: bildirimsiz proje de plan kurabilir)."""
        lay, cfg, _ = self.std()
        if cfg is not None or not (self.arch_root / lay.MANIFEST).exists():
            return None
        try:
            lay.load(self.arch_root)
        except lay.LayoutError as exc:
            return str(exc)
        return None

    def layer_of(self, pkg: str) -> str:
        return pkg.split("/", 1)[0]

    def tier(self, pkg: str) -> int:
        _, cfg, pc = self.std()
        if cfg is None:
            return 0
        if self.layer_of(pkg) == SIDE:
            return max([int(v) for v in (pc.get("tiers") or {}).values()] or [0]) + 1
        return int((pc.get("tiers") or {}).get(self.layer_of(pkg), UNKNOWN_TIER))

    def deferred(self, tid: str) -> dict[str, str]:
        """Bu görevin kapanışında ertelenebilecek eksikler -> onları teslim edecek açık görev.
        "giriş:<akış>": aynı akışı üst katmanda taşıyan açık görev girişi ve HTTP durumunu yazar.
        "dal:<akış>#<dal>": o dalı adıyla taşıyan başka açık görev testini yazar.
        O görevlerin kapanışı akışı tam ister; faz da onlar bitmeden bitmez, yani hiçbir şey kaybolmaz."""
        pid, ph, t = self.find(tid)
        top = self.tiers(t)[1]
        out: dict[str, str] = {}
        for oid, o in self.with_active(pid, ph).items():
            if oid == tid or o.get("status") in FINISHED:
                continue
            for f in o.get("flows") or []:
                fid, _, branch = f.partition("#")
                if branch:
                    out.setdefault(f"dal:{fid}#{branch}", oid)
                elif self.tiers(o)[1] > top:   # akışı taşımayan alt görevde de: F8 (HTTP durumu) bütün projeye bakar
                    out.setdefault(f"giriş:{fid}", oid)
        return out

    def tiers(self, t: dict) -> tuple[int, int]:
        ts = [self.tier(p) for p in t.get("touches") or []] or [0]
        return min(ts), max(ts)

    def code(self, touches: list[str]) -> str:
        _, _, pc = self.std()
        layers = {self.layer_of(p) for p in touches}
        if len(layers) != 1:
            return "X"
        if layers == {SIDE}:
            return "U"
        return str((pc.get("codes") or {}).get(layers.pop(), "X"))

    def tier_names(self) -> dict[int, list[str]]:
        _, _, pc = self.std()
        out: dict[int, list[str]] = {}
        for layer, n in (pc.get("tiers") or {}).items():
            out.setdefault(int(n), []).append(layer)
        return out

    def validate_touch(self, pkg: str) -> None:
        _, cfg, _ = self.std()
        if not re.fullmatch(r"[a-z][a-z0-9_-]*(/[a-z][a-z0-9_-]*)?", pkg):
            raise self.c.Refuse(f"geçersiz paket: {pkg} (katman/ad, ör. infra/store)", 2)
        if self.layer_of(pkg) == SIDE:
            name = pkg.partition("/")[2]
            areas = self.project.ownership().get("areas") or {}
            if not name or not (name in areas or (self.project.root / name).is_dir()):
                raise self.c.Refuse(f"{pkg}: ne sahiplik alanı ne kök klasör (side/<alan>, ör. side/frontend, side/deploy)", 2)
            return
        if cfg is not None and self.layer_of(pkg) not in cfg.layers:
            raise self.c.Refuse(f"katman yok: {self.layer_of(pkg)} (katmanlar: {', '.join(cfg.layers)})", 2)

    # ── görevin dosyaları ──
    def task_files(self, t: dict, tid: str | None = None) -> tuple[list[str], list[str]]:
        """İş kaydının dosyaları ve ortak kayıt dosyaları (yalnız ekleme).
        Feature görevi girişini de yazar; aynı akışın girişini üst katmanda açık bir görev taşıyorsa yazmaz."""
        lay, cfg, pc = self.std()
        files: list[str] = []
        shared: list[str] = []
        kind = t.get("kind")
        if cfg is None:
            return [f"{p}/" for p in t.get("touches") or []], []
        root = cfg.src.relative_to(cfg.project).as_posix()
        tests = cfg.manifest.get("tests") or {}
        troot, groups = str(tests.get("root") or "tests"), list(tests.get("groups") or [])
        entry_later = bool(tid) and any(k.startswith("giriş:") for k in self.deferred(tid))
        for pkg in t.get("touches") or []:
            layer, _, name = pkg.partition("/")
            if layer == SIDE:   # kaynak kökü dışındaki uygulama: aynı adlı sahiplik alanının yolları, yoksa klasörün tamamı
                files += self.side_files(name)
                continue
            if kind != "test":
                if name:
                    files.append(f"{root}/{pkg}/")
                else:   # dosya-katman (bootstrap.py, main.py) klasör değildir
                    files.append(f"{root}/{layer}.py" if f"{layer}.py" in (cfg.core.get("root_files") or []) else f"{root}/{layer}/")
            if kind != "test" and name:
                files += self.migration_dirs(f"{root}/{pkg}/")
            if layer == "features" and name:
                files.append(f"{lay.FLOWS_DIR}/{name}/")   # akış sözleşmesi (değişikliği insan onayı ister)
                if kind != "test" and not entry_later:
                    for unit, u in (cfg.units or {}).items():
                        if u.get("handlers") and (cfg.src / unit).is_dir():
                            files.append(f"{root}/{unit}/{u['handlers']}/{name}.py")
            files += [f"{troot}/{g}/{pkg}/" for g in groups]
        if kind == "arch":
            files += [lay.MANIFEST, "arch/decisions.yaml"]
        if ".py" in cfg.exts:   # yeni paketin üst klasörlerindeki boş paket işaretleri (__init__.py): ortak, yalnız ekleme
            for f in files:
                if not f.endswith("/") or not (f.startswith(root + "/") or f.startswith(troot + "/")):
                    continue
                top = root if f.startswith(root + "/") else troot
                parts = f[len(top) + 1:].rstrip("/").split("/")
                for i in range(len(parts)):
                    marker = "/".join([top, *parts[:i], "__init__.py"])
                    if marker not in shared and marker not in files:
                        shared.append(marker)
        if kind != "test" and any(self.layer_of(p) != SIDE for p in t.get("touches") or []):
            for pattern in pc.get("registries") or []:
                if entry_later and pattern.startswith("interface/"):
                    continue  # giriş ve HTTP durumu üst katmandaki görevin
                for f in sorted(cfg.src.glob(pattern)):
                    rel = f"{root}/{f.relative_to(cfg.src).as_posix()}"
                    if f.is_file() and rel not in shared:
                        shared.append(rel)
        return list(dict.fromkeys(files)), shared

    def migration_dirs(self, pkg_dir: str) -> list[str]:
        """Paket, kilidi 'migrations' olan alandaysa (veri modeli) kaynak kökü dışındaki göç klasörleri de işindir:
        şema değişikliği modelle aynı işte yazılır."""
        areas = self.project.ownership().get("areas") or {}
        if not any("migrations" in (areas.get(n, {}).get("locks") or []) for n in self.c.areas_of(areas, pkg_dir + "x.py")):
            return []
        if not hasattr(self, "_migrations"):
            _, listing = self.c.git(["ls-files"], self.project.root)
            found: list[str] = []
            for rel in listing.splitlines():
                parts = rel.split("/")
                hit = next((i for i, x in enumerate(parts[:-1]) if x in ("migrations", "alembic")), None)
                if hit is not None and "node_modules" not in parts:
                    d = "/".join(parts[: hit + 1]) + "/"
                    if d not in found:
                        found.append(d)
            self._migrations = found
        return [d for d in self._migrations if not d.startswith(pkg_dir)]

    def side_files(self, name: str) -> list[str]:
        area = ((self.project.ownership().get("areas") or {}).get(name) or {})
        paths = [str(x) for x in area.get("paths") or []]
        return [x[:-2] if x.endswith("/**") else x for x in paths] or [f"{name}/"]

    def side_only(self, t: dict) -> bool:
        touches = t.get("touches") or []
        return bool(touches) and all(self.layer_of(p) == SIDE for p in touches)

    def union_attributes(self) -> list[str]:
        _, cfg, pc = self.std()
        if cfg is None:
            return []
        root = cfg.src.relative_to(cfg.project).as_posix()
        return [f"{root}/{p} merge=union" for p in pc.get("registries") or []]

    # ── değişiklikler ──
    def next_task_id(self, pid: str, ph: dict, code: str) -> str:
        used = [int(m.group(3)) for tid in ph["tasks"] if (m := TASK.match(tid)) and m.group(2) == code]
        return f"{pid}-{code}{(max(used) + 1 if used else 1):02d}"

    def add(self, pid: str, kind: str, title: str, touches: list[str], flows: list[str], after: list[str],
            frm: str | None = None, status: str | None = None) -> str:
        if kind not in KINDS:
            raise self.c.Refuse(f"tür şunlardan biri: {', '.join(KINDS)}", 2)
        if not touches:
            raise self.c.Refuse("en az bir --touch (katman/paket) gerekli", 2)
        bad = self.manifest_error()
        if bad:   # katman ve dosyalar bildirimden gelir; okunamazsa görev katmansız ve yanlış yollarla açılırdı
            raise self.c.Refuse(f"mimari bildirimi okunamadı, görev eklenmedi: {bad}")
        for p in touches:
            self.validate_touch(p)
        if pid == LANE:
            self.lane_fits(kind, touches)
            for a in after:
                if self.status_of(a) is None:
                    raise self.c.Refuse(f"after: görev yok: {a}", 2)
            self.ensure_lane()
            status = status or "proposed"   # şerit görevi tek tek onaylanır (nightshift plan approve M-..)
        ph = self.load(pid)
        if self.index()[pid].get("archive"):
            raise self.c.Refuse(f"{pid} arşivde; görev eklenemez")
        if ph.get("status") == "done":
            raise self.c.Refuse(f"{pid} bitti; yeni işi sıradaki fazda planla")
        for a in after:
            if self.status_of(a) is None:
                raise self.c.Refuse(f"after: görev yok: {a}", 2)
        tid = self.next_task_id(pid, ph, self.code(touches))
        ph["tasks"][tid] = {"kind": kind, "title": title, "touches": touches, "flows": flows, "after": after,
                            "from": frm, "status": status or ("proposed" if kind == "arch" else "todo")}
        self.save(pid, ph)
        return tid

    def lane_fits(self, kind: str, touches: list[str]) -> None:
        """Şerit küçük düzeltme taşır: mimari görev ve envanterde olmayan paket bir fazın arch görevidir."""
        if kind == "arch":
            raise self.c.Refuse("mimari görev bakım şeridine girmez: bir faza --kind arch ile ekle (ajan: nightshift flag <iş> ... --backlog)", 2)
        _, cfg, _ = self.std()
        for p in touches:
            layer, _, name = p.partition("/")
            inv = cfg.inventory.get(layer) if cfg is not None else None
            if inv is not None and name and name not in inv:
                raise self.c.Refuse(f"{p} envanterde yok: yeni paket bakım düzeltmesi değil; bir faza --kind arch görevi olarak ekle "
                                   "(ajan: nightshift flag <iş> ... --backlog)", 2)

    def with_active(self, pid: str, ph: dict) -> dict:
        """Fazın görevleri; şeritte ayrıca etkin fazınkiler (şerit işi borcunu ve bayrağını oraya bırakabilir)."""
        pool = dict(ph["tasks"])
        if pid == LANE:
            for qid, q in self.live().items():
                if qid != LANE and q.get("status") == "active":
                    pool.update(q["tasks"])
        return pool

    def ensure_lane(self) -> None:
        """Bakım şeridini ilk görevde açar (dosyası silindiyse yeniden): faz dışı küçük düzeltmeler; faz geçişini tutmaz."""
        index = self.index()
        if LANE in index and (self.dir / f"{LANE}.yaml").exists():
            return
        if not (self.dir / f"{LANE}.yaml").exists():   # index satırı kaybolmuş ama dosya duruyorsa görevleri korunur
            self.save(LANE, {"title": "Bakım şeridi", "goal": "faz dışı küçük düzeltmeler", "exit": [], "status": "lane", "tasks": {}})
        index[LANE] = {"title": "Bakım şeridi", "status": "lane"}   # dosya önce: index'te olup dosyası olmayan şerit planı kilitlerdi
        self.write_index(index)

    def edit(self, tid: str, title: str | None, flows: list[str], after: list[str],
             touches: list[str] | None = None, drop_flows: list[str] | None = None,
             drop_after: list[str] | None = None) -> list[str]:
        """Bitmemiş görevin akışını, paketini, after'ını ya da başlığını değiştirir (akış dosyası görevden sonra yazıldı,
        akış yanlış göreve bağlandı, alt katman işi üst paketten tek satır istiyor). Onaylı fazda görevin onay
        gerekçesi (riski) değişirse görev onaydan çıkar: kullanıcı yeniden onaylar ya da kapanışta işi onaylar.
        Görev alınmışsa iş kaydı nightshift rescope ile görevin yeni hâline getirilir."""
        pid, ph, t = self.find(tid)
        if t.get("status") in FINISHED:
            raise self.c.Refuse(f"{tid} bitti ya da düşürüldü (durum {t.get('status')}): düzenlenemez")
        touches, drop_flows, drop_after = touches or [], drop_flows or [], drop_after or []
        for x in touches:
            self.validate_touch(x)
        if pid == LANE:   # yazmadan önce: reddedilen genişleme dosyada kalmasın
            self.lane_fits(t.get("kind") or "fix", [x for x in touches if x not in (t.get("touches") or [])])
        unknown = [f for f in drop_flows if f not in (t.get("flows") or [])]
        if unknown:
            raise self.c.Refuse(f"{tid} bu akışı taşımıyor: {unknown[0]} (akışları: {', '.join(t.get('flows') or []) or 'yok'})", 2)
        stray = [x for x in drop_after if x not in (t.get("after") or [])]
        if stray:
            raise self.c.Refuse(f"{tid} bu görevi beklemiyor: {stray[0]} (after: {', '.join(t.get('after') or []) or 'yok'})", 2)
        for a in after:
            if self.status_of(a) is None:
                raise self.c.Refuse(f"after: görev yok: {a}", 2)
            if a == tid:
                raise self.c.Refuse("görev kendini bekleyemez", 2)
        before = self.risky(tid, t)
        widened = [x for x in touches if x not in (t.get("touches") or [])]
        self.set_task(tid, title=title or t.get("title"),
                      flows=[f for f in dict.fromkeys([*(t.get("flows") or []), *flows]) if f not in drop_flows],
                      after=[x for x in dict.fromkeys([*(t.get("after") or []), *after]) if x not in drop_after],
                      touches=list(dict.fromkeys([*(t.get("touches") or []), *touches])))
        pid, ph, t = self.find(tid)
        notes = []
        if t.get("work") and t.get("status") in HELD:
            notes.append(f"görevde açık iş var: nightshift rescope {t['work']} iş kaydını görevin yeni hâline getirir")
        ap = approval(ph)
        now = self.risky(tid, t)
        if pid == LANE and widened:
            if t.get("status") in ("todo", "failed"):   # şerit onayı görev başına: kapsam genişleyince yeniden onay
                self.set_task(tid, status="proposed")
                notes.append(f"kapsam genişledi: {tid} yeniden onay bekliyor (nightshift plan approve {tid})")
        if ap and tid in (ap.get("tasks") or []) and (now != before or (widened and now)):
            ap["tasks"] = [x for x in ap["tasks"] if x != tid]
            ap["risky"] = [x for x in ap.get("risky") or [] if x != tid]
            self.save(pid, ph)
            why = (f"onay gerekçesi değişti ({before or 'yok'} → {now or 'yok'})" if now != before
                   else f"onaylı kapsam genişledi (+{', '.join(widened)}; {now})")
            notes.append(f"{why}: {tid} onaydan çıktı; kullanıcı onaylarsa nightshift plan approve {pid} --why \"<sözü>\""
                         + (f" ya da kapanışta nightshift approve {t['work']}" if t.get("work") else ""))
        return notes

    def set_task(self, tid: str, **fields) -> None:
        pid, ph, t = self.find(tid)
        for k, v in fields.items():
            if v is None:
                t.pop(k, None)
            else:
                t[k] = v
        self.save(pid, ph)

    # ── durum aynası ──
    def task_status(self, rec: dict) -> str:
        s = rec.get("status")
        if s == "done":
            return "done"
        if s in ("abandoned", "cancelled"):
            return "failed"
        if s == "blocked":
            return "waiting" if (rec.get("block") or {}).get("state") == WAIT_STATE else "blocked"
        return "taken"

    def sync(self) -> list[str]:
        """İş kayıtlarından görev durumlarını yazar; bitmiş fazı kapatır. Değişenleri döner."""
        if not self.ready():
            return []
        recs = {r.get("id"): r for r in self.project.records()}
        changed: list[str] = []
        index = self.index()
        for pid, row in index.items():
            if row.get("archive"):
                continue
            ph = self.load(pid)
            dirty = False
            for tid, t in ph["tasks"].items():
                rec = recs.get(t.get("work"))
                if rec is None or t.get("status") == "dropped":  # düşürülen görev iş kaydından geri dirilmez
                    continue
                st = self.task_status(rec)
                on = rec.get("waiting_on") if st == "waiting" else None
                if t.get("status") != st or t.get("on") != on:
                    t["status"] = st
                    if on:
                        t["on"] = on
                    else:
                        t.pop("on", None)
                    dirty = True
                    changed.append(f"{tid} {st}")
            if ph.get("status") == "active" and ph["tasks"] and self.phase_complete(ph):
                ph["status"] = "done"
                row["status"] = "done"
                dirty = True
                changed.append(f"{pid} done")
            if dirty:
                self.save(pid, ph)
        self.write_index(index)
        return changed

    def phase_complete(self, ph: dict) -> bool:
        tasks = ph["tasks"].values()
        if not all(t.get("status") in FINISHED for t in tasks):
            return False
        if self.orphaned(ph):
            return False
        verified = {flow_id(f) for t in tasks if t.get("status") == "done" for f in t.get("flows") or []}
        return all(flow_id(f) in verified for f in ph.get("exit") or [])

    def orphaned(self, ph: dict) -> list[str]:
        """Kapanışta ertelenen eksiklerden teslim edecek görevi düşürülmüş olanlar: faz bunlarla bitmiş sayılmaz.
        Düşürülen görevin yerine aynı akışı (dal ertelemesinde aynı dalı ya da akışın tamamını) taşıyan, düşürülmemiş
        başka bir görev varsa eksik ona geçer: o görevin kapanışı akışı tam ister (issue #3)."""
        recs = {r.get("id"): r for r in self.project.records()}
        out = []
        for tid, t in ph["tasks"].items():
            for owner, _, key in (row.partition(" ") for row in (recs.get(t.get("work")) or {}).get("deferred") or []):
                if key.startswith("giriş:") and key[6:] not in {flow_id(f) for f in t.get("flows") or []}:
                    continue   # akışı taşımayan görev girişi yazmayacaktı, yalnız F8'i bekletti: teslim borcu yok
                st = (ph["tasks"].get(owner) or {}).get("status") if owner in ph["tasks"] else self.status_of(owner)
                if st not in (None, "dropped"):   # teslim edecek görev yok: açık (todo, taken) görev ileride teslim eder
                    continue
                kind, _, flow = key.partition(":")
                if any(self.inherits(oid, o, tid, kind, flow, recs) for oid, o in ph["tasks"].items()):
                    continue
                where = "girişin paketi (üst katman)" if kind == "giriş" else "dalın paketi"
                out.append(f"{tid}: {key} ertelenmişti, {owner} {st} (aynı akışı taşıyan görev ekle: nightshift plan add "
                           f"{tid.partition('-')[0]} --title … --touch <{where}> --flow {flow})")
        return out

    @staticmethod
    def inherits(oid: str, o: dict, tid: str, kind: str, flow: str, recs: dict) -> bool:
        """o görevi, tid'in ertelediği eksiği (giriş ya da dal) teslim eder mi: aynı akışı (dal için aynı dalı ya da
        akışın tamamını) taşır, düşürülmemiştir; bitmişse iş kaydı vardır ve kapanışta aynı eksiği kendisi de ertelememiştir.
        Test görevi giriş yazmaz, girişi devralmaz."""
        if oid == tid or o.get("status") == "dropped" or (kind == "giriş" and o.get("kind") == "test"):
            return False
        if not {flow, flow.partition("#")[0]} & set(o.get("flows") or []):
            return False
        if o.get("status") == "done":   # teslimin kanıtı iş kaydıdır: kaydı yoksa ya da aynı eksiği ertelediyse teslim etmemiştir
            rec = recs.get(o.get("work"))
            return rec is not None and not any(row.partition(" ")[2] == f"{kind}:{flow}" for row in rec.get("deferred") or [])
        return True

    # ── plan onayı ──
    def risky(self, tid: str, t: dict) -> str | None:
        """Görev kapanışta insan onayı isterdi: mimari görev ya da onay isteyen risk sınıfı. Plan onayında açıkça gösterilir."""
        if t.get("kind") == "arch":
            return "mimari görev (akış/paket/karar yazar)"
        files, shared = self.task_files(t, tid)
        try:
            area, risk = self.c.task_risk(self.project, files, shared)
        except self.c.Refuse as exc:
            return f"sınıf hesaplanamadı: {exc}"
        if self.c.requires_for(self.project, risk).get("approval"):
            return f"risk {risk or 'bilinmiyor'}" + (f" ({area})" if area else " (alan belirsiz)")
        return None

    def approval_gaps(self, pid: str, ph: dict) -> list[str]:
        """Plan onayının kapsamadığı canlı görevler (onaydan sonra eklenenler)."""
        covered = set(approval(ph).get("tasks") or [])
        return sorted(tid for tid, t in ph["tasks"].items() if t.get("status") not in FINISHED and tid not in covered)

    def decisions(self) -> list[dict]:
        return self.c.read_decisions(self.project)[0]

    def unsettled(self) -> list[dict]:
        """Geri dönüşü zor ama kullanıcının onaylamadığı kararlar: varsayım ya da açık soru (issue #10)."""
        return [d for d in self.decisions() if word(d.get("reversible")) in NO and word(d.get("status")) != "superseded"
                and (word(d.get("assumption")) in YES or word(d.get("status")) == "open")]

    def unsettled_refusal(self, what: str) -> None:
        bad = self.c.read_decisions(self.project)[1]
        if bad:   # okunamayan kayıt kapıyı açmaz; kullanıcıya sorulur
            raise self.c.Refuse(f"{what}: arch/decisions.yaml okunamadı ({bad}); kaydı düzelt ya da kullanıcıya göster", self.c.EXIT_LIMIT)
        open_ = self.unsettled()
        if open_:
            raise self.c.Refuse(f"{what}: geri dönüşü zor {len(open_)} karar kullanıcı onayı bekliyor (arch/decisions.yaml). "
                                "Kullanıcıya sor; onaylarsa kaydın assumption alanını kaldır ya da status: open yerine seçimi yaz\n  "
                                + "\n  ".join(f"{d.get('subject')}: {d.get('choice') or '?'}"
                                              + (" (varsayım)" if word(d.get("assumption")) in YES else " (açık)") for d in open_), self.c.EXIT_LIMIT)

    def superseded_leftovers(self) -> list[str]:
        """Yerine geçen kararın bağlı paketi kaynakta duruyor ve ona dokunan açık görev yok: temizlik önerisi."""
        _, cfg, _ = self.std()
        if cfg is None:
            return []
        root = cfg.src.relative_to(cfg.project).as_posix().strip("/") + "/"
        busy = [p for ph in self.live().values() for t in ph["tasks"].values() if t.get("status") not in FINISHED
                for p in t.get("touches") or []]
        out = []
        for d in self.decisions():
            if word(d.get("status")) != "superseded":
                continue
            raw = d.get("packages")
            pkgs = [raw] if isinstance(raw, str) else [x for x in raw if isinstance(x, str)] if isinstance(raw, list) else []
            known, shaped = [], False
            for x in pkgs:
                x = x.strip("/")
                x = x[len(root):] if x.startswith(root) else x
                parts = x.split("/")
                if len(parts) >= 2 and parts[0] in (cfg.inventory or {}):
                    shaped = True   # biçim doğru; klasör yoksa temizlik bitmiştir
                    if (cfg.src / parts[0] / parts[1]).is_dir():
                        known.append(f"{parts[0]}/{parts[1]}")
            if raw not in (None, [], "") and not shaped:
                out.append(f"karar yerine geçti: {d.get('subject')}; packages alanı kaynakta bir paket göstermiyor ({raw}): "
                           "temizlik önerilemedi (biçim: packages: [\"features/<ad>\"])")
            for pkg in dict.fromkeys(known):
                if any(p == pkg or p.startswith(pkg + "/") or pkg.startswith(p + "/") for p in busy):
                    continue
                out.append(f"karar yerine geçti: {d.get('subject')}" + (f" → {d['superseded_by']}" if d.get("superseded_by") else "")
                           + f"; bağlı paket hâlâ var: {pkg}. Temizlik: nightshift plan add <faz> --title \"Temizlik: {d.get('subject')}\" "
                           f"--touch {pkg} (paket bilerek kalıyorsa kararın packages alanından çıkar)")
        return out

    def approve_phase(self, pid: str, why: str, who: str) -> tuple[dict, list[str], list[str]]:
        errors, warnings = self.check(pid)
        if errors:
            raise self.c.Refuse(f"{pid} onaylanamaz, plan hataları:\n  " + "\n  ".join(errors) + f"\n(nightshift plan check {pid})")
        self.unsettled_refusal(f"{pid} onaylanamaz (plan bu kararların üstüne kurulur)")
        ph = self.load(pid)
        if ph.get("status") == "done":
            raise self.c.Refuse(f"{pid} zaten bitti")
        live = {tid: t for tid, t in ph["tasks"].items() if t.get("status") != "dropped"}
        if not live:
            raise self.c.Refuse(f"{pid} fazında görev yok; önce nightshift plan add")
        risky = []
        for tid, t in live.items():
            reason = self.risky(tid, t)
            if reason:
                risky.append(f"{tid}: {reason}")
            if t.get("status") == "proposed":
                t["status"] = "todo"
        ph["approved"] = {"why": why, "by": who, "at": self.c.stamp(), "branch": self.c.root_branch(self.project),
                          "tasks": sorted(live), "risky": [r.split(":")[0] for r in risky]}
        self.save(pid, ph)
        return ph, risky, warnings

    def next_planned(self) -> str | None:
        rows = [pid for pid, r in self.index().items() if not r.get("archive") and r.get("status") == "planned"]
        return min(rows, key=phase_no) if rows else None

    # ── dağıtım ──
    def busy(self, phases: dict) -> dict[str, str]:
        """Paket -> onu tutan görev (alınmış, engelli ya da bekleyen)."""
        out: dict[str, str] = {}
        for ph in phases.values():
            for tid, t in ph["tasks"].items():
                if t.get("status") in HELD:
                    for p in t.get("touches") or []:
                        out[p] = f"{tid}" + (f" {t['work']}" if t.get("work") else "")
        return out

    def stuck_merges(self) -> list[str]:
        if not hasattr(self, "_stuck"):
            self._stuck = self.c.unmerged_failures(self.project)
        return self._stuck

    def blockers(self, ph: dict, tid: str, t: dict, busy: dict[str, str]) -> list[str]:
        reasons = []
        if self.stuck_merges():
            reasons.append(f"ana dala birleşmeyen iş: {', '.join(self.stuck_merges())} (her yeni iş onu birleştirmeye çalışır; kullanıcı çözer)")
        ap = approval(ph)
        if ap and tid not in (ap.get("tasks") or []):
            reasons.append(f"plan onayından sonra eklendi; kullanıcı onaylayınca başlar (nightshift plan approve {tid} ya da faz)")
        lo, hi = self.tiers(t)
        # yan uygulama (side/...) katman sırasına girmez: sırası yalnız --after ile (ör. ekran API görevinden sonra)
        lower = [] if self.side_only(t) or ph.get("status") == "lane" else sorted(   # şerit görevleri birbirinden bağımsız
            uid for uid, u in ph["tasks"].items()
            if uid != tid and u.get("status") not in FINISHED | {"proposed"} and self.tiers(u)[0] < hi
            and u.get("on") != tid and not self.side_only(u))  # bu görevi bekleyen alt katman işi engel değil (yoksa karşılıklı kilit)
        if lower:
            reasons.append("katman sırası: alt katman bitmedi (" + ", ".join(lower) + ")")
        waits = [a for a in t.get("after") or [] if self.status_of(a) != "done"]
        if waits:
            reasons.append("after: " + ", ".join(waits))
        for p in t.get("touches") or []:
            if p in busy and not busy[p].startswith(tid + " ") and busy[p] != tid and not self.waits_for(busy[p].split()[0], tid):
                reasons.append(f"paket meşgul: {p} ({busy[p]})")
        return reasons

    def waits_for(self, holder: str, tid: str) -> bool:
        """holder görevi tid'i bekliyor (nightshift flag): yazmıyor, sürdüğünde tid'in dalını birleştirir; çakışma sayılmaz."""
        try:
            _, _, h = self.find(holder)
        except self.c.Refuse:
            return False
        return h.get("status") == "waiting" and h.get("on") == tid

    def schedule(self, only: str | None = None) -> dict:
        phases = self.live()
        busy = self.busy(phases)
        out = {"ready": [], "resume": [], "waiting": [], "proposed": [], "running": []}
        claimed: dict[str, str] = {}
        held: list[tuple[str, list[str], list[str]]] = []  # (görev, dosyalar, ortak dosyalar): aynı turda çakışmasın
        for ph in phases.values():
            held += [(tid, *self.task_files(t, tid)) for tid, t in ph["tasks"].items() if t.get("status") in HELD]
        for pid, ph in sorted(phases.items(), key=lambda kv: kv[0] == LANE):   # şerit faz görevlerinden sonra
            if only and pid != only:
                continue
            for tid, t in ph["tasks"].items():
                st = t.get("status")
                dep = self.status_of(t["on"]) if st == "waiting" and t.get("on") and t.get("work") else ""
                if dep == "done":
                    out["resume"].append((tid, t, [f"{t['on']} bitti: nightshift claim {t['work']} (bağımlılık dalı birleşir), sonra writer"]))
                elif dep in ("dropped", None):
                    out["resume"].append((tid, t, [f"{t['on']} düşürüldü: nightshift claim {t['work']} (bağ kalkar; gereken dosya için nightshift rescope), sonra writer"]))
                elif st in HELD:
                    out["running"].append((tid, t, [f"{st}" + (f" {t['work']}" if t.get("work") else "") + (f" → {t['on']}" if t.get("on") else "")]))
                elif st == "proposed":
                    out["proposed"].append((tid, t, [f"onay bekliyor (from {t['from']})" if t.get("from") else "onay bekliyor"]))
            if ph.get("status") not in ("active", "lane"):
                continue
            todo = sorted(((tid, t) for tid, t in ph["tasks"].items() if t.get("status") in ("todo", "failed")),
                          key=lambda x: (self.tiers(x[1])[0], x[0]))
            for tid, t in todo:
                reasons = self.blockers(ph, tid, t, busy)
                reasons += [f"aynı turda {claimed[p]} ile aynı paket: {p}" for p in t.get("touches") or [] if p in claimed]
                files, shared = self.task_files(t, tid)
                for other, ofiles, oshared in held:
                    hit = next((f"{a} ↔ {b}" for a in files for b in ofiles
                                if self.c.paths_overlap(a, b) and not (a == b and a in shared and b in oshared)), None)
                    if hit and other != tid and not self.waits_for(other, tid) and not any(other in r for r in reasons):
                        reasons.append(f"dosya çakışması: {other} ({hit})")
                if reasons:
                    out["waiting"].append((tid, t, reasons))
                else:
                    out["ready"].append((tid, t, []))
                    held.append((tid, files, shared))
                    for p in t.get("touches") or []:
                        claimed[p] = tid
        return out

    # ── okuma araçları (kısa çıktı) ──
    def task_line(self, tid: str, t: dict) -> str:
        extra = (f" [{t['work']}]" if t.get("work") else "") + (f" → {t['on']}" if t.get("on") else "")
        return f"{tid:8} {t.get('status', '?'):8} {t.get('kind', '?'):5} {', '.join(t.get('touches') or []):26} {t.get('title', '')}{extra}"

    def board(self) -> list[str]:
        lines = []
        names = self.tier_names()
        for pid, row in self.index().items():
            if row.get("archive"):
                lines.append(f"{pid:4} done     {row.get('title', '')}  ({row.get('tasks', 0)} görev, {row['archive']})")
                continue
            ph = self.load(pid)
            tasks = ph["tasks"]
            if pid == LANE:
                open_ = [tid for tid, t in tasks.items() if t.get("status") not in FINISHED]
                lines.append(f"{pid:4} şerit    {ph.get('title', '')}: {len(open_)} açık, {len(tasks) - len(open_)} bitmiş"
                             + (f" ({', '.join(open_[:6])}{', …' if len(open_) > 6 else ''})" if open_ else ""))
                continue
            lines.append(f"{pid:4} {ph.get('status', 'planned'):8} {ph.get('title', '')}" + (f" — {ph['goal']}" if ph.get("goal") else ""))
            if not tasks:
                lines.append("     görev yok")
                continue
            by_tier: dict[int, list[dict]] = {}
            for t in tasks.values():
                by_tier.setdefault(self.tiers(t)[0], []).append(t)
            parts = []
            for n in sorted(by_tier):
                ts = [t for t in by_tier[n] if t.get("status") != "dropped"]
                if ts:
                    label = ", ".join(names.get(n, [])) or f"sıra {n}"
                    parts.append(f"{label}: {sum(t.get('status') == 'done' for t in ts)}/{len(ts)}")
            exit_flows = [flow_id(f) for f in ph.get("exit") or []]
            done_flows = {flow_id(f) for t in tasks.values() if t.get("status") == "done" for f in t.get("flows") or []}
            if exit_flows:
                parts.append(f"çıkış akışı {sum(f in done_flows for f in exit_flows)}/{len(exit_flows)}")
            lines.append("     " + " · ".join(parts))
            counts: dict[str, int] = {}
            for t in tasks.values():
                counts[t.get("status", "?")] = counts.get(t.get("status", "?"), 0) + 1
            lines.append("     " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        return lines or ["faz yok: nightshift plan phase P1 --title \"...\" --activate"]

    def select(self, phase: str | None, layer: str | None, kind: str | None, status: str | None, flow: str | None) -> list[str]:
        _, _, pc = self.std()
        codes = pc.get("codes") or {}
        index = self.index()
        pids = [phase] if phase else [p for p, r in index.items() if r.get("status") in ("active", "lane") and not r.get("archive")]
        statuses = set(status.split(",")) if status else None
        out = []
        for pid in pids:
            if pid not in index:
                raise self.c.Refuse(f"faz yok: {pid}")
            for tid, t in self.load(pid)["tasks"].items():
                if pid == LANE and not phase and not statuses and t.get("status") in FINISHED:
                    continue   # şeridin biten görevleri süzgeçsiz listeyi büyütmez
                layers = {self.layer_of(p) for p in t.get("touches") or []}
                if layer and layer not in layers and layer.upper() != TASK.match(tid).group(2) \
                        and not any(codes.get(x) == layer.upper() for x in layers):
                    continue
                if kind and t.get("kind") != kind:
                    continue
                if statuses and t.get("status") not in statuses:
                    continue
                if flow and not any(flow_id(f) == flow or flow_id(f).startswith(flow + ".") for f in t.get("flows") or []):
                    continue
                out.append(self.task_line(tid, t))
        return out

    def card(self, tid: str) -> list[str]:
        """Görev kartı: writer'ın işe başlamak için okuyacağı tek çıktı."""
        pid, ph, t = self.find(tid)
        lay, cfg, _ = self.std()
        later = self.deferred(tid) if t.get("status") not in FINISHED else {}
        lines = [f"{tid} {t.get('kind')}  {t.get('title', '')}" + (f"   (faz {pid}: {ph['goal']})" if ph.get("goal") else "")]
        lines.append(f"durum   {t.get('status')}" + (f"  iş {t['work']}" if t.get("work") else "") + (f"  bekliyor → {t['on']}" if t.get("on") else "")
                     + (f"  kaynak {t['from']}" if t.get("from") else ""))
        ap = None
        if cfg is not None and cfg.std == "backend":
            try:
                ap = lay.archmap().Project(cfg, lay.list_files(cfg))
            except Exception:  # noqa: BLE001 — harita kurulamazsa kart yine verilir
                ap = None
        owners = {}
        for opid, oph in self.live().items():
            for uid, u in oph["tasks"].items():
                for p in u.get("touches") or []:
                    owners.setdefault(p, []).append(f"{uid} {u.get('status')}")
        uses = ap.graph()[0] if ap else {}
        for pkg in t.get("touches") or []:
            purpose = f"kaynak kökü dışında ({', '.join(self.side_files(pkg.partition('/')[2]))}); harita bakmaz, kapılar alanından" \
                if self.layer_of(pkg) == SIDE else (ap.purpose(pkg) if ap else "") or "yeni paket"
            surface = ap.surface(pkg) if ap else []
            lines.append(f"paket   {pkg} — {purpose}" + (f"  yüzey: {', '.join(surface)}" if surface else ""))
            deps = sorted(uses.get(pkg, ()))
            if deps:
                lines.append("kullanır " + ", ".join(f"{d}" + (f" ({'; '.join(owners[d])})" if d in owners else "") for d in deps))
        need: dict[str, list[str]] = {}
        for pkg, name, oid, guess in self.unexposed(tid, ap) if t.get("status") not in FINISHED else []:
            need.setdefault(f"{pkg} {name}" + (" (işlevse; metotsa açılmaz)" if guess else ""), []).append(oid)
        lines += [f"açmalı  {k} (paket kökünden, __all__; {', '.join(v)} kullanacak)" for k, v in need.items()]
        if t.get("after"):
            lines.append("sonra   " + ", ".join(f"{a} {self.status_of(a)}" for a in t["after"]))
        for f in t.get("flows") or []:
            fid, _, branch = f.partition("#")
            flow = ap.flow(fid) if ap else None
            if flow is None:
                lines.append(f"akış    {fid}: arch/flows'ta yok (önce arch görevi ya da niyeti yaz)" if ap else f"akış    {fid}")
                continue
            spec = flow["spec"] if isinstance(flow["spec"], dict) else {}
            lines.append(f"akış    {fid}  {spec.get('entry', '?')} → {spec.get('service', '?')}")
            if branch:
                oc = (spec.get("outcomes") or {}).get(branch) or {}
                lines.append(f"dal     {branch}: " + (f"hata {oc['error']}, " if oc.get("error") else "") + f"test {oc.get('test', '?')}")
            for _, kind, what, _ in lay.archmap().plan(ap, fid)[:8]:
                owner = later.get(f"giriş:{fid}") if kind == "giriş" else \
                    next((o for k, o in later.items() if k.startswith(f"dal:{fid}#") and f"({k.rpartition('#')[2]})" in what), None)
                lines.append(f"eksik   {kind}: {what}" + (f"  → {owner} yazar, sen yazma" if owner else ""))
        deps = sorted({d for pkg in t.get("touches") or [] for d in uses.get(pkg, ())})
        feats = sorted({flow_id(f).split(".")[0] for f in t.get("flows") or []})
        tools = ([f"imza nightshift layout api {' '.join(deps[:3])}"] if deps else []) + \
                [f"hata kodları nightshift layout errors {x}" for x in feats[:1]] + ["yer nightshift layout find <ad>"]
        lines.append("araç    " + "; ".join(tools))
        linked, general = self.c.related_decisions(self.project, {"files": t.get("touches") or [], "flows": t.get("flows") or []})
        lines += [f"karar   {d.get('subject')}: {d.get('choice')}" + ("  [varsayım]" if d.get("assumption") is True else "")
                  + "  (arch/decisions.yaml, olduğu gibi)" for d in linked]
        if general:
            lines.append(f"karar   genel {len(general)} karar: nightshift show {t.get('work') or '<W-xxxx>'} --for writer")
        files, shared = self.task_files(t, tid)
        lines += [f"dosya   {f}" for f in files]
        markers = [f for f in shared if f.endswith("/__init__.py")]
        lines += [f"kayıt   {f}  (yalnız satır ekle)" for f in shared if f not in markers]
        if markers:
            lines.append(f"işaret  üst klasörlerin __init__.py dosyaları ({len(markers)}): yoksa boş aç, varsa dokunma")
        rule = {"test": "yalnız test yaz; kodda değişiklik gerekirse nightshift flag",
                "arch": "mimari değişiklik: kapanışta insan onayı",
                "fix": "hatayı önce kırmızı bir testle göster, sonra düzelt"}.get(str(t.get("kind")), "")
        work = t.get("work") or "<W-xxxx>"
        lines.append(f"kural   başka pakete dokunma; gerekirse: nightshift flag {work} <paket|akış> \"<neden>\"" + (f"; {rule}" if rule else ""))
        if t.get("flows"):
            rest: dict[str, set] = {}
            for k, o in later.items():
                rest.setdefault(o, set()).add(k.split(":")[0])
            lines.append(f"bitti   nightshift layout verify {' '.join(sorted({flow_id(f) for f in t['flows']}))} tam"
                         + (" (ertelenen: " + ", ".join(f"{o} {'/'.join(sorted(v))}" for o, v in sorted(rest.items()))
                            + "; nightshift close bunları beklemez)" if rest else "")
                         + ", nightshift layout check temiz")
        elif all(self.layer_of(p) == SIDE for p in t.get("touches") or []):
            lines.append("bitti   kapılar yeşil (alanın lint ve test komutları)")
        else:
            lines.append("bitti   nightshift layout check temiz, kapılar yeşil")
        if len(lines) > CARD_LINES:
            lines = lines[: CARD_LINES - 1] + [f"... {len(lines) - CARD_LINES + 1} satır daha (nightshift layout anchor <paket>)"]
        return lines

    def unexposed(self, tid: str, ap) -> list[tuple[str, str, str, bool]]:
        """(paket, ad, kullanan görev, tahmin): aynı fazda açık başka bir görevin akışı bu görevin paketinden bu adı
        çağırıyor (ya da çağrılanın zorunlu parametresi bu paketin şeması) ve ad paket kökünün __all__'ında yok. Kullanan
        paket adı yalnız kökten import eder, başka paketin köküne yazamaz; adı açmak üreten görevin işidir (issue #7).
        tahmin: ad henüz kodda yok ve noktasız (kısa metot adı da olabilir)."""
        pid, ph, t = self.find(tid)
        mine = {p for p in t.get("touches") or [] if self.layer_of(p) in ("lib", "features") and "/" in p}
        if not mine or t.get("kind") in ("test", "arch") or ap is None or ap.cfg.mapped:   # eşlemede paket kökü yok
            return []
        out: dict[tuple[str, str, str], bool] = {}
        for oid, o in ph["tasks"].items():
            if oid == tid or o.get("status") in FINISHED:
                continue
            for f in o.get("flows") or []:
                flow = ap.flow(flow_id(f))
                for step in (flow["spec"] if flow and isinstance(flow["spec"], dict) else {}).get("steps") or []:
                    used = str(step.get("uses", "")).split(":")[0] if isinstance(step, dict) else ""
                    if used not in mine or used in (o.get("touches") or []) or not step.get("call"):
                        continue
                    found = package_defs(ap, used)
                    for name in call_names(str(step["call"]), found):
                        if name not in ap.surface(used) and (name in found or self.last_maker(ph, used, oid) == tid):
                            guess = name not in found and "." not in str(step["call"])
                            out[(used, name, oid)] = out.get((used, name, oid), True) and guess   # bir kez kesinse kesin
        return [(*k, g) for k, g in out.items()]

    def last_maker(self, ph: dict, pkg: str, oid: str) -> str | None:
        """Henüz yazılmamış adı yazacak görev: pakete dokunan açık görevlerden kullananın (oid) after zincirinde
        beklediği son üretici. Aralarında sıra olmayan birden çok son üretici varsa None: adı yazan kendi ağacında
        onu tanımlı bulur ve açar."""
        def before(uid: str) -> set[str]:
            seen: set[str] = set()
            todo = list((ph["tasks"].get(uid) or {}).get("after") or [])
            while todo:
                x = todo.pop()
                if x not in seen and x in ph["tasks"]:
                    seen.add(x)
                    todo += ph["tasks"][x].get("after") or []
            return seen
        makers = [uid for uid, u in ph["tasks"].items() if u.get("status") not in FINISHED
                  and u.get("kind") not in ("test", "arch") and pkg in (u.get("touches") or [])]
        waited = before(oid)
        makers = [u for u in makers if u in waited] or makers
        lasts = [u for u in makers if not any(u in before(v) for v in makers if v != u)]
        return lasts[0] if len(lasts) == 1 else None

    def missing_exports(self, tid: str, root) -> list[str]:
        """Kapanış: kullanan görevlerin isteyeceği adlar işin ağacında paket kökünden açılmış mı."""
        lay = self.std()[0]
        cfg = lay.load(root)
        if cfg.std != "backend" or cfg.ts:
            return []
        return [f"yüzey: {pkg} {name} adını paket kökünden açmıyor (__init__.py __all__); {oid} onu kökten import edecek"
                for pkg, name, oid, _ in self.unexposed(tid, lay.archmap().Project(cfg, lay.list_files(cfg)))]

    def split_entry(self, tid: str, t: dict, flow: dict, ap, live: dict) -> list[str]:
        """Akışı taşıyan görev girişi de yazar, meğer ki akışı üst katmanda başka açık görev taşısın (o zaman erteler).
        Girişi henüz kodda olmayan akışta, girişin paketine dokunan ama akışı taşımayan görev varsa plan belirsizdir:
        girişi kim yazacak (issue #7)."""
        entry = flow["spec"].get("entry")
        pkgs = entry_packages(ap, entry) if isinstance(entry, str) else []
        touches = lambda o: any(p == x or p.startswith(x + "/") or x.startswith(p + "/") for p in o.get("touches") or [] for x in pkgs)
        if not pkgs or touches(t) or f"giriş:{flow['id']}" in self.deferred(tid) or ap.entry_status(flow)[0] is True:
            return []
        return [f"{tid}: {flow['id']} girişini kendisi yazar; aynı fazdaki {oid} girişin paketine dokunuyor ama akışı taşımıyor. "
                f"Girişi {oid} yazacaksa akışı ona da bağla: nightshift plan edit {oid} --flow {flow['id']} ({tid} girişi ona erteler)"
                for oid, o in live.items() if oid != tid and o.get("status") not in FINISHED and o.get("kind") != "test"
                and touches(o) and flow["id"] not in (o.get("flows") or [])]

    def check(self, only: str | None = None) -> tuple[list[str], list[str]]:
        lay, cfg, _ = self.std()
        errors, warnings = [], []
        bad = self.manifest_error()
        if bad:
            errors.append(f"mimari bildirimi okunamadı: {bad}")
        flows_known = None
        flow_specs = {}
        ap = None
        if cfg is not None and cfg.std == "backend":
            try:
                ap = lay.archmap().Project(cfg, lay.list_files(cfg))
                flows_known = {f["id"] for f in ap.flows}
                flow_specs = {f["id"]: f["spec"] for f in ap.flows if isinstance(f["spec"], dict)}
            except Exception:  # noqa: BLE001
                flows_known = None
        bad = self.c.read_decisions(self.project)[1]
        if bad:   # hata değil: onaylı planı kilitlemez; faz onayı ve geçişi okunana kadar durur
            warnings.append(f"arch/decisions.yaml okunamadı: {bad} (faz onayı ve geçişi kayıt düzelene kadar durur)")
        warnings += [f"karar onay bekliyor (geri dönüşü zor): {d.get('subject')}: {d.get('choice') or '?'}; faz onayı ve geçişi bunu ister"
                     for d in self.unsettled()] + self.superseded_leftovers()
        if cfg is not None and gate_missing(cfg):
            warnings.append(GATE_MISSING)
        all_ids = {tid: (pid, t) for pid, ph in self.live().items() for tid, t in ph["tasks"].items()}
        for pid, ph in self.live().items():
            if only and pid != only:
                continue
            tasks = ph["tasks"]
            live = {tid: t for tid, t in tasks.items() if t.get("status") not in (FINISHED if pid == LANE else {"dropped"})}
            if len(live) > MAX_TASKS:
                warnings.append(f"{pid}: {len(live)} görev (> {MAX_TASKS}): fazı böl")
            # paketi açan arch görevi bu fazda ya da önceki (önceden planlanmış) bir fazda olabilir
            arch_pkgs = {p for qid, q in self.live().items() if (phase_no(qid) <= phase_no(pid) if pid != LANE else q.get("status") != "planned")
                         for t in q["tasks"].values() if t.get("kind") == "arch" and t.get("status") != "dropped"
                         for p in t.get("touches") or []}
            covered = {flow_id(f) for t in live.values() for f in t.get("flows") or []}
            for f in ph.get("exit") or []:
                if flow_id(f) not in covered:
                    errors.append(f"{pid}: çıkış akışı {f} hiçbir görevde yok")
            errors += [f"{pid}: {o}" for o in self.orphaned(ph)]
            for tid, t in live.items():
                for p in t.get("touches") or []:
                    layer, _, name = p.partition("/")
                    if layer == SIDE:
                        continue
                    if cfg is not None and layer not in cfg.layers:
                        errors.append(f"{tid}: katman yok: {layer}")
                        continue
                    inv = (cfg.inventory.get(layer) if cfg is not None else None)
                    if inv is not None and name and name not in inv and p not in arch_pkgs:
                        errors.append(f"{tid}: {p} envanterde yok ve fazda onu açan arch görevi yok")
                if len({self.layer_of(p) for p in t.get("touches") or []}) > 1:
                    warnings.append(f"{tid}: birden çok katmana dokunuyor; paralellik düşer, bölmeyi düşün")
                for a in t.get("after") or []:
                    if a not in all_ids:
                        if self.status_of(a) is None:   # arşivlenmiş fazın görevi bitmiştir
                            errors.append(f"{tid}: after {a} yok")
                    elif all_ids[a][1].get("status") == "dropped" and t.get("status") not in FINISHED:
                        errors.append(f"{tid}: after {a} düşürülmüş; görev sonsuza kadar bekler (after'ı kaldır: nightshift plan edit {tid} --drop-after {a}; ya da görevi düşür)")
                    elif self.tiers(all_ids[a][1])[0] > self.tiers(t)[1] and not self.side_only(all_ids[a][1]) and not self.side_only(t):
                        warnings.append(f"{tid}: after {a} üst katmanda (katman sırası ters)")
                for f in t.get("flows") or []:
                    fid = flow_id(f)
                    feat = f"features/{fid.split('.')[0]}"
                    if flows_known is not None and fid not in flows_known and feat not in arch_pkgs and not fid.startswith("widgets."):
                        warnings.append(f"{tid}: akış {fid} arch/flows'ta yok (niyet önce yazılmalı)")
                    if fid in flow_specs and "#" not in f and t.get("kind") != "test" and t.get("status") not in FINISHED:
                        warnings += self.split_entry(tid, t, ap.flow(fid), ap, live)
                    for step in (flow_specs.get(fid) or {}).get("steps") or []:
                        used = str(step.get("uses", "")).split(":")[0] if isinstance(step, dict) else ""
                        if used.startswith("features/") and used != feat:
                            others = [uid for uid, u in live.items() if uid != tid and used in (u.get("touches") or [])]
                            missing = [o for o in others if o not in (t.get("after") or [])]
                            if missing:
                                warnings.append(f"{tid}: {fid} {used} kullanıyor; aynı fazdaki {', '.join(missing)} için after yok")
            seen: set[str] = set()

            def visit(tid: str, path: tuple[str, ...]) -> None:
                if tid in path:
                    errors.append("after döngüsü: " + " → ".join((*path, tid)))
                    return
                if tid in seen or tid not in all_ids:
                    return
                seen.add(tid)
                for a in all_ids[tid][1].get("after") or []:
                    visit(a, (*path, tid))
            for tid in live:
                visit(tid, ())
        return sorted(set(errors)), sorted(set(warnings))


# ── Komut satırı: nightshift plan ... ─────────────────────────────────────────────────────────────
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nightshift plan", description="fazlar ve görevler; okuma: (boş) | tasks | show | check")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("tasks", help="süzülmüş görev listesi, satır başına bir görev")
    s.add_argument("phase", nargs="?")
    s.add_argument("--layer", help="katman adı ya da kodu (F, infra ...)")
    s.add_argument("--kind", choices=KINDS)
    s.add_argument("--status", help="virgüllü: todo,taken,waiting,done ...")
    s.add_argument("--flow")
    s = sub.add_parser("show", help="görev kartı")
    s.add_argument("task")
    s = sub.add_parser("check", help="planı mimariye karşı doğrula")
    s.add_argument("phase", nargs="?")
    sub.add_parser("init", help="plan klasörü ve union birleştirme kuralları (ana oturum)")
    s = sub.add_parser("phase", help="faz aç ya da güncelle (ana oturum)")
    s.add_argument("id")
    s.add_argument("--title")
    s.add_argument("--goal")
    s.add_argument("--clear-exit", action="store_true", help="çıkış akışlarını boşalt (yanlış girilen kimlik ya da düz cümle)")
    s.add_argument("--exit", action="append", help="fazın bitiş akışının kimliği, ör. teams.teams.create (yinelenebilir; düz cümle --goal'a)")
    s.add_argument("--activate", action="store_true")
    s = sub.add_parser("add", help="göreve ekle (ana oturum); kimliği yazar")
    s.add_argument("phase", help="faz (P1 ...) ya da M: bakım şeridi (faz dışı küçük düzeltme; görev tek tek onaylanır)")
    s.add_argument("--kind", choices=KINDS, default="build")
    s.add_argument("--title", required=True)
    s.add_argument("--touch", action="append", default=[], help="katman/paket (yinelenebilir); kaynak kökü dışındaki uygulama ya da dağıtım için side/<alan>, ör. side/frontend, side/deploy")
    s.add_argument("--flow", action="append", default=[], help="akış ya da akış#dal (yinelenebilir)")
    s.add_argument("--after", action="append", default=[])
    s = sub.add_parser("edit", help="bitmemiş görevin akışını, paketini, after'ını ya da başlığını değiştir (ana oturum)")
    s.add_argument("task")
    s.add_argument("--title")
    s.add_argument("--flow", action="append", default=[], help="eklenecek akış ya da akış#dal (yinelenebilir)")
    s.add_argument("--drop-flow", action="append", default=[], help="görevden çıkarılacak akış (yanlış göreve bağlandıysa)")
    s.add_argument("--touch", action="append", default=[], help="eklenecek paket (alt katman işi üst paketten tek satır istiyorsa)")
    s.add_argument("--after", action="append", default=[])
    s.add_argument("--drop-after", action="append", default=[], help="kaldırılacak after bağı (beklenen görev gereksizleşti)")
    s = sub.add_parser("approve", help="önerilen görevi ya da fazın planını onayla (kullanıcının sözüyle)")
    s.add_argument("task", help="görev (P1-F01) ya da faz (P1): faz onayı tüm görevlerini ve riskli olanları kapsar")
    s.add_argument("--why", required=True)
    sub.add_parser("advance", help="biten fazı birleştir, testleri koş, arşivle, sıradaki onaylı fazı etkinleştir (ana oturum)")
    s = sub.add_parser("accept-skip", help="faz çıkışında atlanan bir testi kullanıcının sözüyle kabul et (ana oturum)")
    s.add_argument("phase")
    s.add_argument("test", help="plan advance'in listelediği anahtar (dosya::test ya da dosya: neden)")
    s.add_argument("--why", required=True)
    s = sub.add_parser("backlog", help="birikim: karar bekleyen maddeler, önem ve tekrar sırasıyla (--all: hepsi)")
    s.add_argument("--all", action="store_true")
    s = sub.add_parser("triage", help="birikim maddesine kullanıcının kararı: plan (görevle), defer (sonraki faza), drop (ana oturum)")
    s.add_argument("item", help="B<n>")
    s.add_argument("decision", choices=("plan", "defer", "drop"))
    s.add_argument("--task", help="plan kararında maddeyi karşılayan görev; verilmezse bakım şeridinde (M) düzeltme görevi açılır")
    s.add_argument("--why", required=True)
    s = sub.add_parser("drop", help="görevi düşür")
    s.add_argument("task")
    s.add_argument("--why", required=True)
    return p


def main(c, project, argv: list[str], who: str, arch_root: Path | None = None) -> int:
    a = parser().parse_args(argv)
    pl = Plan(c, project, arch_root)
    if a.cmd == "init":
        return cmd_init(c, pl, who)
    if a.cmd == "backlog":   # birikim planı olmayan projede de tutulur
        items = backlog_due(c, pl, []) + ([it for it in backlog_items(c, pl) if it["status"] in ("planned", "dropped") and not plan_lost(pl, it)]
                                          if a.all else [])
        print("\n".join(backlog_line(it) for it in items) if items else "birikim boş")
        return 0
    if a.cmd == "triage":
        with project.mutex():
            return cmd_triage(c, pl, project, who, a)
    pl.require()
    if a.cmd is None:
        print("\n".join(pl.board()))
        return 0
    if a.cmd == "tasks":
        rows = pl.select(a.phase, a.layer, a.kind, a.status, a.flow)
        print("\n".join(rows) if rows else "görev yok")
        return 0
    if a.cmd == "show":
        print("\n".join(pl.card(a.task)))
        return 0
    if a.cmd == "check":
        errors, warnings = pl.check(a.phase)
        for e in errors:
            print(f"HATA   {e}")
        for w in warnings:
            print(f"uyarı  {w}")
        for pid, ph in pl.live().items():
            if a.phase and pid != a.phase:
                continue
            for tid, t in ph["tasks"].items():
                reason = pl.risky(tid, t) if t.get("status") not in FINISHED else None
                if reason:
                    ap = approval(ph)
                    if tid in (ap.get("tasks") or []) and tid in (ap.get("risky") or []):
                        print(f"onay   {tid}: {reason} — plan onayıyla sormadan kapanır (reviewer yine inceler)")
                    else:
                        print(f"onay   {tid}: {reason} — onay bekliyor: nightshift plan approve {tid if pid == LANE else pid} (onaysız kapanışta kullanıcıya sorulur)")
            gaps = pl.approval_gaps(pid, ph) if approval(ph) else []
            if gaps:
                print(f"onay   {pid}: onaydan sonra eklenen görevler onaysız: {', '.join(gaps)} (nightshift plan approve {pid} ile yeniden onaylat)")
        print(f"plan check: {len(errors)} hata, {len(warnings)} uyarı")
        return 1 if errors else 0
    with project.mutex():
        if a.cmd == "phase":
            if a.id == LANE:
                raise c.Refuse("M bakım şeridi, faz değil: ilk görevle kendiliğinden açılır (nightshift plan add M ...)", 2)
            if not PHASE.match(a.id):
                raise c.Refuse(f"geçersiz faz kimliği: {a.id} (P1, P2 ...)", 2)
            index = pl.index()
            row = index.get(a.id)
            if row and row.get("archive"):
                raise c.Refuse(f"{a.id} arşivde")
            ph = pl.load(a.id) if row else {"title": "", "goal": "", "exit": [], "status": "planned", "tasks": {}}
            if not row and not a.title:
                raise c.Refuse("yeni faz --title ister", 2)
            ph["title"] = a.title or ph.get("title")
            ph["goal"] = a.goal if a.goal is not None else ph.get("goal")
            if a.clear_exit:
                ph["exit"] = []
            if a.exit:
                bad = [x for x in a.exit if not re.fullmatch(r"[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)+(#[a-z][a-z0-9_-]*)?", x)]
                if bad:
                    raise c.Refuse(f"--exit akış kimliği alır (<feature>.<kavram>.<akış>, ör. teams.teams.create): {bad[0]!r}. "
                                   "Düz cümleyle çıkış ölçütü --goal'a yazılır; akış dosyası yazılınca kimliği --exit ile ekle", 2)
                ph["exit"] = list(dict.fromkeys([*(ph.get("exit") or []), *a.exit]))
            if a.activate:
                open_ = [p for p, r in index.items() if p not in (a.id, LANE) and not r.get("archive") and r.get("status") != "planned"]
                if open_:
                    raise c.Refuse(f"{', '.join(open_)} arşivlenmedi; faz sırayla ilerler: çıkış ölçütünü doğrula, dalları birleştir, "
                                   f"nightshift archive çalıştır (vazgeçilen fazın görevlerini önce nightshift plan drop ile düşür)")
                ph["status"] = "active"
            index[a.id] = {"title": ph["title"], "status": ph["status"]}
            pl.write_index(index)
            pl.save(a.id, ph)
            project.event(who, a.id, "plan", why=f"faz {ph['status']}: {ph['title']}")
            print(f"{a.id} {ph['status']}: {ph['title']}")
            return 0
        if a.cmd == "add":
            tid = pl.add(a.phase, a.kind, a.title, a.touch, a.flow, a.after)
            project.event(who, tid, "plan", why=f"görev eklendi: {a.title}")
            print(pl.task_line(tid, pl.find(tid)[2]))
            return 0
        if a.cmd == "edit":
            notes = pl.edit(a.task, a.title, a.flow, a.after, a.touch, a.drop_flow, a.drop_after)
            what = [*(f"+akış {f}" for f in a.flow), *(f"-akış {f}" for f in a.drop_flow), *(f"+paket {x}" for x in a.touch),
                    *(f"+after {x}" for x in a.after), *(f"-after {x}" for x in a.drop_after)]
            project.event(who, a.task, "plan", why="görev düzenlendi" + (f": {', '.join(what)}" if what else ""))
            print(pl.task_line(a.task, pl.find(a.task)[2]))
            for n in notes:
                print(f"  not: {n}")
            return 0
        if a.cmd == "approve" and a.task == LANE:
            raise c.Refuse("bakım şeridinin plan onayı yok: görevleri tek tek onaylanır (nightshift plan approve M-..)", 2)
        if a.cmd == "approve" and PHASE.match(a.task):
            ph, risky, warnings = pl.approve_phase(a.task, a.why, who)
            project.event(who, a.task, "plan", why=f"plan onaylandı: {a.why}", data={"kind": "plan_approved", "tasks": ph["approved"]["tasks"]})
            print(f"{a.task} planı onaylandı: {len(ph['approved']['tasks'])} görev")
            for r in risky:
                print(f"  onaylı riskli görev {r}")
            for w in warnings:   # onayı engellemez ama kullanıcı görmeden geçmesin
                print(f"  uyarı {w}")
            return 0
        if a.cmd == "advance":
            return cmd_advance(c, pl, project, who)
        if a.cmd == "accept-skip":
            row = pl.index().get(a.phase)
            if not PHASE.match(a.phase) or not row or row.get("archive"):
                raise c.Refuse(f"{a.phase} arşivlenmemiş bir faz değil")
            ph = pl.load(a.phase)
            ph["accepted_skips"] = [x for x in (ph.get("accepted_skips") or []) if isinstance(x, dict) and x.get("test") != a.test]
            ph["accepted_skips"].append({"test": a.test, "why": a.why})
            pl.save(a.phase, ph)
            project.event(who, a.phase, "plan", why=f"atlanan test kabul edildi: {a.test}: {a.why}")
            print(f"{a.phase}: atlanan test kabul edildi: {a.test}")
            return 0
        if a.cmd == "approve":
            pid, ph, t = pl.find(a.task)
            ap = approval(ph)
            late = bool(ap) and a.task not in ap["tasks"] and t.get("status") not in FINISHED
            if t.get("status") != "proposed" and not late:
                raise c.Refuse(f"{a.task} önerilmiş değil ve onay bekleyen geç eklenmiş görev değil (durum {t.get('status')})")
            if t.get("status") == "proposed":
                pl.set_task(a.task, status="todo")
                pid, ph, _ = pl.find(a.task)
                ap = approval(ph)
            if ap and a.task not in ap["tasks"]:   # onaylı plana kullanıcının sözüyle eklenen görev (riskliler listesine girmez)
                ap["tasks"] = sorted([*ap["tasks"], a.task])
                pl.save(pid, ph)
            project.event(who, a.task, "plan", why=f"onaylandı: {a.why}")
            print(f"{a.task} todo")
            reason = pl.risky(a.task, pl.find(a.task)[2])
            if reason:   # faz onayından sonra eklenen riskli görev: plan onayı kapanıştaki insan onayının yerine geçmez
                print(f"  not: {reason}; bu onay görevi başlatır, kapanışta ayrıca insan onayı ister (nightshift approve <W-xxxx>)")
            return 0
        if a.cmd == "drop":
            _, _, t = pl.find(a.task)
            if t.get("status") in HELD:
                raise c.Refuse(f"{a.task} üzerinde iş var ({t.get('work')}); önce işi kapat ya da iptal et")
            waiting = [uid for ph in pl.live().values() for uid, u in ph["tasks"].items()
                       if a.task in (u.get("after") or []) and u.get("status") not in FINISHED]
            if waiting:
                raise c.Refuse(f"{a.task} düşürülemez: {', '.join(waiting)} onu bekliyor (after); önce onları düşür ya da after'ı kaldır: "
                           + "; ".join(f"nightshift plan edit {w} --drop-after {a.task}" for w in waiting))
            pl.set_task(a.task, status="dropped", note=a.why)
            project.event(who, a.task, "plan", why=f"düşürüldü: {a.why}")
            pl.sync()
            print(f"{a.task} dropped")
            return 0
    return 2


def cmd_triage(c, pl: Plan, project, who: str, a) -> int:
    items = backlog_items(c, pl)
    it = next((x for x in items if x["id"] == a.item), None)
    if it is None:
        raise c.Refuse(f"birikimde {a.item} yok (nightshift plan backlog --all)")
    prior = it.pop("task", None)
    it.pop("deferred", None)
    if a.decision == "plan":
        pl.require()
        if not a.task and prior and str(prior).startswith(LANE + "-") and pl.status_of(prior) not in FINISHED | {None}:
            a.task = prior   # aynı karar yinelendi: şeritteki görev yeniden açılmaz
        if not a.task:   # varsayılan: bakım şeridinde düzeltme görevi; triyaj kullanıcının kararıdır, görev onaylı açılır
            target = str(it.get("target") or "")
            touch = target if "/" in target else f"features/{flow_id(target).split('.')[0]}" if "." in target else ""
            if not touch:
                raise c.Refuse(f"{a.item} hedefi paket değil ({target or '?'}): görevi elle aç (nightshift plan add <faz|M> ...), sonra --task", 2)
            a.task = pl.add(LANE, "fix", str(it.get("title") or it.get("topic") or a.item), [touch], [], [], frm=a.item, status="todo")
            project.event(who, a.task, "plan", why=f"bakım görevi ({a.item}): {a.why}")
            print(pl.task_line(a.task, pl.find(a.task)[2]))
        pid, _, t = pl.find(a.task)
        if t.get("status") in FINISHED or pl.index()[pid].get("archive"):
            raise c.Refuse(f"{a.task} {t.get('status')}: madde ancak yapılacak göreve bağlanır (nightshift plan add)")
        it["task"] = a.task
        it["status"] = "planned"
    elif a.decision == "defer":
        now = current_phases(pl)
        it["deferred"] = now[0] if now else "-"
        it["status"] = "deferred"
    else:
        it["status"] = "dropped"
    it["why"] = a.why
    backlog_save(pl, c, items)
    project.event(who, a.item, "plan", why=f"birikim {a.decision}: {a.why}")
    print(backlog_line(it))
    return 0


SKIP_LINES = (   # atlanan testin adı: pytest -rs, unittest -v, düz "skip <kimlik> (neden)" koşucuları
    (re.compile(r"^SKIPPED \[(\d+)\] (.+?):\d+: (.*)$"), lambda m: f"{m.group(2)}: {m.group(3).strip()}"),
    (re.compile(r"^(\w+) \((.+?)\)(?: \S+)? \.\.\. skipped"), lambda m: m.group(2) if m.group(2).endswith("." + m.group(1)) else f"{m.group(2)}.{m.group(1)}"),
    (re.compile(r"^skip(?:ped)?:? (\S+::\S+)"), lambda m: m.group(1)),
)


def skipped_tests(output: str) -> tuple[int, list[str]]:
    """Test çıktısından atlanan sayısı ve adları. Ad okunamazsa sayı yine sayılır (anahtar '?')."""
    names, covered = [], 0   # covered: okunan satırların kapsadığı atlama sayısı (pytest [n] satırı n atlamadır)
    prev = ""
    for line in output.splitlines():
        head = re.match(r"^(\w+) \(([\w.]+)\)$", prev.strip())   # unittest -v docstring'li test: ad bir satırda, sonuç sonrakinde
        prev = line
        if head and re.search(r" \.\.\. skipped\b", line):
            names.append(head.group(2) if head.group(2).endswith("." + head.group(1)) else f"{head.group(2)}.{head.group(1)}")
            covered += 1
            continue
        for i, (pat, key) in enumerate(SKIP_LINES):
            m = pat.match(line.strip())
            if m:
                names.append(key(m))
                covered += int(m.group(1)) if i == 0 else 1
                break
    counts = [int(n) for n in re.findall(r"\b(\d+) skipped\b", output)] + [int(n) for n in re.findall(r"\bskipped=(\d+)", output)]
    count = max([covered, *counts])
    names = list(dict.fromkeys(names))
    if count > covered:   # adı okunamayan atlama da kabul ister; okunanlar kabul edilince sessizce geçmez
        names.append("?")
    return count, names


def exit_command(run: str, root: str) -> str:
    """Faz çıkış komutu: tests.run kabukta olduğu gibi koşar ({ids} test kökü). Rapor seçenekleri düşer; pytest'e -rs
    (atlananların adı ve nedeni) pytest sözcüğünün hemen arkasına eklenir, boru ya da && sonrasına değil."""
    import shlex
    line = run.replace("{ids}", root)
    if "{report}" in line:   # rapor seçenekleri yalnız verify --run'ındır (görev kapısıyla aynı ayıklama)
        line = " ".join(t for t in shlex.split(line) if "{report}" not in t and not t.startswith("--reporter"))
    if not re.search(r"(?:^|\s)-r\w", line):
        line = re.sub(r"(?:^|(?<=[\s/]))pytest(?=\s|$)", "pytest -rs", line, count=1)   # komut olarak pytest (pytest-env klasörü değil)
    return line


GATE_MISSING = ("ortam kapısı tanımlı değil (architecture.yaml tests.env): faz çıkış testleri servisler kalkmadan koşar; veritabanı "
                "isteyen testler atlanır ya da sahte veritabanıyla geçer, göçler hiç koşmaz")


def gate_missing(cfg) -> bool:
    """Servisleri olan (dağıtım betiği ya da veritabanı paketi) ama ortam kapısı tanımlamamış proje."""
    return not (cfg.manifest.get("tests") or {}).get("env") and \
        ((cfg.project / "deploy/scripts/dev/start-services.sh").exists() or (cfg.src / "infra/database").exists())


def gate_step(c, project, name: str, line: str, seconds: float) -> tuple[int | None, str]:
    """Ortam kapısı adımı: çıktı boruya değil dosyaya gider (arka plana bırakılan servis boruyu tutup kapıyı kilitlemesin)."""
    log = project.locks / f"env-gate-{name}.log"   # git dışı (çıktıda adres ya da parola olabilir)
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"ortam kapısı ({name}): {line}", flush=True)
    import shlex
    rc, _ = c.run_limited(f"(\n{line}\n) > {shlex.quote(str(log))} 2>&1", project.root, seconds)   # satır sonu: komuttaki # yorumu kapatır
    tail = "\n  ".join([ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()][-15:]) if log.exists() else ""
    return rc, tail


def exit_tests(c, pl: Plan, project) -> str | None:
    """Faz çıkışı: bütün test takımını ana dalda bir kez koşar. Kalan test ya da kabul edilmemiş atlanan test hatadır
    (atlanan test, ortamı olmadığı için hiç koşmamış testtir). tests.env varsa önce ortamı kaldırır ve göçleri koşar,
    testleri env.run ile (servis adresleriyle) koşar, en sonda her durumda ortamı kapatır. tests.run yoksa koşmaz."""
    import signal
    _, cfg, _ = pl.std()
    bad = pl.manifest_error()
    if bad:   # bozuk bildirim testsiz geçiş olmaz
        raise c.Refuse(f"faz çıkış testleri koşulamadı, faz arşivlenmedi: {bad}", c.EXIT_LIMIT)
    tests = (cfg.manifest.get("tests") or {}) if cfg else {}
    if not tests.get("run"):
        return "faz çıkış testleri koşulmadı: architecture.yaml tests.run tanımlı değil"
    root = tests.get("root") or (cfg.src.relative_to(cfg.project).as_posix() if cfg.ts else "tests")   # kapıdaki gibi göreli
    env = tests.get("env") or {}
    line = exit_command(str(env.get("run") or tests["run"]), str(root))
    limit = float(project.setting("gate_timeout_minutes"))
    if gate_missing(cfg):
        print(f"uyarı: {GATE_MISSING}", flush=True)

    def stop(signum, _frame):   # SIGTERM/SIGHUP (ör. çağıranın süre aşımı): KeyboardInterrupt gibi; adım öldürülür, down koşar
        raise KeyboardInterrupt(f"sinyal {signum}")
    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP)} if env else {}
    try:
        for step in ("up", "migrate"):   # ortam kapısı: sistem gerçekten kalkar, göçler ileri ve geri koşar
            if env.get(step):
                rc, tail = gate_step(c, project, step, env[step], limit * 60)
                if rc != 0:
                    raise c.Refuse(f"ortam kapısı ({step}) " + ("süre sınırını aştı" if rc is None else f"başarısız (çıkış {rc})")
                                   + f"; faz arşivlenmedi:\n  {tail}", c.EXIT_LIMIT)
        print(f"faz çıkış testleri: {line}", flush=True)
        rc, out = c.run_limited(line, project.root, limit * 60, capture=True)
    finally:
        try:
            if env.get("down"):   # her durumda: kapı ortamı açık bırakmaz
                drc, dtail = gate_step(c, project, "down", env["down"], limit * 60)
                if drc != 0:
                    print("uyarı: ortam kapısı (down) " + ("süre sınırını aştı" if drc is None else f"başarısız (çıkış {drc})")
                          + "; servisler açık kalmış olabilir" + (f":\n  {dtail}" if dtail else ""), flush=True)
        finally:
            for s, h in old.items():
                signal.signal(s, h)
    if rc is None:
        raise c.Refuse(f"faz çıkış testleri süre sınırını aştı ({limit:g} dk); faz arşivlenmedi", c.EXIT_LIMIT)
    if rc != 0:
        tail = "\n  ".join([ln for ln in out.splitlines() if ln.strip()][-15:])
        raise c.Refuse(f"faz çıkışında testler kalıyor (çıkış {rc}); faz arşivlenmedi:\n  {tail}", c.EXIT_LIMIT)
    count, names = skipped_tests(out)
    exiting = [pid for pid, r in pl.index().items() if not r.get("archive") and r.get("status") == "done"]
    accepted = {x.get("test") for pid in exiting for x in (pl.load(pid).get("accepted_skips") or []) if isinstance(x, dict)}
    open_ = [n for n in names if n not in accepted]
    if open_:
        pid = exiting[0] if exiting else "<faz>"
        raise c.Refuse(f"faz çıkışında {count} atlanan test var, {len(open_)} anahtar kabul edilmedi; faz arşivlenmedi. "
                       "Atlanan test hiç koşmamış testtir: ortamı kur ve yeniden koş, ya da kullanıcıya göster; kabul ederse "
                       f"nightshift plan accept-skip {pid} \"<anahtar>\" --why \"<kullanıcının sözü>\"\n  "
                       + "\n  ".join(open_), c.EXIT_LIMIT)
    return f"faz çıkış testleri geçti ({count} atlanan, hepsi kabul edildi)" if count else "faz çıkış testleri geçti, atlanan yok"


def cmd_advance(c, pl: Plan, project, who: str) -> int:
    """Onaylı planda faz geçişi: biten fazın görev dallarını yerelde birleştir, fazı arşivle, sıradaki onaylı fazı etkinleştir.
    Sıradaki faz onaylı değilse (ya da onaydan sonra görev eklendiyse) durur: plan kullanıcının kararıdır."""
    index = pl.index()
    running = [pid for pid, r in index.items() if not r.get("archive") and r.get("status") == "active"]
    if running:
        raise c.Refuse(f"{', '.join(running)} sürüyor; faz bitmeden geçilmez (nightshift next)")
    unmerged = []
    for pid, r in index.items():
        if r.get("archive") or r.get("status") != "done":
            continue
        for tid, t in pl.load(pid)["tasks"].items():
            if t.get("status") == "done" and t.get("work"):
                reason = c.merge_into_root(project, project.record(t["work"]), who)
                if reason:
                    unmerged.append(f"{tid} {t['work']}: {reason}")
    if unmerged:
        raise c.Refuse("biten fazın dalları birleşmedi; faz arşivlenmedi:\n  " + "\n  ".join(unmerged), c.EXIT_CONFLICT)
    exiting = [pid for pid, r in index.items() if not r.get("archive") and r.get("status") == "done"]
    backlog_gate(c, pl, exiting)
    if exiting:
        print(exit_tests(c, pl, project))
    moved = c.archive_phases(project, pl)
    if moved:
        print(f"arşivlenen faz: {', '.join(moved)}")
    nxt = pl.next_planned()
    if not nxt:
        print("plan bitti: sıradaki planlı faz yok")
        return 0
    ph = pl.load(nxt)
    pl.unsettled_refusal(f"{nxt} etkinleşmedi (onaydan sonra yazılan karar; plan bu kararların üstüne kurulur)")
    if not approval(ph):
        raise c.Refuse(f"{nxt} onaylı değil: taslağı kullanıcıya göster; onaylarsa nightshift plan approve {nxt} --why \"<kullanıcının sözü>\"", c.EXIT_LIMIT)
    gaps = pl.approval_gaps(nxt, ph)
    if gaps:
        raise c.Refuse(f"{nxt} onayından sonra eklenen görevler onaysız: {', '.join(gaps)}; kullanıcıya sor, nightshift plan approve {nxt}", c.EXIT_LIMIT)
    errors, _ = pl.check(nxt)
    if errors:
        raise c.Refuse(f"{nxt} plan hataları var; etkinleşmedi:\n  " + "\n  ".join(errors), c.EXIT_LIMIT)
    ph["status"] = "active"
    index = pl.index()
    index[nxt] = {"title": ph.get("title"), "status": "active"}
    pl.write_index(index)
    pl.save(nxt, ph)
    project.event(who, nxt, "plan", why=f"faz active (onaylı plan): {ph.get('title')}")
    print(f"{nxt} active: {ph.get('title')}")
    return 0


def cmd_init(c, pl: Plan, who: str) -> int:
    made = []
    if not pl.ready():
        pl.write_index({})
        made.append(".claude/plan/index.yaml")
    backlog = pl.dir / "backlog.yaml"
    if not backlog.exists():
        write_atomic(backlog, BACKLOG_HEAD + "items: []\n")
        made.append(".claude/plan/backlog.yaml")
    lines = pl.union_attributes()
    if lines:
        attrs = pl.project.root / ".gitattributes"
        have = attrs.read_text(encoding="utf-8").splitlines() if attrs.exists() else []
        new = [ln for ln in lines if ln not in have]
        if new:
            header = [] if any(ln.startswith("# nightshift") for ln in have) else ["# nightshift: ortak kayıt dosyaları yalnız satır ekler; iki dalın eklemeleri yan yana birleşir"]
            attrs.write_text("\n".join([*have, *header, *new]) + "\n", encoding="utf-8")
            made.append(f".gitattributes ({len(new)} union kuralı)")
    print("\n".join(made) if made else "plan zaten kurulu")
    if made:
        attrs_made = any(m.startswith(".gitattributes") for m in made)
        print("commit et: .gitattributes ve .claude/plan (worktree'ler birleştirme kurallarını tabandan alır)" if attrs_made
              else "commit et: .claude/plan")
    return 0


# ── Bayrak ve birikim ───────────────────────────────────────────────────────────────────────
SEVERITY = ("security", "data", "ops", "quality")   # güvenlik, veri bütünlüğü, işletim, kalite
GATED = ("security", "data")   # karar verilmeden faz kapanmaz (nightshift plan triage)
BACKLOG_HEAD = "# Birikim: paket + konu başına tek madde. Liste: nightshift plan backlog; karar: nightshift plan triage\n"


def next_backlog_id(items: list[dict]) -> str:
    return f"B{max([int(m.group(1)) for x in items if (m := re.fullmatch(r'B(\d+)', str(x.get('id') or '')))] or [0]) + 1}"


def backlog_items(c, pl: Plan) -> list[dict]:
    """Birikim maddeleri. Kimliksiz eski satırlar sırayla B<n> alır (dosya yalnız sona ekler, sıra kararlı)."""
    path = pl.dir / "backlog.yaml"
    data = c.parse_yaml(path.read_text(encoding="utf-8")) if path.exists() else {}
    items = [dict(x) for x in (data or {}).get("items") or [] if isinstance(x, dict)]
    for it in items:
        if not it.get("id"):
            it["id"] = next_backlog_id(items)
        it.setdefault("status", "open")
    return items


def backlog_save(pl: Plan, c, items: list[dict]) -> None:
    body = "".join(f"  - {emit(c, it)}\n" for it in items)
    write_atomic(pl.dir / "backlog.yaml", BACKLOG_HEAD + ("items:\n" + body if items else "items: []\n"))


def plan_lost(pl: Plan, it: dict) -> bool:
    """Plana alınan maddenin görevi düşürüldü ya da yok: madde yeniden karar bekler."""
    if it.get("status") != "planned" or not pl.ready():
        return False
    try:
        return pl.find(it.get("task") or "")[2].get("status") == "dropped"
    except pl.c.Refuse:
        return True


def heavier(a, b) -> bool:
    rank = lambda s: SEVERITY.index(s) if s in SEVERITY else len(SEVERITY)
    return rank(a) < rank(b)


def backlog_add(c, pl: Plan, row: dict) -> tuple[dict, list[str]]:
    """Aynı paket ve konu yeni madde açmaz. Döner: (madde, değişiklik notları; boşsa yeni madde). Önem ağırlaşırsa
    yükselir; görevi düşen ya da bitmiş plan maddesi, ağırlaşan bırakılmış madde yeniden açılır (bulgu hâlâ var)."""
    items = backlog_items(c, pl)
    same = next((it for it in items if it.get("target") == row["target"] and it.get("topic") == row["topic"]), None)
    if same is None:
        new = {"id": next_backlog_id(items), "target": row["target"], "topic": row["topic"], "severity": row["severity"],
               "title": row["title"], "from": row["from"], "works": [row["work"]], "seen": 1, "by": row["by"], "at": row["at"], "status": "open"}
        backlog_save(pl, c, [*items, new])
        return new, []
    notes = []
    if row["work"] not in (same.get("works") or []):   # tekrar sayısı: ayrı işte görülme
        same["works"] = [*(same.get("works") or []), row["work"]]
        same["seen"] = int(same.get("seen") or 1) + 1
    raised = heavier(row["severity"], same.get("severity"))
    if raised:
        notes.append(f"önem {same.get('severity') or '?'} → {row['severity']}")
        same["severity"] = row["severity"]
        same["title"] = row["title"]   # ağır önemin gerekçesi başlık olur
    done = same.get("status") == "planned" and pl.ready() and pl.status_of(same.get("task") or "") in FINISHED
    if plan_lost(pl, same) or done or (same.get("status") == "dropped" and raised):
        notes.append(f"yeniden açıldı (önceki karar: {same.get('status')}{' ' + same['task'] if same.get('task') else ''})")
        same["status"] = "open"
        for k in ("task", "deferred"):
            same.pop(k, None)
    backlog_save(pl, c, items)
    return same, notes or ["tekrar"]


def backlog_due(c, pl: Plan, exiting: list[str]) -> list[dict]:
    """Karar bekleyenler, önem ve tekrar sırasıyla: açık, görevi düşmüş plan maddesi ve kapanan fazlardan (exiting)
    önce ertelenmiş madde. Bu fazda ertelenen geçer, sonraki faz yeniden sorar."""
    due = [it for it in backlog_items(c, pl) if it["status"] == "open" or plan_lost(pl, it)
           or (it["status"] == "deferred" and it.get("deferred") not in exiting)]
    for it in due:
        it["lost"] = plan_lost(pl, it)   # yalnız gösterim; kaydedilmez
    rank = lambda it: (SEVERITY.index(it["severity"]) if it.get("severity") in SEVERITY else len(SEVERITY), -int(it.get("seen") or 1))
    return sorted(due, key=rank)


def backlog_line(it: dict) -> str:
    seen = int(it.get("seen") or 1)
    state = it.get("status") + (f" ({it['deferred']} sonrasına)" if it.get("status") == "deferred" else "") + \
        (f" → {it['task']}" if it.get("task") else "") + (" (görev düştü, karar bekliyor)" if it.get("lost") else "")
    return (f"{it['id']:4} {it.get('severity') or '?':8} {it.get('target') or '?'}  {it.get('topic') or '-'}  "
            f"{seen} iş{' (' + ', '.join(it.get('works') or []) + ')' if seen > 1 else ''}  {state} — {it.get('title') or ''}")


def current_phases(pl: Plan) -> list[str]:
    """Kapanışı yaklaşan fazlar: arşivlenmemiş, planlı olmayan (etkin ya da bitmiş)."""
    return [pid for pid, r in pl.index().items() if pid != LANE and not r.get("archive") and r.get("status") != "planned"] if pl.ready() else []


def backlog_gate(c, pl: Plan, exiting: list[str]) -> None:
    """Faz kapanışı birikime bakar: güvenlik ya da veri bütünlüğü maddesi kararsızken faz arşivlenmez."""
    if not exiting:
        return
    due = backlog_due(c, pl, exiting)
    hold = [it for it in due if it.get("severity") in GATED]
    rest = [it for it in due if it.get("severity") not in GATED]
    if rest:
        print(f"birikim: {len(rest)} madde karar bekliyor (faz kapanışını tutmaz; kullanıcıya göster):")
        print("\n".join("  " + backlog_line(it) for it in rest))
    if hold:
        raise c.Refuse(f"birikimde {len(hold)} güvenlik ya da veri bütünlüğü maddesi karar bekliyor; faz arşivlenmedi. Kullanıcıya göster; "
                       "kararı: nightshift plan triage <B..> plan [--task <görev>] | defer | drop --why \"<kullanıcının sözü>\"\n  "
                       + "\n  ".join(backlog_line(it) for it in hold), c.EXIT_LIMIT)


def flag_target(c, pl: Plan, pid: str, ph: dict, src: str, target: str, why: str) -> tuple[str, bool]:
    """Bayrağın hedefini fazda bir göreve bağlar ya da önerilmiş görev açar. (görev, yeni mi)"""
    _, cfg, _ = pl.std()
    if TASK.match(target):   # bekleyeceği görev adıyla (aynı paketteki birden çok görevden biri)
        _, _, u = pl.find(target)
        if target == src or u.get("status") in FINISHED:
            raise c.Refuse(f"{target} beklenemez (durum {u.get('status')})")
        if src in (u.get("after") or []) or u.get("on") == src:
            raise c.Refuse(f"{target} zaten {src} görevini bekliyor: karşılıklı kilit olur")
        return target, False
    if "/" in target:
        pl.validate_touch(target)
        touches, flows = [target], []
        if pl.tier(target) > pl.tiers(ph["tasks"][src])[1]:
            raise c.Refuse(f"{target} {src} görevinin üst katmanında: bağımlılık aşağı akar, üst katman beklenmez "
                           f"(karşılıklı kilit olur). Beklemeyen not: nightshift flag <iş> {target} \"<neden>\" --backlog --topic <konu> --severity <önem>")
        layer, _, name = target.partition("/")
        inv = cfg.inventory.get(layer) if cfg is not None else None
        kind = "arch" if inv is not None and name and name not in inv else "build"
    elif "." in target:
        touches, flows, kind = [f"features/{flow_id(target).split('.')[0]}"], [target], "arch"
    else:
        raise c.Refuse(f"hedef katman/paket ya da akış olmalı: {target}", 2)
    if pid == LANE:
        kind = "fix" if kind == "build" else kind
    for uid, u in pl.with_active(pid, ph).items():   # src'yi bekleyen görev aday değildir (after ya da bayrakla): karşılıklı kilit olur
        if uid != src and u.get("status") not in FINISHED and set(touches) & set(u.get("touches") or []) \
                and (u.get("kind") == kind or (pid == LANE and {u.get("kind"), kind} <= {"build", "fix"})) \
                and src not in (u.get("after") or []) and u.get("on") != src:
            return uid, False
    return pl.add(pid, kind, why, touches, flows, [], frm=src, status="proposed"), True
