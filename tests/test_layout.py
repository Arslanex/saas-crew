"""nightshift layout testleri. Çalıştır: python3 -m unittest discover tests"""
import ast
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
LAYOUT = PKG / "scripts" / "layout.py"
EXAMPLES = PKG / "examples" / "architecture"


def load_layout():
    loader = importlib.machinery.SourceFileLoader("layout_lib", str(LAYOUT))
    spec = importlib.util.spec_from_loader("layout_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


lay = load_layout()
KINDS = {"infra": {"store": "store"}, "lib": {}}


class Proj:
    def __init__(self, example: str | None = None, std: str | None = None, profile: str | None = None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        if example:
            (self.root / "arch").mkdir()
            (self.root / "arch/architecture.yaml").write_text((EXAMPLES / f"{example}.yaml").read_text())
            (self.root / "src" / "app").mkdir(parents=True)
        else:
            lay.init(self.root, std, profile, "src/app" if std == "backend" else "src")

    def __del__(self):
        self.tmp.cleanup()

    def write(self, rel: str, text: str = "x = 1\n") -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def check(self):
        errors, warns = lay.check(self.root)
        return errors, warns

    def rules(self) -> set[str]:
        return {r for r, _, _ in self.check()[0]}

    def scaffold(self, layer, name, kind=None, position="first"):
        return lay.scaffold(self.root, layer, name, kind, position)

    def cli(self, *args):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)}
        return subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "layout", *args], cwd=self.root, env=env, capture_output=True, text=True)


def build_backend(proj: Proj) -> None:
    for layer in ("core", "config", "worker"):
        proj.write(f"src/app/{layer}/__init__.py", "")
    proj.write("src/app/worker/app.py", "RUNTIME: list = []\n")
    proj.write("src/app/worker/kinds.py", "KINDS: dict = {}\n")
    inv = lay.load(proj.root).inventory
    for pkg in inv.get("infra", []):
        proj.scaffold("infra", pkg, "store" if pkg == "store" else "client")
    for pkg in inv.get("lib", []):
        proj.scaffold("lib", pkg, "pure")
    for pkg in inv.get("features", []):
        proj.scaffold("features", pkg, "flat")
    for pkg in inv.get("interface", []):
        proj.scaffold("interface", pkg, None)  # yüzey şablonu standards/backend/surfaces/<ad>/
    write_purposes(proj.root)


def write_purposes(root: Path) -> None:
    """Ajanın scaffold sonrası işi: yer tutucu amaç satırını gerçek amaçla değiştir."""
    for init in root.rglob("__init__.py"):
        text = init.read_text()
        if "<amaç" in text:
            init.write_text(text.replace(lay.PURPOSE, f"{init.parent.name} paketi."))


class ExampleProjects(unittest.TestCase):
    def test_every_example_scaffolds_clean(self):
        for name in ("chatbot", "messaging", "downloader"):
            with self.subTest(name):
                p = Proj(name)
                build_backend(p)
                self.assertEqual(p.check()[0], [])

    def test_frontend_example_and_init_are_clean(self):
        p = Proj(std="frontend")
        for layer, name in (("widgets", "chat-list"), ("widgets", "stats"), ("templates", "app-shell"), ("pages", "home")):
            p.scaffold(layer, name)
        self.assertEqual(p.check()[0], [])

    def test_all_profiles_exist_and_load(self):
        for prof in ("nosql", "sql"):
            p = Proj(std="backend", profile=prof)
            self.assertEqual(lay.load(p.root).manifest["profile"], prof)


class InitOnExistingProject(unittest.TestCase):
    def test_init_refuses_existing_code_and_points_to_discover(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "backend/src/app/api").mkdir(parents=True)
            (root / "backend/src/app/api/routes.py").write_text("x = 1\n")
            with self.assertRaises(lay.LayoutError) as ctx:
                lay.init(root, "backend", "sql", "backend/src/app")
            self.assertIn("/nightshift:discover", str(ctx.exception))
            self.assertFalse((root / "arch").exists())                  # hiçbir şey yazılmadı
            self.assertFalse((root / "tests").exists())

    def test_profile_is_a_decision_not_a_default(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(lay.LayoutError) as ctx:
                lay.init(Path(d), "backend", None, "src/app")
            self.assertIn("--profile nosql | sql", str(ctx.exception))
            with self.assertRaises(lay.LayoutError):
                lay.init(Path(d), "backend", "mongo", "src/app")
            self.assertFalse((Path(d) / "arch").exists())

    def test_monorepo_root_puts_tests_next_to_the_app(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "backend").mkdir()
            lay.init(root, "backend", "sql", "backend/src/app")
            self.assertEqual(lay.load(root).manifest["tests"]["root"], "backend/tests")
            conf = (root / "backend/tests/conftest.py").read_text()
            self.assertIn("parent.parent / 'src'", conf)                    # backend/tests/.. / src = backend/src
            self.assertFalse((root / "tests").exists())
        for given, want in (("backend/src/app", "backend"), ("services/api/src/app", "services/api"),
                            ("./backend/src/app", "backend"), ("src/app", ""), ("./src/app", ""), ("backend/app", "backend")):
            self.assertEqual(lay.app_folder(given), want, given)

    def test_fresh_init_passes_its_own_check_for_each_profile(self):
        for prof in ("sql", "nosql"):
            with tempfile.TemporaryDirectory() as d:
                made = lay.init(Path(d), "backend", prof, "src/app")
                self.assertEqual(lay.check(Path(d))[0], [], prof)
                need = "database" if prof == "sql" else "store"
                self.assertEqual(lay.load(Path(d)).inventory["infra"], ["telemetry", need])
                self.assertIn("sonra: nightshift layout check", made[-1])

    def test_data_package_skeleton_follows_the_profile(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            made = lay.init(root, "backend", "sql", "src/app")
            for rel in ("engine.py", "uow.py", "base.py", "models/__init__.py", "repos/__init__.py", "migrations/__init__.py"):
                self.assertTrue((root / "src/app/infra/database" / rel).exists(), rel)
            self.assertFalse((root / "src/app/infra/database/client.py").exists())
            self.assertTrue(any("bağımlılık dosyası yok" in m for m in made))
            with self.assertRaises(lay.LayoutError):
                lay.scaffold(root, "infra", "cache", "store", "last")     # belge deposu sql projesine açılmaz
        with tempfile.TemporaryDirectory() as d:
            lay.init(Path(d), "backend", "nosql", "src/app")
            with self.assertRaises(lay.LayoutError):
                lay.scaffold(Path(d), "infra", "db2", "database", "last")

    def test_init_refuses_code_elsewhere_in_the_project(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "backend/app").mkdir(parents=True)
            (root / "backend/app/main.py").write_text("x = 1\n")
            (root / "scripts").mkdir()
            (root / "scripts/tool.py").write_text("x = 1\n")        # yardımcı betik engel değil, uygulama kodu engel
            with self.assertRaises(lay.LayoutError) as ctx:
                lay.init(root, "backend", "sql", None)
            self.assertIn("projede kod var (backend/app/main.py)", str(ctx.exception))
            (root / "backend/app/main.py").unlink()
            lay.init(root, "backend", "sql", None)                     # yalnız betik varken kurulur

    def test_check_prints_every_line_on_stdout_with_repo_paths(self):
        p = Proj(std="backend", profile="sql")
        subprocess.run(["git", "init", "-q"], cwd=p.root, check=True)
        (p.root / "src/app/api").mkdir()
        (p.root / "src/app/api/routes.py").write_text("x = 1\n")
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(p.root)}
        res = subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "layout", "check"], cwd=p.root, env=env,
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        self.assertEqual(res.stderr, "")
        self.assertIn("HATA   [A1] src/app/api/routes.py", res.stdout)
        self.assertLess(res.stdout.index("HATA"), res.stdout.index("layout:"))

    def test_worktree_honors_main_baseline(self):
        p = Proj(std="backend", profile="sql")
        g = lambda *a, cwd=p.root: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
        (p.root / "src/app/api").mkdir()
        (p.root / "src/app/api/routes.py").write_text("x = 1\n")
        g("init", "-q"); g("add", "-A"); g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
        wt = p.root.parent / (p.root.name + "-wt")
        g("worktree", "add", "-q", "-b", "w", str(wt))
        self.addCleanup(__import__("shutil").rmtree, wt, True)
        self.assertTrue(lay.check(wt)[0])
        lay.baseline(p.root, accept_growth=False)          # insan ana dizinde tabana alır
        self.assertEqual(lay.check(wt)[0], [])             # worktree'nin eski kopyası onu görmezden gelmez


    def test_worktree_reads_tests_run_from_main(self):
        p = Proj(std="backend", profile="sql")
        g = lambda *a, cwd=p.root: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
        g("init", "-q"); g("add", "-A"); g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
        wt = p.root.parent / (p.root.name + "-wt2")
        g("worktree", "add", "-q", "-b", "w2", str(wt))
        self.addCleanup(__import__("shutil").rmtree, wt, True)
        self.assertIsNone(lay.main_tests_run(lay.load(p.root)))                 # ana dizinde: kendi dosyası
        man = p.root / lay.MANIFEST
        text = man.read_text()
        man.write_text(text.replace("tests:\n", 'tests:\n  run: "venv/bin/python -m pytest -q {ids}"\n', 1) if "  run:" not in text
                       else __import__("re").sub(r"^  run: .*$", '  run: "venv/bin/python -m pytest -q {ids}"', text, flags=__import__("re").M))
        self.assertEqual(lay.main_tests_run(lay.load(wt)), "venv/bin/python -m pytest -q {ids}")


