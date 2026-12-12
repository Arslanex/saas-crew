"""Proje haritası testleri: çapa, akış denetimi (verify), plan, etki, taban listesi, nightshift entegrasyonu.
Çalıştır: python3 -m unittest discover tests"""
import importlib.machinery
import importlib.util
import os
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
EXAMPLE = PKG / "examples" / "projects" / "identity"
NIGHTSHIFT = [sys.executable, str(PKG / "bin" / "nightshift")]
SERVICE = "src/app/features/identity/service.py"
FLOWS = "arch/flows/identity/identity.yaml"
TEST = "tests/unit/features/identity/test_service.py"


def load(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


lay = load("layout_lib2", PKG / "scripts" / "layout.py")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


class Identity:
    """Örnek kimlik projesinin git'li kopyası."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "id"
        shutil.copytree(EXAMPLE, self.root)
        self.git("init", "-q", "-b", "main")
        self.commit("i")

    def __del__(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=ENV, capture_output=True, text=True, check=True).stdout

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def edit(self, rel, old, new):
        path = self.root / rel
        text = path.read_text()
        assert old in text, old
        path.write_text(text.replace(old, new))

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def rules(self):
        return {r for r, _, _ in lay.check(self.root)[0]}

    def project(self):
        cfg = lay.load(self.root)
        return lay.archmap().Project(cfg, lay.list_files(cfg))

    def verify(self, ident, run=None):
        p = self.project()
        return {label: (ok, detail) for label, ok, detail in p.evaluate(p.flow(ident), run)}

    def cli(self, *args):
        return subprocess.run([*NIGHTSHIFT, "layout", *args], cwd=self.root, env={**ENV, "CLAUDE_PROJECT_DIR": str(self.root)},
                              capture_output=True, text=True)


class Example(unittest.TestCase):
    def test_example_is_clean_and_every_flow_complete(self):
        p = Identity()
        self.assertEqual(lay.check(p.root), ([], []))
        res = p.cli("verify")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("verify: 3/3 akış tam", res.stdout)
        self.assertNotIn("✓", res.stdout)  # varsayılan çıktı yalnız eksikleri basar
        self.assertIn("✓ dal ok", p.cli("verify", "--all").stdout)

    def test_anchor_is_one_screen_and_points_to_files(self):
        p = Identity()
        top = p.cli("anchor").stdout.split("girişler")[0].splitlines()
        self.assertEqual(len(top), 5)
        self.assertTrue(any("features/identity" in line and "3 akış" in line and "users, sessions" in line for line in top))
        detail = p.cli("anchor", "features/identity").stdout
        self.assertIn("yüzey (2): CredentialsIn, IdentityService", detail)
        self.assertIn("giriş   POST /v1/auth/register  interface/api/routes/identity.py:", detail)  # arayüz servise container ile ulaşır
        self.assertIn("infra/store:users → lib/passwords → infra/store:sessions", detail)
        self.assertIn("test_login_bad_password  tests/unit/features/identity/test_service.py:", detail)


class ReadTools(unittest.TestCase):
    """api / find / errors: ajan dosya açmadan imza, yer ve hata kodu bilgisini alır."""

    def test_api_gives_signatures_with_locations(self):
        p = Identity()
        out = p.cli("api", "features/identity").stdout
        self.assertIn("IdentityService(users: UsersRepo, sessions: SessionsRepo)  features/identity/service.py:", out)
        self.assertIn("  async .login(data: CredentialsIn) -> SessionOut  :", out)
        self.assertIn("verify_password(password: str, digest: str) -> bool  lib/passwords/hashing.py:", p.cli("api", "lib/passwords").stdout)
        self.assertIn("AppError(code: str)  core/errors.py:", p.cli("api", "core").stdout)  # __all__ yok: alt modüllerden
        self.assertIn("paket yok", p.cli("api", "features/nope").stdout)

    def test_find_names_routes_flows_and_codes(self):
        p = Identity()
        self.assertIn("metot     features/identity/service.py:", p.cli("find", "IdentityService.login").stdout)
        self.assertIn("sınıf     features/identity/schema.py:", p.cli("find", "UserOut").stdout)
        self.assertIn("uç        interface/api/routes/identity.py:", p.cli("find", "/v1/auth/login").stdout)
        self.assertIn("akış      arch/flows/identity/identity.yaml  identity.identity.login", p.cli("find", "identity.identity.login").stdout)
        self.assertIn("hata kodu features/identity/errors.py:", p.cli("find", "bad_credentials").stdout)
        self.assertIn("test      tests/unit/features/identity/test_service.py:", p.cli("find", "test_login_bad_password").stdout)
        self.assertIn("bulunamadı", p.cli("find", "nothing_here").stdout)

    def test_errors_ties_code_status_raise_branch_and_test(self):
        p = Identity()
        out = p.cli("errors", "identity").stdout
        self.assertIn("bad_credentials = bad_credentials → 401; atan features/identity/service.py:", out)
        self.assertIn("identity.identity.login#bad → test_login_bad_password  tests/unit/features/identity/test_service.py:", out)
        p.edit("src/app/interface/http/errors.py", '"bad_credentials"', '"bad_credentials_x"')
        self.assertIn("bad_credentials = bad_credentials → HTTP yok", p.cli("errors", "identity").stdout)

    def test_errors_reads_object_codes_and_status_by_kind(self):
        p = Identity()
        p.write("src/app/core/errors.py", 'from enum import Enum\n\n\nclass ErrorKind(str, Enum):\n    CONFLICT = "conflict"\n'
                '    UNAUTHORIZED = "unauthorized"\n\n\nclass ErrorCode:\n    def __init__(self, code, kind, text=""):\n'
                '        self.code, self.kind = code, kind\n\n\nclass AppError(Exception):\n    def __init__(self, code):\n'
                '        super().__init__(code)\n        self.code = code\n')
        p.write("src/app/features/identity/errors.py", 'from typing import Final\n\nfrom app.core.errors import AppError, ErrorCode, ErrorKind\n\n\n'
                'class IdentityErrorCode:\n    EMAIL_TAKEN: Final = ErrorCode("email_taken", ErrorKind.CONFLICT, "dolu")\n'
                '    BAD_CREDENTIALS: Final = ErrorCode(\n        "bad_credentials", ErrorKind.UNAUTHORIZED, "yanlış"\n    )\n\n\n'
                'class IdentityError(AppError):\n    pass\n')
        p.edit("src/app/interface/http/errors.py", 'STATUS: dict[str, int] = {\n    "email_taken": 409,\n    "bad_credentials": 401,\n    "no_session": 404,\n}',
               'from app.core.errors import ErrorKind\n\nHTTP_STATUS = {ErrorKind.CONFLICT: 409, ErrorKind.UNAUTHORIZED: 401}')
        out = p.cli("errors", "identity").stdout
        self.assertIn("EMAIL_TAKEN = email_taken → 409", out)
        self.assertIn("BAD_CREDENTIALS = bad_credentials → 401", out)
        self.assertNotIn("CONFLICT = conflict", out)            # tür kod değildir

    def test_api_lists_async_function_by_its_name(self):
        p = Identity()
        p.write("src/app/lib/passwords/__init__.py", '"""Parola özeti: üret ve doğrula (I/O yok)."""\nfrom .hashing import hash_password, verify_password, warm\n\n'
                '__all__ = ["hash_password", "verify_password", "warm"]\n')
        with open(p.root / "src/app/lib/passwords/hashing.py", "a") as fh:
            fh.write("\n\nasync def warm() -> None:\n    return None\n")
        out = p.cli("api", "lib/passwords", "warm").stdout
        self.assertIn("async warm() -> None", out)

class Contradictions(unittest.TestCase):
    def test_hidden_dependency_and_undeclared_branch(self):
        p = Identity()
        p.edit(SERVICE, "        if not await self.sessions.delete(token):",
               "        await self.users.find_by_email(token)\n        if not await self.sessions.delete(token):")
        p.edit(SERVICE, '        session = await self.sessions.create(Session(user_id=row.id))',
               '        if getattr(row, "locked", False):\n            raise IdentityError(Code.locked)\n        session = await self.sessions.create(Session(user_id=row.id))')
        p.edit("src/app/features/identity/errors.py", '    no_session = "no_session"', '    no_session = "no_session"\n    locked = "locked"')
        errors = lay.check(p.root)[0]
        self.assertIn(("F2", "arch/flows/identity/identity.yaml#logout"), {(r, path) for r, path, _ in errors})
        self.assertIn(("F7", "arch/flows/identity/identity.yaml#login"), {(r, path) for r, path, _ in errors})
        self.assertFalse(p.verify("identity.identity.logout")["adımlar"][0])
        self.assertFalse(p.verify("identity.identity.login")["dallar"][0])

    def test_declared_step_missing_from_code(self):
        p = Identity()
        p.edit(SERVICE, "password_hash=hash_password(data.password)", "password_hash=data.password")
        row = p.verify("identity.identity.register")["adımlar"]
        self.assertFalse(row[0])
        self.assertIn("kodda yok: lib/passwords", row[1])

    def test_missing_branch_test_fails_verify_but_not_check(self):
        p = Identity()
        p.edit(TEST, "def test_logout_ok", "def test_logout_works")
        self.assertEqual(lay.check(p.root)[0], [])
        self.assertEqual(p.verify("identity.identity.logout")["dal ok"], (False, "test_logout_ok yok"))

    def test_route_must_call_the_service(self):
        p = Identity()
        p.edit("src/app/interface/api/routes/identity.py", "    await c.identity.logout(token)", "    return None")
        ok, detail = p.verify("identity.identity.logout")["giriş"]
        self.assertFalse(ok)
        self.assertIn("logout() çağırmıyor", detail)

    def test_flow_schema(self):
        p = Identity()
        p.write(FLOWS, "x:\n  entry: GO /x\n  service: lower.case\n  steps:\n    - {do: a, uses: 'infra/nope'}\n"
                       "  outcomes:\n    bad: {test: t}\n")
        got = {m for r, _, m in lay.check(p.root)[0] if r == "F0"}
        self.assertTrue(any("entry" in m for m in got))
        self.assertTrue(any("service" in m for m in got))
        self.assertTrue(any("infra/nope envanterde yok" in m for m in got))
        self.assertTrue(any("ok dalı zorunlu" in m for m in got))
        self.assertTrue(any("error ya da returns zorunlu" in m for m in got))

    def test_flow_file_path_is_the_concept_path(self):
        p = Identity()
        flat = p.project().flow("identity.identity.login")
        self.assertEqual((flat["feature"], flat["name"], flat["key"]), ("identity", "identity.login", "login"))
        p.write("arch/flows/identity/password.reset.yaml", "request:\n  entry: POST /x\n")
        f = p.project().flow("identity.password.reset.request")
        self.assertEqual((f["file"], f["key"]), ("arch/flows/identity/password.reset.yaml", "request"))
        self.assertEqual(lay.archmap().flow_file_of(f["id"]), f["file"])   # ilk parça klasör, son parça ad, arası dosya adı
        self.assertEqual(lay.archmap().flow_file_of("identity.identity.login"), FLOWS)

    def test_nested_flow_folder_is_an_error(self):
        p = Identity()
        p.write("arch/flows/identity/password/reset.yaml", "request:\n  entry: POST /x\n")
        got = [(path, m) for r, path, m in lay.check(p.root)[0] if r == "F0"]
        self.assertTrue(any(path == "arch/flows/identity/password/reset.yaml" and "flows-migrate" in m for path, m in got), got)

    def test_old_layout_and_dotted_keys_are_errors(self):
        p = Identity()
        p.write("arch/flows/identity.yaml", "login:\n  entry: POST /x\n")
        p.write("arch/flows/identity/extra.yaml", "a.b:\n  entry: POST /y\n")
        got = {(path, m) for r, path, m in lay.check(p.root)[0] if r == "F0"}
        self.assertTrue(any(path == "arch/flows/identity.yaml" and "flows-migrate" in m for path, m in got))
        self.assertTrue(any(path == "arch/flows/identity/extra.yaml#a.b" and "noktasız" in m for path, m in got))

    def test_flow_file_must_follow_the_code_package(self):
        p = Identity()
        self.assertFalse([w for w in lay.check(p.root)[1] if w[0] == "FP"])
        text = (p.root / FLOWS).read_text()
        (p.root / FLOWS).unlink()
        p.write("arch/flows/identity/sessions.yaml", text)      # kod features/identity/service.py'de: kavram yok
        warns = [w for w in lay.check(p.root)[1] if w[0] == "FP"]
        self.assertTrue(warns and all(FLOWS in m for _, _, m in warns))

    def test_too_many_flows_in_one_file_is_a_warning(self):
        p = Identity()
        extra = "".join(f"f{i}:\n  entry: POST /v1/auth/register\n  service: IdentityService.register\n" for i in range(11))
        p.write(FLOWS, (p.root / FLOWS).read_text() + extra)
        warns = lay.check(p.root)[1]
        self.assertTrue(any(r == "FS" and path == FLOWS for r, path, _ in warns))

    def test_flows_migrate_splits_old_files(self):
        p = Identity()
        text = (p.root / FLOWS).read_text()
        shutil.rmtree(p.root / "arch/flows/identity")
        p.write("arch/flows/identity.yaml", text.replace("login:", "session.login:", 1))
        p.write("arch/baseline.json", '[["F8", "arch/flows/identity.yaml#logout", "x identity.logout"]]\n')
        res = p.cli("flows-migrate")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("identity.logout -> identity.identity.logout", res.stdout)
        self.assertNotIn("identity.session.login ->", res.stdout)          # noktalı anahtarın kimliği değişmez
        self.assertFalse((p.root / "arch/flows/identity.yaml").exists())
        self.assertIn("\nlogin:", "\n" + (p.root / "arch/flows/identity/session.yaml").read_text())
        self.assertIn("\nlogout:", (p.root / FLOWS).read_text())
        self.assertEqual(json.loads((p.root / "arch/baseline.json").read_text()),
                         [["F8", "arch/flows/identity/identity.yaml#logout", "x identity.identity.logout"]])
        self.assertEqual(p.project().flow_errors, [])

    def test_flows_migrate_is_all_or_nothing_and_rewrites_ids_once(self):
        p = Identity()
        p.write("arch/flows/aaa.yaml", "x:\n  entry: POST /x\n")
        p.write("arch/flows/identity.yaml", "login:\n  entry: POST /y\n")      # hedefi (identity/identity.yaml) zaten var
        res = p.cli("flows-migrate")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("hiçbir şey yazılmadı", res.stderr)
        self.assertTrue((p.root / "arch/flows/aaa.yaml").exists())
        self.assertFalse((p.root / "arch/flows/aaa").exists())
        (p.root / "arch/flows/identity.yaml").unlink()
        p.write("arch/flows/aaa.yaml", "find:\n  entry: a\naaa:\n  entry: b\nlogin.x:\n  entry: c\n\"login\":\n  entry: d\n")
        p.write("arch/baseline.json", '[["F8", "arch/flows/aaa.yaml#find", "aaa.find aaa.aaa aaa.login.x aaa.login."]]\n')
        self.assertEqual(p.cli("flows-migrate").returncode, 0)
        row = json.loads((p.root / "arch/baseline.json").read_text())[0]
        self.assertEqual(row, ["F8", "arch/flows/aaa/aaa.yaml#find", "aaa.aaa.find aaa.aaa.aaa aaa.login.x aaa.aaa.login."])
        self.assertIn("\nlogin:", "\n" + (p.root / "arch/flows/aaa/aaa.yaml").read_text())

    def test_flows_migrate_flattens_nested_folders_without_changing_ids(self):
        p = Identity()
        body = "request:\n  entry: POST /x\n"
        p.write("arch/flows/identity/password/reset.yaml", body)
        p.write("arch/baseline.json", '[["F8", "arch/flows/identity/password/reset.yaml#request", "x"]]\n')
        res = p.cli("flows-migrate")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("arch/flows/identity/password/reset.yaml -> arch/flows/identity/password.reset.yaml", res.stdout)
        self.assertNotIn("kimliği değişen", res.stdout)
        self.assertEqual((p.root / "arch/flows/identity/password.reset.yaml").read_text(), body)
        self.assertFalse((p.root / "arch/flows/identity/password").exists())
        self.assertEqual(json.loads((p.root / "arch/baseline.json").read_text()),
                         [["F8", "arch/flows/identity/password.reset.yaml#request", "x"]])
        self.assertIsNotNone(p.project().flow("identity.password.reset.request"))
        self.assertEqual(p.cli("flows-migrate").stdout.strip(), "flows-migrate: eski düzende akış dosyası yok")

    def test_flows_migrate_keeps_an_approved_card_fresh(self):
        p = Identity()
        p.write("arch/flows/identity/password/reset.yaml", "request:\n  entry: POST /x\n")
        before = lay.archfacts().package_hash(p.project(), "features/identity")
        self.assertEqual(p.cli("flows-migrate").returncode, 0)
        self.assertEqual(lay.archfacts().package_hash(p.project(), "features/identity"), before)

    def test_flow_view_survives_bad_specs_and_names_every_reading(self):
        p = Identity()
        p.write("arch/flows/identity/bad.yaml", "a:\n  steps: 7\n  outcomes: [x]\nb: text\nc:\n  outcomes:\n    null: {test: t}\n")
        for ident in ("identity.bad.a", "identity.bad.b", "identity.bad.c"):
            res = p.cli("flow", ident)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("tanım geçersiz", res.stdout)
        p.write("arch/flows/identity/login.yaml", "x:\n  entry: POST /y\n")    # dosya adı = başka akışın adı
        res = p.cli("flow", "login")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("identity.identity.login", res.stderr)
        self.assertIn("identity.login.x", res.stderr)
        self.assertIn("anchor features/identity", p.cli("flow", "identity").stderr)

    def test_audit_measures_the_map_and_links_tests_that_exist(self):
        p = Identity()
        res = p.cli("audit")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("test bağı   6/6 dal bir teste bağlı (%100)", res.stdout)
        self.assertIn("niyet=kod   3/3 akış kodla aynı", res.stdout)
        self.assertIn("tam         3/3 akış eksiksiz", res.stdout)
        p.edit(FLOWS, "test: test_register_email_taken", "test: eksik")      # test var, bağı kopmuş
        p.edit(FLOWS, "test: test_logout_unknown_token", "test: eksik")      # test hata kodunu söylemiyor: bağlanamaz
        p.edit(FLOWS, "test: test_login_ok", "test: test_logout_unknown_token")   # bağlı test login'i hiç anmıyor
        out = p.cli("audit", "identity", "--details").stdout
        self.assertIn("bağsız 2 dal: 1 dalı sınayan test var (bağlanmamış), 0 dalda birden çok aday, 1 dal gerçekten testsiz", out)
        self.assertIn("bağlanabilir  identity.identity.register taken: test_register_email_taken  "
                      "tests/unit/features/identity/test_service.py:24", out)
        self.assertIn("testsiz       identity.identity.logout unknown", out)
        self.assertIn("şüpheli       identity.identity.login ok: test_logout_unknown_token", out)
        tam = next(ln for ln in p.cli("audit").stdout.splitlines() if ln.startswith("  tam"))
        ver = p.cli("verify").stdout.strip().splitlines()[-1]             # iki komut aynı sayıyı söyler
        self.assertEqual(tam.split()[1], ver.split()[1])
        self.assertIn("1/3", tam)
        res = p.cli("audit", "--write-tests")
        self.assertIn("1 dal testine bağlandı", res.stdout)
        text = (p.root / FLOWS).read_text()
        self.assertIn("taken: {error: email_taken, test: test_register_email_taken}", text)
        self.assertIn("unknown: {error: no_session, test: eksik}", text)    # kanıtsız bağ yazılmaz

    def test_audit_does_not_guess_ok_tests_or_crash(self):
        p = Identity()
        tests = "tests/unit/features/identity/test_service.py"
        p.edit(tests, "def test_logout_ok():", "def _was_logout_ok():")       # ok testi yok
        p.edit(FLOWS, "test: test_logout_ok", "test: eksik")
        out = p.cli("audit", "--details").stdout
        self.assertIn("testsiz       identity.identity.logout ok", out)    # hata testi (raises) ok dalına aday değil
        p.write("tests/unit/interface/test_routes.py",
                'URL = "/v1/auth/login"\n\ndef test_login_route(client, uid):\n    client.post(URL)\n\n'
                'def test_register_route(client, uid):\n    client.post(f"/v1/auth/register?u={uid}")\n')
        p.edit(FLOWS, "test: test_login_ok", "test: test_login_route")
        p.edit(FLOWS, "test: test_register_ok", "test: test_register_route")
        out = p.cli("audit", "--details").stdout
        self.assertNotIn("şüpheli", out)                                      # modül sabiti ve f-string uç yolu sayılır
        p.edit(FLOWS, "error: no_session", "error: 42")
        self.assertEqual(p.cli("audit").returncode, 0)
        res = p.cli("audit", "nosuch")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("envanterde yok", res.stderr)

    def test_same_test_name_elsewhere_does_not_steal_the_branch(self):
        p = Identity()
        own = "tests/unit/features/identity/test_service.py"
        p.write("tests/unit/aaa/__init__.py", "")
        p.write("tests/unit/aaa/test_dup.py", "def test_register_ok():\n    assert True\n")   # sırada önce gelir
        proj = p.project()
        flow = proj.flow("identity.identity.register")
        self.assertEqual(proj.test_hit(flow, "test_register_ok")[0], own)
        rows = {label: detail for label, _, detail in proj.evaluate(flow)}
        self.assertIn(own, rows["dal ok"])
        self.assertNotIn("aynı adlı", rows["dal ok"])
        self.assertIn(own, p.cli("flow", "identity.identity.register", "--part", "outcomes").stdout)
        self.assertNotIn("belirsiz", p.cli("audit").stdout)
        p.write("tests/unit/features/identity/test_more.py", "def test_register_ok():\n    assert True\n")   # eşit yakınlık
        proj = p.project()
        rows = {label: detail for label, _, detail in proj.evaluate(proj.flow("identity.identity.register"))}
        self.assertIn("+1 aynı adlı; hepsi koşulur", rows["dal ok"])
        self.assertIn("belirsiz bağ: 1", p.cli("audit").stdout)
        (p.root / "tests/unit/features/identity/test_more.py").unlink()
        p.write("tests/smoke/features/identity/test_live.py", "def test_register_ok():\n    assert True\n")   # canlı grup
        proj = p.project()
        self.assertEqual([h[0] for h in proj.test_hits(proj.flow("identity.identity.register"), "test_register_ok")], [own])
        p.write("arch/flows/identity/password.reset.yaml", "go:\n  entry: cli go\n  service: S.go\n"
                "  outcomes:\n    ok: {test: test_go}\n")
        p.write("tests/unit/features/identity/password/test_a.py", "def test_go():\n    pass\n")
        p.write("tests/unit/features/identity/password/reset/test_b.py", "def test_go():\n    pass\n")
        proj = p.project()                                                  # noktalı kavram: kendi klasörü önce
        self.assertEqual(proj.test_hit(proj.flow("identity.password.reset.go"), "test_go")[0],
                         "tests/unit/features/identity/password/reset/test_b.py")

    def test_flows_migrate_refuses_to_overwrite_a_dotted_file(self):
        p = Identity()
        p.write("arch/flows/identity/password/reset.yaml", "request:\n  entry: POST /x\n")
        p.write("arch/flows/identity/password.reset.yaml", "other:\n  entry: POST /y\n")
        res = p.cli("flows-migrate")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("hiçbir şey yazılmadı", res.stderr)
        self.assertTrue((p.root / "arch/flows/identity/password/reset.yaml").exists())

    def test_duplicate_ids_and_bad_segments_are_errors(self):
        p = Identity()
        p.write("arch/flows/identity/Bad.x.yaml", "k:\n  entry: POST /x\n")
        got = {m for r, _, m in lay.check(p.root)[0] if r == "F0"}
        self.assertTrue(any("Bad" in m and "küçük harf" in m for m in got), got)

    def test_planned_package_is_a_guess_until_scaffolded(self):
        p = Identity()
        man = "arch/architecture.yaml"
        p.edit(man, "owns:", "planned:\n  infra: [mail]\n  features: [calendar]\nowns:")
        p.edit(man, "  identity: [users, sessions]", "  identity: [users, sessions]\n  calendar: [slots]")
        self.assertEqual(lay.check(p.root), ([], []))                 # kodsuz planlı paket ne hata ne uyarı
        out = p.cli("anchor").stdout
        self.assertIn("infra/mail", out)
        self.assertIn("(planlı: kodu yok)", out)
        self.assertIn("veri: slots", out)
        p.write("src/app/infra/mail/client.py", "x = 1\n")            # elle açılamaz
        self.assertTrue(any("planlı paket" in m for r, _, m in lay.check(p.root)[0] if r == "A1"))
        (p.root / "src/app/infra/mail/client.py").unlink()
        (p.root / "src/app/infra/mail").rmdir()
        lay.scaffold(p.root, "infra", "mail", "client", "last")       # scaffold envantere taşır
        cfg = lay.load(p.root)
        self.assertIn("mail", cfg.inventory["infra"])
        self.assertEqual(cfg.planned["infra"], [])
        self.assertEqual(cfg.planned["features"], ["calendar"])
        p.edit(man, "  infra: []", "  infra: [store]")               # iki yerde birden olamaz
        with self.assertRaises(lay.LayoutError):
            lay.load(p.root)

    def test_ownership_draft_marks_sensitive_packages(self):
        p = Identity()
        made = lay.write_ownership(p.root)
        self.assertEqual(made[:2], [".claude/ownership.yaml", ".claude/rules/project.md"])
        own = lay.NIGHTSHIFT.parse_yaml((p.root / ".claude/ownership.yaml").read_text())
        hit = lambda path: lay.NIGHTSHIFT.areas_of(own["areas"], path)
        self.assertEqual(hit("src/app/features/identity/service.py"), ["sensitive"])   # kimlik: inceleme + onay
        self.assertEqual(hit("src/app/infra/store/client.py"), ["sensitive"])           # veri modeli
        self.assertEqual(hit("src/app/interface/api/app.py"), ["code"])
        self.assertEqual(hit("arch/flows/identity/identity.yaml"), ["arch"])
        self.assertEqual(hit("README.md"), ["docs"])
        self.assertEqual(own["areas"]["sensitive"]["risk"], "C3")
        self.assertTrue(own["risk"]["C3"]["approval"])
        self.assertIn("nightshift layout check", (p.root / ".claude/rules/project.md").read_text())
        with self.assertRaises(lay.LayoutError):                                        # var olanın üstüne yazmaz
            lay.write_ownership(p.root)

    def test_ownership_draft_gives_side_folder_its_own_gated_area(self):
        p = Identity()
        (p.root / "web").mkdir()
        (p.root / "web" / "package.json").write_text('{"scripts": {"test": "vitest run", "lint": "oxlint"}}')
        (p.root / "web" / "Dockerfile.prod").write_text("FROM node\n")
        (p.root / "tools").mkdir()                                                       # package.json yok: alan olmaz
        own = lay.NIGHTSHIFT.parse_yaml(lay.ownership_draft(p.root)[0])
        hit = lambda path: lay.NIGHTSHIFT.areas_of(own["areas"], path)
        self.assertEqual(own["areas"]["web"]["test"], ["cd web && npm test"])
        self.assertEqual(own["areas"]["web"]["lint"], ["cd web && npm run lint"])
        self.assertEqual(hit("web/src/App.tsx"), ["web"])
        self.assertIn("deploy", hit("web/Dockerfile.prod"))
        self.assertNotIn("tools", own["areas"])

    def test_ownership_draft_for_frontend_gates_the_source_tree_without_report_flags(self):
        import subprocess, tempfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            made = lay.init(root, "frontend", None, None)
            self.assertTrue(any("package.json, tsconfig.json yok" in m for m in made))
            own = lay.NIGHTSHIFT.parse_yaml(lay.ownership_draft(root)[0])
            test = own["areas"]["code"]["test"][0]
            self.assertNotIn("{report}", test)
            self.assertNotIn("--reporter", test)
            self.assertTrue(test.endswith(" src"), test)

    def test_derived_refresh_commits_in_a_project_without_package_cards(self):
        import subprocess, tempfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            run = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True).stdout
            run("init", "-q")
            run("config", "user.email", "t@t")
            run("config", "user.name", "t")
            lay.init(root, "frontend", None, None)
            run("add", "-A")
            run("commit", "-qm", "init")
            msg = lay.NIGHTSHIFT.refresh_derived(lay.NIGHTSHIFT.Project(root), {"id": "W-0001"})   # arch/packages yok (frontend)
            self.assertIn("commit'lendi", msg or "yenilenecek dosya yok")
            if msg:
                self.assertEqual(run("status", "--porcelain").strip(), "")

    def test_close_merge_refreshes_derived_files_in_their_own_commit(self):
        p = Identity()
        lay.write_ownership(p.root)
        p.commit("own")
        env = {**ENV, "CLAUDE_PROJECT_DIR": str(p.root)}
        run = lambda *a, cwd=None: subprocess.run([*NIGHTSHIFT, *a], cwd=cwd or p.root, env=env, capture_output=True, text=True)
        self.assertEqual(run("open", "--title", "satır", "--file", "src/app/lib/passwords/hashing.py").returncode, 0)
        wt = p.root.parent / "id-wt" / "W-0001"
        with open(wt / "src/app/lib/passwords/hashing.py", "a") as fh:
            fh.write("\n\ndef _extra(value: str) -> str:\n    return value.strip()\n")
        subprocess.run(["git", "commit", "-qam", "fix(lib/passwords): x [W-0001]"], cwd=wt, env=ENV, check=True)
        run("report", "W-0001", "--role", "tester", "--gate", "lint=pass", "--gate", "test=pass")
        run("report", "W-0001", "--role", "reviewer", "--verdict", "uygun")
        run("approve", "W-0001")
        res = run("close", "W-0001", "--merge", "--remove-worktree")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("türetilen dosyalar yenilendi", res.stdout, res.stdout)
        self.assertNotIn("commit'lenemedi", res.stdout, res.stdout)
        log = p.git("log", "--format=%s", "-3").splitlines()
        self.assertEqual(log[0], "chore(arch): türetilen dosyaları yenile [W-0001]")
        self.assertTrue(log[1].startswith("chore(merge):"))
        self.assertEqual(p.git("status", "--porcelain", "--", "arch").strip(), "")

    def test_step_sentence_keeps_the_whole_first_paragraph(self):
        import ast
        am = lay.archmap()
        fn = ast.parse('def f():\n    """Hız kuralı: aşıldıysa `limited`, kural Redis\'e ulaşamadıysa\n    `unavailable`.\n\n    Ayrıntı."""\n').body[0]
        self.assertEqual(am._doc(fn), "Hız kuralı: aşıldıysa `limited`, kural Redis'e ulaşamadıysa `unavailable`.")
        long = ast.parse('def g():\n    """' + "kelime " * 60 + '"""\n').body[0]
        self.assertTrue(am._doc(long).endswith("kelime…"))

    def test_file_of_an_accepted_old_violation_stays_editable(self):
        p = Identity()
        p.write("src/app/infra/store/odd/legacy.py", "X = 1\n")
        old, new = p.root / "src/app/infra/store/odd/legacy.py", p.root / "src/app/infra/store/odd/fresh.py"
        self.assertTrue(lay.path_problems(p.root, old))
        lay.baseline(p.root, accept_growth=True)
        self.assertEqual(lay.path_problems(p.root, old), [])          # tabanda: düzenlenebilir
        self.assertTrue(lay.path_problems(p.root, new))               # aynı yere yeni dosya yine kapalı

    def test_baseline_key_ignores_inventory_lists(self):
        msg = "işleyici dosyası bir feature adı taşımalı (envanter: a, b)"
        grown = "işleyici dosyası bir feature adı taşımalı (envanter: a, b, c)"
        self.assertEqual(lay.norm(("S1", "x.py", msg)), lay.norm(("S1", "x.py", grown)))
        self.assertEqual(lay.norm(("A1", "x.py", "kökte yalnız a.py olabilir")), lay.norm(("A1", "x.py", "kökte yalnız a.py, b.py olabilir")))
        self.assertNotEqual(lay.norm(("S1", "x.py", msg)), lay.norm(("S1", "y.py", msg)))

    def test_test_command_comes_from_the_project_and_a_missing_one_is_named(self):
        p = Identity()
        self.assertRegex(lay.test_command(p.root, "src/app"), r"^python3? -m pytest -q \{ids\}$")   # kilit yok: düz pytest
        (p.root / "src" / "uv.lock").write_text("")                                                   # monorepo: araç alt klasörde
        self.assertEqual(lay.test_command(p.root, "src/app"), "uv run --project src pytest -q {ids}")
        (p.root / "src" / "uv.lock").unlink()
        (p.root / "uv.lock").write_text("")
        self.assertEqual(lay.test_command(p.root, "src/app"), "uv run pytest -q {ids}")
        (p.root / "uv.lock").unlink()
        (p.root / "poetry.lock").write_text("")
        self.assertEqual(lay.test_command(p.root, "src/app"), "poetry run pytest -q {ids}")
        (p.root / "poetry.lock").unlink()
        # olmayan program: testler "kaldı" diye görünmez, komutun kendisi söylenir
        p.edit("arch/architecture.yaml", 'run: "python -m pytest -q {ids}"', 'run: "yok-boyle-program -q {ids}"')
        res = p.cli("verify", "identity.identity.logout", "--run")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("test komutu çalışmıyor: 'yok-boyle-program'", res.stdout + res.stderr)
        self.assertIn("tests.run", res.stdout + res.stderr)
        lay.check_test_command(lay.load(p.root), "PYTHONPATH=src sh -c true {ids}")                    # ortam değişkeni ve kabuk atlanır

    def test_flow_intent_is_optional_and_checked(self):
        p = Identity()
        p.edit(FLOWS, "register:\n", "register:\n  intent: {problem: \"hesap açmak\", who: \"yeni kullanıcı\", success: \"kayıt tamamlanır\"}\n")
        self.assertEqual(lay.check(p.root)[0], [])
        self.assertTrue(all(ok is not False for ok, _ in p.verify("identity.identity.register").values()))
        p.edit(FLOWS, "who: \"yeni kullanıcı\"", "owner: \"biri\"")
        self.assertTrue(any("intent yalnız" in m for r, _, m in lay.check(p.root)[0] if r == "F0"))

    def test_silent_branch_returns_without_error(self):
        p = Identity()
        p.edit(FLOWS, "    taken: {error: email_taken, test: test_register_email_taken}",
               "    taken: {error: email_taken, test: test_register_email_taken}\n    quiet: {returns: UserOut, test: test_register_ok}")
        self.assertEqual(lay.check(p.root)[0], [])
        self.assertTrue(all(ok is not False for ok, _ in p.verify("identity.identity.register").values()))

    def test_flow_writes_and_steps_respect_ownership(self):
        p = Identity()
        p.edit("arch/architecture.yaml", "  identity: [users, sessions]", "  identity: [users]\n  shared: [sessions]")
        self.assertEqual(p.rules(), set())  # shared veri herkesin
        p.edit("arch/architecture.yaml", "  shared: [sessions]", "  shared: []")
        msgs = {m for r, _, m in lay.check(p.root)[0]}
        self.assertTrue(any("'sessions' bu feature'ın verisi değil" in m for m in msgs))
        self.assertTrue(any("'sessions' hiçbir feature'a ait değil" in m for m in msgs))


