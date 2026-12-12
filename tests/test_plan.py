"""nightshift plan testleri: kimlik, katman sırası, çakışma, kayıt dosyaları, bağımlılık dalları, bayrak, arşiv.
Çalıştır: python3 -m unittest discover tests"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
NIGHTSHIFT = PKG / "bin" / "nightshift"
_spec = importlib.util.spec_from_file_location("ns_plan", PKG / "scripts" / "plan.py")
PLAN = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PLAN)
DOWNLOADER = PKG / "examples" / "projects" / "downloader"
OWNERSHIP = """\
version: 1
areas:
  backend:
    paths: ["src/**", "tests/**", "arch/**"]
    rules: .claude/rules/backend.md
    risk: C0
    test: ["true"]
risk:
  C0: {review: false, approval: false}
"""


class Repo:
    """Downloader örneğinin git'li kopyası; nightshift'i CLI olarak çağırır."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "dl"
        shutil.copytree(DOWNLOADER, self.root, ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP)
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        self.git("init", "-q", "-b", "main")
        self.commit("init")

    def __del__(self):
        self.tmp.cleanup()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, check=True).stdout

    def commit(self, msg, cwd=None):
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "--allow-empty", "-m", msg, cwd=cwd)

    def nightshift(self, *args, cwd=None, ok=True):
        res = subprocess.run([sys.executable, str(NIGHTSHIFT), *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True)
        if ok and res.returncode != 0:
            raise AssertionError(f"nightshift {' '.join(args)} -> {res.returncode}\n{res.stdout}{res.stderr}")
        return res

    def out(self, *args, cwd=None):
        return self.nightshift(*args, cwd=cwd).stdout

    def wt(self, work):
        return self.root.parent / "dl-wt" / work

    def append_line(self, work, rel, after, line):
        path = self.wt(work) / rel
        text = path.read_text()
        assert after in text, after
        path.write_text(text.replace(after, after + line, 1))

    def finish(self, work, gates=("test",)):
        """Writer'ın commit'i ve tester raporu; sonra kapanış."""
        self.commit(f"{work} iş", cwd=self.wt(work))
        self.nightshift("report", work, "--role", "tester", *[x for g in gates for x in ("--gate", f"{g}=pass")], cwd=self.wt(work))
        return self.nightshift("close", work, ok=False)

    def phase(self):
        self.out("plan", "init")
        self.commit("plan init")
        self.out("plan", "phase", "P1", "--title", "MVP: indirme", "--goal", "Link ver, izle.",
                 "--exit", "library.library.browse", "--exit", "downloads.downloads.request", "--activate")
        for args in (["--title", "Medya planı", "--touch", "lib/media_plan"],
                     ["--title", "Depo", "--touch", "infra/store"],
                     ["--title", "Çekici", "--touch", "infra/fetcher"],
                     ["--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse"],
                     ["--title", "İndirme isteği", "--touch", "features/downloads", "--flow", "downloads.downloads.request", "--after", "P1-F01"],
                     ["--kind", "test", "--title", "Bilinmeyen indirme", "--touch", "features/downloads", "--flow", "downloads.downloads.status#not_found"]):
            self.out("plan", "add", "P1", *args)


def ready(r: Repo) -> list[str]:
    rows, inside = [], False
    for line in r.out("next").splitlines():
        if not line.startswith("  "):
            inside = line.startswith("başlatılabilir")
        elif inside:
            rows.append(line.split()[0])
    return sorted(rows)


class Plan(unittest.TestCase):
    def test_ids_carry_phase_and_layer_code_and_plan_is_clean(self):
        r = Repo()
        r.phase()
        tasks = r.out("plan", "tasks")
        for tid in ("P1-L01", "P1-I01", "P1-I02", "P1-F01", "P1-F02", "P1-F03"):
            self.assertIn(tid, tasks)
        self.assertIn("plan check: 0 hata", r.out("plan", "check"))
        board = r.out("plan")
        self.assertIn("lib, infra: 0/3 · features: 0/3 · çıkış akışı 0/2", board)
        self.assertEqual(r.out("plan", "tasks", "--kind", "test").count("\n"), 1)
        self.assertEqual(r.out("plan", "tasks", "--layer", "F").count("\n"), 3)
        self.assertEqual(r.out("plan", "tasks", "--layer", "infra").count("\n"), 2)

    def test_layers_go_in_order_and_same_layer_runs_in_parallel(self):
        r = Repo()
        r.phase()
        self.assertEqual(ready(r), ["P1-I01", "P1-I02", "P1-L01"])
        self.assertIn("katman sırası: alt katman bitmedi", r.out("next"))
        res = r.nightshift("take", "P1-F01", ok=False)
        self.assertEqual(res.returncode, 5)
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        self.assertIn("P1-I01   taken", r.out("plan", "tasks"))

    def test_take_gives_package_tests_handlers_and_shared_registries(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        rec = (r.root / ".claude" / "work").glob("W-0001-*.yaml").__next__().read_text()
        self.assertIn("src/app/infra/store/", rec)
        self.assertIn("tests/unit/infra/store/", rec)
        self.assertIn("task: P1-I01", rec)
        self.assertIn("src/app/bootstrap.py", rec.split("shared:")[1])
        card = r.out("plan", "show", "P1-F01").splitlines()
        self.assertLessEqual(len(card), 40)
        self.assertIn("dosya   src/app/interface/api/routes/library.py", card)
        self.assertTrue(any(line.startswith("kullanır ") and "infra/store (P1-I01 taken)" in line for line in card))
        test_card = r.out("plan", "show", "P1-F03")
        self.assertIn("dal     not_found: hata not_found, test test_get_unknown_id", test_card)
        self.assertNotIn("kayıt", test_card)
        self.assertIn("dosya   arch/flows/downloads/\n", test_card)

    def test_registries_open_together_merge_by_union_and_only_grow(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        r.out("take", "P1-I02")  # ikisi de bootstrap.py'yi ortak kayıt olarak tutar: kesişim sayılmaz
        r.out("take", "P1-L01")
        r.append_line("W-0001", "src/app/bootstrap.py", "        queue=queue,\n", "        # store hazır\n")
        r.append_line("W-0002", "src/app/bootstrap.py", "        queue=queue,\n", "        # fetcher hazır\n")
        path = r.wt("W-0003") / "src/app/main.py"
        path.write_text(path.read_text().replace('    "api": api.surface,', '    "api": api.surface,  # değişti'))
        self.assertEqual(r.finish("W-0001").returncode, 0)
        self.assertEqual(r.finish("W-0002").returncode, 0)
        res = r.finish("W-0003")
        self.assertEqual(res.returncode, 1)
        self.assertIn("kayıt dosyasında yalnız ekleme yapılır: src/app/main.py", res.stderr)
        path.write_text(path.read_text().replace("  # değişti", ""))
        r.commit("geri al", cwd=r.wt("W-0003"))
        r.nightshift("report", "W-0003", "--role", "tester", "--gate", "test=pass", cwd=r.wt("W-0003"))
        r.out("close", "W-0003")
        self.assertIn("birleştirilen bağımlılık dalı: 3", r.out("take", "P1-F01"))
        boot = (r.wt("W-0004") / "src/app/bootstrap.py").read_text()
        self.assertIn("# store hazır", boot)
        self.assertIn("# fetcher hazır", boot)
        self.assertEqual(r.finish("W-0004", gates=("test", "flows")).returncode, 0)  # taban birleşmeden sonra: kapsam temiz

    def test_flag_waits_for_approved_dependency_then_resumes_with_its_branch(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        flagged = r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=r.wt("W-0004"))
        self.assertIn("P1-I03 önerildi (proposed); W-0004 bekliyor.", flagged)
        nxt = r.out("next")
        self.assertIn("P1-F01   waiting W-0004 → P1-I03", nxt)
        self.assertIn("P1-I03   onay bekliyor (from P1-F01)", nxt)
        self.assertIn("hâlâ P1-I03", r.nightshift("claim", "W-0004", ok=False).stderr)
        r.out("plan", "approve", "P1-I03", "--why", "test fikstürü: insan onayı yerine")
        self.assertEqual(ready(r), ["P1-I03"])  # yeni alt katman görevi başka feature başlatmaz
        self.assertIn("katman sırası: alt katman bitmedi (P1-I03)", r.out("next"))
        r.out("take", "P1-I03")
        (r.wt("W-0005") / "src/app/infra/store/repos/media.py").write_text(
            (r.wt("W-0005") / "src/app/infra/store/repos/media.py").read_text() + "# sayfalı listeleme\n")
        self.assertEqual(r.finish("W-0005").returncode, 0)
        self.assertIn("P1-F01   P1-I03 bitti: nightshift claim W-0004", r.out("next"))     # beklediği görev bitti: döngüye söylenir
        self.assertIn("devam ettirilebilir", r.out("digest"))
        self.assertIn("P1-I03 dalı birleştirildi", r.out("claim", "W-0004"))
        self.assertIn("# sayfalı listeleme", (r.wt("W-0004") / "src/app/infra/store/repos/media.py").read_text())
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))
        self.assertEqual(r.finish("W-0004", gates=("test", "flows")).returncode, 0)  # birleşen dalın dosyası kapsam dışı sayılmaz

    def test_dropping_the_flagged_task_releases_the_waiting_job(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        r.out("flag", "W-0004", "infra/store", "Sayfalı listeleme gerekli", cwd=r.wt("W-0004"))
        r.out("plan", "drop", "P1-I03", "--why", "gerek yok")
        self.assertIn("P1-I03 düşürüldü: nightshift claim W-0004", r.out("next"))
        self.assertIn("bekleme bağı kaldırıldı", r.out("claim", "W-0004"))
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))

    def test_flow_written_after_the_task_is_attached_without_replanning(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library")
        r.out("plan", "approve", "P1", "--why", "test fikstürü")
        out = r.out("plan", "edit", "P1-F01", "--flow", "library.library.browse")
        self.assertNotIn("onaydan çıktı", out)                         # risk aynı: onay sürer
        r.out("plan", "phase", "P1", "--exit", "library.library.browse")
        self.assertIn("plan check: 0 hata", r.out("plan", "check", "P1"))
        self.assertIn("P1-F01", ready(r))
        self.assertIn("kendini", r.nightshift("plan", "edit", "P1-F01", "--after", "P1-F01", ok=False).stderr)
        r.out("take", "P1-F01")
        self.assertIn("nightshift rescope W-0001", r.out("plan", "edit", "P1-F01", "--title", "y"))   # alınmış görev: iş kaydı eşitlenir

    def test_taken_task_gets_an_upper_package_and_loses_a_wrong_flow_without_cancel(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")                                            # kütüphane, akışlı
        self.assertIn("taşımıyor", r.nightshift("plan", "edit", "P1-F01", "--drop-flow", "yok.yok.yok", ok=False).stderr)
        out = r.out("plan", "edit", "P1-F01", "--drop-flow", "library.library.browse", "--touch", "features/downloads")
        self.assertIn("nightshift rescope W-0004", out)
        res = r.out("rescope", "W-0004")
        self.assertIn("akışları: yok", res)
        self.assertIn("src/app/features/downloads/", res)
        rec = next((r.root / ".claude/work").glob("W-0004-*.yaml")).read_text()
        self.assertNotIn("library.library.browse", rec)
        self.assertNotIn("- flows", rec)

    def test_data_model_task_owns_the_migration_folder_outside_src(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(OWNERSHIP.replace(
            "areas:\n", 'areas:\n  data:\n    paths: ["src/app/infra/store/**", "**/migrations/**"]\n    risk: C0\n    locks: [migrations]\n', 1))
        (r.root / "migrations" / "versions").mkdir(parents=True)
        (r.root / "migrations" / "versions" / "0001_init.py").write_text("x = 1\n")
        r.commit("göç")
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Alan", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Plan", "--touch", "lib/media_plan")
        self.assertIn("dosya   migrations/", r.out("plan", "show", "P1-I01"))
        self.assertNotIn("migrations/", r.out("plan", "show", "P1-L01"))
        self.assertIn("işaret  üst klasörlerin __init__.py", r.out("plan", "show", "P1-L01"))
        r.out("take", "P1-L01")
        rec = next((r.root / ".claude/work").glob("W-0001-*.yaml")).read_text()
        self.assertIn("src/app/lib/__init__.py", rec)                   # yeni paketin üst işareti kapsamda (ortak)
        self.assertIn("tests/unit/lib/__init__.py", rec)
        path = next((r.root / ".claude/work").glob("W-0001-*.yaml"))       # eski sürümle açılmış kayıt: işaretler yok
        path.write_text(rec.replace("  - src/app/lib/__init__.py\n", ""))
        self.assertIn("kapsamı genişledi: src/app/lib/__init__.py", r.out("rescope", "W-0001"))
        self.assertIn("kapsam güncel", r.out("rescope", "W-0001"))
        own = r.root / ".claude/ownership.yaml"                          # insan test komutunu değiştirdi: açık iş izler
        own.write_text(own.read_text().replace('test: ["true"]', 'test: ["python3 -m pytest -q"]', 1))
        self.assertIn("kapı komutları", r.out("rescope", "W-0001"))
        self.assertIn("pytest", next((r.root / ".claude/work").glob("W-0001-*.yaml")).read_text())

    def test_side_app_task_runs_after_backend_with_its_own_files(self):
        r = Repo()
        r.phase()
        (r.root / "web" / "src").mkdir(parents=True)
        (r.root / "web" / "src" / "a.ts").write_text("x\n")
        own = r.root / ".claude" / "ownership.yaml"
        own.write_text(own.read_text().replace("areas:\n", 'areas:\n  deploy:\n    paths: ["deploy/**", ".github/**", "**/Dockerfile*"]\n    risk: C3\n', 1))
        r.commit("web")
        self.assertIn("side/yok", r.nightshift("plan", "add", "P1", "--title", "y", "--touch", "side/yok", ok=False).stderr)
        r.out("plan", "add", "P1", "--title", "Ekran", "--touch", "side/web", "--after", "P1-F02")
        r.out("plan", "add", "P1", "--title", "Dağıtım", "--touch", "side/deploy")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Uçtan uca", "--touch", "features/downloads", "--after", "P1-U02")
        self.assertIn("P1-U01", r.out("plan", "tasks"))
        check = r.out("plan", "check", "P1")
        self.assertIn("plan check: 0 hata, 0 uyarı", check)
        self.assertIn("P1-U02: risk C3 (deploy)", check)          # desenli yol (**/Dockerfile*) alanını bulur
        self.assertIn("P1-U02", ready(r))                        # dağıtım katman sırası beklemez, kimseyi de bekletmez
        self.assertIn("P1-U01   after: P1-F02", r.out("next"))   # ekran yalnız after'ını bekler
        show = r.out("plan", "show", "P1-U02")
        self.assertIn("dosya   .github/\ndosya   **/Dockerfile*", show)
        self.assertIn("bitti   kapılar yeşil", show)
        self.assertIn("dosya   web/", r.out("plan", "show", "P1-U01"))

    def test_side_job_waiting_on_a_fix_in_the_same_app_does_not_deadlock(self):
        r = Repo()
        r.phase()
        (r.root / "web" / "src").mkdir(parents=True)
        (r.root / "web" / "src" / "a.ts").write_text("x\n")
        r.commit("web")
        r.out("plan", "add", "P1", "--title", "Ekran", "--touch", "side/web")
        r.out("plan", "add", "P1", "--title", "Admin ekranı", "--touch", "side/web", "--after", "P1-U01")
        r.out("take", "P1-U01")
        self.assertIn("karşılıklı kilit", r.nightshift("flag", "W-0001", "P1-U02", "x", ok=False).stderr)
        out = r.out("flag", "W-0001", "side/web", "önceden kalan katman ihlali")   # aynı uygulamada düzeltme görevi
        self.assertNotIn("P1-U02", out)                                     # U01'i bekleyen görev aday değil
        self.assertIn("W-0001 bekliyor", out)
        fix = next(x for x in out.split() if x.startswith("P1-U0") and x != "P1-U01")
        r.out("plan", "approve", fix, "--why", "evet")
        self.assertIn(f"  {fix}   todo", r.out("next").split("sürüyor:")[0])   # düzeltme başlatılabilir
        self.assertIn("W-0002", r.out("take", fix))                       # bekleyen iş dosyaları tutsa da açılır
        r.out("block", "W-0002", "eksik-baglam", "inceleyiciye commit verilmedi")
        self.assertIn("devralındı", r.out("claim", "W-0002"))              # düzeltme işi geri alınırken de

    def test_phase_closes_on_exit_flows_and_archive_keeps_ids(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--exit", "library.library.browse", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("take", "P1-F01")
        self.assertEqual(r.finish("W-0001", gates=("test", "flows")).returncode, 0)
        self.assertIn("P1   done", r.out("plan"))
        self.assertIn("arşivlenen faz: P1; arşivlenen iş: 1", r.out("archive"))
        self.assertIn("(1 görev, archive/P1.yaml)", r.out("plan"))
        self.assertFalse(list((r.root / ".claude" / "work").glob("W-0001-*.yaml")))
        self.assertIn('"id": "W-0001"', (r.root / ".claude/work/archive/P1.jsonl").read_text())   # fazın işleri bir arada
        self.assertNotIn('"item": "W-0001"', (r.root / ".claude" / "work" / "events.jsonl").read_text())
        summary = (r.root / ".claude/plan/archive/P1.summary.md").read_text()   # issue #9: iş başına tek satır
        self.assertIn("| P1-F01 | W-0001 | Kütüphane | done, commit ", summary)
        self.assertIn("inceleme 0, onay: gerekmedi |", summary)
        self.assertIn("(arşivde)", r.out("show", "W-0001"))
        self.assertIn("P1-F01 build  Kütüphane", r.out("plan", "show", "P1-F01"))
        self.assertIn("arşivde", r.nightshift("claim", "W-0001", ok=False).stderr)
        r.out("plan", "phase", "P2", "--title", "Sonraki", "--activate")
        r.out("plan", "add", "P2", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("W-0002 açıldı", r.out("take", "P2-I01"))  # arşivlenen kimlik yeniden verilmez

    def test_check_catches_plan_and_architecture_contradictions(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x", "--exit", "library.library.browse", "--exit", "library.missing")
        r.out("plan", "add", "P1", "--title", "Yok", "--touch", "infra/ghost")
        r.out("plan", "add", "P1", "--title", "A", "--touch", "features/library", "--flow", "library.library.browse")
        res = r.nightshift("plan", "check", ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("P1-I01: infra/ghost envanterde yok", res.stdout)
        self.assertIn("çıkış akışı library.missing hiçbir görevde yok", res.stdout)
        self.assertIn("geçersiz paket", r.nightshift("plan", "add", "P1", "--title", "B", "--touch", "Bad", ok=False).stderr)
        self.assertIn("--goal", r.nightshift("plan", "phase", "P1", "--exit", "Kişi notunu bırakır", ok=False).stderr)   # düz cümle akış değildir
        r.out("plan", "phase", "P1", "--clear-exit", "--exit", "library.library.browse")
        self.assertNotIn("library.missing", (r.root / ".claude/plan/P1.yaml").read_text())
        self.assertIn("katman yok", r.nightshift("plan", "add", "P1", "--title", "B", "--touch", "nolayer/x", ok=False).stderr)

    def test_lower_tier_task_defers_entry_and_branch_to_planned_tasks(self):
        """Gerçek senaryo: iptal sökülür; servis (F), worker dalı testi (F, test) ve uç (E) ayrı görevlerdir.
        Feature görevi girişi ve başkasının dal testini yazmaz; kapanış bunları teslim edecek görevlere erteler."""
        r = Repo()
        svc = r.root / "src/app/features/downloads/service.py"
        svc.write_text(svc.read_text().split("    async def cancel")[0].rstrip() + "\n")
        route = r.root / "src/app/interface/api/routes/downloads.py"
        route.write_text(route.read_text().split('\n\n@router.post("/{download_id}/cancel"')[0] + "\n")
        tests = r.root / "tests/unit/features/downloads/test_service.py"
        original_tests = tests.read_text()
        tests.write_text(original_tests.split("\n\ndef test_cancel_pending")[0].replace(
            original_tests[original_tests.index("def test_run_skips_cancelled"):original_tests.index("def test_run_marks_failed")], "") + "\n")
        r.commit("iptal yok")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İptal", "--exit", "downloads.downloads.cancel", "--activate")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Worker dalı", "--touch", "features/downloads",
              "--flow", "downloads.downloads.run#cancelled", "--after", "P1-F01")
        r.out("take", "P1-F01")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("rotası yok  → P1-E01 yazar, sen yazma", card)
        self.assertNotIn("routes/downloads.py", card)               # giriş dosyası uç görevinin
        self.assertNotIn("interface/http/errors.py", card)          # HTTP durumu da
        self.assertIn("ertelenen: P1-E01 giriş, P1-F02 dal", card)
        svc_wt = r.wt("W-0001") / "src/app/features/downloads/service.py"
        svc_wt.write_text((DOWNLOADER / "src/app/features/downloads/service.py").read_text())
        (r.wt("W-0001") / "tests/unit/features/downloads/test_service.py").write_text(
            original_tests.replace(original_tests[original_tests.index("def test_run_skips_cancelled"):original_tests.index("def test_run_marks_failed")], ""))
        res = r.finish("W-0001", gates=("test", "flows"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("ertelendi: giriş:downloads.downloads.cancel → P1-E01", res.stdout)
        self.assertIn("ertelendi: dal:downloads.downloads.run#cancelled → P1-F02", res.stdout)
        before = r.out("plan")
        self.assertIn("P1   active", before)
        r.out("plan", "drop", "P1-E01", "--why", "vazgeçildi")
        r.out("plan", "drop", "P1-F02", "--why", "vazgeçildi")
        self.assertNotIn("P1   done", r.out("plan"))               # ertelenen eksik sahipsiz kaldı
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("giriş:downloads.downloads.cancel ertelenmişti, P1-E01 dropped", res.stdout)
        self.assertIn("nightshift plan add P1 --title … --touch <girişin paketi (üst katman)> --flow downloads.downloads.cancel", res.stdout)   # öneri uygulanabilir bir komut
        # kapanmış kardeş görev eksiği devralmaz (girişi o da yazmadı); test görevi girişi yazmaz, devralmaz
        r.out("plan", "add", "P1", "--title", "Servis 2", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Test", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel")
        plan = r.root / ".claude/plan/P1.yaml"
        plan.write_text("\n".join(line.replace("status: todo", "status: done") if "Servis 2" in line else line
                                  for line in plan.read_text().splitlines()) + "\n")
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("giriş:downloads.downloads.cancel ertelenmişti, P1-E01 dropped", res.stdout)
        # iş kaydı olan ama aynı girişi kendisi de ertelemiş bitmiş görev de devralmaz (iki kapanmış erteleyen birbirini susturmaz)
        plan.write_text("\n".join(line.replace("status: done", "status: done, work: W-0001") if "Servis 2" in line else line
                                  for line in plan.read_text().splitlines()) + "\n")
        self.assertIn("work: W-0001", plan.read_text())
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("giriş:downloads.downloads.cancel ertelenmişti, P1-E01 dropped", res.stdout)
        # issue #3: aynı akışı (ve dalı) taşıyan yeni görevler eklenince ertelenen eksik onlara geçer, faz kilitlenmez
        r.out("plan", "add", "P1", "--title", "Uç 2", "--touch", "interface/api", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Worker dalı 2", "--touch", "features/downloads",
              "--flow", "downloads.downloads.run#cancelled")
        res = r.nightshift("plan", "check", ok=False)
        self.assertNotIn("ertelenmişti", res.stdout + res.stderr)

    def test_check_names_the_entry_task_that_does_not_carry_the_flow(self):
        """issue #7: akış servis görevinde, uç görevi akışı taşımıyor: girişi kimin yazacağı belirsiz. plan check
        bunu söyler ve akışı uç görevine bağlayan komutu verir; bağlanınca servis görevi girişi ona erteler."""
        r = Repo()
        route = r.root / "src/app/interface/api/routes/downloads.py"
        route.write_text(route.read_text().split('\n\n@router.post("/{download_id}/cancel"')[0] + "\n")
        r.commit("iptal ucu yok")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "İptal", "--activate")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads", "--flow", "downloads.downloads.cancel")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--after", "P1-F01")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")       # girişin paketine dokunmayan görev susar
        r.out("plan", "add", "P1", "--title", "Kitaplık", "--touch", "features/library", "--flow", "library.library.browse")  # girişi kodda
        r.out("plan", "add", "P1", "--title", "Ara katman", "--touch", "interface", "--after", "P1-F01")   # katmanın tamamı
        r.out("plan", "add", "P1", "--title", "Uç dalı", "--touch", "interface/api", "--flow", "downloads.downloads.cancel#not_found")
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("P1-F01: downloads.downloads.cancel girişini kendisi yazar; aynı fazdaki P1-E01", res.stdout)
        self.assertIn("nightshift plan edit P1-E01 --flow downloads.downloads.cancel", res.stdout)
        self.assertIn("aynı fazdaki P1-E02", res.stdout)
        self.assertIn("aynı fazdaki P1-E03", res.stdout)                    # yalnız dalı taşımak girişi taşımak değildir
        self.assertNotIn("P1-I01", res.stdout)
        self.assertNotIn("P1-F02:", res.stdout)                            # girişi zaten kodda olan akış
        r.out("plan", "drop", "P1-E02", "--why", "x")
        r.out("plan", "drop", "P1-E03", "--why", "x")
        self.assertIn("uyarı P1-F01: downloads.downloads.cancel girişini kendisi yazar", r.out("plan", "approve", "P1", "--why", "evet"))
        r.out("plan", "edit", "P1-E01", "--flow", "downloads.downloads.cancel")
        self.assertNotIn("girişini kendisi yazar", r.out("plan", "check"))
        self.assertIn("ertelenen: P1-E01 giriş", r.out("plan", "show", "P1-F01"))

    def test_producer_task_exports_what_a_later_task_in_the_phase_calls(self):
        """issue #7: kullanan paket adı yalnız üreten paketin kökünden import eder ve o köke yazamaz. Kart üreten
        göreve açması gereken adı söyler, kapanış ad __all__'da değilse işi kapatmaz."""
        r = Repo()
        init = r.root / "src/app/features/library/__init__.py"
        init.write_text(init.read_text().replace('"MediaIn", "LibraryService"', ""))
        r.commit("kitaplık servisi ve giriş şeması açmıyor")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Kitaplık", "--touch", "features/library")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.run", "--after", "P1-F01")
        r.out("take", "P1-F01")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("açmalı  features/library LibraryService (paket kökünden, __all__; P1-F02 kullanacak)", card)
        self.assertIn("açmalı  features/library MediaIn", card)            # LibraryService.add(MediaIn): kullanan kurar
        self.assertNotIn("MediaOut", card)                                  # dönüş tipini kullanan import etmez
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F02"))
        wt_init = r.wt("W-0001") / "src/app/features/library/__init__.py"
        wt_init.write_text(wt_init.read_text() + "\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 1)
        self.assertIn("yüzey: features/library LibraryService adını paket kökünden açmıyor", res.stdout + res.stderr)
        wt_init.write_text(wt_init.read_text().replace("__all__ = []", '__all__ = ["MediaIn", "LibraryService"]'))
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_name_falls_to_the_task_that_writes_it(self):
        """Pakete iki görev dokunuyor: henüz yazılmamış adı ilk kapanan açmaz, sonuncusu açar. Kısa metot adı
        (call: add) bir ad istemez: paket kökünden açılacak bir şey değildir."""
        r = Repo()
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        text = flows.read_text()
        step = next(line for line in text.splitlines() if "LibraryService.add" in line)
        flows.write_text(text.replace(step, step + "\n" + step.replace("LibraryService.add", "ArchiveService.put")
                                      + "\n" + step.replace("LibraryService.add", "add"), 1))
        r.commit("arşiv adımı")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Listeleme", "--touch", "features/library")
        r.out("plan", "add", "P1", "--title", "Arşiv", "--touch", "features/library", "--after", "P1-F01")
        r.out("plan", "add", "P1", "--kind", "test", "--title", "Test", "--touch", "features/library")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.run", "--after", "P1-F02")
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F01"))
        self.assertIn("açmalı  features/library ArchiveService (paket kökünden, __all__; P1-F04 kullanacak)", r.out("plan", "show", "P1-F02"))
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F03"))      # test görevi ad açmaz
        self.assertNotIn("library add", r.out("plan", "show", "P1-F02"))
        r.out("plan", "edit", "P1-F02", "--drop-after", "P1-F01")         # sırasız iki üretici: yazılmamış adı ikisi de istemez
        r.out("plan", "edit", "P1-F04", "--after", "P1-F01")
        self.assertNotIn("açmalı", r.out("plan", "show", "P1-F02"))
        r.out("take", "P1-F01")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_function_name_is_asked_and_flow_without_entry_does_not_break_check(self):
        """Noktasız ad paketin hiçbir sınıfının metodu değilse işlevdir, sonuncu üretici açar. Girişi yazılmamış akış
        plan check'i ve onayı bozmaz (şema satırı onu ayrıca söyler)."""
        r = Repo()
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        text = flows.read_text()
        step = next(line for line in text.splitlines() if "make_plan" in line)
        flows.write_text(text.replace(step, step + "\n" + step.replace("make_plan", "pick_format"), 1)
                         .replace("  entry: POST /v1/downloads/{download_id}/cancel\n", "", 1))
        r.commit("işlev adımı, girişsiz akış")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Plan", "--touch", "lib/media_plan")
        r.out("plan", "add", "P1", "--title", "İndirme", "--touch", "features/downloads", "--flow", "downloads.downloads.request",
              "--flow", "downloads.downloads.cancel", "--after", "P1-L01")
        self.assertIn("açmalı  lib/media_plan pick_format (işlevse; metotsa açılmaz)", r.out("plan", "show", "P1-L01"))
        res = r.nightshift("plan", "check", ok=False)
        self.assertNotIn("beklenmeyen hata", res.stdout + res.stderr)
        self.assertIn("plan check:", res.stdout)

    def test_task_without_the_flow_defers_nothing(self):
        """Akışı taşımayan görevin giriş ertelemesi teslim borcu değildir: uç görevi düşürülünce faz kilitlenmez."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--flow", "downloads.downloads.cancel", "--after", "P1-F01")
        r.out("take", "P1-F01")
        svc = r.wt("W-0001") / "src/app/features/downloads/service.py"
        svc.write_text(svc.read_text() + "\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn("routes/downloads.py", r.out("plan", "show", "P1-F01"))   # uç dosyası akışı taşıyan uç görevinin
        r.out("plan", "drop", "P1-E01", "--why", "vazgeçildi")
        self.assertNotIn("ertelenmişti", r.nightshift("plan", "check", ok=False).stdout)

    def test_flowless_lower_task_closes_while_the_entry_task_owes_the_http_status(self):
        """Yeni hata kodunun HTTP durumunu (F8) uç görevi yazar; o açıkken akış taşımayan alt görev kapanabilir."""
        r = Repo()
        flows = r.root / "arch/flows/downloads/downloads.yaml"
        flows.write_text(flows.read_text() + "\npurge:\n  entry: DELETE /v1/downloads/{download_id}\n  service: DownloadsService.purge\n"
                         "  steps:\n    - {call: \"DownloadsRepo.get\", uses: \"infra/store:downloads\", out: \"row\"}\n"
                         "    - {check: \"row.locked\", raises: \"locked\"}\n  outcomes:\n"
                         "    ok:     {returns: None, test: test_purge_ok}\n    locked: {error: locked, test: test_purge_locked}\n")
        errors = r.root / "src/app/features/downloads/errors.py"
        errors.write_text(errors.read_text().replace('    already_finished = "already_finished"\n',
                                                     '    already_finished = "already_finished"\n    locked = "download_locked"\n'))
        r.commit("yeni akış ve hata kodu")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Servis", "--touch", "features/downloads", "--flow", "downloads.downloads.purge", "--after", "P1-I01")
        r.out("plan", "add", "P1", "--title", "Uç", "--touch", "interface/api", "--flow", "downloads.downloads.purge", "--after", "P1-F01")
        r.out("take", "P1-I01")
        client = r.wt("W-0001") / "src/app/infra/store/client.py"
        client.write_text(client.read_text() + "\n")
        res = r.finish("W-0001")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("bekletildi: giriş:downloads.downloads.purge → P1-F01", res.stdout)
        r.out("plan", "drop", "P1-E01", "--why", "vazgeçildi")
        self.assertNotIn("P1-I01: giriş", r.nightshift("plan", "check", ok=False).stdout)   # akışı taşımayan görevin borcu değil

    def test_irreversible_assumption_blocks_phase_approval_and_superseded_decision_asks_cleanup(self):
        """Geri dönüşü zor varsayım onaylanmadan faz planı onaylanmaz; yerine geçen kararın paketi temizlik ister."""
        r = Repo()
        stub_tests(r)
        dec = r.root / "arch/decisions.yaml"
        dec.write_text("decisions:\n"
                       "  - {subject: Veritabanı, choice: PostgreSQL, reversible: no, assumption: 'True'}\n"
                       "  - {subject: Kuyruk, choice: yerel kuyruk, reversible: true, assumption: true}\n"
                       "  - {subject: İndirici, choice: eski indirici, status: Superseded, superseded_by: Çekici, packages: [src/app/features/downloads/sub]}\n"
                       "  - {subject: Kayıt, choice: eski, status: superseded, packages: 5}\n")
        r.commit("kararlar")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "x", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        check = r.nightshift("plan", "check", ok=False).stdout
        self.assertIn("karar onay bekliyor (geri dönüşü zor): Veritabanı", check)
        self.assertNotIn("Kuyruk", check)                                          # geri alınır varsayım beklemez
        self.assertIn("karar yerine geçti: İndirici → Çekici; bağlı paket hâlâ var: features/downloads", check)
        self.assertIn("Kayıt; packages alanı kaynakta bir paket göstermiyor", check)
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("Veritabanı: PostgreSQL (varsayım)", res.stderr)
        good = dec.read_text().replace("reversible: no, assumption: 'True'", "reversible: no").replace("packages: 5", "packages: []")
        dec.write_text(good + "   - bozuk\n")
        res = r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False)   # bozuk kayıt kapıyı açmaz
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("arch/decisions.yaml okunamadı", res.stderr)
        dec.write_text("---\ndecisions:\n")                                     # değersiz anahtar: karar yok, kilit yok
        self.assertNotIn("okunamadı", r.nightshift("plan", "check", ok=False).stdout)
        dec.write_text(good)
        r.out("plan", "add", "P1", "--title", "Temizlik: İndirici", "--touch", "features/downloads")
        check = r.nightshift("plan", "check", ok=False).stdout
        self.assertNotIn("karar", check)                                           # onaylandı, temizlik planlandı
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("plan", "phase", "P2", "--title", "y")
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P2", "--why", "evet")
        dec.write_text(good + "  - {subject: Kimlik sağlayıcı, choice: yerel, reversible: false, status: open}\n")   # onaydan sonra
        for tid in ("P1-I01", "P1-F01"):
            r.out("plan", "drop", tid, "--why", "x")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("P2 etkinleşmedi", res.stderr)
        self.assertIn("Kimlik sağlayıcı: yerel (açık)", res.stderr)
        shutil.rmtree(r.root / "src/app/features/downloads")                     # temizlik bitti: uyarı susar
        self.assertNotIn("İndirici", r.nightshift("plan", "check", ok=False).stdout)

    def test_drop_after_removes_dependency(self):
        """issue #3: after bağı görevi düşürmeden kaldırılabilir; böylece beklenen görev düşürülebilir."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "A", "--activate")
        r.out("plan", "add", "P1", "--title", "Alt", "--touch", "features/downloads")
        r.out("plan", "add", "P1", "--title", "Üst", "--touch", "interface/api", "--after", "P1-F01")
        self.assertIn("onu bekliyor", r.nightshift("plan", "drop", "P1-F01", "--why", "gereksiz", ok=False).stderr)
        self.assertIn("bu görevi beklemiyor", r.nightshift("plan", "edit", "P1-E01", "--drop-after", "P1-X09", ok=False).stderr)
        r.out("plan", "edit", "P1-E01", "--drop-after", "P1-F01")
        self.assertNotIn("sonra", r.out("plan", "show", "P1-E01"))
        r.out("plan", "drop", "P1-F01", "--why", "gereksiz")


class AuditFixes(unittest.TestCase):
    def test_drop_of_failed_task_sticks_and_dependents_block_drop(self):
        r = Repo()
        r.phase()
        r.out("take", "P1-I01")
        r.nightshift("close", "W-0001", "--abandon", ok=False)
        self.assertIn("failed", r.out("plan", "tasks"))
        r.out("plan", "drop", "P1-I01", "--why", "gereksiz")
        r.out("next")
        self.assertRegex(r.out("plan", "tasks"), r"P1-I01\s+dropped")
        res = r.nightshift("plan", "drop", "P1-F01", "--why", "x", ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("P1-F02", res.stderr)

    def test_next_does_not_offer_tasks_whose_files_overlap(self):
        r = Repo()
        r.phase()
        r.out("plan", "add", "P1", "--title", "Tüm infra", "--touch", "infra")
        nxt = r.out("next")
        self.assertIn("dosya çakışması", nxt)
        self.assertLess(len(ready(r)), 4)

    def test_flag_to_upper_layer_does_not_deadlock(self):
        r = Repo()
        r.phase()
        for tid in ("P1-I01", "P1-I02", "P1-L01"):
            r.out("take", tid)
        for w in ("W-0001", "W-0002", "W-0003"):
            self.assertEqual(r.finish(w).returncode, 0)
        r.out("take", "P1-F01")
        res = r.nightshift("flag", "W-0004", "interface/api", "Yeni uç gerekli", cwd=r.wt("W-0004"), ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("üst katmanında", res.stderr)
        self.assertIn("P1-F01   taken", r.out("plan", "tasks"))  # iş beklemeye geçmedi
        r.out("flag", "W-0004", "interface/api", "Yeni uç gerekli", "--backlog", "--topic", "new-endpoint", "--severity", "quality", cwd=r.wt("W-0004"))

    def test_check_reports_task_waiting_on_dropped_dependency(self):
        r = Repo()
        r.phase()
        path = r.root / ".claude/plan/P1.yaml"
        text = path.read_text()
        self.assertIn("P1-F01", text)
        r.out("plan", "add", "P1", "--title", "Sonraki", "--touch", "infra/fetcher", "--after", "P1-I02")
        body = path.read_text()
        i = body.index("P1-I02:")
        j = body.index("status: todo", i)
        path.write_text(body[:j] + "status: dropped" + body[j + len("status: todo"):])
        res = r.nightshift("plan", "check", ok=False)
        self.assertIn("düşürülmüş", res.stdout + res.stderr)
        path.write_text(body.replace("P1-I02: {", "P1-I02: bozuk # {"))
        res = r.nightshift("plan", "check", ok=False)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("bozuk", res.stderr)

    def test_plan_events_match_the_event_schema(self):
        import json
        import re
        r = Repo()
        r.phase()
        r.out("plan", "drop", "P1-F03", "--why", "x")
        schema = json.loads((PKG / "schemas/event.schema.json").read_text())
        events = [json.loads(x) for x in (r.root / ".claude/work/events.jsonl").read_text().splitlines()]
        plan = [e for e in events if e["event"] == "plan"]
        self.assertGreater(len(plan), 3)
        for e in events:
            self.assertIn(e["event"], schema["properties"]["event"]["enum"], e)
            self.assertRegex(e["item"], schema["properties"]["item"]["pattern"], e)
            self.assertFalse(set(e) - set(schema["properties"]), e)

    def test_next_phase_waits_for_archive(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "İskelet", "--activate")
        r.out("plan", "phase", "P2", "--title", "Sonraki", "--goal", "yalnız başlık ve amaç")   # şekillendirme serbest
        self.assertIn("arşivlenmedi", r.nightshift("plan", "phase", "P2", "--activate", ok=False).stderr)
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")           # sonraki faz önceden planlanır
        self.assertNotIn("P2-I01", ready(r))                                                     # ama etkin olmadan dağıtılmaz
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")               # etkin faza görev açılır


RISKY = OWNERSHIP.replace("""risk:
  C0: {review: false, approval: false}""", """  store:
    paths: ["src/app/infra/store/**"]
    rules: .claude/rules/backend.md
    risk: C3
    test: ["true"]
risk:
  C0: {review: false, approval: false}
  C3: {review: true, approval: true}""")


def stub_tests(r: Repo, output: str = "ok   tests/unit/x.py::test_a\n", code: int = 0, run: str = "python3 tests/stub.py {ids}") -> None:
    """Faz çıkış testlerini belirli bir çıktıyla koşan sahte koşucu (örneğin gerçek testleri ortama bağlı atlanır)."""
    (r.root / "tests/stub_out.txt").write_text(output)
    (r.root / "tests/stub.py").write_text(f"import sys; print(open('tests/stub_out.txt').read()); sys.exit({code})\n")
    arch = r.root / "arch/architecture.yaml"
    arch.write_text(re.sub(r'(?m)^  run: .*$', lambda _: f"  run: '{run}'", arch.read_text()))


def change(r: Repo, work: str, rel: str) -> str:
    """İş worktree'sinde küçük bir değişiklik, commit ve tester raporu; HEAD'i döner."""
    path = r.wt(work) / rel
    path.write_text(path.read_text() + f"\n# {work}\n")
    r.commit(f"{work} iş", cwd=r.wt(work))
    r.nightshift("report", work, "--role", "tester", "--gate", "test=pass", cwd=r.wt(work))
    return r.git("rev-parse", "HEAD", cwd=r.wt(work)).strip()


class AutonomousPlan(unittest.TestCase):
    """Onaylı plan sormadan yürür: plan onayı riskli işi kapatır (inceleme yine şart), iş yerelde birleşir,
    faz bitince sıradaki onaylı faz etkinleşir, takılan iş sabah raporunda soru olur."""

    def test_plan_approval_covers_listed_risky_tasks_but_not_later_ones(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("onay   P1-I01: risk C3", r.out("plan", "check", "P1"))     # geniş C0 alanın içindeki dar C3 alan sayılır
        out = r.out("plan", "approve", "P1", "--why", "evet, planı onaylıyorum")
        self.assertIn("onaylı riskli görev P1-I01: risk C3", out)
        self.assertIn("approved: {why: ", (r.root / ".claude" / "plan" / "P1.yaml").read_text())
        r.out("plan", "add", "P1", "--title", "Kiracı", "--touch", "infra/store")   # onaydan sonra eklenen görev
        self.assertIn("onaydan sonra eklenen görevler onaysız: P1-I02", r.out("plan", "check", "P1"))
        self.assertIn("risk: C3 (inceleme: True, onay: True)", r.out("take", "P1-I01"))
        change(r, "W-0001", "src/app/infra/store/client.py")
        self.assertIn("reviewer raporu yok", r.nightshift("close", "W-0001", ok=False).stderr)   # plan onayı incelemenin yerine geçmez
        self.assertNotIn("insan onayı yok", r.nightshift("close", "W-0001", ok=False).stderr)
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        self.assertIn("(onay: plan P1)", r.out("close", "W-0001"))
        self.assertIn('"approval": "plan P1"', (r.root / ".claude" / "work" / "events.jsonl").read_text())
        # onaydan sonra eklenen görev kendiliğinden başlamaz; tek başına onaylansa da riskli listesine girmez
        self.assertIn("plan onayından sonra eklendi", r.nightshift("take", "P1-I02", ok=False).stderr)
        r.out("plan", "approve", "P1-I02", "--why", "evet, kiracı görevi de")
        r.out("take", "P1-I02")
        change(r, "W-0002", "src/app/infra/store/tenant.py")
        r.nightshift("report", "W-0002", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0002"))
        self.assertIn("insan onayı yok", r.nightshift("close", "W-0002", ok=False).stderr)
        self.assertIn("W-0002 insan onayı bekliyor", r.out("digest"))

    def test_widening_an_approved_risky_task_needs_the_human_again(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        out = r.out("plan", "edit", "P1-I01", "--touch", "features/downloads")   # aynı sınıf, daha geniş kapsam
        self.assertIn("onaylı kapsam genişledi", out)
        self.assertIn("nightshift approve W-0001", out)
        r.out("rescope", "W-0001")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        self.assertIn("insan onayı yok", r.nightshift("close", "W-0001", ok=False).stderr)

    def test_human_rejection_wins_over_plan_approval(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
        r.out("reject", "W-0001", "--why", "böyle değil")
        r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", cwd=r.wt("W-0001"))
        self.assertIn("insan onayı yok (son olay ret)", r.nightshift("close", "W-0001", ok=False).stderr)

    def test_unapproved_phase_cannot_be_approved_with_plan_errors(self):
        r = Repo()
        r.out("plan", "init")
        r.out("plan", "phase", "P1", "--title", "x")
        self.assertIn("görev yok", r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False).stderr)
        r.out("plan", "add", "P1", "--title", "Yok", "--touch", "infra/ghost")
        self.assertIn("plan hataları", r.nightshift("plan", "approve", "P1", "--why", "evet", ok=False).stderr)
        r.out("plan", "add", "P1", "--kind", "arch", "--title", "Hayalet paketi aç", "--touch", "infra/ghost")
        self.assertIn("proposed", r.out("plan", "tasks", "P1"))
        out = r.out("plan", "approve", "P1", "--why", "evet")              # arch görevi paketi açar; faz onayı öneriyi de onaylar
        self.assertIn("mimari görev", out)
        self.assertNotIn("proposed", r.out("plan", "tasks", "P1"))

    def test_close_merges_locally_and_advance_moves_to_next_approved_phase(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "phase", "P2", "--title", "Çekici")
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P1", "--why", "evet")
        self.assertIn("sürüyor", r.nightshift("plan", "advance", ok=False).stderr)
        r.out("take", "P1-I01")
        tip = change(r, "W-0001", "src/app/infra/store/client.py")
        self.assertIn("yerelde birleşti: nightshift/W-0001 → main", r.out("close", "W-0001", "--merge"))
        self.assertEqual(r.git("merge-base", "--is-ancestor", tip, "main"), "")
        self.assertIn("[W-0001]", r.git("log", "-1", "--format=%s", "main"))
        self.assertIn("faz geçişi: nightshift plan advance", r.out("next"))
        res = r.nightshift("plan", "advance", ok=False)                              # P2 onaylı değil: plan kullanıcının kararı
        self.assertEqual(res.returncode, 3)
        self.assertIn("P2 onaylı değil", res.stderr)
        self.assertIn("(1 görev, archive/P1.yaml)", r.out("plan"))             # biten faz yine de arşivlendi
        self.assertIn("P2 planı: gözden geçir ve onayla", r.out("digest"))
        r.out("plan", "approve", "P2", "--why", "evet")
        self.assertIn("P2 active", r.out("plan", "advance"))
        self.assertEqual(ready(r), ["P2-I01"])
        r.out("take", "P2-I01")
        self.assertEqual(r.git("merge-base", "--is-ancestor", tip, "HEAD", cwd=r.wt("W-0002")), "")   # yeni iş birleşmiş koddan başlar
        change(r, "W-0002", "src/app/infra/fetcher/client.py")
        r.out("close", "W-0002", "--merge")
        self.assertIn("plan bitti", r.out("plan", "advance"))

    def test_advance_merges_unmerged_branches_and_stops_on_conflict(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")                                               # --merge olmadan kapandı
        client = r.root / "src/app/infra/store/client.py"
        client.write_text(client.read_text() + "\n# ana dalda çakışan satır\n")
        r.commit("çakışma")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 5)
        self.assertIn("P1-I01 W-0001", res.stderr)
        self.assertFalse((r.root / ".git" / "MERGE_HEAD").exists())           # yarım birleştirme bırakılmaz
        self.assertIn("P1   done", r.out("plan"))                                 # arşivlenmedi
        self.assertIn("BİRLEŞMEDİ", r.out("digest"))

    def test_advance_runs_the_suite_and_refuses_unaccepted_skips(self):
        r = Repo()
        stub_tests(r, "SKIPPED [2] tests/integration/test_db.py:12: DATABASE_URL yok\n1 passed, 2 skipped in 0.1s\n",
                   run="NIGHTSHIFT_X=a?b python3 tests/stub.py {ids} && true")       # tests.run kabuk sözdizimi taşır
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("2 atlanan test", res.stderr)
        self.assertIn("tests/integration/test_db.py: DATABASE_URL yok", res.stderr)
        self.assertNotIn("-rs", res.stdout)                                       # pytest değil: -rs eklenmez
        self.assertIn("P1   done", r.out("plan"))                                 # arşivlenmedi
        res = r.nightshift("archive", ok=False)                                   # archive aynı kapıdan geçer
        self.assertEqual(res.returncode, 3)
        self.assertIn("2 atlanan test", res.stderr)
        self.assertIn("P1   done", r.out("plan"))
        r.out("plan", "accept-skip", "P1", "tests/integration/test_db.py: DATABASE_URL yok", "--why", "veritabanı sonraki fazda")
        self.assertIn("accepted_skips", (r.root / ".claude/plan/P1.yaml").read_text())
        svc = r.root / "deploy/scripts/dev/start-services.sh"
        svc.parent.mkdir(parents=True)
        svc.write_text("#!/bin/sh\n")
        out = r.out("plan", "advance")
        self.assertIn("ortam kapısı tanımlı değil", out)                         # servis betiği var, tests.env yok: uyarı, tutmaz
        self.assertIn("2 atlanan, hepsi kabul edildi", out)
        self.assertIn("plan bitti", out)

    def test_backlog_merges_repeats_and_phase_exit_waits_for_triage(self):
        """Aynı paket ve konu tek madde; güvenlik maddesi kararsızken faz arşivlenmez, kalite maddesi yalnız gösterilir."""
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("take", "P1-I01")
        r.out("take", "P1-I02")
        leak = ("flag", "infra/db", "SQL parametreleri kayda yazılıyor", "--backlog", "--topic", "sql-params-in-logs", "--severity", "security")
        self.assertIn("birikime yazıldı: B1", r.out(leak[0], "W-0001", *leak[1:]))
        self.assertIn("birikimde zaten vardı: B1 (2 iş", r.out(leak[0], "W-0002", *leak[1:]))
        self.assertIn("B1 (2 iş", r.out(leak[0], "W-0002", *leak[1:]))           # aynı işin tekrarı sayılmaz
        r.out("flag", "W-0002", "lib/text", "kısaltma ortak olabilir", "--backlog", "--topic", "abbrev", "--severity", "quality")
        listing = r.out("plan", "backlog")
        self.assertLess(listing.index("B1"), listing.index("B2"))                 # önem sırası
        self.assertIn("2 iş (W-0001, W-0002)", listing)
        self.assertIn("B1", r.out("digest"))
        self.assertIn("birikim B1 (security)", r.out("digest"))                  # senden beklenen
        for w, f in (("W-0001", "src/app/infra/store/client.py"), ("W-0002", "src/app/infra/fetcher/client.py")):
            change(r, w, f)
            r.out("close", w, "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("karar bekliyor; faz arşivlenmedi", res.stderr)
        self.assertIn("B2", res.stdout)                                           # kalite maddesi gösterilir, tutmaz
        self.assertEqual(r.nightshift("archive", ok=False).returncode, 3)         # archive aynı kapıdan geçer
        self.assertIn("envanterde", r.nightshift("plan", "triage", "B1", "plan", "--why", "x", ok=False).stderr)   # infra/db yok: yeni paket bakım görevi olmaz
        r.out("plan", "triage", "B1", "defer", "--why", "sonraki fazda ayrı rol")
        r.out("plan", "triage", "B2", "drop", "--why", "gerek yok")
        r.out("plan", "phase", "P2", "--title", "Rol")
        r.out("plan", "add", "P2", "--title", "Göç rolü", "--touch", "infra/store")
        r.out("plan", "approve", "P2", "--why", "evet")
        self.assertIn("P2 active", r.out("plan", "advance"))
        self.assertIn("deferred (P1 sonrasına)", r.out("plan", "backlog"))
        self.assertIn("birikim B1 (security)", r.out("digest"))                  # P2 kapanışını tutacak: yeniden sorulur
        self.assertNotEqual(r.nightshift("plan", "triage", "B1", "plan", "--task", "P1-I01", "--why", "x", ok=False).returncode, 0)   # bitmiş görev
        r.out("plan", "triage", "B1", "plan", "--task", "P2-I01", "--why", "P2'de")
        self.assertNotIn("B1", r.out("plan", "backlog"))
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P2-I02", "--why", "evet")
        r.out("plan", "drop", "P2-I01", "--why", "vazgeçildi")
        self.assertIn("görev düştü", r.out("plan", "backlog"))                    # görevi düşen madde yeniden karar bekler
        r.out("plan", "triage", "B1", "drop", "--why", "kabul edilen risk")
        r.out("take", "P2-I02")
        self.assertIn("yeniden açıldı", r.out("flag", "W-0003", "lib/text/", "kısaltma", "--backlog", "--topic", "abbrev", "--severity", "data"))
        self.assertIn("data     lib/text  abbrev  2 iş (W-0002, W-0003)  open — kısaltma", r.out("plan", "backlog"))   # önem yükseldi, yeniden açıldı

    def test_maintenance_lane_runs_outside_phases(self):
        """issue #9: bakım şeridi (M) faz dışı küçük düzeltme taşır; görev tek tek onaylanır, faz geçişini tutmaz,
        next onu faz görevlerinden sonra gösterir; triyajın plan kararı --task'sız şeritte görev açar."""
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        self.assertNotEqual(r.nightshift("plan", "phase", "M", "--title", "x", ok=False).returncode, 0)
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("M-I01", r.out("plan", "add", "M", "--kind", "fix", "--title", "Kayıt düzeltmesi", "--touch", "infra/fetcher"))
        self.assertIn("M-I01    proposed", r.out("plan", "tasks"))
        self.assertNotIn("M-I01", ready(r))                                          # onaysız başlamaz
        self.assertNotEqual(r.nightshift("plan", "approve", "M", "--why", "x", ok=False).returncode, 0)
        self.assertIn("envanterde yok", r.nightshift("plan", "add", "M", "--title", "x", "--touch", "infra/brandnew", ok=False).stderr)
        self.assertIn("şeridine girmez", r.nightshift("plan", "add", "M", "--kind", "arch", "--title", "x", "--touch", "infra/store", ok=False).stderr)
        r.out("plan", "approve", "M-I01", "--why", "evet")
        self.assertEqual(ready(r), ["M-I01", "P1-I01"])
        nxt = r.out("next")
        self.assertLess(nxt.index("P1-I01"), nxt.index("M-I01"))                     # faz görevi önce
        self.assertIn("M    şerit    Bakım şeridi: 1 açık", r.out("plan"))
        self.assertNotEqual(r.nightshift("plan", "edit", "M-I01", "--touch", "infra/brandnew", ok=False).returncode, 0)
        self.assertNotIn("brandnew", (r.root / ".claude/plan/M.yaml").read_text())     # reddedilen genişleme yazılmaz
        r.out("take", "P1-I01")
        r.out("take", "M-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        self.assertIn("P1   done", r.out("plan"))                                        # açık şerit görevi fazı tutmaz
        self.assertIn("faz geçişi", r.out("next"))                                    # sürüyor olsa da geçişi gizlemez
        r.out("plan", "phase", "P2", "--title", "Sonraki")
        r.out("plan", "add", "P2", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P2", "--why", "evet")
        self.assertIn("P2 active", r.out("plan", "advance"))
        change(r, "W-0002", "src/app/infra/fetcher/client.py")
        r.out("close", "W-0002", "--merge")
        self.assertIn("M    şerit    Bakım şeridi: 0 açık, 1 bitmiş", r.out("plan"))
        r.out("flag", "W-0002", "infra/objects", "nesne adı doğrulanmıyor", "--backlog", "--topic", "object-name", "--severity", "quality")
        out = r.out("plan", "triage", "B1", "plan", "--why", "bakımda düzelt")
        self.assertIn("M-I02", out)
        self.assertNotIn("M-I03", r.out("plan", "triage", "B1", "plan", "--why", "yine"))   # aynı karar görevi yinelemez
        self.assertIn("M-I02    todo     fix", r.out("plan", "tasks"))                 # triyaj kullanıcının kararı: onaylı açılır
        self.assertIn("planned → M-I02", r.out("plan", "backlog", "--all"))
        r.out("archive")
        self.assertIn("M-I02", r.out("plan"))                                         # şerit arşivlenmez

    def test_environment_gate_brings_the_system_up_and_always_down(self):
        """tests.env: faz çıkışında servisler kalkar, göçler koşar, testler o ortama karşı koşar, ortam her durumda kapanır."""
        r = Repo()
        stub_tests(r)
        arch = r.root / "arch/architecture.yaml"
        arch.write_text(re.sub(r"(?m)^(  run: .*)$", lambda m: m.group(1) + "\n  env: {up: 'touch env_up; sleep 2 & echo kalktı # servis', migrate: 'python3 tests/mig.py', "
                               "run: 'GATE_DB=up python3 tests/stub.py {ids}', down: 'touch env_down'}",
                               arch.read_text(), count=1))
        (r.root / "tests/mig.py").write_text("import sys, os; print('downgrade -1 kırıldı'); sys.exit(0 if os.path.exists('mig_ok') else 1)\n")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("ortam kapısı (migrate) başarısız", res.stderr)
        self.assertIn("downgrade -1 kırıldı", res.stderr)
        self.assertTrue((r.root / "env_up").exists() and (r.root / "env_down").exists())   # hata olsa da kapandı
        self.assertIn("P1   done", r.out("plan"))                                               # arşivlenmedi
        (r.root / "env_down").unlink()
        (r.root / "mig_ok").write_text("")
        out = r.out("plan", "advance")
        self.assertIn("ortam kapısı (up): touch env_up", out)                    # arka plandaki süreç kapıyı tutmaz
        self.assertIn("faz çıkış testleri: GATE_DB=up", out)                     # testler kapının adresleriyle koşar
        self.assertIn("faz çıkış testleri geçti", out)
        self.assertTrue((r.root / "env_down").exists())
        arch.write_text(arch.read_text().replace("up: 'touch env_up; sleep 2 & echo kalktı # servis', ", ""))
        self.assertIn("tests.env", r.nightshift("layout", "check", ok=False).stderr + r.nightshift("layout", "check", ok=False).stdout)   # up zorunlu

    def test_advance_refuses_when_the_suite_fails(self):
        r = Repo()
        stub_tests(r, "FAIL tests/unit/x.py::test_a\n", code=1)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001", "--merge")
        res = r.nightshift("plan", "advance", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("testler kalıyor", res.stderr)
        self.assertIn("FAIL tests/unit/x.py::test_a", res.stderr)

    def test_card_quotes_linked_decisions(self):
        """issue #8: görev kartı işe bağlı kararları kayıttan alıntılar."""
        r = Repo()
        (r.root / "arch/decisions.yaml").write_text(
            "decisions:\n"
            '  - {subject: "Liste", choice: "sayfa başına 50", why: "x", flows: ["library"]}\n'
            '  - {subject: "Depo", choice: "tek yazıcı", why: "y", packages: ["infra/store"], assumption: true}\n'
            '  - {subject: "Barındırma", choice: "tek sunucu", why: "z"}\n')
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Kütüphane", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        card = r.out("plan", "show", "P1-F01")
        self.assertIn("karar   Liste: sayfa başına 50  (arch/decisions.yaml, olduğu gibi)", card)
        self.assertNotIn("tek yazıcı", card)
        self.assertIn("karar   genel 1 karar", card)
        self.assertIn("karar   Depo: tek yazıcı  [varsayım]", r.out("plan", "show", "P1-I01"))

    def test_broken_manifest_stops_planning(self):
        """Katman ve dosyalar bildirimden gelir: okunamazsa görev katmansız açılmaz, plan check hata sayar."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        arch = r.root / "arch/architecture.yaml"
        arch.write_text(arch.read_text().replace("{ids}", "tests"))
        res = r.nightshift("plan", "add", "P1", "--title", "X", "--touch", "infra/store", ok=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("mimari bildirimi okunamadı", res.stderr)
        self.assertIn("mimari bildirimi okunamadı", r.nightshift("plan", "check", ok=False).stdout)

    def test_exit_command_keeps_shell_syntax_and_places_rs_after_pytest(self):
        ec = PLAN.exit_command
        self.assertEqual(ec("DATABASE_URL=x?y uv run pytest -q {ids} | tee out.log", "tests"),
                         "DATABASE_URL=x?y uv run pytest -rs -q tests | tee out.log")
        self.assertEqual(ec("python -m pytest -q -ra {ids}", "tests"), "python -m pytest -q -ra tests")      # -r zaten var
        self.assertEqual(ec("python3 tests/runner.py {ids} && true", "tests"), "python3 tests/runner.py tests && true")
        self.assertEqual(ec("npx vitest run {ids} --reporter=json --outputFile={report}", "src"), "npx vitest run src")
        self.assertEqual(ec("cd pytest-env && .venv/bin/pytest -q {ids}", "tests"), "cd pytest-env && .venv/bin/pytest -rs -q tests")
        self.assertEqual(ec("pytest {ids}", "tests"), "pytest -rs tests")

    def test_archive_says_exit_tests_did_not_run_for_unmerged_branches(self):
        """Elle yürütülen fazda birleştirme kullanıcının kararı: archive fazı arşivler ama testleri fazın kodu olmadan
        koşup "geçti" demez; birleşmiş fazda kapı işler (kabul edilmemiş atlama arşivi durdurur)."""
        r = Repo()
        stub_tests(r, "SKIPPED [1] tests/i/test_db.py:3: no db\n1 skipped\n")
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")                                               # --merge olmadan
        res = r.nightshift("archive")
        self.assertIn("faz çıkış testleri koşulmadı", res.stderr)
        self.assertIn("P1-I01 W-0001", res.stderr)
        self.assertNotIn("geçti", res.stdout)
        self.assertIn("arşivlenen faz: P1", res.stdout)

    def test_archive_does_not_bypass_the_exit_gate_of_an_approved_phase(self):
        r = Repo()
        stub_tests(r)
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")                                               # onaylı planda --merge unutuldu
        res = r.nightshift("archive", ok=False)
        self.assertEqual(res.returncode, 3)
        self.assertIn("nightshift plan advance", res.stderr)
        self.assertIn("P1   done", r.out("plan"))
        self.assertIn("faz çıkış testleri geçti", r.out("plan", "advance"))   # advance birleştirir ve testleri koşar

    def test_skipped_tests_reads_common_runners(self):
        sk = PLAN.skipped_tests
        self.assertEqual(sk("SKIPPED [3] tests/i/test_db.py:9: no db\n= 4 passed, 3 skipped in 1s ="), (3, ["tests/i/test_db.py: no db"]))
        self.assertEqual(sk("test_x (pkg.mod.T.test_x) ... skipped 'no db'\nOK (skipped=1)"), (1, ["pkg.mod.T.test_x"]))
        self.assertEqual(sk("skip tests/a.py::test_b (fastapi yok)\nok   tests/a.py::test_c"), (1, ["tests/a.py::test_b"]))
        self.assertEqual(sk("....ss\n6 passed, 2 skipped"), (2, ["?"]))
        self.assertEqual(sk("test_x (pkg.mod.T) ... skipped 'no db'"), (1, ["pkg.mod.T.test_x"]))      # 3.10 öncesi biçim
        self.assertEqual(sk("5 passed in 0.2s"), (0, []))
        # unittest -v docstring'li testin adını bir satıra, sonucunu sonrakine yazar (python 3.15'te denendi)
        self.assertEqual(sk("test_doc (t.T.test_doc)\nGerçek db. ... skipped 'no db'\ntest_plain (t.T.test_plain) ... skipped 'x'\n"
                            "OK (skipped=2)"), (2, ["t.T.test_doc", "t.T.test_plain"]))
        # adı okunamayan atlama, okunan atlamanın yanında da kabul ister
        self.assertEqual(sk("test_plain (t.T.test_plain) ... skipped 'x'\n....s\nOK (skipped=2)"), (2, ["t.T.test_plain", "?"]))
        self.assertEqual(sk("SKIPPED [3] tests/a.py:1: no db\n4 skipped"), (4, ["tests/a.py: no db", "?"]))
        self.assertEqual(sk("setUpClass (t.Db) ... skipped 'no db'\ntest_s (t.U.test_s) ... skipped 'x'\nOK (skipped=2)"),
                         (2, ["t.Db.setUpClass", "t.U.test_s"]))

    def test_digest_collects_parked_work_and_questions(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--after", "P1-I01")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        r.out("block", "W-0001", "karar-celiskisi", "Kiracı kimliği başlıktan mı gelsin, yoldan mı?")
        out = r.out("digest")
        self.assertIn("kenara alınan işler:", out)
        self.assertIn("P1-F01", out.split("bekleyen görevler:")[1])           # bağımlı görev de bekler
        self.assertIn("1. W-0001 (P1-I01): Kiracı kimliği başlıktan mı gelsin, yoldan mı?", out)


    def test_plan_approval_does_not_cover_unplanned_flow_change(self):
        """Build görevi akış sözleşmesini değiştirdiyse bu plan dışı mimari değişikliktir: kullanıcıya sorulur."""
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "K", "--activate")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library", "--flow", "library.library.browse")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-F01")
        f = r.wt("W-0001") / "arch/flows/library/library.yaml"
        f.write_text(f.read_text().replace("test: test_browse_lists_newest_first}", "test: test_browse_lists_newest_first, note: x}", 1))
        r.commit("akış", cwd=r.wt("W-0001"))
        r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0001"))
        self.assertIn("insan onayı yok — gerekçe: akış niyeti değişti", r.nightshift("close", "W-0001", ok=False).stderr)

    def test_plan_approval_covers_a_test_task_rewriting_its_flow_test(self):
        """Onaylı test görevi akış testini değiştirmek için vardır: değişiklik plan onayıyla kapanır; testi silmek yine sorulur."""
        RISKY_LIB = OWNERSHIP.replace("""risk:
  C0: {review: false, approval: false}""", """  library:
    paths: ["src/app/features/library/**", "tests/unit/features/library/**"]
    rules: .claude/rules/backend.md
    risk: C3
    test: ["true"]
risk:
  C0: {review: false, approval: false}
  C3: {review: true, approval: true}""")
        for case in ("own", "delete", "other"):
            delete = case != "own"
            r = Repo()
            (r.root / ".claude" / "ownership.yaml").write_text(RISKY_LIB)
            r.out("plan", "init")
            r.commit("plan")
            r.out("plan", "phase", "P1", "--title", "K", "--activate")
            r.out("plan", "add", "P1", "--title", "Test", "--kind", "test", "--touch", "features/library", "--flow", "library.library.browse")
            r.out("plan", "approve", "P1", "--why", "evet")
            r.out("take", "P1-F01")
            t = r.wt("W-0001") / "tests/unit/features/library/test_service.py"
            body = t.read_text()
            if case == "other":   # aynı dosyada başka akışın (link) testi: plan onayı kapsamaz
                t.write_text(body.replace("def test_link_unknown_media():", "def test_link_unknown_media():\n    assert True", 1))
            else:
                t.write_text(body.replace("def test_browse_lists_newest_first():", "def test_browse_gone():" if delete else
                                          "def test_browse_lists_newest_first():\n    assert True", 1))
            r.commit("test", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
            res = r.nightshift("close", "W-0001", ok=delete is False)
            if delete:
                self.assertIn("insan onayı yok", res.stderr)
                self.assertIn("akış testi silindi" if case == "delete" else "akış testi değişti: tests/unit/features/library/test_service.py::test_link_unknown_media (library.library.link)", res.stderr)
            else:
                self.assertIn("(onay: plan P1)", res.stdout)

    def test_plan_approval_covers_a_test_task_rebinding_its_own_flow(self):
        """Yüksek riskli alanda akış dosyası her değişiklikte onay ister; yalnız kendi akışının test bağı çevrildiyse
        gerekçe bunu söyler ve onaylı test görevi plan onayıyla kapanır. Başka akışın bağı insana gider."""
        RISKY_LIB = OWNERSHIP.replace("""risk:
  C0: {review: false, approval: false}""", """  library:
    paths: ["src/app/features/library/**", "tests/unit/features/library/**", "arch/flows/library/**"]
    rules: .claude/rules/backend.md
    risk: C3
    test: ["true"]
risk:
  C0: {review: false, approval: false}
  C3: {review: true, approval: true}""")
        for own, fill, more in ((True, False, False), (False, False, False), (True, True, False), (True, False, True)):
            r = Repo()
            (r.root / ".claude" / "ownership.yaml").write_text(RISKY_LIB)
            r.out("plan", "init")
            r.commit("plan")
            r.out("plan", "phase", "P1", "--title", "K", "--activate")
            r.out("plan", "add", "P1", "--title", "Test", "--kind", "test", "--touch", "features/library", "--flow", "library.library.browse")
            r.out("plan", "approve", "P1", "--why", "evet")
            old_test = "test_browse_lists_newest_first" if own else "test_link_unknown_media"
            if fill:   # bağsız dal (eksik) tabanda; görev onu teste bağlar
                main_flow = r.root / "arch/flows/library/library.yaml"
                main_flow.write_text(main_flow.read_text().replace(f"test: {old_test}", "test: eksik", 1))
                r.commit("eksik bağ")
            r.out("take", "P1-F01")
            f = r.wt("W-0001") / "arch/flows/library/library.yaml"
            txt = f.read_text()
            if fill:
                f.write_text(txt.replace("test: eksik", f"test: {old_test}", 1))
            else:
                self.assertIn(f"test: {old_test}", txt)
                new_test = "test_link_unknown_media" if own else "test_browse_lists_newest_first"   # var olan başka teste
                txt = txt.replace(f"test: {old_test}", f"test: {new_test}", 1)
                if more:   # aynı akışta adım metni de değişti: yalnız bağ değil, katı sınıfta insana gider
                    txt = txt.replace('do: "videoları listele"', 'do: "en yeni videoları listele"', 1)
                f.write_text(txt)
            r.commit("rebind", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "tester", "--gate", "test=pass", "--gate", "flows=pass", cwd=r.wt("W-0001"))
            r.nightshift("report", "W-0001", "--role", "reviewer", "--verdict", "uygun", cwd=r.wt("W-0001"))
            res = r.nightshift("close", "W-0001", ok=own and not more)
            if own and not more:
                self.assertIn("(onay: plan P1)", res.stdout)
            elif more:
                self.assertIn("akış sözleşmesi değişti: arch/flows/library/library.yaml", res.stderr)
            else:
                self.assertIn("insan onayı yok", res.stderr)
                self.assertIn("akış testi bağı değişti: arch/flows/library/library.yaml::link (library.library.link)", res.stderr)

    def test_done_phase_takes_no_new_tasks(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        r.out("close", "W-0001")
        self.assertIn("P1 bitti", r.nightshift("plan", "add", "P1", "--title", "Geç", "--touch", "infra/fetcher", ok=False).stderr)

    def test_unmerged_branch_holds_new_takes_until_the_user_merges(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Altyapı", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Kütüphane", "--touch", "features/library")
        r.out("plan", "approve", "P1", "--why", "evet")
        r.out("take", "P1-I01")
        change(r, "W-0001", "src/app/infra/store/client.py")
        client = r.root / "src/app/infra/store/client.py"
        client.write_text(client.read_text() + "\n# ana dalda çakışan satır\n")
        r.commit("çakışma")
        self.assertIn("birleşmedi: çakışma: CONFLICT", r.out("close", "W-0001", "--merge"))
        self.assertEqual(ready(r), [])                                           # her yeni iş o dalı birleştirmeye çalışırdı
        self.assertIn("ana dala birleşmeyen iş: W-0001", r.out("next"))
        self.assertIn("çözülene kadar yeni görev alınmaz", r.out("digest"))
        subprocess.run(["git", "merge", "nightshift/W-0001"], cwd=r.root, env=r.env, capture_output=True)
        client.write_text(client.read_text().replace("<<<<<<<", "#").replace("=======", "#").replace(">>>>>>>", "#"))
        r.commit("kullanıcı çözdü")
        self.assertEqual(ready(r), ["P1-F01"])
        self.assertIn("birleşti (elle)", r.out("digest"))

    def test_merge_never_touches_a_users_unfinished_merge_or_another_branch(self):
        r = Repo()
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        r.out("plan", "add", "P1", "--title", "Çekici", "--touch", "infra/fetcher")
        r.out("plan", "approve", "P1", "--why", 'tamam "bkz #12, [x" başla')    # tırnak, # ve [ içeren söz kaydı bozmaz
        r.out("take", "P1-I01")
        r.out("take", "P1-I02")
        change(r, "W-0001", "src/app/infra/store/client.py")
        change(r, "W-0002", "src/app/infra/fetcher/client.py")
        r.git("checkout", "-q", "-b", "deneme")
        self.assertIn("plan main dalı için onaylandı", r.out("close", "W-0001", "--merge"))
        r.git("checkout", "-q", "main")
        (r.root / ".git" / "MERGE_HEAD").write_text(r.git("rev-parse", "HEAD"))   # kullanıcının yarım birleştirmesi
        self.assertIn("yarım kalmış bir birleştirme", r.out("close", "W-0002", "--merge"))
        self.assertTrue((r.root / ".git" / "MERGE_HEAD").exists())
        (r.root / ".git" / "MERGE_HEAD").unlink()
        self.assertIn('bkz #12, [x', (r.root / ".claude" / "plan" / "P1.yaml").read_text())
        self.assertIn("W-0002", r.out("digest"))                                  # onay kaydı okunuyor, rapor çökmez

    def test_strictest_area_gives_gates_and_answered_block_resets_rounds(self):
        r = Repo()
        (r.root / ".claude" / "ownership.yaml").write_text(RISKY.replace('''    risk: C3
    test: ["true"]''', '''    risk: C3
    test: ["true"]
    lint: ["true"]'''))
        r.out("plan", "init")
        r.commit("plan")
        r.out("plan", "phase", "P1", "--title", "Depo", "--activate")
        r.out("plan", "add", "P1", "--title", "Depo", "--touch", "infra/store")
        self.assertIn("risk C3 (store)", r.out("plan", "check", "P1"))
        self.assertIn("kapılar: lint (true), test (true)", r.out("take", "P1-I01"))
        r.out("round", "W-0001")
        r.out("round", "W-0001")
        self.assertEqual(r.nightshift("round", "W-0001", ok=False).returncode, 3)
        r.out("block", "W-0001", "dogrulama-basarisiz", "Test neden kırmızı?")
        r.out("claim", "W-0001")                                                   # kullanıcı cevapladı
        self.assertIn("tur 1/", r.out("round", "W-0001"))