class BackendRules(unittest.TestCase):
    def setUp(self):
        self.p = Proj("chatbot")
        build_backend(self.p)

    def test_unlisted_infra_package_is_refused(self):
        self.p.write("src/app/infra/access/__init__.py", "")
        self.assertIn("A1", self.p.rules())

    def test_category_and_bag_names_are_refused(self):
        for rel in ("src/app/infra/auth.py", "src/app/features/chat/misc_service.py", "src/app/lib/chat_engine/utils.py", "src/app/features/chat/helpers/a.py"):
            with self.subTest(rel):
                self.p.write(rel)
                self.assertIn("A2", self.p.rules())

    def test_layer_matrix(self):
        self.p.write("src/app/interface/api/routes/chat.py", "from app.infra.store import client\n")
        errors = self.p.check()[0]
        self.assertTrue(any(r == "B1" and "interface -> infra" in m for r, _, m in errors))

    def test_lib_isolation(self):
        self.p.write("src/app/lib/chat_engine/engine.py", "from app.lib.other import x\n")
        self.p.scaffold("lib", "other", "pure")
        self.assertIn("B2", self.p.rules())

    def test_feature_order_and_package_root(self):
        # envanter: chat solda; conversations sağda. chat -> conversations serbest, tersi yasak.
        self.p.write("src/app/features/chat/service.py", "from app.features.conversations import ConversationsService\n")
        self.assertNotIn("B3", self.p.rules())
        self.p.write("src/app/features/conversations/service.py", "from app.features.chat import ChatService\n")
        self.assertIn("B3", self.p.rules())
        self.p.write("src/app/features/conversations/service.py", "x = 1\n")
        self.p.write("src/app/features/chat/service.py", "from app.features.conversations.schema import X\n")
        self.assertIn("B3", self.p.rules())

    def test_relative_imports_are_resolved(self):
        self.p.write("src/app/features/conversations/service.py", "from ..chat import ChatService\n")
        self.assertIn("B3", self.p.rules())

    def test_sdk_confinement(self):
        self.p.write("src/app/features/chat/service.py", "import pymongo\n")
        self.assertIn("B4", self.p.rules())
        self.p.write("src/app/features/chat/service.py", "x = 1\n")
        self.p.write("src/app/infra/store/repos/messages.py", "import pymongo\n")
        self.assertNotIn("B4", self.p.rules())

    def test_infra_used_only_by_interface(self):
        self.p.write("src/app/features/chat/service.py", "x = 1\n")
        self.p.write("src/app/interface/http/__init__.py", "")
        self.p.write("src/app/interface/http/deps.py", "x = 1\n")
        self.assertNotIn("B5", self.p.rules())  # interface infra'yı zaten B1 ile import edemez
        self.p.write("src/app/bootstrap.py", "from app.infra.llm import client\n")
        self.assertIn("B5", self.p.rules())  # yalnız bootstrap kullanıyor
        self.assertTrue(any(e[0] == "B5" and "bir features servisi bu paketi sarar" in e[2] for e in self.p.check()[0]))
        self.p.write("src/app/features/chat/service.py", "from app.infra.llm import client\n")
        self.assertNotIn("B5", self.p.rules())

    def test_nosql_profile_shape(self):
        self.p.write("src/app/infra/store/migrations/0001.py")
        rules = self.p.rules()
        self.assertIn("A4", rules)
        (self.p.root / "src/app/infra/store/tenant.py").unlink()
        self.assertTrue(any("zorunlu dosya yok: tenant.py" in m for _, _, m in self.p.check()[0]))

    def test_feature_root_files(self):
        self.p.write("src/app/features/chat/loading.py")
        self.assertIn("A3", self.p.rules())

    def test_service_takes_in_and_returns_out(self):
        svc = "src/app/features/chat/service.py"
        ok = ("from enum import Enum\n\n\nclass Mode(str, Enum):\n    a = 'a'\n\n\nclass ChatService:\n"
              "    async def send(self, chat_id: str, data: 'MessageIn', actor: 'UserActor') -> 'MessageOut | None': ...\n"
              "    async def page(self, owner: str, limit: int, cursor: str) -> 'tuple[list[MessageOut], int]': ...\n"
              "    async def mode(self, mode: Mode) -> dict[str, int]: ...\n"
              "    def _load(self, x): ...\n")
        self.p.write(svc, ok)
        self.assertNotIn("C2", self.p.rules())
        for bad in ("    async def raw(self, chat_id: str) -> dict: ...\n",                      # dict dışarı çıkmaz
                    "    async def leak(self, chat_id: str) -> 'Message': ...\n",                # model dışarı çıkmaz
                    "    async def bare(self, chat_id: str): ...\n",                             # dönüş tipi yok
                    "    async def wide(self, a: str, b: str, c: int, d: int) -> None: ...\n",    # In nesnesi gerekir
                    "    async def model(self, row: 'Message') -> None: ...\n",                  # girdi In değil
                    "    async def kw(self, **fields: str) -> None: ...\n"):
            self.p.write(svc, ok + bad)
            self.assertIn("C2", self.p.rules(), bad)
        self.p.write(svc, ok + "\n\nclass Chats:\n    def all(self) -> dict: ...\n")       # ada göre kaçış yok
        self.assertIn("C2", self.p.rules())
        self.p.write(svc, ok + "\n\ndef export() -> list[dict]: ...\n")
        self.assertIn("C2", self.p.rules())
        self.p.write(svc, ok)
        self.p.write("arch/architecture.yaml", (self.p.root / "arch/architecture.yaml").read_text() + "context: [Tenant]\n")
        self.p.write(svc, ok + "    async def scoped(self, tenant: 'Tenant') -> None: ...\n")   # proje kendi bağlam tipini ekler
        self.assertNotIn("C2", self.p.rules())

    def test_schema_is_only_in_and_out(self):
        sch = "src/app/features/chat/schema.py"
        self.p.write(sch, "from enum import Enum\n\n\nclass _Base:\n    pass\n\n\nclass Kind(str, Enum):\n    a = 'a'\n\n\nclass MessageIn(_Base):\n    pass\n\n\nclass MessageOut(_Base):\n    pass\n")
        self.assertNotIn("C3", self.p.rules())
        self.p.write(sch, "class MessageDTO:\n    pass\n")
        self.assertIn("C3", self.p.rules())

    def test_repo_takes_model_and_returns_model(self):
        repo = "src/app/infra/store/repos/messages.py"
        ok = ("class MessagesRepo:\n    async def add(self, message: 'Message') -> 'Message': ...\n"
              "    async def get(self, message_id: str) -> 'Message | None': ...\n"
              "    async def set_status(self, message_id: str, status: str) -> None: ...\n"
              "    async def counts(self) -> dict[str, int]: ...\n"
              "    async def delete(self, message_id: str) -> bool: ...\n")
        self.p.write(repo, ok)
        self.assertNotIn("C4", self.p.rules())
        for bad in ("    async def add(self, text: str, owner: str) -> 'Message': ...\n",   # servis modeli kurar
                    "    async def find(self, q: str) -> dict | None: ...\n",
                    "    async def patch(self, message_id: str, **fields) -> None: ...\n",
                    "    async def first(self, q): ...\n"):
            self.p.write(repo, ok.replace("    async def add(self, message: 'Message') -> 'Message': ...\n", "") + bad)
            self.assertIn("C4", self.p.rules(), bad)

    def test_no_port_in_feature_and_no_module_level_client(self):
        self.p.write("src/app/features/chat/service.py", "from typing import Protocol\n\n\nclass Sink(Protocol):\n    pass\n")
        self.assertIn("C5", self.p.rules())
        self.p.write("src/app/features/chat/service.py", "from enum import Enum\n\n\nclass Protocol(str, Enum):\n    http = 'http'\n")
        self.assertNotIn("C5", self.p.rules())
        self.p.write("src/app/infra/store/client.py", "import pymongo\n\nclient = pymongo.MongoClient()\n")
        self.assertIn("C6", self.p.rules())
        self.p.write("src/app/infra/store/client.py", "from functools import cache\n\n_n = 0\n\n\n@cache\ndef pattern():\n    return 1\n\n\ndef bump():\n    global _n\n")
        self.assertIn("C6", self.p.rules())   # global durum; saf fonksiyonda @cache serbest
        self.p.write("src/app/infra/store/client.py", "from functools import cache\n\n\n@cache\ndef pattern():\n    return 1\n")
        self.assertNotIn("C6", self.p.rules())

    def test_helper_with_one_user_and_big_service_warn(self):
        self.p.write("src/app/features/chat/helpers.py", "def shared():\n    pass\n\n\ndef lonely():\n    pass\n")
        self.p.write("src/app/features/chat/service.py", "from .helpers import lonely, shared\n" + "# x\n" * 401)
        self.assertNotIn("SZ", {r for r, _, _ in self.p.check()[1]})   # yorum ve docstring boyut sayılmaz
        self.p.write("src/app/features/chat/service.py", '"""' + "belge\n" * 300 + '"""\nfrom .helpers import lonely, shared\n'
                     + "".join(f"x{i} = {i}\n" for i in range(401)))
        self.p.write("src/app/features/chat/runner.py", "from .helpers import shared\n")
        warns = {(r, m.split(":")[0]) for r, _, m in self.p.check()[1]}
        self.assertIn(("HP", "lonely"), warns)
        self.assertNotIn(("HP", "shared"), warns)
        self.assertIn("SZ", {r for r, _ in warns})
        self.assertIn("kod satırı", next(m for r, _, m in self.p.check()[1] if r == "SZ"))

    def test_root_files(self):
        self.p.write("src/app/stray.py")
        self.assertIn("A1", self.p.rules())

    def test_exception_needs_reason_and_works(self):
        manifest = self.p.root / "arch/architecture.yaml"
        self.p.write("src/app/infra/store/leases.py")
        self.p.write("src/app/worker/app.py", "from app.infra.store import leases\n")
        self.assertIn("B1", self.p.rules())
        manifest.write_text(manifest.read_text().replace("exceptions: []", 'exceptions:\n  - {from: worker, to: infra/store/leases, why: "iş kirası"}'))
        self.assertNotIn("B1", self.p.rules())
        manifest.write_text(manifest.read_text().replace(', why: "iş kirası"', ""))
        with self.assertRaises(lay.LayoutError):
            lay.load(self.p.root)

    def test_syntax_error_is_reported(self):
        self.p.write("src/app/features/chat/service.py", "def (:\n")
        self.assertIn("B0", self.p.rules())

    def test_path_problems_for_guard(self):
        root = self.p.root
        self.assertEqual(lay.path_problems(root, root / "src/app/features/chat/service.py"), [])
        self.assertTrue(lay.path_problems(root, root / "src/app/infra/access/client.py"))
        self.assertTrue(lay.path_problems(root, root / "src/app/features/chat/utils.py"))
        self.assertEqual(lay.path_problems(root, root / "docs/readme.md"), [])