class RealWorld(unittest.TestCase):
    def test_class_name_import_is_not_a_submodule_on_case_insensitive_fs(self):
        p = Identity()
        p.write("src/app/lib/passwords/hasher/__init__.py", "")
        p.edit("src/app/lib/passwords/hashing.py", "import hashlib", "import hashlib\n\n\nclass Hasher:\n    pass")
        p.edit("src/app/lib/passwords/__init__.py", "from .hashing import hash_password, verify_password",
               "from .hashing import Hasher, hash_password, verify_password")
        p.edit(SERVICE, "from app.lib.passwords import hash_password, verify_password",
               "from app.lib.passwords import Hasher, hash_password, verify_password")
        cfg = lay.load(p.root)
        targets = {m for _, m in lay.py_imports(cfg, "features/identity/service.py", (p.root / SERVICE).read_text())}
        self.assertIn("lib/passwords", targets)
        self.assertNotIn("lib/passwords/Hasher", targets)

    def test_nested_route_file_may_be_named_auth(self):
        p = Identity()
        p.write("src/app/interface/api/routes/admin/__init__.py", "")
        p.write("src/app/interface/api/routes/admin/auth.py", "X = 1\n")
        self.assertNotIn("A2", p.rules())


class Ownership(unittest.TestCase):
    def test_other_feature_cannot_touch_my_data(self):
        p = Identity()
        lay.scaffold(p.root, "features", "billing", None, "first")
        p.edit("src/app/features/billing/__init__.py", lay.PURPOSE, "Faturalama.")
        p.write("src/app/features/billing/service.py", "from app.infra.store import UsersRepo\n\n\nclass BillingService:\n    pass\n")
        errors = [e for e in lay.check(p.root)[0] if e[0] == "O1"]
        self.assertEqual(len(errors), 1)
        self.assertIn("identity feature'ının verisi", errors[0][2])

    def test_data_needs_single_owner(self):
        p = Identity()
        p.edit("arch/architecture.yaml", "  identity: [users, sessions]", "  identity: [users, sessions]\n  shared: [users]")
        with self.assertRaises(lay.LayoutError):
            lay.load(p.root)


class Packages(unittest.TestCase):
    def test_package_init_needs_purpose_and_surface(self):
        p = Identity()
        p.write("src/app/lib/passwords/__init__.py", "from .hashing import hash_password\n")
        self.assertEqual(p.rules(), {"D1", "D2"})

    def test_no_single_file_packages_in_any_package_layer(self):
        p = Identity()
        p.write("src/app/lib/clock.py", "X = 1\n")
        self.assertIn("A3", p.rules())

    def test_shifted_lines_are_not_drift_but_changed_code_is(self):
        p = Identity()
        drift = lambda: {path for r, path, _ in lay.check(p.root)[1] if r == "AR"}
        self.assertEqual(drift(), set())
        p.edit(SERVICE, "from app.infra.store", "# yukarıya eklenen satır\n\nfrom app.infra.store")
        self.assertEqual(drift(), set())                                   # yalnız satırlar kaydı
        p.edit(SERVICE, "async def logout(self, token: str)", "async def logout(self, token: str, everywhere: bool = False)")
        self.assertIn("arch/packages/features.identity.yaml", drift())     # imza değişti: kart eskidi


class Greenfield(unittest.TestCase):
    def test_plan_builds_from_intent_in_order(self):
        p = Identity()
        lay.scaffold(p.root, "features", "billing", None, "first")
        p.edit("src/app/features/billing/__init__.py", lay.PURPOSE, "Faturalama.")
        p.edit("arch/architecture.yaml", "  identity: [users, sessions]", "  identity: [users, sessions]\n  billing: [invoices]")
        p.write("arch/flows/billing/billing.yaml",
                "charge:\n  entry: POST /v1/billing/charge\n  service: BillingService.charge\n  steps:\n"
                "    - {do: kullanıcı, uses: features/identity}\n    - {do: fatura, uses: 'infra/store:invoices'}\n"
                "  outcomes:\n    ok: {writes: [invoices], test: test_charge_ok}\n    no_user: {error: user_missing, test: test_charge_no_user}\n")
        self.assertEqual(lay.check(p.root)[0], [])  # kod yokken çelişki yok
        kinds = [k for _, k, _, _ in lay.archmap().plan(p.project(), "billing")]
        self.assertEqual(kinds, ["infra", "servis", "servis", "giriş", "giriş", "test", "test"])  # giriş: rota + STATUS satırı
        self.assertEqual(p.cli("verify", "billing").returncode, 1)


class Impact(unittest.TestCase):
    def test_surface_change_reaches_dependent_flows(self):
        p = Identity()
        p.edit("src/app/lib/passwords/hashing.py", "def verify_password(password: str, digest: str) -> bool:",
               "def verify_password(password: str, digest: str, pepper: str = '') -> bool:")
        res = lay.archmap().impact(p.project(), ["src/app/lib/passwords/hashing.py"], "HEAD")
        self.assertEqual(res["surface_changed"], ["lib/passwords"])
        self.assertIn("features/identity", res["affected"])
        self.assertIn("identity.identity.login", res["flows"])
        self.assertIn("tests/unit/features/identity", res["tests"])

    def test_internal_change_stays_local(self):
        p = Identity()
        p.edit("src/app/lib/passwords/hashing.py", "    return hashlib.sha256(password.encode()).hexdigest()",
               "    data = password.encode()\n    return hashlib.sha256(data).hexdigest()")
        res = lay.archmap().impact(p.project(), ["src/app/lib/passwords/hashing.py"], "HEAD")
        self.assertEqual(res["surface_changed"], [])
        self.assertEqual(res["affected"], ["lib/passwords"])


class Baseline(unittest.TestCase):
    def test_baseline_hides_old_and_only_shrinks(self):
        p = Identity()
        p.write("src/app/lib/passwords/__init__.py", "from .hashing import hash_password\n")
        self.assertIn("baseline", lay.baseline(p.root, False) + "baseline")
        self.assertEqual(lay.check(p.root)[0], [])
        p.write("src/app/infra/store/__init__.py", "from .client import StoreClient\n")
        self.assertEqual(p.rules(), {"D1", "D2"})
        with self.assertRaises(lay.LayoutError):
            lay.baseline(p.root, False)
        p.write("src/app/lib/passwords/__init__.py", '"""x."""\nfrom .hashing import hash_password\n\n__all__ = ["hash_password"]\n')
        warns = lay.check(p.root)[1]
        self.assertTrue(any(r == "BL" for r, _, _ in warns))