class CoreStandards(unittest.TestCase):
    """issue #14: core'un küçük standartları (saat, kimlik, bağlam), config'te ortam, infra/telemetry ile kayıt."""

    def test_fresh_skeleton_is_clean_and_brings_core_standards(self):
        p = Proj(std="backend", profile="sql")
        for f in ("core/clock.py", "core/ids.py", "core/context.py", "infra/telemetry/logs.py"):
            self.assertTrue((p.root / "src/app" / f).is_file(), f)
        self.assertIn("telemetry", lay.load(p.root).inventory["infra"])
        errors, warns = p.check()
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if w[0] in ("CR", "B5") and "telemetry" in w[1] + w[2]], warns)
        self.assertFalse([w for w in warns if w[0] == "CR"], warns)

    def test_core_standards_warnings(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "orders", "flat")
        p.write("src/app/features/orders/helpers.py",
                "import os\nfrom datetime import datetime\nimport uuid\n\n"
                "def f():\n    return os.environ.get('X'), datetime.now(), uuid.uuid4()\n")
        cr = [m for r, _, m in p.check()[1] if r == "CR"]
        self.assertEqual(len(cr), 3, cr)
        p.write("src/app/config/extra.py", "import os\nX = os.getenv('X')\n")   # config serbest
        self.assertEqual(len([w for w in p.check()[1] if w[0] == "CR"]), 3)

    def test_clock_and_id_warnings_need_the_core_modules(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "orders", "flat")
        p.write("src/app/features/orders/helpers.py", "from datetime import datetime\nfrom uuid import uuid4\nA = (datetime.now(), uuid4())\n")
        self.assertEqual(len([w for w in p.check()[1] if w[0] == "CR"]), 2)
        (p.root / "src/app/core/clock.py").unlink()
        (p.root / "src/app/core/ids.py").unlink()
        p.write("src/app/core/events.py", "")
        self.assertEqual([w for w in p.check()[1] if w[0] == "CR"], [])

    def test_missing_logging_setup_warns(self):
        p = Proj(std="backend", profile="sql")
        text = (p.root / "src/app/bootstrap.py").read_text()
        p.write("src/app/bootstrap.py", text.replace("    configure_logging(settings.log_level)\n", ""))
        warns = p.check()[1]
        self.assertTrue(any(r == "CR" and "kayıt" in m for r, _, m in warns), warns)   # tanım ve import çağrı sayılmaz
        self.assertFalse([w for w in warns if w[0] == "B5" and "telemetry" in w[1]], warns)

    def test_model_defaults_and_core_files_are_checked(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("features", "orders", "flat")
        p.write("src/app/features/orders/helpers.py", "from dataclasses import field\nfrom datetime import datetime\nfrom uuid import uuid4\n"
                "A = field(default_factory=uuid4)\nB = field(default_factory=datetime.utcnow)\n")
        p.write("src/app/core/week.py", "import os\nX = os.environ.get('X')\n")
        cr = {(f, m.split(";")[0]) for r, f, m in p.check()[1] if r == "CR"}
        self.assertEqual(len([f for f, _ in cr if f.endswith("helpers.py")]), 2, cr)
        self.assertTrue(any(f.endswith("core/week.py") for f, _ in cr), cr)

    def test_telemetry_scaffold_brings_context_on_older_projects(self):
        p = Proj(std="backend", profile="sql")
        for f in ("core/context.py", "infra/telemetry/__init__.py", "infra/telemetry/logs.py"):
            (p.root / "src/app" / f).unlink()
        (p.root / "src/app/infra/telemetry").rmdir()
        text = (p.root / "arch/architecture.yaml").read_text().replace("infra: [telemetry, database]", "infra: [database]")
        p.write("arch/architecture.yaml", text)
        made = p.scaffold("infra", "telemetry", "telemetry")
        self.assertIn("src/app/core/context.py", made)
        self.assertTrue(any("configure_logging" in m for m in made))
        out = subprocess.run([sys.executable, "-c", "import app.infra.telemetry"], cwd=p.root / "src", capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_skeleton_settings_and_event_context(self):
        p = Proj(std="backend", profile="sql")
        code = ("import dataclasses\nfrom app.config.settings import Settings, SettingsError\n"
                "@dataclasses.dataclass(frozen=True, kw_only=True)\nclass S(Settings):\n    database_url: str\n"
                "try:\n    S.from_env({'DATABASE_URL': ''})\n    print('geçti')\nexcept SettingsError as e:\n    print(e)\n"
                "from app.core.context import bound\nfrom app.core.events import Event\nfrom app.core.clock import SystemClock\n"
                "with bound(request_id='r1', correlation_id='c1'):\n    e = Event(type='a.b', occurred_at=SystemClock().now())\n"
                "print(e.correlation_id, e.causation_id)\n")
        out = subprocess.run([sys.executable, "-c", code], cwd=p.root / "src", capture_output=True, text=True)
        self.assertEqual(out.stdout.split("\n")[:2], ["eksik ortam değişkenleri: DATABASE_URL", "c1 r1"], out.stderr)


class ClientShape(unittest.TestCase):
    """issue #13: infra istemci şekli (dosya rolleri, iç yön, boy), core'da sağlayıcı hataları ve Retry-After."""

    HELPER = "def _wait(v):\n    if not v:\n        return None\n    n = float(v)\n    return max(n, 0)\n"

    def warns(self, p, code):
        return [w for w in p.check()[1] if w[0] == code and w[1].startswith("infra/")]

    def test_traits_scaffold_role_files_and_check_is_clean(self):
        p = Proj(std="backend", profile="sql")
        made = lay.scaffold(p.root, "infra", "mailer", None, "first", "posta gönderir", ("parse", "credentials"))
        self.assertTrue(any(m.endswith("infra/mailer/credentials.py") for m in made), made)
        self.assertIn("kimlik doğrulama", (p.root / "src/app/infra/mailer/credentials.py").read_text().lower())
        errors, warns = p.check()
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warns if w[0] in ("A4", "SZ", "CR")], warns)
        for layer, name, kind, traits in (("infra", "feed", None, ("bogus",)), ("features", "orders", None, ("parse",)),
                                          ("infra", "storage", None, ("parse",)), ("infra", "logs", "telemetry", ("parse",))):
            with self.assertRaises(lay.LayoutError):
                lay.scaffold(p.root, layer, name, kind, "first", None, traits)
        lay.scaffold(p.root, "infra", "storage", "client", "first", None, ("parse",))   # veri adı ama açık istemci
        self.assertTrue((p.root / "src/app/infra/storage/parse.py").is_file())

    def test_shape_order_size_and_errors_warn(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("infra", "storage", "client")   # veri adı taşısa da istemci: denetlenir
        p.write("src/app/infra/storage/helpers.py", "class S3Error(Exception):\n    pass\n")
        p.write("src/app/infra/storage/parse.py", "from .client import StorageClient\n")
        p.write("src/app/infra/storage/types.py", "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from .client import X\n"
                + "\n".join(f"x{i} = {i}" for i in range(201)) + "\n")
        p.write("src/app/infra/storage/errors.py", "from app.infra.storage import StorageClient\n")
        p.write("src/app/infra/storage/verify.py", "class BadSignature(ValueError):\n    pass\n")
        a4 = [m for _, _, m in self.warns(p, "A4")]
        self.assertTrue(any("şekil dışı dosya: helpers.py" in m for m in a4), a4)
        ters = [w for w in self.warns(p, "A4") if "yön ters" in w[2]]
        self.assertEqual(sorted(w[1] for w in ters), ["infra/storage/errors.py", "infra/storage/parse.py"], ters)   # TYPE_CHECKING sayılmaz
        self.assertEqual([w[1] for w in self.warns(p, "SZ")], ["infra/storage/types.py"])
        self.assertEqual([w[2].split(":")[0] for w in self.warns(p, "CR")], ["S3Error"])   # şekil dışı dosyada da; verify.py değil
        (p.root / "src/app/infra/storage/client.py").unlink()
        self.assertTrue(any("zorunlu dosya yok: client.py" in m for _, _, m in self.warns(p, "A4")))
        p.write("src/app/infra/legacy/repos/users.py", "")   # depo taşıyan paket veri paketidir: şekil yok, CR var
        p.write("src/app/infra/legacy/notes.py", "class LegacyError(Exception):\n    pass\n")
        self.assertFalse([w for w in p.check()[1] if w[0] == "A4" and ("database" in w[1] or "legacy" in w[1])])
        self.assertTrue([w for w in self.warns(p, "CR") if "legacy" in w[1]])
        p.write("src/app/infra/llm/models/names.py", "")   # models/ tek başına veri işareti değil
        p.write("src/app/infra/llm/client.py", "")
        self.assertTrue([w for w in self.warns(p, "A4") if w[1] == "infra/llm"])

    def test_duplicate_helper_and_retry_after_parsing(self):
        p = Proj(std="backend", profile="sql")
        p.scaffold("infra", "mailer")
        p.scaffold("infra", "feed")
        p.write("src/app/infra/mailer/parse.py", self.HELPER)
        self.assertEqual(self.warns(p, "CR"), [])   # tek pakette
        method = "class C:\n    def _delay(self, value):\n        if not value:\n            return None\n" \
                 "        k = float(value)\n        return max(k, 0)\n"
        p.write("src/app/infra/feed/parse.py", method)   # metot, farklı adlar: aynı gövde
        cr = self.warns(p, "CR")
        self.assertEqual(len(cr), 1, cr)
        self.assertIn("src/app/infra/", cr[0][2])
        p.write("src/app/infra/feed/client.py", "def wait(r):\n    return r.headers.get('Retry-After')\n")
        self.assertTrue(any("Retry-After" in m for _, _, m in self.warns(p, "CR")))
        p.write("src/app/infra/feed/client.py", "from app.core.retry import retry_after\n\ndef wait(r, now):\n"
                "    return retry_after(r.headers.get('Retry-After'), now)\n")
        p.write("src/app/infra/feed/types.py", "HEADER = 'Retry-After'\n")   # paket core.retry kullanıyor: sus
        self.assertFalse(any("Retry-After başlığı" in m for _, _, m in self.warns(p, "CR")))
        p.write("src/app/infra/feed/parse.py", "class C:\n    def _get(self, path):\n        r = self.http.get(path)\n"
                "        r.raise_for_status()\n        return r.json()\n")
        p.write("src/app/infra/mailer/parse.py", "class D:\n    def _fetch(self, url):\n        r = self.http.get(url)\n"
                "        r.raise_for_status()\n        return r.json()\n")
        self.assertEqual(self.warns(p, "CR"), [])   # self kullanan metot core'a taşınamaz

    def test_old_project_gets_retry_and_provider_note(self):
        p = Proj(std="backend", profile="sql")
        (p.root / "src/app/core/retry.py").unlink()
        errs = p.root / "src/app/core/errors.py"
        errs.write_text(errs.read_text().split("class ProviderError")[0])
        made = p.scaffold("infra", "mailer")
        self.assertTrue((p.root / "src/app/core/retry.py").is_file())
        self.assertTrue(any("ProviderError" in m for m in made), made)
        p.write("src/app/infra/mailer/errors.py", "class MailError(Exception):\n    pass\n")
        self.assertIn("projede yok", self.warns(p, "CR")[0][2])

    def test_mapped_layout_skips_shape_but_keeps_cr(self):
        p = Proj(std="backend", profile="sql")
        p.write("src/app/clients/mail.py", "class MailError(Exception):\n    pass\n")
        cfg = lay.load(p.root)
        man = cfg.manifest_file if hasattr(cfg, "manifest_file") else p.root / "arch/architecture.yaml"
        man.write_text(man.read_text() + "layout: mapped\nmap:\n  - \"clients/{name}.py infra/{name}/sender.py\"\n")
        warns = p.check()[1]
        self.assertFalse([w for w in warns if w[0] == "A4" and "infra/mail" in w[1] + w[2]], warns)
        self.assertTrue([w for w in warns if w[0] == "CR" and "MailError" in w[2]], warns)
        with self.assertRaises(lay.LayoutError):
            lay.scaffold(p.root, "infra", "feed", None, "first", None, ("parse",))

    def test_retry_after_parser(self):
        ns: dict = {}
        exec((PKG / "standards/backend/template/src/core/retry.py").read_text(encoding="utf-8"), ns)   # şablon, paket değil
        ra = ns["retry_after"]
        from datetime import datetime, timezone
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(ra("120", now), 120.0)
        self.assertEqual(ra("Thu, 01 Jan 2026 00:01:00 GMT", now), 60.0)
        self.assertEqual(ra("Wed, 31 Dec 2025 00:00:00 GMT", now), 0.0)
        self.assertEqual(ra("120", now, cap=30), 30.0)
        for bad in (None, "", "-5", "1.5", "inf", "nan", "soon", "+5", "120, 60"):
            self.assertIsNone(ra(bad, now), bad)
        self.assertEqual(ra("9" * 5000, now), 1e9)
        self.assertEqual(ra("0000000000120", now), 120.0)
        with self.assertRaises(ValueError):
            ra("120", datetime(2026, 1, 1))


class HttpKernel(unittest.TestCase):
    """issue #11: çekirdek feature bilmez; security yapı taşları; yüzey deps.py; websocket kapanış kodu tek tablodan."""

    def test_kernel_importing_feature_warns_and_surface_deps_is_allowed(self):
        p = Proj(std="backend", profile="sql")
        for f in ("security/__init__.py", "security/bearer.py", "security/signature.py"):
            self.assertTrue((p.root / "src/app/interface/http" / f).is_file(), f)
        self.assertTrue((p.root / "src/app/interface/api/deps.py").is_file())
        lay.scaffold(p.root, "interface", "admin", None, "first")
        self.assertTrue((p.root / "src/app/interface/admin/deps.py").is_file())
        p.scaffold("features", "identity", "flat")
        imp = "from app.features.identity import IdentityService\n"
        p.write("src/app/interface/api/deps.py", imp)   # yüzey: serbest
        errors, warns = p.check()
        self.assertFalse([e for e in errors if e[0] in ("A4", "B2")], errors)
        self.assertFalse([w for w in warns if w[0] == "B2"], warns)
        p.write("src/app/interface/http/security/bearer.py", imp)
        p.write("src/app/interface/http/middleware/audit.py", imp)
        b2 = [w for w in p.check()[1] if w[0] == "B2"]
        self.assertEqual(sorted(w[1] for w in b2), ["interface/http/middleware/audit.py", "interface/http/security/bearer.py"], b2)
        self.assertIn("interface/api/deps.py", b2[0][2])

    def test_security_and_close_code_templates(self):
        base = PKG / "standards/backend/surfaces/http"
        ns: dict = {}
        exec((base / "security/bearer.py").read_text(encoding="utf-8"), ns)
        exec((base / "security/signature.py").read_text(encoding="utf-8"), ns)
        bearer, valid = ns["bearer"], ns["valid_hmac"]
        self.assertEqual(bearer("Bearer abc"), "abc")
        for bad in (None, "", "Basic abc", "Bearer ", "Bearer", "Bearer a b"):
            self.assertIsNone(bearer(bad), bad)
        import hashlib
        import hmac
        sig = hmac.new(b"k", b"body", hashlib.sha256).hexdigest()
        self.assertTrue(valid(b"k", b"body", sig) and valid(b"k", b"body", "sha256=" + sig.upper()))
        for args in ((b"k", b"x", sig), (b"", b"body", sig), (b"k", b"body", None), (b"k", b"body", "ğ")):
            self.assertFalse(valid(*args), args)
        tree = ast.parse((base / "errors.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "close_code")
        ns = {"STATUS": {"orders_not_found": 404, "boom": 503}}
        exec(compile(ast.Module([fn], []), "errors.py", "exec"), ns)
        self.assertEqual([ns["close_code"](c) for c in ("orders_not_found", "boom", "unknown")], [4404, 1011, 1011])


class Resources(unittest.TestCase):
    """issue #15: arch/resources.yaml (niyet) kodla, örnek ortam dosyasıyla ve karar kaydıyla karşılaştırılır (RS);
    layout system zinciri gösterir. Kayıt yoksa denetim yok."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")
        for name in ("mailer", "authsaas"):
            self.p.scaffold("infra", name, "client")
        settings = self.p.root / "src/app/config/settings.py"
        settings.write_text(settings.read_text().replace('    log_level: str = "INFO"\n',
                            '    log_level: str = "INFO"\n    database_url: str\n    mail_token: str = ""\n    auth_key: str = ""\n'))
        self.p.write(".env.example", "DATABASE_URL=postgres://x\nAUTH_KEY=\n")
        subprocess.run(["git", "init", "-q"], cwd=self.p.root, check=True)

    def rs(self):
        return sorted((w[1], w[2]) for w in self.p.check()[1] if w[0] == "RS")

    def test_no_record_no_check_and_system_prints_draft(self):
        self.assertEqual(self.rs(), [])
        out = self.p.cli("system")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("\n  mailer\n", out.stdout)
        self.assertNotIn("telemetry", out.stdout)   # süreç kurulumu kaynak sayılmaz

    def test_record_drift(self):
        self.p.write("arch/resources.yaml", """resources:
  db: {kind: postgres, via: database, env: [DATABASE_URL]}
  mailer: {kind: email-api, via: mailer, env: [MAIL_TOKEN, MAIL_FROM]}
  authsaas: {kind: saas-api, via: authsaas, env: [AUTH_KEY], status: removed}
  cache: {kind: redis, via: cache, env: [redis_url], colour: red}
""")
        text = "\n".join(f"{a}: {b}" for a, b in self.rs())
        for part in ("mailer: kayıttaki ortam anahtarını kod okumuyor: MAIL_FROM",
                     "mailer: bağlantı anahtarı örnek ortam dosyasında yok: MAIL_TOKEN, MAIL_FROM",
                     "authsaas kaldırıldı ama infra/authsaas paketi duruyor",
                     "authsaas kaldırıldı ama kod hâlâ okuyor: AUTH_KEY (config/settings.py)",
                     "authsaas kaldırıldı ama örnek ortam dosyasında duruyor: AUTH_KEY",
                     "authsaas kaldırıldı ama kararı bağlı değil",
                     "cache: bilinmeyen alan colour",
                     "cache: env büyük harfli",
                     "cache: via infra/cache envanterde yok"):
            self.assertIn(part, text)
        self.assertNotIn("db:", text)
        self.assertNotIn("infra/authsaas: hiçbir", text)   # kaldırılan kaynağın paketi ayrıca 'bağsız' sayılmaz
        self.assertNotIn("infra/telemetry", text)
        self.p.write("deploy/docker/compose.development.yaml", "services:\n  postgres:\n    image: postgres:16\n    ports:\n      - \"5432:5432\"\n")
        out = self.p.cli("system", "--resource", "db")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("compose  postgres (deploy/docker/compose.development.yaml: 5432:5432)", out.stdout)
        self.assertIn("sapma yok", out.stdout)
        self.assertNotEqual(self.p.cli("system", "--resource", "yok").returncode, 0)

    def test_unbound_package_and_decision_link(self):
        self.p.write("arch/resources.yaml", "resources:\n  db: {kind: postgres, via: database, env: [DATABASE_URL]}\n"
                                            "  authsaas: {via: authsaas, status: removed, decision: kimlik}\n")
        rs = self.rs()
        self.assertIn(("infra/mailer", "hiçbir kaynağa bağlı değil: arch/resources.yaml'a kaynağını yaz (via: mailer) (uyarı)"), rs)
        self.assertTrue(any("kararı arch/decisions.yaml'da yok ya da geçerli değil (açık, yerine geçilmiş): kimlik" in m for _, m in rs), rs)
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: kimlik, choice: kendi, status: superseded}\n")
        self.assertTrue(any("kararı arch" in m for _, m in self.rs()))   # yerine geçilmiş karar bağ değildir
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: kimlik, choice: kendi}\n")
        self.assertFalse(any("kararı" in m for _, m in self.rs()))
        for text, msg in (("resources: [db]\n", "resources bir eşleme olmalı (ad: {kind, via, env}) (uyarı)"),
                          ("- a\n", "kök bir eşleme olmalı: resources: {ad: {kind, via, env}} (uyarı)"),
                          ("resources:\n  db: {via: database}\nresources:\n  x: {via: x}\n",
                           "resources anahtarı birden çok kez yazılmış; tek resources: altında birleştir (uyarı)"),
                          ("resources:\n  db: {via: database}\n  db: {via: mailer}\n", "aynı kaynak birden çok kez yazılmış: db (uyarı)")):
            self.p.write("arch/resources.yaml", text)
            self.assertEqual([m for _, m in self.rs()], [msg], text)

    def test_provider_swap_keeps_shared_package(self):
        """Sağlayıcı değişir, paket ve anahtar kalır: kaldırılan kaynak etkin olanın paketini sildirmez."""
        self.p.write(".env.example", "DATABASE_URL=x\nMAIL_TOKEN=\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: e-posta sağlayıcı, choice: yeni}\n")
        self.p.write("arch/resources.yaml", """resources:
  db: {kind: postgres, via: database, env: [DATABASE_URL]}
  mail: {kind: email-api, via: mailer, env: [MAIL_TOKEN]}
  oldmail: {kind: email-api, via: mailer, env: [MAIL_TOKEN], status: removed, decision: e-posta sağlayıcı}
  auth: {kind: saas-api, via: authsaas, env: [AUTH_KEY], status: gone}
""")
        msgs = [m for _, m in self.rs()]
        self.assertFalse([m for m in msgs if m.startswith("oldmail")], msgs)
        self.assertIn("auth: status 'gone' geçersiz; active ya da removed (uyarı)", msgs)
        self.assertFalse([m for m in msgs if "infra/authsaas" in m or "hiçbir" in m], msgs)   # geçersiz satır da paketi bağlar

    def test_duplicate_scan_is_scoped_to_resources_block(self):
        dup = lay.resources().duplicates
        self.assertEqual(dup("resources:\n  db:\n    via: database\n    env:\n      - DATABASE_URL\n  db:\n    via: mailer\n"), ["db"])
        self.assertEqual(dup('resources:\n  "db": {via: a}\n  db: {via: b}\n'), ["db"])
        self.assertEqual(dup("resources:\n  db: {via: a}\n  mail: {via: b}\nnotes:\n  db: ana\n"), [])
        self.assertEqual(dup("meta:\n  owner: me\nresources:\n  owner: {via: a}\n"), [])
        self.assertEqual(dup("resources:\n  -db: {via: a}\n  -db: {via: b}\n  x:\n    - y: 1\n    - y: 2\n"), ["-db"])
        self.p.write("arch/resources.yaml", "resources:\n  db: {kind: a,\n    via: database}\n")
        self.assertTrue(any("tek satırda yazılır" in m for _, m in self.rs()))
        (self.p.root / "arch/resources.yaml").write_text("\ufeffresources:\n  db: {via: database}\n", encoding="utf-8")
        self.assertFalse(any("infra/database" in w for w, _ in self.rs()))   # BOM'lu kayıt okunur
        (self.p.root / "arch/resources.yaml").write_bytes(b"resources:\n  db: {via: database, note: \"caf\xe9\"}\n")
        self.assertTrue(any("okunamadı" in m for _, m in self.rs()))   # UTF-8 dışı bayt check'i düşürmez
        self.p.write("arch/resources.yaml", "# eski {not\nresources:\n  db: {via: database}\n   bad: x\n")
        self.assertFalse(any("tek satırda" in m for _, m in self.rs()))   # yorumdaki { ipucu doğurmaz
        self.p.write("arch/resources.yaml", "---\nresources:\n  mail: {kind: email-api, via: [mailer]}\n  db: {via: database, env: [DATABASE_URL]}\n"
                                            "  authsaas: {via: authsaas, status: removed, decision: kimlik}\n")
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: kimlik, choice: kendi, status: Superseded}\n")
        msgs = [m for _, m in self.rs()]
        self.assertIn("mail: via tek paket adı olmalı (ör. via: mailer) (uyarı)", msgs)
        self.assertFalse([m for m in msgs if "okunamadı" in m or "hiçbir" in m], msgs)   # --- soyulur; liste via paketi bağlar
        self.assertTrue([m for m in msgs if "kararı arch" in m], msgs)   # büyük harfli durum da yerine geçilmiş sayılır

    def test_doc_example_parses(self):
        text = (PKG / "docs/arch-files.md").read_text(encoding="utf-8")
        block = text[text.index("## arch/resources.yaml"):]
        block = block[block.index("```yaml") + 7:]
        self.p.write("arch/resources.yaml", block[:block.index("```")])
        self.assertFalse([m for _, m in self.rs() if "okunamadı" in m or "bilinmeyen" in m or "eşleme" in m])


class LibRules(unittest.TestCase):
    """0.8.0 lib kuralları: L1 saflık, L2 dış paket, L3 paket kökü, LK test çifti, L4 motor katmanı, LY döngü, LT tip yolu, SZ, C2L."""
    def setUp(self):
        self.p = Proj("chatbot")
        build_backend(self.p)
        self.lib = "src/app/lib/chat_engine"

    def found(self, code: str, errors: bool = True) -> list[str]:
        e, w = self.p.check()
        return [f"{r} {m}" for r, _, m in (e if errors else w) if r == code]

    def manifest(self, extra: str) -> None:
        path = self.p.root / "arch/architecture.yaml"
        path.write_text(path.read_text().replace("exceptions: []\n", "") + extra)

    def test_clean_scaffold_has_no_lib_findings(self):
        e, w = self.p.check()
        self.assertEqual([x for x in e + w if x[0] in ("L1", "L2", "L3", "L4", "LK", "LY", "LT", "C2L")], [])

    def test_purity_resolves_aliases(self):
        cases = {
            "from datetime import datetime as dt\n\ndef f() -> str:\n    return str(dt.now())\n": "datetime.datetime.now",
            "import datetime\n\ndef f() -> str:\n    return str(datetime.date.today())\n": "datetime.date.today",
            "import secrets\n": "secrets",
            "from pathlib import Path\n\ndef f(p: str) -> str:\n    return Path(p).read_text()\n": "pathlib.read_text",
            "import os\nX = os.environ.get('A')\n": "os.environ",
            "def f(p: str) -> str:\n    return open(p).read()\n": "open",
            "from uuid import uuid4 as u\nX = u()\n": "uuid.uuid4",
        }
        for code, want in cases.items():
            with self.subTest(want):
                self.p.write(f"{self.lib}/calc.py", code)
                self.assertTrue(any(want in x for x in self.found("L1")), self.found("L1"))
        self.p.write(f"{self.lib}/calc.py", "from datetime import datetime, timedelta\n\ndef later(now: datetime) -> datetime:\n    return now + timedelta(days=1)\n")
        self.assertEqual(self.found("L1"), [])

    def test_purity_exception_needs_reason_and_applies(self):
        self.p.write(f"{self.lib}/codes.py", "import secrets\n")
        self.manifest("exceptions:\n  - {from: lib/chat_engine/codes.py, to: secrets, why: kurtarma kodu}\n")
        self.assertEqual(self.found("L1"), [])

    def test_external_allowlist(self):
        self.p.write(f"{self.lib}/calc.py", "import argon2\nimport pydantic\nimport regex\n")
        self.assertEqual([x.split(":")[0] for x in self.found("L2")], ["L2 argon2"])
        self.manifest("lib:\n  external:\n    - {module: argon2, why: parola özeti}\n")
        self.assertEqual(self.found("L2"), [])
        self.manifest("lib:\n  external:\n    - {module: jwt}\n")
        with self.assertRaises(lay.LayoutError):
            lay.load(self.p.root)

    def test_root_only_and_testing(self):
        self.p.write(f"{self.lib}/calc.py", "def f(x: int) -> int:\n    return x\n")
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine.calc import f\n")
        self.assertTrue(self.found("L3"))
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine.testing import FixedClock\n")
        self.assertTrue(self.found("LK"))
        self.assertFalse(self.found("L3"))
        self.p.write("src/app/features/chat/service.py", "x = 1\n")
        self.p.write(f"{self.lib}/engine.py", "from .testing import FixedClock\n")
        self.assertTrue(self.found("LK"))

    def test_engine_layering_and_cycles(self):
        for st in ("scoring", "rules"):
            self.p.write(f"{self.lib}/{st}/__init__.py", f"from .core import {st}_fn\n\n__all__ = ['{st}_fn']\n")
        self.p.write(f"{self.lib}/scoring/core.py", "def scoring_fn(x: int) -> int:\n    return x\n")
        self.p.write(f"{self.lib}/rules/core.py", "from ..scoring import scoring_fn\n\ndef rules_fn(x: int) -> int:\n    return scoring_fn(x)\n")
        self.p.write(f"{self.lib}/engine.py", "from .rules import rules_fn\n")
        self.assertEqual(self.found("L4"), [])
        self.p.write(f"{self.lib}/engine.py", "from .rules.core import rules_fn\n")
        self.assertTrue(any("kapısından" in x for x in self.found("L4")))
        self.p.write(f"{self.lib}/engine.py", "from .rules import rules_fn\n")
        self.p.write(f"{self.lib}/scoring/core.py", "from .. import ChatEngineEngine\n\ndef scoring_fn(x: int) -> int:\n    return x\n")
        self.assertTrue(any("paket kökünü" in x for x in self.found("L4")))
        self.p.write(f"{self.lib}/scoring/core.py", "from ..rules import rules_fn\n\ndef scoring_fn(x: int) -> int:\n    return x\n")
        self.assertTrue(any("rules → scoring → rules" in x or "scoring → rules → scoring" in x for x in self.found("LY", errors=False)))
        self.p.write(f"{self.lib}/scoring/core.py", "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from ..rules import rules_fn\n\ndef scoring_fn(x: int) -> int:\n    return x\n")
        self.assertEqual(self.found("LY", errors=False), [])
        self.p.write(f"{self.lib}/text.py", "from .rules import rules_fn\n")
        self.assertTrue(any("kök yardımcısı" in x for x in self.found("L4")))

    def test_type_path_and_signature(self):
        self.p.write(f"{self.lib}/types.py", "from pydantic import BaseModel\n\nclass Verdict(BaseModel):\n    ok: bool\n")
        self.p.write(f"{self.lib}/__init__.py", '"""Sohbet motoru."""\nfrom typing import Any\nfrom .engine import ChatEngineEngine\nfrom .types import Verdict\n\n'
                     "def parse(data: dict[str, Any]) -> Verdict:\n    return Verdict(ok=True)\n\n__all__ = ['ChatEngineEngine', 'Verdict', 'parse']\n")
        self.p.write("src/app/features/conversations/__init__.py", '"""Konuşmalar."""\nfrom app.lib.chat_engine import Verdict\n\n__all__ = ["Verdict"]\n')
        self.p.write("src/app/features/chat/service.py", "from app.features.conversations import Verdict\n")
        kinds = sorted(x.split("(")[0] for x in self.found("LT", errors=False))
        self.assertEqual(len(kinds), 2, kinds)
        self.assertTrue(any("parse" in x and "Any" in x for x in self.found("C2L", errors=False)))

    def test_review_regressions(self):
        self.p.write(f"{self.lib}/codes.py", "from http import HTTPStatus\nfrom typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import socket\n\n"
                     "class Lease:\n    def touch(self) -> None:\n        pass\n\ndef f(open: bool, lease: Lease) -> bool:\n    lease.touch()\n    return open\n")
        self.assertEqual(self.found("L1"), [])
        self.p.write("src/app/features/chat/testing.py", "from app.lib.chat_engine.testing import FixedClock\n")
        self.assertTrue(self.found("LK"))

    def test_baseline_key_ignores_allowed_file_list(self):
        a = ("A4", "infra/database/x.py", "infra/database yalnız şunları taşır: a.py, b.py")
        b = ("A4", "infra/database/x.py", "infra/database yalnız şunları taşır: a.py, b.py, migrations/*.py")
        self.assertEqual(lay.norm(a), lay.norm(b))

    def test_c2l_typed_container_ok(self):
        self.p.write(f"{self.lib}/meters.py", "from collections.abc import Mapping\nfrom dataclasses import dataclass\nfrom typing import Any\n\n"
                     "@dataclass\nclass Rights:\n    n: int\n\ndef merge(m: Mapping[str, Rights]) -> dict[str, Rights]:\n    return dict(m)\n\n"
                     "def raw(m: Mapping, x: dict[str, Any]) -> None:\n    pass\n")
        self.p.write(f"{self.lib}/__init__.py", '"""x"""\nfrom .meters import merge, raw\n\n__all__ = ["merge", "raw"]\n')
        msgs = self.found("C2L", errors=False)
        self.assertFalse(any("merge" in m for m in msgs), msgs)
        self.assertTrue(any("raw" in m and "Mapping" in m and "Any" in m for m in msgs), msgs)

    def test_l3_root_exported_submodule_ok(self):
        self.p.write(f"{self.lib}/evals/__init__.py", '"""Değerlendirme yardımcıları."""\n\n__all__: list[str] = []\n')
        self.p.write(f"{self.lib}/__init__.py", '"""Sohbet motoru."""\nfrom . import evals\n\n__all__ = ["evals"]\n')
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine import evals\n")
        self.assertEqual(self.found("L3"), [])
        self.p.write(f"{self.lib}/evals/metrics.py", "def ndcg() -> float:\n    return 1.0\n")
        self.p.write("src/app/features/chat/service.py", "from app.lib.chat_engine.evals.metrics import ndcg\n")
        self.assertTrue(self.found("L3"))

    def test_lib_module_size(self):
        self.p.write(f"{self.lib}/big.py", "".join(f"X{i} = {i}\n" for i in range(410)))
        self.assertTrue(any("lib/chat_engine/big.py" in r for r, *_ in [(v[1],) for v in self.p.check()[1] if v[0] == "SZ"]))


class Scaffold(unittest.TestCase):
    def test_scaffold_registers_in_inventory_and_position(self):
        p = Proj(std="backend", profile="nosql")
        p.scaffold("features", "chat", "flat")
        p.scaffold("features", "billing", "flat", "last")
        self.assertEqual(lay.load(p.root).inventory["features"], ["chat", "billing"])
        p.scaffold("features", "admin", "flat")
        self.assertEqual(lay.load(p.root).inventory["features"][0], "admin")

    def test_scaffold_refuses_bad_input(self):
        p = Proj(std="backend", profile="nosql")
        p.scaffold("features", "chat", "flat")
        for args in (("features", "chat"), ("features", "Bad-Name"), ("features", "utils"), ("features", "x_service"), ("nope", "x"), ("core", "x")):
            with self.subTest(args):
                with self.assertRaises(lay.LayoutError):
                    p.scaffold(*args)

    def test_cli_exit_codes(self):
        p = Proj(std="backend", profile="nosql")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=p.root, check=True)
        self.assertEqual(p.cli("scaffold", "features", "chat").returncode, 0)
        res = p.cli("check")
        self.assertIn("layout:", res.stdout)
        p.write("src/app/infra/access/__init__.py", "")
        self.assertEqual(p.cli("check").returncode, 1)
        self.assertEqual(p.cli("scaffold", "features", "chat").returncode, 2)
        self.assertEqual(json.loads(p.cli("check", "--json").stdout)["errors"][0][0], "A1")


class TenantRules(unittest.TestCase):
    """Kiracı ayarı transaction'la sınırlı (SQL), kiracı başlıktan alınmaz (her profil); iskeletin UoW'u kurala uyar."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")
        self.uow = "src/app/infra/database/uow.py"
        self.p.write("arch/decisions.yaml", "decisions:\n  - {subject: tenancy, choice: multi, why: test}\n")

    def test_tenancy_decision_drives_rls_rules(self):
        """issue #12: kiracı modeli kararı RLS kurallarını belirler; politikasız RLS + iki rol hatadır; iskelet RLS testini yazar."""
        test = (self.p.root / "tests/integration/infra/database/test_rls.py").read_text()   # iskelet: multi kararıyla
        self.assertIn('from app.infra.database import rls_problems', test)
        self.assertNotIn("TENANCY", test)                                                       # karar tek yerde
        compile(test, "test_rls.py", "exec")
        self.assertTrue((self.p.root / "tests/integration/infra/__init__.py").exists())
        self.assertFalse([w for w in self.p.check()[1] if w[0] == "T1"])                        # iskelet kendi kuralına uyar
        rel = "src/app/infra/database/migrations/versions/0002_rls.py"
        down = "\n\ndef downgrade():\n    op.execute('select 1')\n"
        policy = "CREATE POLICY t ON notes USING (true)"
        mg = lambda i: [m for r, _, m in self.p.check()[i] if r == "MG"]
        self.p.write(rel, f'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n    op.execute("{policy}")' + down)
        self.assertTrue(any("FORCE" in m for m in mg(1)))                                     # çok kiracılı: FORCE ister
        dec = self.p.root / "arch/decisions.yaml"
        dec.write_text("decisions:\n  - {subject: tenancy, choice: multi, status: superseded}\n  - {subject: Tenancy, choice: Single}\n")
        self.assertEqual(mg(1), [])                                                            # tek kiracılı: FORCE istenmez
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + down)
        self.assertTrue(any("politikası yok: notes" in m for m in mg(1)))                      # rol yok: uyarı
        self.assertEqual(mg(0), [])
        self.p.write("deploy/data/README.md", "CREATE ROLE app LOGIN NOSUPERUSER\n")                     # açıklama rol değil
        self.p.write("deploy/data/postgres/initdb/00-ro.sql", "-- CREATE ROLE x LOGIN NOSUPERUSER\nCREATE ROLE ro NOLOGIN;\n")
        self.assertEqual(mg(0), [])
        self.p.write("src/app/infra/database/migrations/versions/0003_doc.py",
                     '"""Uygulama rolü sonra CREATE ROLE app LOGIN ile ayrılacak."""\n\ndef upgrade():\n    pass  # CREATE ROLE b LOGIN\n' + down)
        self.assertEqual(mg(0), [])                                                            # göçün açıklaması rol değil
        self.p.write("deploy/data/postgres/initdb/01-roles.sh", "psql -c 'create role app login password x nosuperuser'\n")
        self.assertTrue(any("uygulama bu tabloları okuyamaz: notes" in m and "RLS'yi açma" in m for m in mg(0)))   # iki rol: hata
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")  # rls-owner-only: notes\n' + down)
        self.assertTrue(mg(0))                                                                 # gerekçesiz istisna geçmez
        self.p.write(rel, 'def upgrade():\n    # rls-owner-only: notes yalnız göç rolü yazar\n'
                          '    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + down)
        self.assertEqual(mg(0), [])                                                            # gerekçeli istisna
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + down)
        dec.write_text("decisions:\n  - {subject: tenancy, choice: single}\n  - {subject: tenancy, choice: multi}\n")
        self.assertTrue(any("çelişiyor" in m for m in mg(1)))
        dec.write_text("decisions:\n   - bozuk\n  - x\n")
        self.assertTrue(any("okunamadı" in m for m in mg(1)))
        dec.write_text("decisions: []\n")
        self.assertEqual(mg(0), [])                                                            # karar yok: geçiş, hata değil
        self.assertTrue(any("kiracı modeli kararı yok" in m for m in mg(1)))
        dec.write_text("decisions:\n  - {subject: tenancy, choice: çok}\n")
        self.assertTrue(any("single ya da multi" in m for m in mg(1)))

    def test_rls_problems_skips_multi_tenant_checks_for_single(self):
        import types
        fake = types.ModuleType("sqlalchemy")
        fake.Connection, fake.text = object, str
        if "sqlalchemy" not in sys.modules:
            sys.modules["sqlalchemy"] = fake
            self.addCleanup(sys.modules.pop, "sqlalchemy")
        ns: dict = {}
        exec((self.p.root / "src/app/infra/database/rls.py").read_text(), ns)

        class Conn:
            def execute(self, sql, params):
                return [("notes",)]
        multi = ns["rls_problems"](Conn())
        single = ns["rls_problems"](Conn(), tenancy="single")
        self.assertEqual(len(multi), 4)
        self.assertEqual(len(single), 2)
        self.assertTrue(any("superuser" in s for s in single) and any("politikası yok" in s for s in single))

    def c1(self, rel):
        return [m for r, path, m in self.p.check()[0] if r == "C1" and path.endswith(rel.split("src/app/")[1])]

    def test_scaffolded_unit_of_work_passes(self):
        self.assertEqual(self.c1(self.uow), [])
        self.assertIn("set_config('app.tenant_id', :t, true)", (self.p.root / self.uow).read_text())

    def test_session_level_setting_is_refused_local_is_allowed(self):
        bad = ('conn.execute(text("SET app.tenant_id = :t"))\n', 'conn.execute(text("set session app.tenant_id = 1"))\n',
               "conn.execute(text(\"select set_config('app.tenant_id', :t, false)\"))\n")
        for line in bad:
            with self.subTest(line):
                self.p.write(self.uow, line)
                self.assertTrue(any("havuzdaki bağlantıyla" in m for m in self.c1(self.uow)), line)
        for line in ('conn.execute(text("SET LOCAL app.tenant_id = :t"))\n',
                     "conn.execute(text(\"select set_config('app.tenant_id', :t, true)\"))\n",
                     "self.settings.app = 1\n"):
            with self.subTest(line):
                self.p.write(self.uow, line)
                self.assertEqual(self.c1(self.uow), [], line)

    def test_comments_and_docstrings_do_not_trigger_content_rules(self):
        self.p.write(self.uow, '"""Oturum düzeyi SET app.tenant_id sızar; set_config(..., false) da."""\n'
                               '# SET app.x yazma\nX = 1  # set_config(\'app.t\', t, false)\n')
        self.assertEqual(self.c1(self.uow), [])
        self.p.write(self.uow, 'Q = "SET app.x = 1"  # kod\n')
        self.assertTrue(self.c1(self.uow))

    def test_nested_and_quoted_false_and_header_param_are_caught(self):
        for line in ("conn.execute(text(\"select set_config('app.t', str(t), false)\"))\n",
                     "conn.execute(text(\"select set_config('app.t', :t, 'false')\"))\n",
                     'conn.execute(text("select set_config(:name, :value, false)"))\n'):
            with self.subTest(line):
                self.p.write(self.uow, line)
                self.assertTrue(self.c1(self.uow), line)
        rel = "src/app/interface/http/deps.py"
        for line in ("def tenant(x_tenant_id: str = Header()):\n    return x_tenant_id\n",
                     "def tenant(x_tenant_id: Annotated[str, Header()]):\n    return x_tenant_id\n"):
            with self.subTest(line):
                self.p.write(rel, line)
                self.assertTrue(self.c1(rel), line)

    def test_scaffold_has_rls_guard_and_migration_without_force_warns(self):
        self.assertIn("def rls_problems", (self.p.root / "src/app/infra/database/rls.py").read_text())
        self.assertEqual([e for e in self.p.check()[0]], [])
        rel = "src/app/infra/database/migrations/versions/0002_rls.py"
        body = "\n\ndef downgrade():\n    op.execute('drop policy t on notes')\n"
        policy = "CREATE POLICY t ON notes USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        self.p.write(rel, f'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n    op.execute("{policy}")' + body)
        self.assertTrue(any(r == "MG" and "FORCE" in m for r, _, m in self.p.check()[1]))
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY; '
                          f'ALTER TABLE notes FORCE ROW LEVEL SECURITY")\n    op.execute("{policy}")' + body)
        self.assertFalse(any(r == "MG" for r, _, m in self.p.check()[1]))

    def test_migration_root_outside_the_package(self):
        """issue #6: göç kökü paket dışında (kökte alembic.ini + migrations/): MG o kökü okur, yerleşim hata vermez.
        alembic.ini paket içini gösterirse ya da paket kaynağı (paket:yol) yazarsa varsayılan yer geçerli kalır."""
        self.p.write("alembic.ini", "[alembic]\nscript_location = %(here)s/migrations\nsqlalchemy.url = driver://\n")
        self.p.write("migrations/env.py", "from alembic import context\n")
        self.p.write("migrations/versions/0001_notes.py",
                     'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n')
        errors, warns = self.p.check()
        self.assertEqual(errors, [])
        got = [(path, m) for r, path, m in warns if r == "MG"]
        self.assertTrue(any(path == "migrations/versions/0001_notes.py" and "downgrade" in m for path, m in got), got)
        self.assertTrue(any("politikası yok: notes" in m for _, m in got), got)
        self.p.write("alembic.ini", "[alembic]\nscript_location = migrations  # paket dışı kök\n")
        self.assertTrue(any(path == "migrations/versions/0001_notes.py" for r, path, _ in self.p.check()[1] if r == "MG"))
        for loc in ("src/app/infra/database/migrations", "app.infra.database:migrations"):
            self.p.write("alembic.ini", f"[alembic]\nscript_location = {loc}\n")
            self.assertFalse(any(path.startswith("migrations/") for r, path, _ in self.p.check()[1] if r == "MG"), loc)

    def test_migration_root_in_a_monorepo_backend(self):
        """issue #6 örneği: kaynak kökü backend/src/app, alembic.ini ve migrations/ backend/ altında."""
        p = Proj.__new__(Proj)
        p.tmp = tempfile.TemporaryDirectory()
        p.root = Path(p.tmp.name).resolve()
        lay.init(p.root, "backend", "sql", "backend/src/app")
        p.write("backend/alembic.ini", "[alembic]\nscript_location = migrations\n")
        p.write("backend/migrations/versions/0001_x.py", 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n')
        self.assertEqual(lay.migration_root(lay.load(p.root)), "backend/migrations")
        got = [(path, m) for r, path, m in p.check()[1] if r == "MG"]
        self.assertTrue(any(path == "backend/migrations/versions/0001_x.py" and "downgrade" in m for path, m in got), got)

    def test_rls_without_policy_warns_lockout_not_force(self):
        """issue #12: politikasız RLS tablosunu sahibi olmayan uygulama rolü hiç göremez (Postgres'te denendi: 0 satır,
        hata yok). FORCE önerilmez (sahibi de kilitler); politika sonraki göçte yazılırsa uyarı kalkar."""
        rel = "src/app/infra/database/migrations/versions/0002_rls.py"
        body = "\n\ndef downgrade():\n    op.execute('alter table notes disable row level security')\n"
        self.p.write(rel, 'def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")' + body)
        got = [m for r, _, m in self.p.check()[1] if r == "MG"]
        self.assertTrue(any("politika" in m and "notes" in m for m in got), got)
        self.assertFalse(any("FORCE" in m for m in got), got)
        self.p.write("src/app/infra/database/migrations/versions/0003_policy.py",
                     'def upgrade():\n    op.execute("CREATE POLICY app_all ON notes TO app USING (true)")'
                     '\n\n\ndef downgrade():\n    op.execute("DROP POLICY app_all ON notes")\n')
        got = [m for r, _, m in self.p.check()[1] if r == "MG"]
        self.assertFalse(any("politikası yok" in m for m in got), got)

    def mg(self, *files):
        """Göç sürümlerini yazar, MG iletilerini döner (önceki sürümler silinir)."""
        vdir = self.p.root / "src/app/infra/database/migrations/versions"
        vdir.mkdir(parents=True, exist_ok=True)
        for f in vdir.glob("0*.py"):
            f.unlink()
        for i, up in enumerate(files, 1):
            down = "\n\n\ndef downgrade():\n    raise NotImplementedError('veri')\n"
            (vdir / f"000{i}_x.py").write_text("def upgrade():\n" + up + down)
        return [m for r, _, m in self.p.check()[1] if r == "MG"]

    def test_rls_statement_forms_from_reviews(self):
        """İnceleyicilerin denediği biçimler: tek deyimde virgüllü FORCE, tırnaklı ve boşluklu politika adı, kaçışlı
        tırnaklı şema, f-string döngüsü, sonraki göçte DISABLE, yorumda ve downgrade'de geçen ENABLE."""
        pol = '    op.execute(\'CREATE POLICY "tenant isolation" ON public.notes USING (true)\')\n'
        self.assertEqual(self.mg('    op.execute("""ALTER TABLE notes\n ENABLE ROW LEVEL SECURITY,\n FORCE ROW LEVEL SECURITY""")\n' + pol), [])
        self.assertEqual(self.mg('    op.execute("ALTER TABLE \\"public\\".\\"notes\\" ENABLE ROW LEVEL SECURITY")\n'
                                 '    op.execute("ALTER TABLE notes FORCE ROW LEVEL SECURITY")\n' + pol), [])
        got = self.mg('    op.execute("ALTER TABLE \\"public\\".\\"notes\\" ENABLE ROW LEVEL SECURITY")\n' + pol)
        self.assertTrue(any("FORCE" in m and "notes" in m for m in got), got)
        got = self.mg('    for t in T:\n        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")\n')
        self.assertTrue(any("FORCE" in m for m in got), got)                  # eski sayım kuralının yakaladığı
        got = self.mg('    op.execute("ALTER TABLE a ENABLE ROW LEVEL SECURITY; ALTER TABLE a FORCE ROW LEVEL SECURITY")\n'
                      '    for t in T:\n        op.execute(f"CREATE POLICY p ON {t} USING (true)")\n')
        self.assertFalse(any("politikası yok" in m for m in got), got)        # politika koddan gelen adla: bilinmez
        self.assertEqual(self.mg('    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n',
                                 '    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n'), [])   # issue #12
        self.assertEqual(self.mg('    # ALTER TABLE notes ENABLE ROW LEVEL SECURITY\n    pass\n'), [])
        vdir = self.p.root / "src/app/infra/database/migrations/versions"
        (vdir / "0001_x.py").write_text('def upgrade():\n    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n\n\n'
                                        'def downgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n')
        self.assertEqual([m for r, _, m in self.p.check()[1] if r == "MG"], [])
        got = self.mg('    op.execute("ALTER TABLE audit.notes ENABLE ROW LEVEL SECURITY")\n'
                      '    op.execute("CREATE POLICY p ON notes USING (true)")\n')
        self.assertTrue(any("politikası yok: audit.notes" in m for m in got), got)   # başka şemadaki aynı ad

    def test_rls_outside_upgrade_loop_names_and_hash_order(self):
        """İkinci inceleme turu: modül sabitindeki ya da yardımcıdaki SQL de okunur (yalnız downgrade okunmaz); döngüde
        p_{t} adlı politika "politikası yok" dedirtmez; alembic'in onaltılık dosya adlarında DISABLE sırası önemsizdir."""
        vdir = self.p.root / "src/app/infra/database/migrations/versions"
        vdir.mkdir(parents=True, exist_ok=True)
        down = "\n\n\ndef downgrade():\n    raise NotImplementedError('veri')\n"

        def mg(**files):
            for f in vdir.glob("*.py"):
                f.unlink()
            for name, text in files.items():
                (vdir / f"{name}.py").write_text(text + down)
            return [m for r, _, m in self.p.check()[1] if r == "MG"]

        got = mg(a1='SQL = "ALTER TABLE notes ENABLE ROW LEVEL SECURITY"\n\n\ndef upgrade():\n    op.execute(SQL)\n')
        self.assertTrue(any("politikası yok: notes" in m for m in got), got)
        got = mg(a1='def _rls(t):\n    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")\n\n\n'
                    'def upgrade():\n    for t in T:\n        _rls(t)\n')
        self.assertTrue(any("FORCE" in m for m in got), got)
        got = mg(a1='def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY")\n'
                    '    for t in T:\n        op.execute(f"CREATE POLICY p_{t} ON {t} USING (true)")\n')
        self.assertEqual(got, [])
        pol = '    op.execute("CREATE POLICY p ON notes USING (true)")\n'
        got = mg(a1='def upgrade():\n    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n    op.execute("UPDATE notes SET x = 1")\n'
                    '    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n' + pol)
        self.assertTrue(any("FORCE" in m and "notes" in m for m in got), got)   # aynı dosyada son durum ENABLE
        got = mg(a1='def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY")\n' + pol,
                 b2='def upgrade():\n    op.execute("ALTER TABLE notes NO\n FORCE ROW LEVEL SECURITY")\n')
        self.assertTrue(any("FORCE" in m and "notes" in m for m in got), got)   # sonraki göçte NO FORCE
        got = mg(f3a_enable='def upgrade():\n    op.execute("ALTER TABLE notes ENABLE ROW LEVEL SECURITY")\n',
                 a1b_disable='def upgrade():\n    op.execute("ALTER TABLE notes DISABLE ROW LEVEL SECURITY")\n')
        self.assertEqual(got, [])

    def test_rls_guard_finds_policyless_tables(self):
        """Sorgu postgres:16'da denendi (politikasız a bulunur; politikalı b ve auth şemasındaki tablo bulunmaz)."""
        text = (self.p.root / "src/app/infra/database/rls.py").read_text()
        self.assertIn("pg_policy", text)
        self.assertIn("current_schemas(false)", text)                  # Supabase auth.* gibi başka şemalar sayılmaz
        self.assertIn("ignore: tuple[str, ...] = ()", text)           # bilerek politikasız bırakılan tablo

    def test_engine_skeleton_hides_parameters_and_bare_engine_warns(self):
        """issue #12: hata metnine ve kayda SQL parametresi (e-posta gibi kişisel veri) yazılmaz."""
        engine = self.p.root / "src/app/infra/database/engine.py"
        self.assertIn("hide_parameters=True", engine.read_text())
        self.assertFalse(any(r == "DB" for r, _, _ in self.p.check()[1]))
        for call in ("create_engine(url)", "create_engine(url, hide_parameters=False)", "create_engine(url, hide_parameters=DEBUG)",
                     "engine_from_config(cfg, prefix='sqlalchemy.')"):
            engine.write_text(f"from sqlalchemy import create_engine\n\n\ndef make_engine(url, cfg):\n    return {call}\n")
            self.assertTrue(any(r == "DB" and "hide_parameters" in m for r, _, m in self.p.check()[1]), call)
        engine.write_text("from sqlalchemy import create_engine\n\n\ndef make_engine(url, **kw):\n    return create_engine(url, **kw)\n")
        self.assertFalse(any(r == "DB" for r, _, _ in self.p.check()[1]))

    def test_tenant_header_is_refused_in_interface_only(self):
        rel = "src/app/interface/http/deps.py"
        self.p.write(rel, 'def tenant(request):\n    return request.headers.get("X-Tenant-Id")\n')
        self.assertTrue(any("kiracı istemcinin başlığından" in m for m in self.c1(rel)))
        self.p.write(rel, 'def tenant(request):\n    return request.headers.get("x-request-id")\n')
        self.assertEqual(self.c1(rel), [])

    def test_nosql_has_no_sql_rule_but_keeps_header_rule(self):
        p = Proj(std="backend", profile="nosql")
        p.write("src/app/infra/store/client.py", 'Q = "SET app.tenant_id = 1"\n')
        self.assertFalse(any("havuzdaki" in m for r, _, m in p.check()[0] if r == "C1"))


class ShortRules(unittest.TestCase):
    """0.9.1 kısa kurallar: lib log yazmaz (L1), mesaj SDK'ları infra'da (B4), göçün geri alması (MG uyarı)."""

    def setUp(self):
        self.p = Proj(std="backend", profile="sql")

    def test_logging_in_lib_is_refused_but_allowed_in_features(self):
        self.p.scaffold("lib", "pricing", "pure")
        self.p.scaffold("features", "orders", "flat")
        self.p.write("src/app/lib/pricing/rules.py", "import logging\n\nlog = logging.getLogger(__name__)\n")
        self.assertTrue(any(r == "L1" and "log" in m for r, _, m in self.p.check()[0]))
        self.p.write("src/app/lib/pricing/rules.py", "X = 1\n")
        self.p.write("src/app/features/orders/helpers.py", "import logging\n\nlog = logging.getLogger(__name__)\n")
        self.assertFalse(any(r in ("L1", "C6") for r, _, _ in self.p.check()[0]))

    def test_messaging_sdk_only_in_infra(self):
        self.p.scaffold("features", "orders", "flat")
        for mod in ("sendgrid", "twilio", "resend", "postmarker"):
            with self.subTest(mod):
                self.p.write("src/app/features/orders/helpers.py", f"import {mod}\n")
                self.assertIn("B4", self.p.rules())
        self.p.write("src/app/features/orders/helpers.py", "X = 1\n")

    def test_migration_without_downgrade_warns(self):
        rel = "src/app/infra/database/migrations/versions/0001_orders_add.py"
        cases = {"def upgrade():\n    pass\n": True,
                 'def upgrade():\n    pass\n\n\ndef downgrade():\n    """geri"""\n    pass\n': True,
                 "def upgrade():\n    pass\n\n\ndef downgrade():\n    op.drop_column('orders', 'x')\n": False,
                 'def upgrade():\n    pass\n\n\ndef downgrade():\n    raise NotImplementedError("veri silinir")\n': False}
        for text, warns in cases.items():
            with self.subTest(text):
                self.p.write(rel, text)
                got = [m for r, path, m in self.p.check()[1] if r == "MG"]
                self.assertEqual(bool(got), warns, got)


class FrontendRules(unittest.TestCase):
    def setUp(self):
        self.p = Proj(std="frontend")
        for layer, name in (("widgets", "chat-list"), ("widgets", "stats"), ("templates", "app-shell"), ("pages", "home")):
            self.p.scaffold(layer, name)

    def test_widgets_are_isolated_and_pages_are_data(self):
        self.p.write("src/widgets/chat-list/View.tsx", "import S from '@/widgets/stats/View'\nexport default function A() { return null }\n")
        self.p.write("src/pages/home/page.ts", "import { definePage } from '@/shared/page'\nimport V from '../../widgets/stats/View'\nexport default definePage({route:'/',template:'a',slots:{}})\n")
        errors = self.p.check()[0]
        self.assertTrue(any(r == "B2" for r, _, _ in errors))
        self.assertTrue(any(r == "B1" and r and "pages" in p for r, p, _ in errors))

    def test_dynamic_import_is_seen(self):
        self.p.write("src/widgets/stats/api.ts", "export const load = () => import('../chat-list/View')\n")
        self.assertIn("B2", self.p.rules())

    def test_banned_packages_and_fetch(self):
        self.p.write("src/widgets/stats/api.ts", "import _ from 'lodash'\n")
        self.assertIn("B4", self.p.rules())
        self.p.write("src/widgets/stats/api.ts", "export {}\n")
        self.p.write("src/widgets/stats/View.tsx", "export default function A() { fetch('/x'); return null }\n")
        self.assertIn("C1", self.p.rules())

    def test_content_rules(self):
        self.p.write("src/widgets/stats/View.tsx", "export function A() { return null }\n")
        self.assertIn("C1", self.p.rules())  # default export yok
        self.p.write("src/widgets/stats/View.tsx", "export default function A() { return null }\n")
        self.p.write("src/widgets/stats/meta.ts", "import V from './View'\nexport default {}\n")
        self.assertIn("C1", self.p.rules())  # meta View'u import edemez

    def test_closed_shapes(self):
        self.p.write("src/widgets/stats/deep/a.ts", "export {}\n")
        self.p.write("src/shared/stuff/a.ts", "export {}\n")
        self.p.write("src/pages/home/extra.ts", "export {}\n")
        rules = [r for r, _, _ in self.p.check()[0]]
        self.assertGreaterEqual(rules.count("A3"), 2)
        self.assertIn("A1", rules)

    def test_required_files(self):
        (self.p.root / "src/widgets/stats/View.tsx").unlink()
        self.assertTrue(any("zorunlu dosya yok: View.tsx" in m for _, _, m in self.p.check()[0]))

    def test_tests_may_cross_import(self):
        self.p.write("src/widgets/stats/View.test.tsx", "import A from '../chat-list/View'\n")
        self.assertEqual(self.p.check()[0], [])

    def test_runtime_files_are_part_of_the_standard(self):
        for rel in ("app/registry.ts", "app/PageRenderer.tsx", "app/routes.tsx", "shared/page/index.ts"):
            self.assertTrue((self.p.root / "src" / rel).exists(), rel)


class GuardAndClose(unittest.TestCase):
    def test_guard_scope_blocks_misplaced_file_in_job_worktree(self):
        sys.path.insert(0, str(PKG / "scripts"))
        import guard_scope  # noqa: PLC0415
        p = Proj("chatbot")
        build_backend(p)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "CLAUDE_PROJECT_DIR": str(p.root)}
        run = lambda *a: subprocess.run(a, cwd=p.root, env=env, capture_output=True, text=True, check=True)
        run("git", "init", "-q", "-b", "main")
        run("git", "add", "-A")
        run("git", "commit", "-q", "-m", "i")
        opened = subprocess.run([sys.executable, str(PKG / "bin" / "nightshift"), "open", "--title", "t", "--file", "src/app/"], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        wt = p.root.parent / f"{p.root.name}-wt" / "W-0001"
        good = wt / "src/app/features/chat/service.py"
        bad = wt / "src/app/infra/access/client.py"
        ok, _ = guard_scope.decide({"agent_type": "nightshift:writer", "cwd": str(p.root), "tool_input": {"file_path": str(good)}})
        self.assertTrue(ok)
        ok, why = guard_scope.decide({"agent_type": "nightshift:writer", "cwd": str(p.root), "tool_input": {"file_path": str(bad)}})
        self.assertFalse(ok)
        self.assertIn("kapalı yerleşim", why)
        ok, why = guard_scope.decide({"agent_type": "nightshift:writer", "cwd": str(p.root), "tool_input": {"file_path": str(wt / "src/app/features/chat/utils.py")}})
        self.assertFalse(ok)



class BaselineLineNumbers(unittest.TestCase):
    def test_line_numbers_in_messages_do_not_change_the_baseline_key(self):
        n = lay.norm
        self.assertEqual(n(("C6", "a.py", "satır 47: global durum; x")), n(("C6", "a.py", "satır 52: global durum; x")))
        self.assertEqual(n(("B0", "a.py", "ayrıştırılamadı: y (satır 1)")), n(("B0", "a.py", "ayrıştırılamadı: y (satır 9)")))
        self.assertNotEqual(n(("C6", "a.py", "satır 4: global durum")), n(("C6", "b.py", "satır 4: global durum")))

if __name__ == "__main__":
    unittest.main()