class Concepts(unittest.TestCase):
    """Kavram haritası, servis döngüsü (CY), kod satırı sayımı ve taban listesinin görünürlüğü."""

    def setUp(self):
        self.p = Identity()
        f = "src/app/features/identity"
        for c in ("alpha", "beta", "gamma"):
            self.p.write(f"{f}/{c}/__init__.py", f'"""{c}."""\n')
        self.p.write(f"{f}/alpha/service.py", "from ..beta.service import B\n\n\nclass A:\n    def run(self) -> None:\n        B()\n")
        self.p.write(f"{f}/beta/service.py", "from ..alpha.service import A\n\n\nclass B:\n    def run(self) -> None:\n        A()\n")
        self.p.write(f"{f}/gamma/service.py", "from ..beta.service import B\n\n\nclass G:\n    pass\n")
        self.p.write(f"{f}/gamma/sub/__init__.py", '"""sub."""\n')
        self.p.write(f"{f}/gamma/sub/runner.py", "x = 1\n")
        self.p.write(f"{f}/gamma/sub/service.py", "from ...beta.service import B\n")

    def test_cycle_is_warned_and_shown_in_map(self):
        am = lay.archmap()
        idx = self.p.project().idx
        self.assertEqual(am.service_cycles(idx, "identity"),
                         [["features/identity/alpha/service.py", "features/identity/beta/service.py", "features/identity/alpha/service.py"]])
        warns = [m for r, _, m in lay.check(self.p.root)[1] if r == "CY"]
        self.assertEqual(warns, ["servis döngüsü: alpha/service.py → beta/service.py → alpha/service.py; bağımlılık tek yönde olmalı (uyarı)"])
        cmap = am.concept_map(idx, "identity")
        self.assertEqual(cmap["cycles"], [["alpha", "beta"]])
        self.assertEqual(cmap["levels"], [["alpha", "beta"], ["gamma"]])
        self.assertEqual(cmap["items"]["gamma"]["subs"], {"sub": ["schedule"]})

    def test_map_levels_are_ordered_and_deterministic(self):
        self.p.write("src/app/features/identity/alpha/service.py", "class A:\n    pass\n")
        am = lay.archmap()
        cmap = am.concept_map(self.p.project().idx, "identity")
        self.assertEqual(cmap["cycles"], [])
        self.assertEqual(cmap["levels"], [["alpha"], ["beta"], ["gamma"]])
        self.assertEqual(cmap["items"]["alpha"]["classes"], {"A": 2})
        self.assertFalse(any(r == "CY" for r, _, _ in lay.check(self.p.root)[1]))
        out = self.p.cli("anchor", "features/identity").stdout
        self.assertIn("3 kavram", out)
        self.assertIn(" 2  gamma (1 alt)", out)
        self.assertIn("nightshift layout anchor features/identity --files", out)
        self.assertNotIn("alpha/service.py", out)
        self.assertIn("alpha/service.py", self.p.cli("anchor", "features/identity", "--files").stdout)

    def test_card_carries_map_and_line_counts_do_not_drift(self):
        lay_facts = self.p.cli("facts")
        self.assertEqual(lay_facts.returncode, 0, lay_facts.stdout + lay_facts.stderr)
        card = (self.p.root / "arch/packages/features.identity.yaml").read_text()
        self.assertIn("  levels: [[alpha, beta], [gamma]]", card)
        self.assertIn("    gamma: {lines: 3, classes: {G: 2}, subs: {sub: [schedule]}}", card)
        drifted = lambda: [m for r, path, m in lay.check(self.p.root)[1] if r == "AR" and "identity" in path]
        self.assertEqual(drifted(), [])
        self.p.write("src/app/features/identity/gamma/service.py", "from ..beta.service import B\n\n\nclass G:\n    x = 1\n    y = 2\n")
        self.assertEqual(drifted(), [])   # yalnız satır sayısı değişti
        self.p.write("src/app/features/identity/gamma/service.py", "class G:\n    pass\n")
        self.p.write("src/app/features/identity/gamma/sub/service.py", "x = 1\n")
        self.assertTrue(drifted())        # kavram sırası değişti (gamma artık beta'ya bağlı değil)

    def test_type_only_import_is_not_a_cycle_and_reexport_edge_is_kept(self):
        f = "src/app/features/identity"
        self.p.write(f"{f}/beta/service.py", "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from ..alpha.service import A\n\n\nclass B:\n    pass\n")
        am = lay.archmap()
        self.assertEqual(am.service_cycles(self.p.project().idx, "identity"), [])
        # beta/service yalnız alpha/schema'dan aldığı adı dışa açıyor; gamma onu beta/service'ten alır: beta/service yine yüklenir
        self.p.write(f"{f}/alpha/schema.py", "class AIn:\n    pass\n")
        self.p.write(f"{f}/beta/service.py", "from ..alpha.schema import AIn\nfrom ..gamma.service import G\n")
        self.p.write(f"{f}/gamma/service.py", "from ..beta.service import AIn\n\n\nclass G:\n    pass\n")
        self.p.write(f"{f}/alpha/service.py", "class A:\n    pass\n")
        cycles = am.service_cycles(self.p.project().idx, "identity")
        self.assertEqual([c[:2] for c in cycles], [["features/identity/beta/service.py", "features/identity/gamma/service.py"]])

    def test_three_sibling_cycle_and_reordered_longest_do_not_drift(self):
        f = "src/app/features/identity"
        self.p.write(f"{f}/alpha/service.py", "from ..gamma.service import G\n\n\nclass A:\n    def a(self):\n        return 1\n\n    def b(self):\n        return 2\n")
        self.p.write(f"{f}/beta/service.py", "from ..alpha.service import A\n")
        self.p.write(f"{f}/gamma/service.py", "from ..beta.service import B\n\n\nclass G:\n    pass\n")
        cyc = lay.archmap().service_cycles(self.p.project().idx, "identity")
        self.assertEqual(len(cyc), 1)
        self.assertEqual(len(cyc[0]), 4)   # alpha → gamma → beta → alpha
        self.p.cli("facts")
        drifted = lambda: [m for r, path, m in lay.check(self.p.root)[1] if r == "AR" and "identity" in path]
        self.assertEqual(drifted(), [])
        self.p.write(f"{f}/alpha/service.py", "from ..gamma.service import G\n\n\nclass A:\n    def a(self):\n        return 1\n\n    def b(self):\n        x = 1\n        y = 2\n        return x + y\n")
        self.assertEqual(drifted(), [])   # en uzun metot sırası değişti, yalnız satır

    def test_code_lines_skip_docstrings_comments_and_blanks(self):
        am = lay.archmap()
        text = '"""Modül.\n\nUzun açıklama.\n"""\n# yorum\n\nclass A:\n    """Sınıf."""\n\n    def f(self):\n        return 1  # satır içi\n'
        self.assertEqual(am.code_lines(text), 3)

    def test_summary_and_list_show_baseline(self):
        p = Identity()
        p.write("src/app/lib/passwords/__init__.py", "from .hashing import hash_password\n")
        lay.baseline(p.root, False)
        out = p.cli("check").stdout
        self.assertIn("· tabanda 2 eski hata (nightshift layout baseline --list)", out)
        listed = p.cli("baseline", "--list").stdout
        self.assertIn("arch/baseline.json: 2 eski hata", listed)
        self.assertIn("lib/passwords", listed)
        self.assertIn("kayıtlar:", p.cli("baseline", "--list", "--details").stdout)
        p.write("src/app/lib/passwords/__init__.py", '"""x."""\nfrom .hashing import hash_password\n\n__all__ = ["hash_password"]\n')
        self.assertNotIn("tabanda", p.cli("check").stdout)   # düzelen eski hata sayılmaz
        self.assertNotIn("tabanda", Identity().cli("check").stdout)


class RunTests(unittest.TestCase):
    def test_verify_run_uses_manifest_command(self):
        p = Identity()
        runner = p.root / "fake_runner.py"
        runner.write_text("import sys\nsys.exit(1 if any('unknown' in a for a in sys.argv) else 0)\n")
        p.edit("arch/architecture.yaml", 'run: "python -m pytest -q {ids}"', f'run: "{sys.executable} fake_runner.py {{ids}}"')
        rows = p.verify("identity.identity.logout", run=f"{sys.executable} fake_runner.py {{ids}}")
        self.assertEqual(rows["dal ok"][0], True)
        self.assertEqual(rows["dal unknown"][0], False)
        res = p.cli("verify", "identity.identity.register", "--run", "--all")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("geçti", res.stdout)


class NightshiftIntegration(unittest.TestCase):
    def test_guard_bash_layout_subcommands(self):
        sys.path.insert(0, str(PKG / "scripts"))
        import guard_bash  # noqa: PLC0415
        for role, cmd, allowed in (("tester", "nightshift layout verify identity --run", True),
                                   ("reviewer", "nightshift layout impact --base HEAD", True),
                                   ("tester", "nightshift layout baseline", False),
                                   ("reviewer", "nightshift layout scaffold lib x", False),
                                   ("writer", "nightshift layout scaffold lib x", True),
                                   ("writer", "nightshift layout baseline --accept-growth", False),
                                   ("writer", "nightshift layout init backend", False),
                                   ("tester", "nightshift layout api features/identity", True),
                                   ("reviewer", "nightshift layout find IdentityService.login", True),
                                   ("writer", "nightshift layout errors identity", True),
                                   ("reviewer", "nightshift layout system --resource db", True),
                                   ("reviewer", "nightshift layout flow identity.identity.login --part outcomes", True),
                                   ("tester", "nightshift layout flow login", True),
                                   ("reviewer", "nightshift layout audit billing --details", True),
                                   ("writer", "nightshift layout audit --write-tests", False)):
            if allowed:
                guard_bash.check_segment(cmd, set(), role)
            else:
                with self.assertRaises(guard_bash.Deny, msg=f"{role}: {cmd}"):
                    guard_bash.check_segment(cmd, set(), role)

    def test_job_gate_checks_flows_and_flags_contract_changes(self):
        p = Identity()
        base = p.git("rev-parse", "HEAD").strip()
        self.assertEqual(lay.job_gate(p.root, ["identity.identity.login"], base), ([], []))
        problems, _ = lay.job_gate(p.root, ["identity.identity.nope"], base)
        self.assertEqual(problems, ["akış yok: identity.identity.nope (arch/flows/<feature>/<kavram>.yaml)"])
        p.edit(FLOWS, "    bad: {error: bad_credentials, test: test_login_bad_password}\n", "")
        p.edit(TEST, "        run(svc.login(CredentialsIn(\"a@x.io\", \"nope\")))", "        run(svc.login(CredentialsIn(\"a@x.io\", \"nope!\")))")
        p.commit("change")
        problems, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)
        self.assertTrue(any("niyette yok: bad_credentials" in x for x in problems))
        self.assertTrue(any("akış niyeti değişti" in r and "login" in r for r in reasons))   # dal silindi
        self.assertTrue(any("akış testi değişti" in r and "test_login_bad_password" in r for r in reasons))
        _, strict = lay.job_gate(p.root, ["identity.identity.login"], base, strict=True)
        self.assertTrue(any("akış sözleşmesi değişti" in r for r in strict))

    def test_placeholder_test_binding_counts_as_unbound(self):
        af = lay.archfacts()
        flow = lambda t, extra="": {"entry": "POST /x", "outcomes": {"ok": {"test": t}, "bad": {"error": "e" + extra}}}
        self.assertEqual(af.rebound_tests(flow("eksik"), flow("test_a")), [])                  # eksik → test: bağlama
        self.assertEqual(af.rebound_tests(flow("TODO"), flow("test_a")), [])
        self.assertEqual(af.rebound_tests(flow("test_a"), flow("eksik")), ["ok: test_a → boş"])
        self.assertTrue(af.bound_only(flow("eksik"), flow("test_a")))
        self.assertFalse(af.bound_only(flow("eksik"), flow("test_a", "2")))                     # başka alan da değişti
        self.assertFalse(af.bound_only(flow("test_a"), flow("test_b")))
        self.assertTrue(af.tests_only(flow("test_a"), flow("test_b")))
        self.assertFalse(af.tests_only(flow("test_a"), flow("test_b", "2")))                    # bağ + başka alan

    def test_rebinding_a_branch_to_another_test_needs_approval_filling_an_empty_one_does_not(self):
        p = Identity()
        p.edit(FLOWS, "    bad: {error: bad_credentials, test: test_login_bad_password}", "    bad: {error: bad_credentials}")
        p.commit("boş bağ")
        base = p.git("rev-parse", "HEAD").strip()
        p.edit(FLOWS, "    bad: {error: bad_credentials}", "    bad: {error: bad_credentials, test: test_login_bad_password}")
        self.assertEqual(lay.job_gate(p.root, ["identity.identity.login"], base)[1], [])          # boş dalı teste bağlamak açıklamadır
        self.assertIn("login: yalnız açıklama", p.cli("flow-diff").stdout)
        p.commit("bağ")
        base = p.git("rev-parse", "HEAD").strip()
        p.edit(FLOWS, "    bad: {error: bad_credentials, test: test_login_bad_password}", "    bad: {error: bad_credentials, test: test_login_ok}")
        _, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)
        self.assertEqual(reasons, [f"akış testi bağı değişti: {FLOWS}::login (identity.identity.login)"])
        res = p.cli("flow-diff")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("login: test bağı değişti (bad: test_login_bad_password → test_login_ok)", res.stdout)

    def test_breaking_schema_change_needs_approval_additive_does_not(self):
        p = Identity()
        base = p.git("rev-parse", "HEAD").strip()
        schema = "src/app/features/identity/schema.py"
        p.edit(schema, "class UserOut:\n    id: str\n    email: str\n", "class UserOut:\n    id: str\n    email: str\n    name: str = \"\"\n")
        p.edit(schema, "    password: str\n", "    password: str\n    remember: bool = False\n")
        p.commit("ekleme")
        _, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)
        self.assertEqual([r for r in reasons if "API" in r], [])
        p.edit(schema, "    token: str\n", "    token: int\n")
        p.edit(schema, "    email: str\n    name", "    name")
        p.edit(schema, "    remember: bool = False\n", "    remember: bool = False\n    device: str\n")
        p.commit("kırıcı")
        _, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)
        got = sorted(r.split("schema.py ")[1] for r in reasons if "API sözleşmesi kırıldı" in r)
        self.assertEqual(got, ["CredentialsIn.device zorunlu alan eklendi", "SessionOut.token tipi değişti (str → int)",
                               "UserOut.email kaldırıldı"])

    def test_unpublished_schema_class_can_change_freely(self):
        """issue #7: scaffold'un yer tutucusu gibi kaynakta hiç kullanılmayan çıktı sınıfı hiçbir yanıtta yoktur;
        silinmesi ya da değişmesi onay istemez. Kullanılan sınıf (servis döndürüyor) yine sözleşmedir."""
        p = Identity()
        schema = "src/app/features/identity/schema.py"
        p.edit(schema, "@dataclass\nclass UserOut:\n", "@dataclass\nclass IdentityOut:\n    id: str\n\n\n@dataclass\nclass UserOut:\n")
        p.commit("iskelet")
        base = p.git("rev-parse", "HEAD").strip()
        p.edit(schema, "@dataclass\nclass IdentityOut:\n    id: str\n\n\n", "")
        p.edit(schema, "class UserOut:\n    id: str\n    email: str\n", "class UserOut:\n    id: str\n")
        p.commit("gerçek sınıf")
        _, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)
        self.assertEqual([r.split("schema.py ")[1] for r in reasons if "API" in r], ["UserOut.email kaldırıldı"])
        p.edit(schema, "@dataclass\nclass UserOut:\n", "@dataclass\nclass ProfileOut:\n    bio: str\n\n\n@dataclass\nclass UserOut:\n    profile: ProfileOut\n")
        p.commit("iç içe çıktı")
        base = p.git("rev-parse", "HEAD").strip()
        p.edit(schema, "class ProfileOut:\n    bio: str\n", "class ProfileOut:\n    pass\n")
        p.commit("iç içe çıktıdan alan çıktı")
        _, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)   # yayınlanmış UserOut'un içinde: istemci kırılır
        self.assertEqual([r.split("schema.py ")[1] for r in reasons if "API" in r], ["ProfileOut.bio kaldırıldı"])

    def test_schema_breaks_reads_pydantic_field_defaults(self):
        old = "class AIn:\n    a: str\n"
        cases = {"b: str = Field(...)": True, "b: str = Field(min_length=1)": True, "b: str = Field()": True,
                 "b: str = Field('x')": False, "b: list = Field(default_factory=list)": False,
                 "b: str | None = Field(default=None)": False, "b: str = 'x'": False, "b: list = field(default_factory=list)": False}
        for line, breaks in cases.items():
            with self.subTest(line):
                self.assertEqual(bool(lay.archmap().schema_breaks(old, old + f"    {line}\n")), breaks)
        self.assertEqual(lay.archmap().schema_breaks("class AOut(FeatureOut):\n    a: str\n", "x = 1\n"), ["AOut kaldırıldı"])

    def test_schema_breaks_edge_cases_from_review(self):
        br = lay.archmap().schema_breaks
        same = {   # tel şekli değişmeyen yazımlar: onay yok
            "Optional yazımı": ("class AOut:\n    a: Optional[int]\n", "class AOut:\n    a: int | None\n"),
            "typing.List": ("class AOut:\n    a: List[str]\n", "class AOut:\n    a: list[str]\n"),
            "tırnaklı not": ("class AOut:\n    a: 'int'\n", "class AOut:\n    a: int\n"),
            "alan tabana taşındı": ("class AOut:\n    a: int\n    b: str\n",
                                    "class Base:\n    a: int\n\n\nclass AOut(Base):\n    b: str\n"),
            "model_config, ClassVar": ("class AOut:\n    model_config: ConfigDict = ConfigDict()\n    k: ClassVar[int] = 1\n    a: int\n",
                                       "class AOut:\n    a: int\n"),
            "Annotated Field default": ("class AIn:\n    a: int\n", "class AIn:\n    a: int\n    b: Annotated[int, Field(default=1)]\n"),
            "In tipi genişledi": ("class AIn:\n    a: int\n", "class AIn:\n    a: int | None\n"),
            "alan adı değişti, alias aynı": ("class AOut:\n    blockers: str\n", "class AOut:\n    blocked_by: str = Field(alias='blockers')\n"),
        }
        for why, (old, new) in same.items():
            with self.subTest(why):
                self.assertEqual(br(old, new), [], why)
        broken = {
            "In varsayılan kalktı": ("class AIn:\n    a: int = 0\n", "class AIn:\n    a: int\n", "AIn.a zorunlu oldu"),
            "In tipi daraldı": ("class AIn:\n    a: int | None = None\n", "class AIn:\n    a: int = 0\n", "AIn.a tipi daraldı"),
            "Field(default=...) zorunlu": ("class AIn:\n    a: int\n", "class AIn:\n    a: int\n    b: int = Field(default=...)\n", "AIn.b zorunlu alan"),
            "alias değişti": ("class AOut:\n    a: str\n", "class AOut:\n    a: str = Field(serialization_alias='b')\n", "AOut.a kaldırıldı"),
            "taban sınıftan alan gitti": ("class Base:\n    a: int\n\n\nclass AOut(Base):\n    b: str\n",
                                          "class Base:\n    pass\n\n\nclass AOut(Base):\n    b: str\n", "AOut.a kaldırıldı"),
            "In alanı gitti": ("class AIn:\n    a: str | None = None\n", "class AIn:\n    b: str | None = None\n", "AIn.a kaldırıldı"),
            "tabana zorunlu alan": ("class Base:\n    pass\n\n\nclass AIn(Base):\n    b: str\n",
                                    "class Base:\n    z: int\n\n\nclass AIn(Base):\n    b: str\n", "AIn.z zorunlu alan"),
        }
        for why, (old, new, want) in broken.items():
            with self.subTest(why):
                got = br(old, new)
                self.assertTrue(any(g.startswith(want) for g in got), (why, got))

    def test_syncing_steps_needs_no_approval_but_a_new_package_does(self):
        p = Identity()
        base = p.git("rev-parse", "HEAD").strip()
        text = (p.root / FLOWS).read_text()
        first = next(l for l in text.splitlines() if l.strip().startswith("- {call"))
        p.edit(FLOWS, first + "\n", first.replace("}", ', out: "renamed"}') + "\n")
        p.commit("rename out")
        _, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)
        self.assertEqual([r for r in reasons if "akış" in r], [])
        p.edit(FLOWS, first.replace("}", ', out: "renamed"}'), first.replace("}", ', out: "renamed"}') + '\n    - {call: "X.y", uses: "infra/other"}')
        p.commit("new pkg")
        _, reasons = lay.job_gate(p.root, ["identity.identity.login"], base)
        self.assertTrue(any("akış niyeti değişti" in r for r in reasons))

    def test_open_records_flows_and_adds_gate(self):
        p = Identity()
        p.edit("arch/architecture.yaml", 'run: "python -m pytest -q {ids}"', 'run: "true {ids}"')   # test koşucusu makineden bağımsız
        p.commit("run")
        env = {**ENV, "CLAUDE_PROJECT_DIR": str(p.root)}
        bad = subprocess.run([*NIGHTSHIFT, "open", "--title", "t", "--file", "src/app/", "--flow", "Login"], cwd=p.root, env=env,
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        ok = subprocess.run([*NIGHTSHIFT, "open", "--title", "t", "--file", "src/app/", "--flow", "identity.identity.login"], cwd=p.root, env=env,
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("akışlar: identity.identity.login", ok.stdout)
        self.assertIn("flows", ok.stdout)
        wt = next(x for x in (p.root.parent / "id-wt").iterdir() if x.name.startswith("W-0001"))
        self.assertEqual(subprocess.run([*NIGHTSHIFT, "gate", "W-0001", "flows", "--", "x"], cwd=p.root, env=env).returncode, 2)
        self.assertEqual(subprocess.run([*NIGHTSHIFT, "gate", "W-0001", "flows"], cwd=p.root, env=env, capture_output=True).returncode, 0)
        # flows kapısı verify'ı işin worktree'sinde koşar: akışın testi yalnız worktree'de silinince kapı kırılır
        subprocess.run(["git", "rm", "-q", "tests/unit/features/identity/test_service.py"], cwd=wt, env=ENV, check=True)
        subprocess.run(["git", "commit", "-qm", "drop"], cwd=wt, env=ENV, check=True)
        gate = subprocess.run([*NIGHTSHIFT, "gate", "W-0001", "flows"], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertIn("layout verify identity.identity.login --base", gate.stdout)
        self.assertNotEqual(gate.returncode, 0, gate.stdout)
        self.assertIn("test_login_ok yok", gate.stdout)
        shutil.rmtree(p.root.parent / "id-wt", ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


DOWNLOADER = PKG / "examples" / "projects" / "downloader"


class Downloader(Identity):
    """Worker'lı örnek: video indirici."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "dl"
        shutil.copytree(DOWNLOADER, self.root)
        self.git("init", "-q", "-b", "main")
        self.commit("i")


class WorkerAndCalls(unittest.TestCase):
    def test_downloader_is_complete_with_tests_run(self):
        p = Downloader()
        self.assertEqual(lay.check(p.root), ([], []))
        res = p.cli("verify", "--run", "--all")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("job download  worker/kinds.py:", res.stdout)
        self.assertIn("call: LibraryService dışa açık; kullanan: features/downloads", res.stdout)

    def test_unreachable_database_is_not_a_red_test(self):
        p = Downloader()
        p.edit("arch/architecture.yaml", 'run: "python3 tests/runner.py {ids}"',
               'run: "python3 tests/down.py {ids}"')
        (p.root / "tests/down.py").write_text(
            "import sys\nprint('E   ConnectionRefusedError: [Errno 61] Connect call failed (127.0.0.1, 5432)')\nsys.exit(1)\n")
        res = p.cli("verify", "--run")
        self.assertEqual(res.returncode, 1)
        self.assertNotIn("  kaldı\n", res.stdout)
        self.assertIn("koşulamadı: ortam hazır değil", res.stdout)
        self.assertIn("ortam hazır değil: testler bağlanamadı", res.stdout)
        self.assertIn("bağlanılamayan adres: 127.0.0.1:5432 (PostgreSQL varsayılan portu)", res.stdout)
        self.assertIn("akışın testi koşulamadı", res.stdout)
        self.assertRegex(res.stdout, r"verify: 0/\d+ akış tam")

    def test_real_failure_still_counts_as_red(self):
        p = Downloader()
        p.edit("arch/architecture.yaml", 'run: "python3 tests/runner.py {ids}"',
               'run: "python3 tests/down.py {ids}"')
        (p.root / "tests/down.py").write_text("import sys\nprint('AssertionError: 2 != 3')\nsys.exit(1)\n")
        res = p.cli("verify", "--run")
        self.assertIn("  kaldı\n", res.stdout)
        self.assertNotIn("ortam hazır değil", res.stdout)

    def test_unreachable_addresses_are_listed_not_guessed(self):
        archmap = load("archmap_hosts", PKG / "scripts" / "archmap.py")
        self.assertEqual(archmap.endpoints("Connect call failed ('127.0.0.1', 55442)"), ["127.0.0.1:55442"])
        self.assertEqual(archmap.endpoints('connection to server at "localhost" (::1), port 5432 failed'),
                         ["localhost:5432 (PostgreSQL varsayılan portu)"])
        self.assertEqual(archmap.endpoints("Error 61 connecting to localhost:6379. Connection refused."),
                         ["localhost:6379 (Redis varsayılan portu)"])
        self.assertEqual(archmap.endpoints("ConnectionRefusedError: [Errno 61] Connection refused"), [])
        self.assertEqual(archmap.endpoints("Connect call failed ('::1', 5432, 0, 0)"), ["::1:5432 (PostgreSQL varsayılan portu)"])
        self.assertEqual(archmap.endpoints("Error 111 connecting to db:6379."), ["db:6379 (Redis varsayılan portu)"])
        self.assertEqual(archmap.endpoints("docker-compose.yml:12"), [])
        self.assertEqual(archmap.endpoints("sqlalchemy/engine/base.py:3311: in connect\n"
                                           "Connect call failed ('127.0.0.1', 55442)"), ["127.0.0.1:55442"])

    def test_env_failure_needs_every_failed_test_to_be_env(self):
        archmap = load("archmap_env", PKG / "scripts" / "archmap.py")
        env = "_____ ERROR at setup of test_db _____\nE   ConnectionRefusedError: [Errno 61] Connect call failed\n"
        red = ("_____ test_msg _____\n    assert 'Connection refused' in str(e)\n"
               "E   AssertionError: assert 'Connection refused' in 'timeout'\n")
        self.assertIn("ConnectionRefusedError", archmap.env_down("=== ERRORS ===\n" + env + env.replace("test_db", "test_b")))
        self.assertIsNone(archmap.env_down("=== FAILURES ===\n" + red))
        self.assertIsNone(archmap.env_down("=== ERRORS ===\n" + env + red))
        self.assertIsNone(archmap.env_down("E   AssertionError: 2 != 3\n"))

    def test_a_test_command_that_ran_no_test_is_not_a_failure(self):
        archmap = load("archmap_broken", PKG / "scripts" / "archmap.py")
        self.assertIn("fastapi", archmap.run_broken(2, "ERROR collecting tests/x.py\nE   ModuleNotFoundError: No module named 'fastapi'\n1 error"))
        self.assertIn("command not found", archmap.run_broken(127, "sh: python: command not found"))
        self.assertIsNone(archmap.run_broken(1, "FAILED tests/x.py::t - assert 1 == 2\n1 failed, 1 passed in 0.1s"))
        self.assertIsNone(archmap.run_broken(1, "E  AssertionError: ImportError: x\n1 failed in 0.1s"))

    def test_with_target_and_context_built_fields_resolve_to_repo_calls(self):
        p = Identity()
        p.write("src/app/infra/store/uow.py",
                '"""İşlem birimi."""\nfrom .repos.users import UsersRepo\n\n\nclass Uow:\n'
                '    async def __aenter__(self) -> "Uow":\n        self.users = UsersRepo(None)\n        return self\n\n'
                '    async def __aexit__(self, *exc) -> None:\n        return None\n')
        p.edit("src/app/features/identity/service.py", "    async def logout(self, token: str) -> None:",
               "    async def probe(self, email: str):\n        from app.infra.store.uow import Uow\n"
               "        async with Uow() as u:\n            return await u.users.find_by_email(email)\n\n"
               "    async def logout(self, token: str) -> None:")
        proj = p.project()
        mod = proj.idx.by_path["features/identity/service"]
        cls = mod.classes["IdentityService"]
        fn = next(f for f in cls.body if getattr(f, "name", "") == "probe")
        steps = lay.archmap().Steps(proj.idx, "identity").run(mod, fn, cls)
        self.assertIn("UsersRepo.find_by_email", [s.get("call") for s in steps])

    def test_extra_code_steps_keep_order_and_sync_restores_them(self):
        p = Identity()
        drop = '    - {call: "verify_password", uses: "lib/passwords", do: "parolayı doğrula"}\n'
        p.edit(FLOWS, drop, "")
        rows = dict((lb, (ok, d)) for lb, ok, d in p.project().evaluate(p.project().flow("identity.identity.login")))
        self.assertTrue(rows["sıra"][0], rows["sıra"])
        self.assertIn("kodda ayrıca 1 adım", rows["sıra"][1])
        p.edit(FLOWS, '"SessionsRepo.create"', '"SessionsRepo.nope"')   # yazılı adım kodda yok
        rows = dict((lb, (ok, d)) for lb, ok, d in p.project().evaluate(p.project().flow("identity.identity.login")))
        self.assertFalse(rows["sıra"][0])
        self.assertIn("kodda bu sırada yok", rows["sıra"][1])
        p.edit(FLOWS, '"SessionsRepo.nope"', '"SessionsRepo.create"')
        out = lay.sync_flow(p.root, "identity.identity.login")
        self.assertIn("3 adım → 4 adım", out[0])
        text = (p.root / FLOWS).read_text()
        self.assertIn('do: "kullanıcıyı bul"', text)
        self.assertIn('do: "oturum aç"', text)
        self.assertIn("verify_password", text)
        self.assertIn("logout:", text)
        self.assertEqual(lay.sync_flow(p.root, "identity.identity.login"), ["identity.identity.login: adımlar zaten kodla aynı"])
        rows = dict((lb, (ok, d)) for lb, ok, d in p.project().evaluate(p.project().flow("identity.identity.login")))
        self.assertEqual(rows["sıra"][1], "4 adım kodla aynı sırada")

    def test_route_whose_work_is_a_depends_function_reaches_the_service(self):
        p = Identity()
        deps = "src/app/interface/http/deps.py"
        p.write(deps, (p.root / deps).read_text() + "\n\nasync def logged_out(token: str, c: Container = Depends(container)) -> None:\n"
                "    await c.identity.logout(token)\n")
        p.edit(deps, "from fastapi import Request", "from fastapi import Depends, Request")
        route = "src/app/interface/api/routes/identity.py"
        p.edit(route, "async def logout(token: str, c: Container = Depends(container)):\n    await c.identity.logout(token)",
               "async def logout(done: None = Depends(logged_out)):\n    return done")
        p.edit(route, "import container", "import container, logged_out")
        rows = dict((lb, (ok, d)) for lb, ok, d in p.project().evaluate(p.project().flow("identity.identity.logout")))
        self.assertTrue(rows["giriş"][0], rows["giriş"])

    def test_error_raised_in_a_called_feature_passes_through(self):
        p = Identity()
        p.write("src/app/features/audit/__init__.py", '"""Denetim."""\n')
        p.write("src/app/features/audit/service.py",
                "from app.features.identity.service import IdentityService\n\n\nclass AuditService:\n"
                "    def __init__(self, identity: IdentityService) -> None:\n        self.identity = identity\n\n"
                "    async def drop(self, token: str) -> None:\n        await self.identity.logout(token)\n")
        proj = p.project()
        mod = proj.idx.by_path["features/audit/service"]
        cls = mod.classes["AuditService"]
        fn = next(f for f in cls.body if getattr(f, "name", "") == "drop")
        ol = lay.archmap().Outline(proj.idx, "audit")
        ol.walk_function(mod, fn, cls)
        self.assertIn("no_session", ol.via)
        self.assertNotIn("no_session", ol.codes)

    def test_module_level_metric_is_neither_step_nor_hidden_dependency(self):
        p = Downloader()
        tel = p.root / "src/app/infra/telemetry"
        tel.mkdir()
        (tel / "__init__.py").write_text('"""Ölçüm."""\n')
        (tel / "metrics.py").write_text(
            '"""Sayaçlar."""\n\n\nclass Counter:\n    def inc(self) -> None:\n        pass\n\n\nADDED = Counter()\n')
        p.edit("arch/architecture.yaml", "infra: [store, fetcher, transcoder, objects]",
               "infra: [store, fetcher, transcoder, objects, telemetry]")
        p.edit("src/app/features/library/service.py", "from app.infra.objects import ObjectsClient\n",
               "from app.infra.objects import ObjectsClient\nfrom app.infra.telemetry import metrics\n")
        p.edit("src/app/features/library/service.py",
               "        row = await self.media.add(Media(title=data.title, key=data.key, seconds=data.seconds))\n",
               "        row = await self.media.add(Media(title=data.title, key=data.key, seconds=data.seconds))\n"
               "        metrics.ADDED.inc()\n")
        rows = p.verify("library.library.add")
        self.assertTrue(rows["adımlar"][0], rows["adımlar"][1])
        self.assertTrue(rows["sıra"][0], rows["sıra"][1])

    def test_module_level_callable_called_directly_is_still_a_dependency(self):
        p = Downloader()
        tel = p.root / "src/app/infra/telemetry"
        tel.mkdir()
        (tel / "__init__.py").write_text('"""Ölçüm."""\n')
        (tel / "metrics.py").write_text(
            '"""Oturum."""\n\n\ndef _make() -> int:\n    return 1\n\n\nsession = _make\n')
        p.edit("arch/architecture.yaml", "infra: [store, fetcher, transcoder, objects]",
               "infra: [store, fetcher, transcoder, objects, telemetry]")
        p.edit("src/app/features/library/service.py", "from app.infra.objects import ObjectsClient\n",
               "from app.infra.objects import ObjectsClient\nfrom app.infra.telemetry import metrics\n")
        p.edit("src/app/features/library/service.py",
               "        row = await self.media.add(Media(title=data.title, key=data.key, seconds=data.seconds))\n",
               "        row = await self.media.add(Media(title=data.title, key=data.key, seconds=data.seconds))\n"
               "        metrics.session()\n")
        ok, detail = p.verify("library.library.add")["adımlar"]
        self.assertFalse(ok)
        self.assertIn("gizli bağımlılık: infra/telemetry", detail)

    def test_flow_review_is_remembered_and_goes_stale_when_code_changes(self):
        p = Downloader()
        res = p.cli("review", "library.library.add")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("--state", res.stdout + res.stderr)
        res = p.cli("review", "library.library.add", "--state", "doğru", "--note", 'kayıt eklenir: "böyle kalsın"')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        listing = p.cli("reviews", "library").stdout
        self.assertIn("doğru", listing)
        self.assertIn('kayıt eklenir: "böyle kalsın"', listing)
        self.assertIn("bakılmadı  library.library.browse", listing)
        self.assertIn("gözden geçirme 1/3 akış kullanıcıyla bakıldı: doğru 1", p.cli("audit", "library").stdout)
        p.edit("src/app/features/library/service.py", "    async def add(self, data: MediaIn) -> MediaOut:\n",
               '    async def add(self, data: MediaIn) -> MediaOut:\n        """Kaydı ekler."""\n')
        self.assertIn("doğru      library.library.add", p.cli("reviews", "library").stdout)  # yalnız açıklama: bayatlamaz
        p.edit("src/app/features/library/service.py", "seconds=data.seconds))", "seconds=data.seconds or 0))")
        out = p.cli("reviews", "library").stdout
        self.assertIn("bayat      library.library.add", out)
        self.assertIn("bayat 1", p.cli("audit", "library").stdout)

    def test_flow_review_hash_follows_behaviour_not_tests_or_comments(self):
        p = Downloader()
        self.assertEqual(p.cli("review", "library.library.add", "--state", "doğru").returncode, 0)
        state = lambda: next(l.split()[0] for l in p.cli("reviews", "library").stdout.splitlines()
                             if l.strip().endswith("library.library.add") or " library.library.add " in l + " ")
        p.edit("arch/flows/library/library.yaml", "test: test_add_records_media}", "test: test_add_records_media_again}")
        self.assertEqual(state(), "doğru")   # test bağı niyet değildir
        p.edit("src/app/features/library/service.py", "def _out(row: Media) -> MediaOut:\n",
               'def _out(row: Media) -> MediaOut:\n    """Kaydı çıktıya çevirir."""\n')
        self.assertEqual(state(), "doğru")   # yardımcının yalnız açıklaması
        p.edit("src/app/features/library/service.py", "seconds=row.seconds)", "seconds=row.seconds or 0)")
        self.assertEqual(state(), "bayat")   # yardımcının mantığı değişti

    def test_descriptions_do_not_stale_reviews_and_flow_diff_tells_them_apart(self):
        p = Downloader()
        lib = "arch/flows/library/library.yaml"
        self.assertEqual(p.cli("review", "library.library.add", "--state", "doğru").returncode, 0)
        p.commit("review")
        state = lambda: next(l.split()[0] for l in p.cli("reviews", "library").stdout.splitlines() if " library.library.add " in l + " ")
        self.assertIn("açıklama    0/3 akışın", p.cli("audit", "library").stdout)
        p.edit(lib, "add:\n  entry: call", 'add:\n  summary: "Tamamlanan video kitaplığa kaydedilir."\n  entry: call')
        p.edit(lib, 'do: "videoyu kaydet"}', 'do: "Video kaydı (media) yazılır."}')
        p.edit(lib, "writes: [media], test: test_add_records_media}", 'writes: [media], test: test_add_records_media, summary: "kayıt döner"}')
        self.assertEqual(lay.check(p.root)[0], [])
        self.assertEqual(state(), "doğru")                          # açıklama gözden geçirmeyi bayatlatmaz
        res = p.cli("flow-diff")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("add: yalnız açıklama", res.stdout)
        flow = p.cli("flow", "library.library.add").stdout
        self.assertIn("özet    Tamamlanan video kitaplığa kaydedilir.", flow)
        self.assertIn("1. Video kaydı (media) yazılır.", flow)
        self.assertIn("kayıt döner", flow)
        self.assertIn("açıklama    1/3 akışın", p.cli("audit", "library").stdout)
        p.edit(lib, 'out: "row", do: "Video kaydı', 'out: "media", do: "Video kaydı')   # adım adı: koda eşitleme
        res = p.cli("flow-diff")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("add: adımlar koda eşitlendi", res.stdout)
        p.edit(lib, "writes: [media], test: test_add_records_media,", "writes: [media, files], test: test_add_records_media,")   # dal
        res = p.cli("flow-diff")
        self.assertEqual(res.returncode, 1)
        self.assertIn("add: niyet değişti", res.stdout)
        res = p.cli("flow-diff", "--base=--output=x")
        self.assertEqual(res.returncode, 2)
        self.assertFalse((p.root / "x").exists())
        self.assertEqual(state(), "bayat")
        p.edit(lib, 'summary: "Tamamlanan video', 'summary: "TODO listesindeki video')     # serbest metin
        self.assertFalse(any("TODO" in m for r, _, m in lay.check(p.root)[0] if r == "F0"))
        p.edit(lib, 'summary: "TODO listesindeki', 'summary: ""\n  x_summary: "Tamamlanan')
        self.assertTrue(any("summary akışı anlatan" in m for r, _, m in lay.check(p.root)[0] if r == "F0"))

    def test_review_written_by_older_version_stays_fresh(self):
        p = Downloader()
        lib = "arch/flows/library/library.yaml"
        p.edit(lib, 'do: "videoyu kaydet"}', 'do: "videoyu kaydet", note: "n"}')
        self.assertEqual(p.cli("review", "library.library.add", "--state", "doğru").returncode, 0)
        proj, af = p.project(), lay.archfacts()
        flow = proj.flow("library.library.add")
        new, old = af.flow_hash(proj, lay.archmap(), flow), af.flow_hash(proj, lay.archmap(), flow, legacy=True)
        self.assertNotEqual(new, old)                               # eski özet 'do'yu sayardı
        path = p.root / "arch/reviews.yaml"
        path.write_text(path.read_text().replace(new, old))         # 0.6.0'ın yazdığı kayıt
        self.assertIn("doğru      library.library.add", p.cli("reviews", "library").stdout)
        self.assertIn("1 kayıt yeni özete", p.cli("reviews", "library", "--rehash").stdout)
        p.edit(lib, 'do: "videoyu kaydet", note: "n"}', 'do: "Video kaydı yazılır.", note: "n"}')   # sonra açıklama
        self.assertIn("doğru      library.library.add", p.cli("reviews", "library").stdout)

    def test_broken_review_file_is_reported_and_never_overwritten(self):
        p = Downloader()
        self.assertEqual(p.cli("review", "library.library.add", "--state", "doğru",
                               "--note", "a\u2028b\nc").returncode, 0)
        text = (p.root / "arch/reviews.yaml").read_text()
        self.assertIn('note: "a b c"', text)
        (p.root / "arch/reviews.yaml").write_text(text + "  bozuk satır {\n")
        broken = (p.root / "arch/reviews.yaml").read_text()
        res = p.cli("review", "library.library.browse", "--state", "doğru")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("okunamadı", res.stdout + res.stderr)
        self.assertEqual((p.root / "arch/reviews.yaml").read_text(), broken)
        self.assertNotEqual(p.cli("reviews", "library").returncode, 0)
        self.assertIn("gözden geçirme arch/reviews.yaml okunamadı", p.cli("audit", "library").stdout)

    def test_package_review_still_works_and_rejects_flow_options(self):
        p = Downloader()
        res = p.cli("review", "features/library", "--state", "doğru")
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(p.cli("review", "features/library").returncode, 0)

    def test_missing_worker_registration_fails_entry(self):
        p = Downloader()
        p.edit("src/app/worker/kinds.py", '    "download": lambda c, ref: c.downloads.run(ref),\n', "")
        ok, detail = p.verify("downloads.downloads.run")["giriş"]
        self.assertFalse(ok)
        self.assertIn("worker/kinds.py KINDS tablosunda 'download' yok", detail)

    def test_extra_route_into_a_flow_service_needs_its_own_flow(self):
        p = Downloader()
        p.edit("src/app/interface/api/routes/downloads.py", '@router.post("/{download_id}/cancel"',
               '@router.post("/{download_id}/retry")\nasync def retry(download_id: str, c: Container = Depends(container)):\n'
               '    return await c.downloads.run(download_id)\n\n\n@router.post("/{download_id}/cancel"')
        self.assertIn("F4", p.rules())

    def test_change_in_one_feature_runs_flows_of_its_users(self):
        p = Downloader()
        base = p.git("rev-parse", "HEAD").strip()
        p.edit("src/app/features/library/service.py", "    async def add(self, data: MediaIn) -> MediaOut:",
               "    async def add(self, data: MediaIn, shelf: str) -> MediaOut:")
        res = p.cli("verify", "library.library.add", "--base", base, "--run")
        self.assertEqual(res.returncode, 1)
        self.assertIn("✗ downloads.downloads.run", res.stdout)
        problems, _ = lay.job_gate(p.root, ["library.library.add"], base)
        self.assertEqual(problems, [])  # statik olarak tam; kırılmayı --run'lı kapı yakalar


    def test_affected_flow_old_red_test_does_not_fail_verify_new_one_does(self):
        p = Downloader()
        tf = "tests/unit/features/downloads/test_service.py"
        p.edit(tf, '    assert run(c.downloads.get(out.id)).status == "failed"\n',
               '    assert run(c.downloads.get(out.id)).status == "failed"\n    assert False, "eski kırık"\n')
        p.commit("eski kırık test")                              # downloads.run'ın failed dalı base'de de kırmızı
        base = p.git("rev-parse", "HEAD").strip()
        p.edit("src/app/features/library/service.py", "    async def add(self, data: MediaIn) -> MediaOut:",
               "    async def add(self, data: MediaIn) -> MediaOut:  # yorum")
        p.commit("iş")
        res = p.cli("verify", "library.library.add", "--base", base, "--run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("önceden de böyleydi", res.stdout)
        self.assertIn("etkilenen akışın eksiği", res.stdout)
        res = p.cli("verify", "downloads.downloads.run", "--base", base, "--run")   # istenen akış her zaman tam olmalı
        self.assertEqual(res.returncode, 1, res.stdout)
        p.edit("src/app/features/library/service.py", "    async def add(self, data: MediaIn) -> MediaOut:  # yorum",
               "    async def add(self, data: MediaIn, shelf: str) -> MediaOut:")
        p.commit("yeni kırık")                                    # bu iş downloads.run'ın öteki dallarını da kırar
        res = p.cli("verify", "library.library.add", "--base", base, "--run")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("✗ downloads.downloads.run", res.stdout)

    def test_affected_flow_old_gap_does_not_block_new_gap_does(self):
        p = Downloader()
        fl = "arch/flows/downloads/downloads.yaml"
        p.edit(fl, '    failed:    {error: fetch_failed, writes: [downloads], test: test_run_marks_failed_on_fetch_error}\n', "")
        p.commit("eski eksik")                                   # downloads.run: kod fetch_failed atıyor, niyette yok
        base = p.git("rev-parse", "HEAD").strip()
        p.edit("src/app/features/library/service.py", "    async def add(self, data: MediaIn) -> MediaOut:",
               "    async def add(self, data: MediaIn) -> MediaOut:  # yorum")
        p.commit("iş")
        problems, _ = lay.job_gate(p.root, ["library.library.add"], base)
        self.assertEqual(problems, [])                           # etkilenen akışın eski eksiği bu işin değil
        p.edit(fl, "    - {call: \"LibraryService.add\", uses: \"features/library\", out: \"media\", do: \"kitaplığa ekle\"}\n", "")
        p.commit("yeni eksik")
        problems, _ = lay.job_gate(p.root, ["library.library.add"], base)
        self.assertTrue(any("downloads.downloads.run (değişiklikten etkilenen akış)" in x for x in problems), problems)


class Init(unittest.TestCase):
    def test_init_starts_clean_and_scaffold_asks_for_purpose(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lay.init(root, "backend", "nosql", None)
            self.assertEqual(lay.check(root)[0], [])
            self.assertTrue((root / "src/app/worker/kinds.py").exists())
            self.assertTrue((root / "tests/conftest.py").exists())
            lay.scaffold(root, "infra", "fetcher", None, "first")
            self.assertIn("infra: [telemetry, store, fetcher]", (root / "arch/architecture.yaml").read_text())
            self.assertEqual({r for r, _, _ in lay.check(root)[0]}, {"D1"})


class Adoption(unittest.TestCase):
    """Var olan proje: mimari dosyası ve akışlar yokken koddan çıkarılır."""

    def legacy(self):
        p = Downloader()
        (p.root / "arch/architecture.yaml").unlink()
        shutil.rmtree(p.root / "arch")
        return p

    def test_discover_rebuilds_manifest(self):
        p = self.legacy()
        lines = lay.discover(p.root, None)
        self.assertIn("profil nosql, kök src/app", lines[0])
        text = (p.root / "arch/architecture.yaml").read_text()
        self.assertIn("features: [downloads, library]", text)  # kullanan solda
        self.assertIn("downloads: [downloads]", text)
        self.assertIn("library: [media]", text)
        self.assertEqual(lay.check(p.root)[0], [])

    def test_draft_finds_entries_steps_branches_and_tests(self):
        p = self.legacy()
        lay.discover(p.root, None)
        cfg = lay.load(p.root)
        text = lay.archmap().draft(lay.archmap().Project(cfg, lay.list_files(cfg)), "downloads")
        for want in ("entry: POST /v1/downloads\n", "entry: job download\n", "entry: GET /v1/downloads/{download_id}\n",
                     'uses: "features/library"', "invalid_url: {error: invalid_url, test: test_request_rejects_non_youtube_url}",
                     "not_found: {error: not_found, test: test_get_unknown_id}",
                     "already_finished: {error: already_finished, test: test_cancel_finished_download}",
                     "ok: {returns: \"DownloadOut\", writes: [downloads], test: test_cancel_pending}",
                     '    - {call: "DownloadsRepo.get", uses: "infra/store:downloads", out: "row"}\n'
                     '    - {check: "row is None", raises: "not_found"}\n',       # adımlar kod sırasıyla, hata yeriyle
                     '{check: "info.seconds > self.settings.max_seconds", raises: "too_long"}',
                     'ok: {writes: [downloads], test: test_run_stores_and_adds_to_library}'):   # sessiz dal (skips) ok testi değil
            self.assertIn(want, text)
        self.assertIn("sessiz dal", text)  # request ve run: iki ok adayı -> sessiz dal ipucu
        lib = lay.archmap().draft(lay.archmap().Project(cfg, lay.list_files(cfg)), "library")
        self.assertIn("girişsiz servis metodu (akış değil, başka akışların adımı): 1 — LibraryService.add", lib)
        self.assertNotIn("\nadd:", lib)  # library.library.add yalnız downloads'tan çağrılır: akış değil, downloads'un adımı

    def test_live_and_rate_limit_tests_are_not_branch_tests(self):
        am = lay.archmap()
        tests = {"test_reset_ok": [("tests/unit/features/identity/test_service.py", 10)],
                 "test_auth_flood_gets_429_with_retry_after": [("tests/smoke/test_edge.py", 67)],
                 "test_both": [("tests/smoke/test_edge.py", 5), ("tests/unit/test_x.py", 9)]}
        usable = am._branch_tests(tests)                                 # çalışan sunucu isteyen grup dal testi olamaz
        self.assertEqual(sorted(usable), ["test_both", "test_reset_ok"])
        self.assertEqual(usable["test_both"], [("tests/unit/test_x.py", 9)])
        for name in ("test_auth_flood_gets_429_with_retry_after", "test_login_rate_limited", "test_upload_exceeds_quota",
                     "test_account_locked_after_five_tries", "test_returns_503_when_down"):
            self.assertTrue(am.NEGATIVE.search(name), name)             # adı sınır ya da hata söyleyen test ok dalının testi değil
        for name in ("test_reset_ok", "test_register_creates_user", "test_list_returns_page"):
            self.assertFalse(am.NEGATIVE.search(name), name)

    def test_unfinished_draft_cannot_pass(self):
        p = self.legacy()
        lay.discover(p.root, None)
        cfg = lay.load(p.root)
        text = lay.archmap().draft(lay.archmap().Project(cfg, lay.list_files(cfg)), "downloads")
        p.write("arch/flows/downloads/downloads.yaml", text.replace("test: test_get_unknown_id", "test: TODO"))   # bulunamayan test
        msgs = {m for r, _, m in lay.check(p.root)[0] if r == "F0"}
        self.assertTrue(any("TODO" in m for m in msgs))

    def test_facts_describe_entries_auth_tests_runtime_and_warn_on_drift(self):
        p = Downloader()
        res = p.cli("facts")
        self.assertEqual(res.returncode, 0, res.stderr)
        entries = (p.root / "arch/entries.yaml").read_text()
        self.assertIn('at: "download", code: "src/app/worker/kinds.py:4", calls: "DownloadsService.run", flow: "downloads.downloads.run"', entries)
        self.assertIn('auth: "public"', entries)
        self.assertIn("public:\n", (p.root / "arch/auth.yaml").read_text())
        tests = (p.root / "arch/tests.yaml").read_text()
        self.assertIn("unit: {files: 5, tests: 21}", tests)
        self.assertIn("verified: {}", tests)                       # koşulmadan doğrulandı yazılmaz
        self.assertIn('runs: "DownloadsService.run"', (p.root / "arch/runtime.yaml").read_text())
        self.assertEqual([w for w in lay.check(p.root)[1] if w[0] == "AR"], [])
        p.write("src/app/interface/api/routes/extra.py", "from fastapi import APIRouter\nrouter = APIRouter(prefix='/v1/x')\n"
                "@router.get('')\nasync def x():\n    return {}\n")
        errors, warns = lay.check(p.root)
        self.assertTrue(any(w[0] == "AR" and w[1] == "arch/entries.yaml" for w in warns), warns)   # kodla uyuşmuyor: uyarı
        self.assertFalse(any(e[0] == "AR" for e in errors))

    def test_package_cards_track_operations_review_and_staleness(self):
        p = Downloader()
        self.assertEqual(p.cli("facts").returncode, 0)
        card = (p.root / "arch/packages/lib.media_plan.yaml").read_text()
        self.assertIn("kind: pure", card)
        self.assertIn('"make_plan": {in: "url: str, quality: str", out: "MediaPlan", raises: [PlanError], flows: [downloads.downloads.request], used_by: [features/downloads]', card)
        feat = (p.root / "arch/packages/features.downloads.yaml").read_text()
        self.assertIn("depends: {lib: [media_plan], infra: [fetcher, objects, store, transcoder], features: [library], external: []}", feat)
        self.assertIn("flows: [downloads.downloads.cancel]", feat)                    # işlem -> onu kullanan akış
        out = p.cli("packages").stdout
        self.assertIn("onaylandı 0 · kalan 7", out)
        self.assertLess(out.index("infra/store"), out.index("lib/media_plan"))          # okuma sırası: infra, lib, feature
        self.assertLess(out.index("features/library"), out.index("features/downloads"))  # kullanılan önce
        # dış kütüphane kilit dosyasındaki kurulu sürümle yazılır
        (p.root / "requirements.txt").write_text("PyYAML==6.0.2\nhttpx==0.28.1\n")
        fetcher = p.root / "src/app/infra/fetcher/client.py"
        fetcher.write_text("import httpx  # noqa\nimport yaml  # noqa\n" + fetcher.read_text())
        p.cli("facts")
        self.assertIn("external: [httpx 0.28.1, yaml 6.0.2]", (p.root / "arch/packages/infra.fetcher.yaml").read_text())
        # insan alanları yeniden üretimde korunur
        p.edit("arch/packages/lib.media_plan.yaml", "contracts: []", 'contracts:\n  - "ağa çıkmaz"')
        self.assertEqual(p.cli("review", "lib/media_plan").returncode, 0)
        p.cli("facts")
        card = (p.root / "arch/packages/lib.media_plan.yaml").read_text()
        self.assertIn('  - "ağa çıkmaz"', card)
        self.assertIn('state: "onaylandı"', card)
        self.assertEqual([w for w in lay.check(p.root)[1] if w[0] in ("PK", "AR")], [])
        # yorum ve boşluk kartı bayatlatmaz; kod değişince bayat
        p.edit("src/app/lib/media_plan/plan.py", "def make_plan(", "# yalnız yorum\n\ndef make_plan(")
        self.assertEqual([w for w in lay.check(p.root)[1] if w[0] == "PK"], [])
        p.edit("src/app/lib/media_plan/plan.py", "def make_plan(", "EXTRA = 1\n\n\ndef make_plan(")
        warns = lay.check(p.root)[1]
        self.assertTrue(any(w[0] == "PK" and "lib/media_plan" in w[2] for w in warns), warns)
        self.assertIn("lib/media_plan                   bayat", p.cli("packages").stdout)
        # akış niyeti de onayın parçası: akış dosyası değişince feature kartı bayatlar
        self.assertEqual(p.cli("review", "features/library").returncode, 0)
        self.assertFalse(any(w[0] == "PK" and "features/library" in w[2] for w in lay.check(p.root)[1]))
        flows = p.root / "arch/flows/library/library.yaml"
        flows.write_text(flows.read_text() + "\n# niyet değişti\n")
        self.assertTrue(any(w[0] == "PK" and "features/library" in w[2] for w in lay.check(p.root)[1]))

    def test_route_decorator_is_not_a_service_call(self):
        p = Downloader()
        r = next(r for r in p.project().routes if r["path"] == "" and r["method"] == "GET")
        self.assertNotIn("get", r["calls"])


class Precision(unittest.TestCase):
    """Yanlış alarm vermemeli."""

    def test_same_method_name_in_two_features_is_attributed_by_type(self):
        p = Downloader()
        p.edit("src/app/features/library/service.py", "    async def add(",
               "    async def get(self, media_id: str):\n        return await self.media.get(media_id)\n\n    async def add(")
        p.edit("src/app/interface/api/routes/library.py", '@router.get("/{media_id}/link"',
               '@router.get("/{media_id}")\nasync def one(media_id: str, c: Container = Depends(container)):\n'
               '    return await c.library.get(media_id)\n\n\n@router.get("/{media_id}/link"')
        f4 = [m for r, _, m in lay.check(p.root)[0] if r == "F4"]
        self.assertEqual(len(f4), 1)
        self.assertIn("library servisini", f4[0])

    def test_error_code_through_local_variable(self):
        p = Downloader()
        p.edit("src/app/features/downloads/service.py", "            raise DownloadsError(Code.too_long)",
               "            code = Code.too_long\n            raise DownloadsError(code)")
        self.assertTrue(p.verify("downloads.downloads.request")["dallar"][0])

    def test_untyped_dependency_is_reported_with_reason(self):
        p = Downloader()
        p.edit("src/app/features/downloads/service.py", "queue: JobQueue, fetcher: FetcherClient,", "queue: JobQueue, fetcher,")
        ok, detail = p.verify("downloads.downloads.run")["adımlar"]
        self.assertFalse(ok)
        self.assertIn("tipsiz", detail)

    def test_route_dependency_through_annotated_alias(self):
        p = Identity()
        route = "src/app/interface/api/routes/identity.py"
        p.edit(route, "from fastapi import APIRouter, Depends", "from typing import Annotated\n\nfrom fastapi import APIRouter, Depends")
        p.edit(route, 'router = APIRouter(prefix="/auth")', 'router = APIRouter(prefix="/auth")\nC = Annotated[Container, Depends(container)]')
        p.edit(route, "async def logout(token: str, c: Container = Depends(container)):", "async def logout(token: str, c: C):")
        r = next(r for r in p.project().routes if r["path"] == "/logout")
        self.assertIn("IdentityService.logout", r["targets"])
        self.assertTrue(p.verify("identity.identity.logout")["giriş"][0])


class LiveRunRegressions(unittest.TestCase):
    """Gerçek ajan koşusunda çıkan hatalar."""

    def test_allowlisted_gate_command_with_env_prefix_is_allowed(self):
        sys.path.insert(0, str(PKG / "scripts"))
        import guard_bash  # noqa: PLC0415
        gate = "PYTHONDONTWRITEBYTECODE=1 python -m pytest -q tests"
        guard_bash.check_segment(gate, {gate}, "tester")
        with self.assertRaises(guard_bash.Deny):
            guard_bash.check_segment("FOO=1 python -m pytest -q tests", {gate}, "tester")

    def test_layout_runs_on_the_worktree_it_is_called_from(self):
        p = Identity()
        wt = p.root.parent / "wt"
        p.git("worktree", "add", "-q", "-b", "job", str(wt))
        (wt / "src/app/lib/passwords/__init__.py").write_text("from .hashing import hash_password\n")
        env = {**ENV, "CLAUDE_PROJECT_DIR": str(p.root)}
        res = subprocess.run([*NIGHTSHIFT, "layout", "check"], cwd=wt, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("D1", res.stdout)
        main = subprocess.run([*NIGHTSHIFT, "layout", "check"], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(main.returncode, 0, main.stderr)


class WorktreeDerived(unittest.TestCase):
    """issue #8, #5 yorumu: türetilen dosyalar iş worktree'sinde yazılmaz ve bayatlıkları orada uyarı değildir;
    kapanış ana dalda yeniler. Worktree'de yazılan türetilen dosya kapanışı kapsam dışı diye düşürüyordu."""

    def test_facts_does_not_write_in_a_work_worktree_and_drift_is_silent_there(self):
        p = Identity()
        wt = p.root.parent / "proj-wt" / "W-0001"
        p.git("worktree", "add", "-q", "-b", "nightshift/W-0001", str(wt))
        svc = wt / SERVICE
        svc.write_text(svc.read_text() + "\n\ndef extra():\n    return 1\n")
        (wt / "src/app/interface/api/routes/identity.py").write_text(
            (wt / "src/app/interface/api/routes/identity.py").read_text() + '\n\n@router.get("/ping")\nasync def ping():\n    return {}\n')
        env = {**ENV, "CLAUDE_PROJECT_DIR": str(p.root)}
        before = (wt / "arch/entries.yaml").read_text()
        res = subprocess.run([*NIGHTSHIFT, "layout", "facts"], cwd=wt, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("worktree", res.stdout)
        self.assertIn("arch/entries.yaml", res.stdout)               # neyin değişeceğini söyler
        self.assertEqual((wt / "arch/entries.yaml").read_text(), before)
        run = subprocess.run([*NIGHTSHIFT, "layout", "facts", "--run"], cwd=wt, env=env, capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)                          # testler koşulmadı: başarı sayılmaz
        self.assertIn("koşulmadı", run.stdout + run.stderr)
        check = subprocess.run([*NIGHTSHIFT, "layout", "check"], cwd=wt, env=env, capture_output=True, text=True)
        self.assertNotIn("[AR]", check.stdout)
        own = p.root.parent / "feature"                                 # kullanıcının kendi worktree'si iş worktree'si değil
        p.git("worktree", "add", "-q", "-b", "feature", str(own))
        for rel in (SERVICE, "src/app/interface/api/routes/identity.py"):
            (own / rel).write_text((wt / rel).read_text())
        check = subprocess.run([*NIGHTSHIFT, "layout", "check"], cwd=own, env=env, capture_output=True, text=True)
        self.assertIn("[AR]", check.stdout)                             # aynı bayatlık başka yerde görünür (kontrol)
        res = subprocess.run([*NIGHTSHIFT, "layout", "facts"], cwd=own, env=env, capture_output=True, text=True)
        self.assertIn("yenilendi", res.stdout)
        self.assertNotEqual((own / "arch/entries.yaml").read_text(), before)
        main = subprocess.run([*NIGHTSHIFT, "layout", "facts"], cwd=p.root, env=env, capture_output=True, text=True)
        self.assertEqual(main.returncode, 0, main.stderr)
        self.assertNotIn("worktree", main.stdout)                      # ana checkout'ta yazar (orada kod değişmedi: güncel)


class Surfaces(unittest.TestCase):
    """Giriş yüzeyleri: http çekirdek + ayrı yüzey paketleri; birim şekli, kayıt listeleri, ince işleyici, durum tablosu."""

    def surface(self, p, name):
        lay.scaffold(p.root, "interface", name, None, "last")
        return f"src/app/interface/{name}"

    def entry(self, p, entry, service):
        return p.project().entry_status({"spec": {"entry": entry, "service": service}, "feature": service.split("Service")[0].lower()})

    def test_every_surface_scaffolds_clean_and_names_are_legal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lay.init(root, "backend", "nosql", None)
            self.assertTrue((root / "src/app/interface/http/server.py").exists())
            self.assertTrue((root / "src/app/interface/api/app.py").exists())
            children = lay.read_yaml(lay.STANDARDS / "backend" / "core.yaml")["layers"]["interface"]["children"]
            for name in children:
                if name not in ("http", "api"):
                    lay.scaffold(root, "interface", name, None, "last")
            self.assertEqual(lay.check(root)[0], [])
            with self.assertRaises(lay.LayoutError):
                lay.scaffold(root, "interface", "grpc", None, "last")  # kapalı liste

    def test_handler_file_carries_a_feature_name(self):
        p = Downloader()
        p.write("src/app/interface/api/routes/notes.py", "from fastapi import APIRouter\nrouter = APIRouter()\n")
        self.assertIn("S1", p.rules())

    def test_chain_and_handler_files_must_be_registered(self):
        p = Downloader()
        p.write("src/app/interface/http/middleware/audit.py", "class Middleware: ...\n")
        self.assertIn("S2", p.rules())
        p = Downloader()
        p.write("src/app/worker/runtime/retry.py", "def wrap(fn): return fn\n")
        self.assertIn("S2", p.rules())
        p = Downloader()
        p.edit("src/app/interface/api/app.py", "    library,\n]", "]")
        self.assertIn("S3", p.rules())

    def test_surfaces_do_not_import_each_other_and_kernel_knows_none(self):
        p = Downloader()
        self.surface(p, "webhooks")
        self.assertEqual(lay.check(p.root)[0], [])
        p.edit("src/app/interface/webhooks/app.py", "from app.interface.http import Surface",
               "from app.interface.http import Surface\nfrom app.interface.api import surface as api_surface")
        self.assertIn("B2", p.rules())
        p = Downloader()
        p.edit("src/app/interface/http/server.py", "from . import errors", "from . import errors\nfrom app.interface import api")
        self.assertIn("B2", p.rules())

    def test_routes_defined_on_a_non_http_surface_are_entries(self):
        """issue #16: webhook yüzeyinin kendi dosyasındaki uç giriş kaydında öneki ile görünür; şablonun genel
        dağıtıcısı (POST /{provider}) uç sayılmaz, girişleri sağlayıcı tablosundan (EVENTS) gelir."""
        p = Downloader()
        self.surface(p, "webhooks")
        p.edit("src/app/interface/webhooks/app.py", "surface = Surface(",
               '@router.post("/billing")\nasync def billing(request: Request):\n    return {"ok": True}\n\n\n'
               '@router.post("/{account}")\nasync def sync(account: str):\n    return {"ok": True}\n\n\nsurface = Surface(')
        p.cli("facts")
        entries = (p.root / "arch/entries.yaml").read_text()
        self.assertIn('at: "POST /webhooks/billing", code: "src/app/interface/webhooks/app.py:', entries)
        self.assertIn('at: "POST /webhooks/{account}"', entries)     # yol parametreli elle yazılmış uç da
        self.assertNotIn("{provider}", entries)                            # HANDLERS'tan seçen dağıtıcı değil
        self.assertIn("/webhooks/billing", (p.root / "arch/auth.yaml").read_text())   # kimlik denetimi de görür

    def test_handlers_stay_thin(self):
        p = Downloader()
        p.edit("src/app/interface/api/routes/library.py", "from fastapi import", "try:\n    import os\nexcept ImportError:\n    pass\nfrom fastapi import")
        self.assertIn("C1", p.rules())

    def test_every_http_error_code_has_a_status(self):
        p = Downloader()
        p.edit("src/app/interface/http/errors.py", '    "already_finished": 409,\n', "")
        errors = [e for e in lay.check(p.root)[0] if e[0] == "F8"]
        self.assertEqual(len(errors), 1)
        self.assertIn("already_finished", errors[0][2])

    def test_route_path_is_surface_prefix_plus_router_prefix(self):
        p = Downloader()
        self.assertTrue(self.entry(p, "POST /v1/downloads", "DownloadsService.request")[0])
        p.edit("src/app/interface/api/app.py", 'PREFIX = "/v1"', 'PREFIX = "/v2"')
        ok, detail = self.entry(p, "POST /v1/downloads", "DownloadsService.request")
        self.assertFalse(ok)
        self.assertIn("rotası yok", detail)

    def test_each_entry_kind_is_checked_against_its_table(self):
        p = Downloader()
        for name in ("webhooks", "realtime", "mcp", "events", "cli"):
            self.surface(p, name)
        p.write("src/app/interface/webhooks/providers/stripe.py",
                'def verify(body, headers): return True\n\n\ndef event_type(p): return p["type"]\n\n\n'
                'EVENTS = {"paid": lambda c, p: c.downloads.request(p["url"])}\n')
        p.write("src/app/interface/realtime/channels/downloads.py", 'CHANNELS = {"progress": lambda c, q: c.downloads.get(q["id"])}\n')
        p.write("src/app/interface/mcp/handlers/downloads.py", 'TOOLS = {"fetch": lambda c, a: c.downloads.request(a["url"])}\n')
        p.write("src/app/interface/events/topics/downloads.py", 'TOPICS = {"media.removed": lambda c, p: c.downloads.cancel(p["id"])}\n')
        p.write("src/app/interface/cli/commands/downloads.py", 'COMMANDS = {"downloads.get": lambda c, a: c.downloads.get(a["id"])}\n')
        p.write("src/app/worker/schedules.py", 'SCHEDULES = {"sweep": lambda c: c.downloads.cancel("old")}\n')
        for surface, folder, mod in [("webhooks", "providers", "stripe"), ("realtime", "channels", "downloads"), ("mcp", "handlers", "downloads"),
                                     ("events", "topics", "downloads"), ("cli", "commands", "downloads")]:
            p.edit(f"src/app/interface/{surface}/app.py", "HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)\n",
                   f"from .{folder} import {mod}\n\nHANDLERS: list = [\n    {mod},\n")
        for entry, service in [("webhook stripe paid", "DownloadsService.request"), ("ws progress", "DownloadsService.get"),
                               ("tool fetch", "DownloadsService.request"), ("event media.removed", "DownloadsService.cancel"),
                               ("cli downloads.get", "DownloadsService.get"), ("job download", "DownloadsService.run"),
                               ("schedule sweep", "DownloadsService.cancel")]:
            with self.subTest(entry):
                ok, detail = self.entry(p, entry, service)
                self.assertTrue(ok, detail)
                ok, _ = self.entry(p, entry, "DownloadsService.nope")  # kayıt var ama başka metodu çağırıyor
                self.assertFalse(ok)
        self.assertFalse(self.entry(p, "webhook github paid", "DownloadsService.request")[0])  # sağlayıcı dosyası yok
        self.assertEqual(lay.check(p.root)[0], [])

    def test_anchor_lists_every_entry_with_its_chain(self):
        p = Downloader()
        out = p.cli("anchor").stdout.split("girişler")[1]
        self.assertIn("interface/http       çekirdek zincir: request_id · hata tablosu: 5 kod", out)
        self.assertIn("interface/api        /v1 zincir: (çekirdek)", out)
        self.assertIn("POST /v1/downloads → downloads.downloads.request", out)
        self.assertIn("job download → downloads.downloads.run", out)

    def test_surface_templates_run_on_fastapi(self):
        py = os.environ.get("NIGHTSHIFT_FASTAPI_PYTHON", sys.executable)
        if subprocess.run([py, "-c", "import fastapi, httpx"], capture_output=True).returncode != 0:
            self.skipTest("FastAPI yok (NIGHTSHIFT_FASTAPI_PYTHON ile FastAPI'li bir python ver)")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lay.init(root, "backend", "nosql", None)
            for name in ("admin", "webhooks", "realtime", "mcp", "events", "cli"):
                lay.scaffold(root, "interface", name, None, "last")
            res = subprocess.run([py, "-I", "-W", "ignore", str(PKG / "tests" / "surface_smoke.py"), str(root / "src")],
                                 capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertNotIn("FAIL", res.stdout)
