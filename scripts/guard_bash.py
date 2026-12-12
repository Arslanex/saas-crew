#!/usr/bin/env python3
"""PreToolUse(Bash) koruması: nightshift:tester ve nightshift:reviewer yalnız izin listesindeki komutları koşar.

Girdi stdin'de hook JSON'u. Engel: çıkış kodu 2 + stderr gerekçe. Ayrıştıramazsa engeller.
nightshift:writer için yalnız iş yaşam döngüsü komutları (open/close/approve/...) engellenir.
nightshift:deployer okur ve dağıtım dosyalarını yalnız statik doğrular (docker compose config --quiet, shellcheck, cloudflared
ingress validate); container başlatamaz, sunucuya, ağa, sırlara ve uzak docker'a erişemez.
Alt ajan olmayan çağrılara (ana oturum) karışmaz. Test: python3 guard_bash.py --self-test
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import re
import fnmatch
import shlex
import sys
from pathlib import Path

READONLY = {"grep", "rg", "cat", "ls", "find", "head", "tail", "wc", "pwd", "cd", "echo"}   # echo: çıkış kodunu görmek için ($? ; $( ) ve yönlendirme ayrıca engellenir)
GIT_READ = {"status", "diff", "log", "show", "rev-parse", "ls-files", "ls-tree", "blame", "cat-file", "describe",
            "merge-base", "shortlog", "name-rev", "rev-list", "for-each-ref", "branch", "worktree"}
BRANCH_LIST_FLAGS = {"-a", "-r", "-v", "-vv", "--list", "--show-current", "--all", "--remotes", "--contains", "--merged", "--no-merged"}
NIGHTSHIFT_READ = {"report", "beat", "block", "status", "show", "scope", "area", "next", "gate"}
NIGHTSHIFT_WRITER_DENIED = {"open", "claim", "round", "approve", "reject", "close", "cancel", "take", "archive", "rescope"}
PLAN_READ = {"", "tasks", "show", "check", "backlog"}   # nightshift plan alt komutları: bunlar dışındakiler (init, phase, add, approve, drop) ana oturumun
LAYOUT_READ = {"check", "audit", "anchor", "flow", "flow-diff", "verify", "plan", "impact", "draft", "api", "find", "errors", "packages", "system"}   # tester/reviewer: yalnız okuyan alt komutlar
ISSUE_AGENT = {"draft", "list"}   # alt ajan nightshift'in kendi engeli için yalnız taslak yazar; göstermek ve göndermek ana oturumun (kullanıcı onayıyla)
DISCOVER_READ = {"", "questions", "group", "files"}   # keşif notlarını okumak; run/answer/report/finalize ana oturumun
LAYOUT_WRITER = LAYOUT_READ | {"scaffold"}                     # taban listesi ve init insan/ana oturum işidir
FIND_DENIED = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
SAFE_REDIRECTS = re.compile(r"\s*\d?>\s*/dev/null|\s*2>&1|\s*&>\s*/dev/null")


class Deny(Exception):
    pass


LAYOUT_DEPLOYER = LAYOUT_READ | {"deploy"}
DEPLOY_LINTERS = {"shellcheck", "actionlint", "hadolint", "yamllint"}   # yalnız dosya argümanıyla (seçenek program koşturabilir)
COMPOSE_VALUE_OPTS = {"-f", "--file", "--env-file", "--profile", "--ansi", "--progress"}
GIT_DEPLOYER = {"status", "diff", "log", "show", "add", "commit", "rev-parse", "ls-files", "mv"}
GIT_DENY_ARGS = ("--output", "--ext-diff", "--exec", "--upload-pack", "--receive-pack", "-o")
SECRET_FILE = re.compile(r"^\.env(\..+)?$", re.I)
SECRET_OK = (".example", ".sample", ".template")
SECRET_DIRS = {".ssh", ".aws", ".docker", ".gnupg", ".kube", ".config", ".netrc", ".npmrc", ".pypirc", ".git-credentials",
               ".azure", ".gcloud", "credentials", ".password-store"}
NIGHTSHIFT_BIN = (Path(__file__).resolve().parent.parent / "bin" / "nightshift")
# 1.1 öncesi ad; bin/crew yalnız bin/nightshift'e geçer. Koruma ikisini aynı komut sayar.
NAMES = ("nightshift", "crew")
BINS = (NIGHTSHIFT_BIN, NIGHTSHIFT_BIN.parent / "crew")


def load_nightshift():
    path = Path(__file__).resolve().parent.parent / "bin" / "nightshift"
    loader = importlib.machinery.SourceFileLoader("nightshift_lib", str(path))
    spec = importlib.util.spec_from_loader("nightshift_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def split_segments(command: str) -> list[str]:
    """Tırnak dışında ; | & newline ile böler. Tırnak dışı > < , `$(` , `<<` ve tek & engellenir."""
    command = SAFE_REDIRECTS.sub(" ", command)
    segments, cur, quote, i = [], "", "", 0
    while i < len(command):
        ch, nxt = command[i], command[i + 1] if i + 1 < len(command) else ""
        if ch == "\\" and quote != "'":
            cur += ch + nxt
            i += 2
            continue
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif quote == '"':
            if ch == '"':
                quote = ""
            elif ch == "`" or (ch == "$" and nxt == "("):
                raise Deny("komut değiştirme ($(...) ya da ``) engelli" + HINT)
        elif ch == "$" and nxt in "'\"":
            raise Deny("$'...' ve $\"...\" tırnakları engelli")
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (not cur or cur[-1].isspace()):
            raise Deny("yorum (#) engelli: kabuk ve koruma satırı farklı okur")
        elif ch == "`" or (ch == "$" and nxt in "(" ) or (ch == "$" and nxt == "{"):
            raise Deny("komut değiştirme ya da değişken genişletme engelli" + HINT)
        elif ch == ">" or (ch == "<" and nxt in "<("):
            raise Deny("yönlendirme, heredoc ve süreç değiştirme engelli" + HINT)
        elif ch == "<":
            raise Deny("girdi yönlendirmesi engelli")
        elif ch in ";\n|" or (ch == "&" and nxt == "&"):
            segments.append(cur)
            cur = ""
            i += 2 if (ch in "|&" and nxt == ch) else 1
            continue
        elif ch == "&":
            raise Deny("arka plan çalıştırma (&) engelli")
        cur += ch
        i += 1
    if quote:
        raise Deny("kapanmamış tırnak")
    segments.append(cur)
    return [s.strip() for s in segments if s.strip()]


def project_commands(project_dir: str | None) -> set[str]:
    """ownership.yaml'daki test ve lint komutlarının her bir segmenti."""
    if not project_dir:
        return set()
    nightshift = load_nightshift()
    allowed: set[str] = set()
    for row in ((nightshift.Project(Path(project_dir)).ownership().get("areas")) or {}).values():
        for key in ("test", "lint"):
            for cmd in row.get(key) or []:
                for seg in split_segments(str(cmd)):
                    allowed.add(" ".join(shlex.split(seg)))
    return allowed


WRAPPERS = {"env", "command", "exec", "nohup", "time", "builtin", "nice", "sudo", "xargs", "stdbuf", "caffeinate", "ionice",
            "setsid", "doas", "arch", "unbuffer", "taskpolicy"}
# Değer alan seçenekler: `nice -n 5 x`, `stdbuf -o 0 x` gibi yazımlarda değer asıl komut sanılmasın.
WRAPPER_VALUE = {"nice": {"-n", "--adjustment"}, "stdbuf": {"-i", "-o", "-e", "--input", "--output", "--error"},
                 "caffeinate": {"-t", "-w"}, "ionice": {"-c", "-n", "-p", "-P", "-u", "--class", "--classdata"},
                 "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "-R", "-T", "--user", "--group", "--close-from",
                          "--chdir", "--host", "--prompt", "--role", "--type", "--other-user", "--chroot", "--command-timeout"},
                 "exec": {"-a"}, "taskpolicy": {"-c", "-d", "-g", "-p", "-t", "-l"}, "arch": {"-e"}, "doas": {"-u", "-C"},
                 "env": {"-u", "-C", "--unset", "--chdir"}}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
STATE = (".claude/work", ".claude/plan", ".claude/discover", ".claude/nightshift", ".claude/crew", "arch/decisions.yaml", "arch/product.md", "arch/baseline.json")


# Argümanını komut olarak koşturmayan git alt komutları: içlerinde nightshift adı geçmesi serbest (git grep -n crew take)
GIT_PLAIN = {"grep", "log", "add", "commit", "diff", "show", "mv", "rm", "status", "blame", "restore"}


def known_heads() -> set[str]:
    return {*NAMES, *WRAPPERS, *SHELLS, *READONLY, *INLINE, *RUNNERS, *AWKS, "git", "gh", "xargs", "timeout", "find", "python", "python3"}


def unwrap(tokens: list[str]) -> list[str]:
    """Sarmalayıcıları (env, command, xargs, python .../nightshift, /yol/nightshift) soyar: asıl komut başa gelir.
    Yazarın nightshift yasakları çıplak 'nightshift' sözcüğüne bağlı kalmasın diye."""
    while tokens:
        name = os.path.basename(tokens[0])
        if name != name.lower() and (name.lower() in known_heads() or re.fullmatch(r"python[\d.]*", name.lower())):
            # macOS'ta dosya sistemi büyük-küçük harfe duyarsız: CREW, NightShift, NICE, Bash aynı programı koşar
            raise Deny(f"komut adı küçük harfle yazılır: {name}")
        if "=" in tokens[0] and not tokens[0].startswith(("-", "=")):
            tokens = tokens[1:]
        elif name in WRAPPERS:
            rest = tokens[1:]
            while rest and (rest[0].startswith("-") or ("=" in rest[0] and name == "env")):
                rest = rest[2:] if rest[0] in WRAPPER_VALUE.get(name, ()) else rest[1:]
            tokens = rest
        elif re.fullmatch(r"python[\d.]*", name):
            script = next((t for t in tokens[1:] if not t.startswith("-")), "")
            if os.path.basename(script).lower() not in NAMES:
                break
            tokens = ["nightshift"] + tokens[tokens.index(script) + 1:]
        elif name in NAMES:
            return ["nightshift"] + tokens[1:]
        else:
            break
    return tokens


def subcommand(tokens: list[str], start: int) -> str:
    """Alt komut: seçenekleri ve değerlerini (--who x) atlayarak ilk sözcük. `nightshift plan --who x approve` da approve'dur."""
    i = start
    while i < len(tokens) and tokens[i].startswith("-"):
        i += 1 if "=" in tokens[i] or tokens[i] == "--" else 2   # `--` değer almaz: `plan -- approve` approve'dur
    return tokens[i] if i < len(tokens) else ""


def is_secret(token: str) -> bool:
    """Sır dosyasına ya da kimlik klasörüne değen argüman: .env, .ENV, .env.production, HEAD:.env, -f.env, --x=.env,
    ~/.ssh/..., ve nokta ile başlayan glob (.e*, .en?). Örnek dosyalar (.env.example) serbest."""
    values = {token, token.split("=", 1)[-1], token.split(":", 1)[-1]}
    if token.startswith("-") and not token.startswith("--") and len(token) > 2:
        values.add(token[2:])   # bitişik kısa seçenek değeri: -f.env
    for v in values:
        v = v.rstrip("/")
        if v.startswith("~"):
            return True
        parts = [x for x in v.replace("\\", "/").split("/") if x]
        if {x.lower() for x in parts} & SECRET_DIRS:
            return True
        name = parts[-1] if parts else ""
        if SECRET_FILE.match(name) and not name.lower().endswith(SECRET_OK):
            return True
        if name.startswith(".") and any(c in name for c in "*?["):
            return True
    return False


def env_token(token: str) -> bool:
    """Argüman bir .env dosyasını gösteriyor (örnekler hariç): değeri okunmaz, nightshift env adları ve dolu/boş bilgisini verir."""
    for v in {token, token.split("=", 1)[-1], token.split(":", 1)[-1], token[2:] if token[:1] == "-" and token[1:2] != "-" else token}:
        if re.search(r"\{[^{}]*\.\.[^{}]*\}", v):
            return True   # aralık açılımı ({n..n}, {a..z}) her harfi üretebilir; ajanın buna ihtiyacı yok
        size = 1
        for g in re.findall(r"\{([^{}]*,[^{}]*)\}", v):
            size *= g.count(",") + 1
        if size > 256 or v.count("{") > 16:
            return True   # açılımı çok büyük: üretmeden reddet (bellek ve süre)
        for x in braces(v):   # açılım bütün argümana: {./.env,x} yol parçası taşır
            if re.search(r"\{[^{}]*,[^{}]*\}", x):
                return True   # açılım sınırı aşıldı ({,}{,}{,}{,}{,}.{env,x}): içeriği bilinmiyor, güvenli yön
            if env_name(x.rstrip("/").replace("\\", "/").rsplit("/", 1)[-1]):
                return True
    return False


def braces(name: str, depth: int = 0) -> list[str]:
    """Kabuğun süslü parantez açılımı (.{env,x} -> .env, .x); iç içe ve çok gruplu da açılır, sınırlı."""
    m = re.search(r"\{([^{}]*,[^{}]*)\}", name)
    if not m or depth > 4:
        return [name]
    return [y for x in m.group(1).split(",") for y in braces(name[:m.start()] + x + name[m.end():], depth + 1)]


def env_name(name: str) -> bool:
    """Ad .env dosyası ya da ona açılabilecek bir glob mu. Kabukta *, ? ve [..] baştaki noktayla eşleşmez:
    yalnız literal noktayla başlayan glob'a bakılır; ilk meta karaktere kadarki önek .env ile uyuşuyorsa reddedilir
    (.env*, .en?, .[e]nv, .*, .e*.staging). `ls src/*`, `cat *` serbesttir."""
    if SECRET_FILE.match(name) and not name.lower().endswith(SECRET_OK + (".dist",)):
        return True
    if not name.startswith(".") or not any(c in name for c in "*?["):
        return False
    prefix = re.split(r"[*?\[]", name, maxsplit=1)[0]
    if not (".env".startswith(prefix) or prefix.startswith(".env")):
        return False
    return not any(name.lower().endswith(ok) for ok in SECRET_OK + (".dist",))


ENV_NAMES = (".env", ".env.local", ".env.production", ".env.staging", ".env.development", ".env.dev", ".env.test",
             ".env.prod", ".env.ci", ".env.docker", ".env.bak", ".env.backup", ".env.old")
CODE_EXT = {"py", "pyi", "ts", "tsx", "js", "jsx", "mjs", "cjs", "json", "yaml", "yml", "md", "toml", "txt", "sql", "html",
            "css", "scss", "sh", "cfg", "ini", "lock", "vue", "svelte", "go", "rs", "java", "kt", "rb", "php"}


def _values(tokens: list[str], *names: str) -> list[str]:
    """--ad=değer, --ad değer ve kısa -X değer / -Xdeğer biçimlerindeki değerler (sırayla)."""
    out = []
    for i, t in enumerate(tokens):
        for n in names:
            if t == n and i + 1 < len(tokens):
                out.append(tokens[i + 1])
            elif n.startswith("--") and t.startswith(n + "="):
                out.append(t[len(n) + 1:])
            elif not n.startswith("--") and t.startswith(n) and len(t) > len(n):
                out.append(t[len(n):])
    return out


def _candidates(patterns: list[str]) -> list[str]:
    """Denetlenecek sır adları: bilinen .env adları ve desenin kuyruğundan türeyen .env.<ek> (kod uzantıları hariç)."""
    out = list(ENV_NAMES)
    for x in patterns:
        m = re.search(r"\.([A-Za-z0-9_-]+)$", x)
        if m and m.group(1).lower() not in CODE_EXT:
            out.append(".env." + m.group(1))
    return out


def _excludes_all_env(pattern: str) -> bool:
    """Dışlama deseni her .env* adını kapsıyor mu: yalnız '.env*', '.en*', '.e*', '.*' biçimi (önek + tek *)."""
    return pattern.endswith("*") and not any(c in pattern[:-1] for c in "*?[{") and ".env".startswith(pattern[:-1])


GREP_VALUE = {"-e", "-f", "-A", "-B", "-C", "-m", "-d", "-D", "--regexp", "--file", "--max-count",
              "--after-context", "--before-context", "--directories", "--devices", "--label"}   # --color/--context değerini yalnız = ile alır


def _grep_paths(args: list[str]) -> list[str]:
    """grep'in yol argümanları: seçenek ve değerleri atılır; -e yoksa ilk serbest argüman desendir."""
    free, skip = [], False
    for t in args:
        if skip:
            skip = False
            continue
        if t == "--":
            continue
        if t.startswith("-") and t != "-":
            skip = t in GREP_VALUE
            continue
        free.append(t)
    # desen -e/-f ile verildiyse (kısa kümede de: -ne, -nf) konumsal desen yoktur; hepsi yoldur
    given = any(t.startswith(("--regexp", "--file=")) or t == "--file" or (t.startswith("-") and not t.startswith("--") and
                re.search(r"[ef]", t.lstrip("-").split("A")[0].split("B")[0].split("C")[0].split("m")[0])) for t in args)
    return free if given else free[1:]


SAFE_GREP_SHORT = set("nicvlLqshHowxEFGPbuUTZaIz")   # özyineleme, gizli dosya ya da dizin seçeneği olmayan kısa bayraklar
SAFE_GREP_LONG = ("--line-number", "--ignore-case", "--no-ignore-case", "--count", "--files-with-matches",
                  "--files-without-match", "--only-matching", "--with-filename", "--no-filename", "--word-regexp",
                  "--line-regexp", "--invert-match", "--extended-regexp", "--fixed-strings", "--basic-regexp",
                  "--perl-regexp", "--quiet", "--silent", "--max-count", "--after-context", "--before-context",
                  "--context", "--regexp", "--file", "--color", "--colour", "--include", "--exclude", "--byte-offset",
                  "--text", "--binary-files", "--null", "--label")


def _safe_grep_short(cluster: str) -> bool:
    """-nA3, -in gibi küme yalnız güvenli bayraklardan mı oluşuyor; değer alan harften (A B C m e f) sonrası değerdir."""
    for ch in cluster[1:]:
        if ch in "ABCmef":
            return True
        if ch not in SAFE_GREP_SHORT:
            return False
    return True


RG_VALUE = set("ABCmMefjEtTrg")   # rg'de değer alan kısa bayraklar (kümede kalan ya da sonraki token değerdir)


def rg_globs(args: list[str]) -> list[str]:
    """rg'nin glob'ları sırayla: -g X, -gX, --glob=X, --iglob X ve kümenin sonundaki g (-ig X, -Sg'*')."""
    out, i = [], 0
    while i < len(args):
        t = args[i]
        if t in ("--glob", "--iglob"):
            out.append(args[i + 1] if i + 1 < len(args) else "")
            i += 2
            continue
        if t.startswith(("--glob=", "--iglob=")):
            out.append(t.split("=", 1)[1])
        elif t.startswith("-") and not t.startswith("--") and len(t) > 1:
            for k, ch in enumerate(t[1:], 1):
                if ch in RG_VALUE:
                    value = t[k + 1:]
                    if not value:
                        value = args[i + 1] if i + 1 < len(args) else ""
                        i += 1
                    if ch == "g":
                        out.append(value)
                    break
        i += 1
    return out


def recursive_env_leak(tokens: list[str], cwd: str | None = ".") -> str:
    """Özyinelemeli arama .env dosyasının içeriğini de basar: dışlanmadıkça reddedilir (boş: sorun yok). İhtiyatlı okunur:
    grep'te r/R taşıyan her kısa küme (-rA0) ve her uzun önek (--recur, --direc=...) özyineleme sayılır; --include varsa
    hiçbiri bir .env adına uymamalı (BSD'de sonraki --include dışlamayı geri alır), yoksa .env* dışlaması şart; rg'de her
    .env adı için son eşleşen glob kazanır (pozitif glob gizli dosyaya da girer); git grep --untracked/--no-index kapalı."""
    if not tokens:
        return ""
    cmd = os.path.basename(tokens[0])
    args = tokens[1:]
    longs = [t.split("=", 1)[0] for t in args if t.startswith("--") and len(t) > 2]
    shorts = [t for t in args if t.startswith("-") and not t.startswith("--") and len(t) > 1]
    if cmd in ("grep", "egrep", "fgrep"):
        # Claude Code'un grep'i (ugrep) dizin argümanını -r olmadan da gizli dosyalarla tarar; -NUM, -S, --depth da
        # özyinelemedir. Beyaz liste: bilinen güvenli kısa/uzun seçenekler ve dosya olduğu kesin yollar dışındaki her şey
        # (., src, glob, cd sonrası göreli yol, tanınmayan seçenek) özyineleme sayılır
        dirs = [x for x in _grep_paths(args) if x != "-" and (any(c in x for c in "*?[{") or
                (cwd is None and not os.path.isabs(x)) or not os.path.isfile(os.path.join(cwd or "/", x)))]
        recursive = bool(dirs) or any(not _safe_grep_short(t) for t in shorts) \
            or any(not t.startswith(SAFE_GREP_LONG) for t in longs)
        if not recursive:
            return ""
        if any(t == "--include" or t == "--exclude" or (t.startswith(("--inc", "--exc")) and not t.startswith(("--include=", "--exclude=")))
               for t in args):
            return "grep -r: --include/--exclude yalnız bitişik yazılır (--include='*.py', --exclude='.env*')"
        includes = [t[len("--include="):] for t in args if t.startswith("--include=")]
        excludes = [t[len("--exclude="):] for t in args if t.startswith("--exclude=")]
        if includes:   # beyaz liste: yalnız *.<kod uzantısı>
            if all(re.fullmatch(r"\*\.[A-Za-z0-9]+", x) and x[2:].lower() in CODE_EXT for x in includes):
                return ""
        elif any(_excludes_all_env(x) for x in excludes):
            return ""
        return "grep -r .env dosyasını da okur: --exclude='.env*' ekle ya da --include ile dosya türünü sınırla"
    if cmd == "rg":
        us = sum(t.count("u") for t in shorts) + sum(1 for t in longs if t.startswith("--unr"))
        hidden = any(t.startswith("--hid") for t in longs) or any("." in t for t in shorts) or us >= 2
        globs = rg_globs(args)
        risky = [g for g in globs if not g.startswith("!") and not
                 (re.fullmatch(r"\*\.[A-Za-z0-9]+", g) and g[2:].lower() in CODE_EXT)]   # pozitif glob gizli süzgeci aşar
        loose = any(t.startswith(("--ig", "--glob-c", "--type-a")) for t in longs)
        if (hidden or risky or loose) and not (globs and globs[-1].startswith("!") and _excludes_all_env(globs[-1][1:])):
            return "rg .env dosyasını da okur (--hidden/-uu ya da -g ile): en sona -g '!.env*' ekle"
        return ""
    if cmd == "git" and any(t.startswith("--no-i") for t in args):
        return "git --no-index izlenmeyen .env'i okur (git diff/grep --no-index): izlenen dosyalarla çalış"
    if cmd == "git" and "grep" in args and any(t.startswith("--un") for t in args):
        return "git grep --untracked izlenmeyen .env'i okur: izlenen dosyalarda ara (bayraksız git grep)"
    return ""


def exclusion_values(tokens: list[str]) -> set[int]:
    """Dışlama deseni olan argümanların yeri (dosya okumaz; .env denetimi bunlara bakmaz): --exclude=..., --glob=!...,
    -g'den hemen sonra gelen !... ve bitişik -g!..."""
    out = set()
    for i, t in enumerate(tokens):
        if t.startswith(("--exclude=", "--glob=!", "--iglob=!", "-g!")):
            out.add(i)
        elif t.startswith("!") and i > 0 and tokens[i - 1] in ("-g", "--glob", "--iglob"):
            out.add(i)
    return out


def unquoted_paren(seg: str) -> bool:
    """Tırnak dışında ( var mı: zsh'te glob niteleyicisi (*(D)) ve gruplama (.e(n)v) gizli dosyaları açar."""
    quote, esc = "", False
    for ch in seg:
        if esc:
            esc = False
        elif ch == "\\" and quote != "'":
            esc = True
        elif quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            return True
    return False


SHELL_FLAGS = {"--norc", "--noprofile", "--login", "--posix", "--restricted", "--verbose", "--noediting", "--no-rcs",
               "--no-globalrcs"}   # değer almayan, tanınan uzun kabuk seçenekleri


def shell_text(tokens: list[str]) -> str | None:
    """bash/sh/zsh çağrısındaki komut metni: -c (kümede de: -ec, -lc) varsa seçeneklerden ve -o/-O değerlerinden sonraki ilk
    konumsal; betik dosyası koşuluyorsa None. Stdin'den okuyan kabuk (dosyasız, -s), tanınmayan uzun seçenek ve okunamayan
    bayrak reddedilir: komut metninin yeri belirsiz kalmasın."""
    command_mode, i = False, 1
    while i < len(tokens):
        t = tokens[i]
        if t == "--":
            i += 1
            break
        if t in ("--rcfile", "--init-file"):
            i += 2
            continue
        if t.startswith("--"):
            if t not in SHELL_FLAGS:
                raise Deny(f"kabuk seçeneği tanınmıyor ({t}): komutu doğrudan yaz")
            i += 1
            continue
        if t[:1] in "-+" and len(t) > 1:
            if not re.fullmatch(r"[-+][A-Za-z]+", t):
                raise Deny(f"kabuk bayrağı okunamadı ({t}): komutu doğrudan yaz")
            letters = t[1:]
            if "s" in letters:
                raise Deny("kabuğa stdin'den betik verilmez (-s): komutu doğrudan yaz")
            command_mode = command_mode or "c" in letters
            i += 1 + sum(1 for ch in letters if ch in "oO")   # -euo pipefail: her o/O bir değer tüketir
            continue
        break
    rest = tokens[i:]
    if command_mode:
        if not rest:
            raise Deny("kabuk -c metni bulunamadı")
        return rest[0]
    if not rest:
        raise Deny("kabuğa stdin'den betik verilmez (echo ... | bash): komutu doğrudan yaz")
    return None


def env_guard(segments: list[str], cwd: str | None) -> None:
    """.env içeriğine giden her yol: adı ya da glob'u, özyinelemeli arama, zsh parantezi; bash -c/sh -c metnine de iner.
    cd/pushd (sarmalayıcı ardında da) sonrası göreli yollar çözülemez sayılır."""
    moved = cwd is None
    for seg in segments:
        if unquoted_paren(seg):
            raise Deny("tırnak dışı parantez engelli (zsh'te glob niteleyicisi ve gruplama gizli dosyaları açar)")
        tokens = shlex.split(seg)
        skip = exclusion_values(tokens)
        if any(env_token(t) for n, t in enumerate(tokens) if n not in skip) and not is_nightshift_env(tokens):
            raise Deny(".env değeri okunmaz ve elle yazılmaz: anahtar adları, dolu/boş ve eksikler için nightshift env keys | nightshift env check")
        core = unwrap(list(tokens))
        grep = bool(core) and os.path.basename(core[0]) in ("grep", "egrep", "fgrep")
        # kabuk {a,b}'yi argümana açar (--include=*.{py,env}); rg glob'u kendisi açar, ham hâli denetlenir
        expanded = [y for t in core for y in braces(t)] if grep else core
        leak = recursive_env_leak(expanded, None if moved else cwd)
        if leak:
            raise Deny(leak)
        for head in command_heads(core) if core else []:   # timeout 5 bash -c, uv run sh -c, find -exec sh -c
            if os.path.basename(head[0]) in SHELLS:
                text = shell_text(head)
                if text is not None:
                    env_guard(split_segments(text), None if moved else cwd)
        moved = moved or (bool(core) and core[0] in ("cd", "pushd", "popd"))




def is_nightshift_env(tokens: list[str]) -> bool:
    t = [x for x in tokens if not x.startswith("python")]
    return len(t) > 1 and (t[0] in NAMES or os.path.basename(t[0]) in NAMES) and t[1] == "env"


def check_git_write(tokens: list[str]) -> None:
    """Yazar ve deployer: git yalnız iş worktree'sinde; push ve uzak işlemler kapalı."""
    rest = tokens[1:]
    while rest and rest[0].startswith("-"):   # genel seçenekler: -C <yol>, -c <ayar>, --git-dir=..., --work-tree ...
        opt = rest[0]
        if opt in ("-C", "--git-dir", "--work-tree") or opt.startswith(("--git-dir=", "--work-tree=")):
            target = opt.split("=", 1)[1] if "=" in opt else (rest[1] if len(rest) > 1 else "")
            if not re.search(r"-wt/W-\d{4}(/|$)", target):
                raise Deny(f"git {opt.split('=')[0]} yalnız iş worktree'sine (…-wt/W-xxxx); ana checkout'a ve başka depoya yazma yazara kapalı")
        rest = rest[1:] if "=" in opt or opt not in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[2:]
    if rest and rest[0] in ("push", "remote", "send-email", "request-pull", "fetch", "pull", "clone", "submodule"):
        raise Deny(f"git {rest[0]} kapalı; dışa açık işlem ana oturumun ve kullanıcının")


def check_compose(tokens: list[str]) -> None:
    """docker yalnız 'docker compose [-f ...] [--env-file ...] config --quiet': dosyayı doğrular, hiçbir şey basmaz ve
    başlatmaz. Container başlatmak deployer'a kapalı: compose dosyasını kendisi yazdığından bu kod koşturmak olurdu."""
    if len(tokens) < 2 or tokens[1] != "compose":
        raise Deny("docker yalnız 'docker compose ... config --quiet' ile (run, exec, push, login, context ve uzak host kapalı)")
    i = 2
    while i < len(tokens) and tokens[i].startswith("-"):
        name, eq, _ = tokens[i].partition("=")
        if name not in COMPOSE_VALUE_OPTS:
            raise Deny(f"docker compose {name} seçeneği deployer'a kapalı")
        i += 1 if eq else 2
    if i >= len(tokens) or tokens[i] != "config":
        raise Deny("docker compose yalnız 'config --quiet' (doğrulama); container başlatmak, kurmak ve çekmek kullanıcının ya da tester'ın")
    rest = tokens[i + 1:]
    if not {"-q", "--quiet"} & set(rest):
        raise Deny("docker compose config yalnız --quiet ile (çıktı .env değerlerini açar)")
    if any(r not in ("-q", "--quiet", "--no-interpolate", "--no-normalize", "--no-path-resolution", "--no-consistency") for r in rest):
        raise Deny("docker compose config yalnız --quiet (ve --no-interpolate gibi doğrulama bayrakları) alır")


WT = re.compile(r"^(.*-wt/W-\d{4})(/|$)")
GLOB = re.compile(r"[*?\[]")


class Ctx:
    """Deployer komutunun bağlamı: çalışma dizini ve iş worktree'si. Deployer yalnız worktree'nin içini okur: worktree
    yalnız depoya kayıtlı dosyaları taşır, .env gibi git dışı sırlar orada yoktur."""

    def __init__(self, cwd: str):
        self.cwd = os.path.normpath(cwd or os.getcwd())
        m = WT.match(self.cwd)
        self.wt = m.group(1) if m else None

    def path(self, token: str) -> str:
        """Yol argümanını worktree içine çözer; dışındaysa Deny."""
        if not token or token.startswith("~") or any(c in token for c in "{}$`"):
            raise Deny(f"yol {token!r}: ~, {{}} ve $ deployer'da kapalı")
        full = os.path.normpath(token if os.path.isabs(token) else os.path.join(self.cwd, token))
        if self.wt is None:
            m = WT.match(full)
            if not m:
                raise Deny(f"{token}: deployer yalnız iş worktree'sinin (…-wt/W-xxxx) içini okur; önce cd <worktree> ya da mutlak yol")
            self.wt = m.group(1)
        if not (full == self.wt or full.startswith(self.wt + "/")):
            raise Deny(f"{token}: iş worktree'sinin ({self.wt}) dışında")
        probe = full[:GLOB.search(full).start()] if GLOB.search(full) else full
        probe = probe if not GLOB.search(full) else os.path.dirname(probe) or "/"
        real, realwt = os.path.realpath(probe), os.path.realpath(self.wt)
        if not (real == realwt or real.startswith(realwt + "/")):
            raise Deny(f"{token}: bağ worktree dışına çıkıyor")
        if is_secret(full):
            raise Deny(f"{token}: sır dosyası")
        return full


def _paths(tokens: list[str], value_opts: set[str]) -> list[str]:
    """Seçenek olmayan argümanlar; değer alan seçeneğin değeri atlanır."""
    out, skip = [], False
    for tok in tokens:
        if skip:
            skip = False
            continue
        if tok.startswith("-") and tok != "-":
            if tok in value_opts:
                skip = True
            continue
        out.append(tok)
    return out


def check_git_deployer(tokens: list[str], ctx: Ctx) -> None:
    """git yalnız 'git -C <iş worktree'si> <okuma|add|commit|mv> ...'; genel seçenek, takma ad ve dış komut yok."""
    if len(tokens) < 4 or tokens[1] != "-C":
        raise Deny("git deployer'da yalnız 'git -C <worktree> <komut>' biçiminde")
    target = ctx.path(tokens[2])
    if target != ctx.wt:
        raise Deny("git -C iş worktree'sinin kendisi olmalı")
    sub, args = tokens[3], tokens[4:]
    if sub not in GIT_DEPLOYER:
        raise Deny(f"git {sub} deployer'a kapalı (izinli: {', '.join(sorted(GIT_DEPLOYER))})")
    if any(a.startswith(GIT_DENY_ARGS + ("--no-index", "-F", "--file", "-O", "--template", "--pathspec-from-file")) for a in args):
        raise Deny("git dosya okuyan/yazan ya da komut koşturan seçeneği kapalı (--output, --no-index, -F, -O, --ext-diff, --exec)")
    free = {i + 1 for i, a in enumerate(args) if a in ("-m", "--message")}   # commit iletisi serbest yazıdır
    if any(is_secret(a) for i, a in enumerate(args) if i not in free and not a.startswith(("-m", "--message="))):
        raise Deny(".env ve kimlik dosyaları deployer'a kapalı")
    if sub == "mv":
        paths = [os.path.relpath(ctx.path(os.path.join(ctx.wt, a) if not os.path.isabs(a) else a), ctx.wt)
                 for a in args if not a.startswith("-")]
        seed_move = len(paths) == 2 and is_seed(paths[0], "deploy/") and is_seed(paths[1], "")   # P5: deploy/seed -> kökteki seed/
        for rel in paths:
            if not seed_move and not deploy_kind(rel):
                raise Deny(f"git mv yalnız dağıtım dosyaları arasında: {rel}")


def is_seed(rel: str, prefix: str) -> bool:
    return rel == prefix + "seed" or rel.startswith(prefix + "seed/")


def check_mkdir_deployer(tokens: list[str], ctx: Ctx) -> None:
    """nightshift layout deploy taşımalarının hedef klasörü: yalnız 'mkdir -p', yalnız deploy/, .github/workflows/ ya da seed/ altında."""
    if len(tokens) < 3 or tokens[1] != "-p" or any(t.startswith("-") for t in tokens[2:]):
        raise Deny("mkdir yalnız 'mkdir -p <klasör>' biçiminde")
    for tok in tokens[2:]:
        rel = os.path.relpath(ctx.path(tok), ctx.wt)
        if not (rel.startswith("deploy/") or rel.startswith(".github/workflows") or is_seed(rel, "")):
            raise Deny(f"mkdir yalnız dağıtım klasörleri için (deploy/, .github/workflows/, seed/): {tok}")


def deploy_kind(rel: str) -> bool:
    loader = importlib.machinery.SourceFileLoader("nightshift_deploymap", str(Path(__file__).resolve().parent / "deploymap.py"))
    spec = importlib.util.spec_from_loader("nightshift_deploymap", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod.is_deploy_file(rel)


def check_nightshift_path(tokens: list[str]) -> list[str] | None:
    """nightshift çağrısı yalnız çıplak 'nightshift' ya da eklentinin kendi bin/nightshift dosyasıyla; aynı adlı başka dosya koşturulmaz."""
    head = tokens[0]
    if os.path.basename(head) != os.path.basename(head).lower() and os.path.basename(head).lower() in known_heads():
        raise Deny(f"komut adı küçük harfle yazılır: {os.path.basename(head)}")
    if head in NAMES:
        return ["nightshift"] + tokens[1:]
    if os.path.basename(head) in NAMES:
        if Path(head).resolve() not in [b.resolve() for b in BINS]:
            raise Deny("yalnız eklentinin nightshift komutu koşar")
        return ["nightshift"] + tokens[1:]
    if re.fullmatch(r"python[\d.]*", os.path.basename(head)):
        if len(tokens) > 1 and os.path.basename(tokens[1]) != os.path.basename(tokens[1]).lower() \
                and os.path.basename(tokens[1]).lower() in NAMES:
            raise Deny(f"komut adı küçük harfle yazılır: {os.path.basename(tokens[1])}")
        if len(tokens) < 2 or tokens[1].startswith("-") or Path(tokens[1]).resolve() not in [b.resolve() for b in BINS]:
            raise Deny("python deployer'a kapalı (yalnız eklentinin bin/nightshift dosyası: python3 <eklenti>/bin/nightshift ...)")
        return ["nightshift"] + tokens[2:]
    return None


def _prefix_of(tok: str, full: str) -> bool:
    name = tok.split("=", 1)[0]
    return len(name) >= 3 and full.startswith(name)


def check_report(tokens: list[str], role: str) -> None:
    """nightshift report: tek --role, o da rolün kendi yuvası (kısaltmalar da sayılır; komut kısaltmayı zaten reddeder)."""
    given = []
    for i, t in enumerate(tokens):
        if _prefix_of(t, "--role"):
            given.append(t.split("=", 1)[1] if "=" in t else (tokens[i + 1] if i + 1 < len(tokens) else ""))
    if len(given) != 1 or given[0] != role:
        raise Deny(f"nightshift report tek bir --role {role} ile (verilen: {', '.join(given) or '?'})")


def baseline_read_only(args: list[str]) -> bool:
    """nightshift layout baseline --list yazmaz (check'in özeti onu önerir); yazan biçim (bayraksız ya da --accept-growth) kapalı kalır.
    argparse kısaltmaları da sayılır: --l / --li… listeler, --a… büyütür."""
    flags = [a for a in args if a.startswith("--")]
    return any("--list".startswith(a) and len(a) >= 3 for a in flags) and not any(a.startswith("--a") for a in flags) \
        and all(a.startswith("--") for a in args)


def check_deployer(tokens: list[str], ctx: Ctx) -> None:
    cmd = tokens[0]
    if "=" in cmd and not cmd.startswith(("-", "=")):
        raise Deny(f"ortam değişkeni atamalı komut engelli: {cmd}")
    nightshift = check_nightshift_path(tokens)
    if nightshift is not None:   # nightshift dosya okumaz; not ve soru metni serbest yazıdır
        sub = nightshift[1] if len(nightshift) > 1 else ""
        if sub == "layout":
            lsub = nightshift[2] if len(nightshift) > 2 else ""
            if lsub == "baseline" and baseline_read_only(nightshift[3:]):
                return
            if lsub not in LAYOUT_DEPLOYER:
                raise Deny(f"nightshift layout {lsub or '?'} deployer'a kapalı (izinli: {', '.join(sorted(LAYOUT_DEPLOYER))})")
            if lsub == "audit" and any(t.startswith("--w") for t in nightshift[3:]):
                raise Deny("nightshift layout audit --write-tests yalnız ana oturum")
            if lsub == "draft" and any(t.startswith("--s") for t in nightshift[3:]):
                raise Deny("nightshift layout draft --sync akış dosyasına yazar; yalnız yazar")
            return
        if sub == "report":
            check_report(nightshift, "writer")
            if any(_prefix_of(t, "--verdict") or _prefix_of(t, "--gate") for t in nightshift):
                raise Deny("deployer yalnız yazar raporu bağlar (--verdict ve --gate kapalı)")
            return
        if sub == "issue":
            if subcommand(nightshift, 2) not in ISSUE_AGENT:
                raise Deny("nightshift issue yalnız taslak (draft) ve liste (list); göndermek ana oturumun")
            return
        if sub in ("plan", "discover"):
            s2 = subcommand(nightshift, 2)
            if s2 not in (PLAN_READ if sub == "plan" else DISCOVER_READ):
                raise Deny(f"nightshift {sub} {s2} yalnız ana oturumun")
            return
        if sub not in NIGHTSHIFT_READ | {"flag"}:
            raise Deny(f"nightshift {sub or '?'} deployer'a kapalı")
        return
    if cmd == "git":
        check_git_deployer(tokens, ctx)
        return
    if cmd == "mkdir":
        check_mkdir_deployer(tokens, ctx)
        return
    if cmd == "cd":
        if len(tokens) != 2:
            raise Deny("cd <worktree içi klasör>")
        ctx.cwd = ctx.path(tokens[1])
        return
    if cmd == "pwd":
        return
    if cmd == "docker":
        check_compose(tokens)
        i = 2
        while i < len(tokens) and tokens[i].startswith("-"):
            name, eq, val = tokens[i].partition("=")
            if name in ("-f", "--file", "--env-file"):
                ctx.path(val if eq else tokens[i + 1])
            i += 1 if eq else 2
        return
    if cmd == "cloudflared":
        rest = tokens[1:]
        if rest[:1] == ["tunnel"] and len(rest) >= 2:
            if rest[1] == "--config" and len(rest) >= 3:
                cfg, tail = rest[2], rest[3:]
            elif rest[1].startswith("--config="):
                cfg, tail = rest[1].split("=", 1)[1], rest[2:]
            else:
                cfg, tail = None, []
            if cfg and (tail == ["ingress", "validate"] or (len(tail) == 3 and tail[:2] == ["ingress", "rule"] and tail[2].startswith("http"))):
                ctx.path(cfg)
                return
        raise Deny("cloudflared yalnız 'tunnel --config <dosya> ingress validate|rule <url>'")
    if os.path.basename(cmd) in ("bash", "sh"):
        if len(tokens) != 3 or tokens[1] != "-n" or tokens[2].startswith(("-", "+")):
            raise Deny("kabuk yalnız sözdizimi sınaması için: bash -n <tek betik> (betik koşmak kapalı)")
        ctx.path(tokens[2])
        return
    if cmd in DEPLOY_LINTERS:
        if any(t.startswith("-") for t in tokens[1:]):
            raise Deny(f"{cmd} yalnız dosya argümanıyla (seçenekler başka program koşturabilir ya da dosya izleyebilir)")
        for tok in tokens[1:]:
            ctx.path(tok)
        return
    if cmd in ("cat", "ls", "wc", "head", "tail"):
        for tok in _paths(tokens[1:], {"-n", "-c"}):
            ctx.path(tok)
        return
    if cmd == "find":
        if FIND_DENIED & set(tokens) or {"-L", "-follow", "-H"} & set(tokens):
            raise Deny("find -delete/-exec/-fprint/-L engelli")
        starts = []
        for tok in tokens[1:]:
            if tok.startswith(("-", "(", "!")):
                break
            starts.append(tok)
        if not starts:
            raise Deny("find <worktree içi klasör> ... (başlangıç yolu açıkça)")
        for tok in starts:
            ctx.path(tok)
        return
    if cmd in ("grep", "rg"):
        if cmd == "rg" and any(t.startswith(("--pre", "--hostname-bin", "--search-zip", "--follow")) or re.fullmatch(r"-[A-Za-z]*[zL][A-Za-z]*", t) for t in tokens):
            raise Deny("rg: dış program ve bağ izleme seçenekleri kapalı")
        if cmd == "grep" and any(t.startswith(("-f", "--file", "-R", "--dereference")) for t in tokens):
            raise Deny("grep -f/-R kapalı")
        value = {"-e", "-A", "-B", "-C", "-m", "-g", "--glob", "-t", "--type", "-T", "--type-not", "--max-depth", "-d", "--directories", "-E" if False else "-e"}
        rest = _paths(tokens[1:], value)
        has_e = any(t == "-e" or t.startswith("--regexp") for t in tokens)
        paths = rest if has_e else rest[1:]
        recursive = cmd == "rg" or any(t in ("--recursive", "--directories", "-d") or t.startswith("--directories") or re.fullmatch(r"-[A-Za-z]*r[A-Za-z]*", t) for t in tokens)
        if recursive and not paths:
            raise Deny(f"{cmd} aranacak yolu açıkça ver (worktree içi)")
        for tok in paths:
            ctx.path(tok)
        return
    raise Deny(f"izin listesinde olmayan komut: {cmd} (deployer okur ve doğrular; koşturmaz)")


INLINE = {   # yorumlayıcı: (satır içi kod bayrakları, değer alan kısa harfler, değer alan uzun seçenekler)
    "python": ("c", "WXQ", ()), "pypy": ("c", "WX", ()), "ipython": ("c", "", ()),
    "node": ("ep", "rC", ("--require", "--import", "--loader", "--experimental-loader", "--input-type", "--title")),
    "tsx": ("ep", "r", ("--require", "--import", "--tsconfig")), "ts-node": ("ep", "rP", ("--require", "--project")),
    "deno": ("", "", ()), "bun": ("e", "r", ("--require", "--preload")), "perl": ("eE", "IMmlx", ()),
    "ruby": ("e", "rICEx", ()), "php": ("r", "dcz", ()), "fish": ("c", "", ()), "osascript": ("e", "l", ()),
    "pwsh": ("c", "", ()), "lua": ("e", "l", ()), "luajit": ("e", "l", ()), "Rscript": ("e", "", ()),
    "R": ("e", "", ()), "julia": ("e", "LJ", ()),
}
INLINE_LONG = {"--eval", "--print", "--command", "-command"}
CODE_MODULES = {"timeit", "pdb", "code", "cProfile", "profile", "trace", "runpy", "idlelib", "IPython", "asyncio"}
INFO_FLAGS = {"--version", "-V", "-VV", "-v", "-h", "--help", "--test", "--check", "--watch", "--help-env", "--help-xoptions"}
RUNNERS = {"uv": ("run",), "poetry": ("run",), "pipx": ("run",), "npx": (), "bunx": (), "pnpm": ("dlx", "exec"),
           "npm": ("exec", "x"), "yarn": ("dlx", "exec"), "pdm": ("run",), "hatch": ("run",), "rye": ("run",)}
RUNNER_VALUE = {"--with", "--from", "--python", "-p", "--package", "--env-file", "--directory", "--project", "--group",
                "--extra", "-w", "--with-requirements", "--index", "--index-url"}
AWKS = {"awk", "gawk", "nawk", "mawk"}
GIT_C_SAFE = ("user.", "color.", "core.quotepath", "core.autocrlf", "core.safecrlf", "commit.gpgsign", "tag.gpgsign",
              "init.defaultbranch", "advice.", "log.", "diff.renames", "diff.algorithm", "merge.conflictstyle",
              "status.", "i18n.", "pull.rebase", "fetch.prune")
EXEC_ENV = re.compile(r"(?!GIT_(AUTHOR|COMMITTER)_(NAME|EMAIL|DATE)=)(GIT_\w+|PAGER|EDITOR|VISUAL|LESSOPEN|LESSCLOSE)=(?!(true|:)$)")


def _interp_key(name: str) -> str:
    if re.fullmatch(r"python[\d.]*", name):
        return "python"
    if re.fullmatch(r"pypy[\d.]*", name):
        return "pypy"
    return name


def command_heads(tokens: list[str]) -> list[list[str]]:
    """Koşulan komutlar: baştaki, koşucuların (uv run, npx, timeout N, nice -n N) ardındaki ve find -exec içindekiler."""
    out, t = [], list(tokens)
    while t:
        out.append(t)
        name = os.path.basename(t[0])
        nxt = None
        if name in RUNNERS:
            k, subs = 1, RUNNERS[name]
            while k < len(t) and t[k].startswith("-") and t[k] != "-":
                k += 2 if t[k] in RUNNER_VALUE else 1
            if subs:
                if k < len(t) and t[k] in subs:
                    k += 1
                    while k < len(t) and t[k].startswith("-") and t[k] != "-":
                        k += 2 if t[k] in RUNNER_VALUE else 1
                    nxt = t[k:]
                elif name == "npx":
                    nxt = t[k:]
            else:
                nxt = t[k:]
            if any(a in ("-c", "--call") for a in t[1:k]):   # npx -c '…', npm exec -c '…': kabuk metni
                raise Deny(f"{name} -c kabuk metni koşturur: komutu doğrudan yaz")
        elif name in ("timeout", "gtimeout"):
            k = 1
            while k < len(t) and t[k].startswith("-"):
                k += 2 if t[k] in ("-s", "--signal", "-k", "--kill-after") else 1
            nxt = t[k + 1:]
        elif name == "find":
            for k, a in enumerate(t):
                if a in ("-exec", "-execdir", "-ok", "-okdir"):
                    end = next((m for m in range(k + 1, len(t)) if t[m] in (";", "+")), len(t))
                    out.extend(command_heads(t[k + 1:end]))
        if nxt and nxt[0] in ("-", "/dev/stdin"):
            raise Deny(f"{name} - kodu stdin'den koşturur: komutu dosyadan koştur")
        t = unwrap(nxt) if nxt else []
    return out


def inline_code(head: list[str]) -> str:
    """Komut başındaki yorumlayıcı satır içi koda ya da stdin'den koda bakıyor mu; bakıyorsa açıklama (boş: sorun yok)."""
    name = os.path.basename(head[0])
    if name in AWKS:
        prog = next((a for a in head[1:] if not a.startswith("-")), "")
        if "-f" not in head and re.search(r"system|getline|\|", prog):
            return f"{name} programı komut koşturur (system/getline/|)"
        return ""
    key = _interp_key(name)
    if key not in INLINE:
        return ""
    inline, value_letters, value_long = INLINE[key]
    if key == "deno":
        return f"deno {head[1]}" if len(head) > 1 and head[1] in ("eval", "repl") else ""
    k = 1
    while k < len(head):
        a = head[k]
        if a == "--":
            k += 1
            break
        if a == "-" or not a.startswith("-"):
            break
        if a.startswith("--"):
            base = a.split("=", 1)[0]
            if base in INLINE_LONG:
                return f"{name} {base}"
            k += 2 if base in value_long and "=" not in a else 1
            continue
        if a in INLINE_LONG:
            return f"{name} {a}"
        consumed = False
        for n, ch in enumerate(a[1:], 1):
            if ch in inline:
                return f"{name} -{ch}"
            if ch in value_letters:
                consumed = n == len(a) - 1   # değer ayrı token'da
                break
            if key in ("python", "pypy") and ch == "m":
                mod = a[n + 1:] or (head[k + 1] if k + 1 < len(head) else "")
                return f"{name} -m {mod}" if mod.split(".")[0] in CODE_MODULES else ""
        k += 2 if consumed else 1
    rest = head[k:]
    informational = any((a in INFO_FLAGS and not (key in ("python", "pypy") and a == "-v")) or a.startswith("--test")
                        for a in head[1:k])   # --version, node --test; python -v ayrıntılı kiptir, stdin'i koşar
    if (not rest and not informational) or (rest and rest[0] in ("-", "/dev/stdin", "/dev/fd/0")):
        return f"{name} kodu stdin'den okur"
    return ""


LOCAL_REF = re.compile(r"(HEAD|@|ORIG_HEAD|HEAD@\{\d+\}|[0-9a-f]{7,40})([~^]\d*)*")


_CWD: str | None = None   # decide() komutun klasörünü buraya koyar: argümanın yol mu dal mı olduğu git'e sorulur


def _ref_like(a: str) -> bool:
    """git'e sorulamazsa (klasör depo değil): nokta, sonda / ya da joker olmayan argüman dal sayılır."""
    return bool(a) and not a.startswith("-") and "." not in a and not a.endswith("/") and not any(c in a for c in "*?[:")


def _foreign(arg: str, surely_ref: bool) -> bool:
    """Argüman başka bir dalı ya da etiketi gösteriyor mu? HEAD'e göre, ORIG_HEAD ve commit kimliği yereldir. Yol mu
    dal mı belirsizse önce disk (var olan dosya ya da klasör yoldur), sonra git'in kendisi karar verir."""
    if not arg or LOCAL_REF.fullmatch(arg):
        return False
    if surely_ref:
        return True
    if _CWD and os.path.exists(os.path.join(_CWD, arg)):
        return False
    try:
        rc = subprocess.run(["git", "-C", _CWD or ".", "rev-parse", "--verify", "-q", "--end-of-options", f"{arg}^{{commit}}"],
                            capture_output=True, timeout=5).returncode
        inside = subprocess.run(["git", "-C", _CWD or ".", "rev-parse", "--git-dir"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        rc, inside = 1, False
    return rc == 0 if inside else _ref_like(arg)


RESET_MODES = ("--hard", "--soft", "--mixed", "--keep", "--merge")


def foreign_ref(rest: list[str]) -> str | None:
    """Başka dalın içeriğini iş dalına alan biçimler: checkout <ref> <yol>, restore --source <ref>, reset <ref>.
    Ref HEAD'e göre ya da commit kimliği değilse (main, release-1.4.0, nightshift/W-0002) onu döner. Bu bir ret
    listesidir: olağan biçimleri durdurur; asıl güvence kapanışın kapsam ve türetilen dosya denetimidir."""
    if not rest:
        return None
    sub, args = rest[0], rest[1:]
    head = args[:args.index("--")] if "--" in args else args
    pos = [a for a in head if not a.startswith("-")]
    if sub == "checkout" and pos and ("--" in args or len(pos) >= 2):
        return pos[0] if _foreign(pos[0], "--" in args) else None
    if sub == "restore":
        for i, a in enumerate(args):
            key = a.split("=", 1)[0]
            val = None
            if len(key) >= 4 and "--source".startswith(key):          # --sou, --source=…
                val = a.split("=", 1)[1] if "=" in a else (args[i + 1] if i + 1 < len(args) else "")
            else:
                m = re.fullmatch(r"-([A-Za-z]*?)s(.*)", a)           # -s main, -smain, -Ws main, -sorigin/main
                if m and not a.startswith("--"):
                    val = m.group(2) or (args[i + 1] if i + 1 < len(args) else "")
            if val and _foreign(val, True):
                return val
        return None
    if sub == "reset" and pos:
        mode = any(len(a) >= 4 and any(m.startswith(a) for m in RESET_MODES) for a in head if a.startswith("--"))
        return pos[0] if _foreign(pos[0], mode or "--" in args) else None
    return None


def check_writer_git(t: list[str]) -> None:
    """Yazarın git'i: komut koşturan ayarlar (alias, pager, external diff, hook yolu…) kapalı; -c yalnız güvenli anahtarlar."""
    k = 1
    while k < len(t) and t[k].startswith("-"):
        opt = t[k]
        if opt in ("-c", "--config-env") or opt.startswith(("-c", "--config-env=")):
            val = opt.split("=", 1)[1] if opt.startswith("--config-env=") else (opt[2:] if opt.startswith("-c") and len(opt) > 2
                                                                                 else (t[k + 1] if k + 1 < len(t) else ""))
            if not val.lower().startswith(GIT_C_SAFE):
                raise Deny(f"git -c {val.split('=')[0]} yazara kapalı (takma ad ve komut koşturan ayarlar); izinli: user.*, color.*, core.quotepath …")
        k += 2 if opt in ("-c", "-C", "--config-env", "--git-dir", "--work-tree", "--namespace") else 1
    if k < len(t) and t[k] == "config":
        args = [a for a in t[k + 1:] if not a.startswith("-")]
        reading = any(a in ("--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin") for a in t[k + 1:]) \
            or (args[:1] == ["get"]) or (len(args) == 1 and args[0] not in ("set", "unset", "edit"))
        if not reading:
            raise Deny("git config yazmak yazara kapalı (takma ad, pager, hook yolu komut koşturabilir); okuma serbest")


def check_segment(seg: str, extra: set[str], role: str) -> None:
    tokens = shlex.split(seg)
    if not tokens:
        return
    cmd = tokens[0]
    joined = " ".join(tokens)
    if any(joined == e or joined.startswith(e + " ") for e in extra):
        return  # ownership.yaml'daki kapı komutu, ortam ataması dahil, olduğu gibi izinli (deployer test koşmaz: tester'ın)
    if role == "writer":
        tokens = unwrap(tokens)
        if not tokens:
            return
        if os.path.basename(tokens[0]) == "git":   # /usr/bin/git, ./git: kurallar adla değil komutla eşleşir
            tokens = ["git", *tokens[1:]]
        cmd = tokens[0]
        if cmd.startswith("$") or cmd == "eval":
            raise Deny(f"{cmd.split()[0]} yazara kapalı: koşacak komut değişkenden ya da metinden gelir, denetlenemez")
        if os.path.basename(cmd) in SHELLS:
            text = shell_text(tokens)
            if text is None:
                return  # betik dosyası koşmak: yazarın kendi worktree işi (içeriği guard görmez; bkz. docs/architecture/safety.md)
            for inner in split_segments(text):
                check_segment(inner, extra, role)
            return
        raw = shlex.split(seg)
        if any(EXEC_ENV.match(a) for a in raw[:len(raw) - len(tokens)] + raw[:1]):
            raise Deny("GIT_*, PAGER, EDITOR ataması yazara kapalı: komut koşturabilir")
        if "xargs" in [os.path.basename(a) for a in raw] and os.path.basename(cmd) in ("git", "gh", *NAMES):
            raise Deny(f"xargs {os.path.basename(cmd)} yazara kapalı: alt komut stdin'den gelir, denetlenemez")
        for head in command_heads(tokens)[1:]:   # koşucu ve find -exec ardındaki komutlar
            check_segment(shlex.join(head), extra, role)
        for m, a in enumerate(raw):   # env -S 'python3 -c …', xargs -I {} sh -c '…': metin ya da komut arada kalabilir
            if a in ("-S", "--split-string") and m + 1 < len(raw) or a.startswith("--split-string="):
                check_segment(a.split("=", 1)[1] if "=" in a else raw[m + 1], extra, role)
            name = os.path.basename(a)
            if m > 0 and name.lower() in NAMES and os.path.basename(cmd).lower() not in (*NAMES, *READONLY) \
                    and not (cmd == "git" and subcommand(tokens, 1) in GIT_PLAIN):
                # sarmalayıcı listesi hiç bitmez (arch, script, time -o, python3 -X dev …): nightshift adı nerede geçerse
                # ardındaki alt komut da yazar kuralıyla denetlenir
                check_segment(shlex.join(["nightshift", *raw[m + 1:]]), extra, role)
            if m == 0 or ("/" in a and not a.startswith(("/", "./", "../"))):   # tests/python bir yoldur, komut değil
                continue
            if name in SHELLS and any(re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", b) for b in raw[m + 1:]):
                text = shell_text(raw[m:])
                if text is not None:
                    for inner in split_segments(text):
                        check_segment(inner, extra, role)
            elif _interp_key(name) in INLINE or name in AWKS:
                why = inline_code(raw[m:])
                if why and "stdin" not in why:
                    raise Deny(f"satır içi kod yazara kapalı ({why}): kodu kapsamdaki bir dosyaya yaz ve koş")
        why = inline_code(tokens)
        if why:
            raise Deny(f"satır içi kod yazara kapalı ({why}): kodu kapsamdaki bir dosyaya yaz ve koş (diff'te görünür, inceleyici okur)")
        if cmd == "git":
            check_writer_git(tokens)
            if "rebase" in tokens and any(a.startswith("--e") or (re.match(r"-[A-Za-z]", a) and "x" in a.split("=")[0])
                                          for a in tokens[tokens.index("rebase") + 1:]):
                raise Deny("git rebase --exec komut koşturur; yazara kapalı")
            if any(t in ("filter-branch", "mergetool", "difftool") for t in tokens) or \
                    ("bisect" in tokens and "run" in tokens[tokens.index("bisect") + 1:]):
                raise Deny("git bisect run, difftool, mergetool ve filter-branch komut koşturur; yazara kapalı")
            if "grep" in tokens and any(t.startswith(("-O", "--open-files-in-pager", "--open-files")) for t in tokens[tokens.index("grep") + 1:]):
                raise Deny("git grep -O komut koşturur; yazara kapalı")
            rest = tokens[1:]
            while rest and rest[0].startswith("-"):   # genel seçenekler: -C <yol>, -c <ayar>, --git-dir=..., --work-tree ...
                opt = rest[0]
                if opt in ("-C", "--git-dir", "--work-tree") or opt.startswith(("--git-dir=", "--work-tree=")):
                    target = opt.split("=", 1)[1] if "=" in opt else (rest[1] if len(rest) > 1 else "")
                    if not re.search(r"-wt/W-\d{4}(/|$)", target):
                        raise Deny(f"git {opt.split('=')[0]} yalnız iş worktree'sine (…-wt/W-xxxx); ana checkout'a ve başka depoya yazma yazara kapalı")
                rest = rest[1:] if "=" in opt or opt not in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[2:]
            if rest and rest[0] in ("push", "remote", "send-email", "request-pull"):
                raise Deny(f"git {rest[0]} yazara kapalı; dışa açık işlem ana oturumun ve kullanıcının")
            if rest and rest[0] in ("tag", "switch", "fetch", "pull", "clone", "submodule", "worktree"):
                raise Deny(f"git {rest[0]} yazara kapalı: dal, etiket ve uzak depo kararı kullanıcının; commit iş dalında kalır")
            if rest and (rest[0] in ("cherry-pick", "am", "read-tree", "update-ref", "commit-tree") or (rest[0] in ("merge", "rebase") and rest[1:] not in
                                                                            (["--abort"], ["--quit"], ["--continue"], ["--skip"]))):
                raise Deny(f"git {rest[0]} yazara kapalı: başka dalın işi iş dalına girmez (kapanış kapsam dışı dosya diye "
                           "reddeder); bağımlı olunan işin dalı nightshift claim ile birleşir, ana dal kapanışta birleşir")
            foreign = foreign_ref(rest)
            if foreign:
                raise Deny(f"git {rest[0]} {foreign} yazara kapalı: başka dalın dosyası iş dalına alınmaz; yalnız HEAD'e göre "
                           "ya da commit kimliğiyle (iş tabanı) geri alınır. Yol kastedildiyse -- ile yaz: git "
                           f"{rest[0]} -- {foreign}")
            if rest and rest[0] == "checkout" and any(x in ("-b", "-B", "--orphan") for x in rest[1:]):
                raise Deny("git checkout -b yazara kapalı: dal kararı kullanıcının")
            if rest and rest[0] == "branch" and any(not x.startswith("-") or x in ("-m", "-M", "-d", "-D", "-c", "-C", "-f") for x in rest[1:]):
                raise Deny("git branch ile dal açmak, silmek ya da adlandırmak yazara kapalı: dal kararı kullanıcının")
        if cmd == "gh":
            raise Deny("gh yazara kapalı (PR, sürüm, API dışa açık işlemdir)")
        if cmd not in READONLY and cmd not in ("git", *NAMES) and any(m in t for t in tokens[1:] for m in STATE):
            raise Deny("iş kayıtları, plan, kararlar ve taban listesi yazara kapalı (nightshift komutları yazar)")
    if "=" in cmd and not cmd.startswith(("-", "=")):
        raise Deny(f"ortam değişkeni atamalı komut engelli: {cmd}")
    if cmd in NAMES:
        while len(tokens) > 1 and tokens[1] == "--":   # argparse baştaki -- işaretini yutar: `nightshift -- approve`
            tokens = [tokens[0], *tokens[2:]]
        sub = tokens[1] if len(tokens) > 1 else ""
        if "$" in sub or "`" in sub:
            raise Deny("nightshift alt komutu değişkenle verilmez; açıkça yaz")
        if sub == "layout":
            lsub = tokens[2] if len(tokens) > 2 else ""
            allowed = LAYOUT_WRITER if role == "writer" else LAYOUT_READ
            if lsub == "baseline" and baseline_read_only(tokens[3:]):
                return
            if lsub not in allowed:
                raise Deny(f"nightshift layout {lsub or '?'} bu role kapalı (izinli: {', '.join(sorted(allowed))})")
            if lsub == "audit" and any(t.startswith("--w") for t in tokens[3:]):   # kısaltma da (--wr) yazar
                raise Deny("nightshift layout audit --write-tests tüm akış dosyalarına yazar; yalnız ana oturum (insan onayıyla)")
            if lsub == "draft" and role != "writer" and any(t.startswith("--s") for t in tokens[3:]):
                raise Deny("nightshift layout draft --sync akış dosyasına yazar; yalnız yazar (tester ve inceleyici okur)")
            return
        if sub == "discover":
            dsub = subcommand(tokens, 2)
            if dsub not in DISCOVER_READ:
                raise Deny(f"nightshift discover {dsub} yalnız ana oturumun; okuma: nightshift discover [questions|group|files]")
            return
        if sub == "plan":
            psub = subcommand(tokens, 2)
            if psub not in PLAN_READ:
                raise Deny(f"nightshift plan {psub} yalnız ana oturumun (koordinatör); okuma: nightshift plan [tasks|show|check|backlog]")
            return
        if sub == "flag":
            if role == "tester":
                raise Deny("tester bayrak açmaz; kırmızı kapıyı raporla")
            if role == "reviewer" and "--backlog" not in tokens:
                raise Deny("reviewer yalnız nightshift flag <iş> <hedef> \"<neden>\" --backlog --topic <konu> --severity <önem> ile birikime yazar")
            return
        if sub == "env":   # okuma herkesin (değer basmaz); yazma ana oturumun (kullanıcı onayıyla)
            if subcommand(tokens, 2) not in ("", "keys", "check"):
                raise Deny("nightshift env set/unset yalnız ana oturumun (kullanıcı onayıyla); okuma: nightshift env keys | nightshift env check")
            return
        if sub == "issue":
            isub = subcommand(tokens, 2)
            if isub not in ISSUE_AGENT:
                raise Deny(f"nightshift issue {isub or '?'} yalnız ana oturumun (kullanıcıya gösterir, onayıyla gönderir); alt ajan taslak yazar: nightshift issue draft")
            return
        if sub == "report":  # her rol yalnız kendi raporunu yazar
            check_report(tokens, role)
            return
        if role == "writer":
            if sub in NIGHTSHIFT_WRITER_DENIED:
                raise Deny(f"nightshift {sub} yazara kapalı; işi ana oturum yürütür")
            return
        if sub not in NIGHTSHIFT_READ:
            raise Deny(f"nightshift {sub or '?'} bu role kapalı (izinli: {', '.join(sorted(NIGHTSHIFT_READ))})")
        return
    if role == "writer":
        return
    if cmd == "git":
        rest = tokens[1:]
        while rest and rest[0] == "-C" and len(rest) > 1:
            rest = rest[2:]
        if not rest or rest[0].startswith("-"):
            raise Deny("git genel seçenekleri engelli (yalnız -C <yol>)")
        sub, args = rest[0], rest[1:]
        if sub not in GIT_READ:
            raise Deny(f"git {sub} yazma ya da tanınmayan komut")
        if any(a.startswith("--output") for a in args):
            raise Deny("git --output dosya yazar")
        if sub == "branch":
            flags = [x for x in args if x.startswith("-")]
            positional = [x for x in args if not x.startswith("-")]
            listing = any(f in ("--list", "--contains", "--merged", "--no-merged") for f in flags)
            if any(f not in BRANCH_LIST_FLAGS for f in flags) or (positional and not listing):
                raise Deny("git branch yalnız listeleme için")
        if sub == "worktree" and (not args or args[0] != "list"):
            raise Deny("git worktree yalnız list")
        return
    if cmd == "sed":   # yalnız satır aralığı okuma: sed -n 'A,Bp' <dosya>...; -i, w, e ve başka betik yazar ya da koşturur
        if len(tokens) >= 4 and tokens[1] == "-n" and re.fullmatch(r"\d+(,\d+)?p", tokens[2]) and not any(t.startswith("-") for t in tokens[3:]):
            return
        raise Deny("sed yalnız satır aralığı okumak için: sed -n 'A,Bp' <dosya>")
    if cmd in READONLY:
        if cmd == "find" and FIND_DENIED & set(tokens):
            raise Deny("find -delete/-exec/-fprint engelli")
        if cmd == "rg" and any(t.startswith("--pre") for t in tokens):
            raise Deny("rg --pre komut çalıştırır")
        return
    near = sorted(e for e in extra if e.split(" ", 1)[0] == cmd)
    if near:   # kapı komutu değiştirilerek koşuldu: nightshift'in hatası değil, komut olduğu gibi (sonuna ek yapılabilir) koşulur
        raise Deny(f"kapı komutu olduğu gibi koşulur (yalnız sonuna argüman eklenebilir): {near[0]}; araya bayrak eklenmez")
    raise Deny(f"izin listesinde olmayan komut: {cmd}")


OLD_SLUG = "arslanex/saas-" + "crew"   # 1.1 öncesi depo adı; GitHub eski adı yeni depoya yönlendirir


def nightshift_repo_slug() -> str:
    try:
        meta = json.loads((Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        m = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", str(meta.get("repository") or ""))
        return m.group(1).lower() if m else ""
    except (OSError, ValueError):
        return ""


def check_main(payload: dict) -> tuple[bool, str]:
    """Ana oturuma tek kural: nightshift deposuna issue ya da yorum elle açılmaz; yalnız nightshift issue send ile
    (temizlenmiş ve kullanıcıya gösterilmiş metin). Komutu ayrıştırmaya çalışmaz (sarmalayıcı, $(...), bash -c
    biçimleri çoktur): nightshift deposunun adı ve gh geçiyorsa, issue yazan bir fiil ya da issues API'si varsa engeller."""
    command = (payload.get("tool_input") or {}).get("command")
    slug = nightshift_repo_slug()
    if not isinstance(command, str) or not slug:
        return True, ""
    flat = re.sub(r"[\"'\\]", "", command).lower()
    if not any(x in flat for x in (slug, OLD_SLUG)) or not re.search(r"(?:^|[\s;&|(`/])gh(?=\s)", flat):
        return True, ""
    if re.search(r"\bissues?\b[^;&|]*?\b(?:create|new|comment|edit|reopen|transfer)\b", flat) or re.search(r"\bapi\b[^;&|]*?/issues", flat):
        return False, ("nightshift deposuna issue yalnız nightshift issue send ile açılır (metin temizlenir ve önce kullanıcıya "
                       "gösterilir): nightshift issue draft → nightshift issue show → kullanıcı onayı → nightshift issue send")
    return True, ""


def decide(payload: dict, project_dir: str | None = None, extra: set[str] | None = None) -> tuple[bool, str]:
    role = {"nightshift:tester": "tester", "nightshift:reviewer": "reviewer", "nightshift:writer": "writer",
            "nightshift:deployer": "deployer"}.get(str(payload.get("agent_type") or ""))
    if role is None:
        return check_main(payload)
    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str) or not command.strip():
        return False, "komut okunamadı"
    try:
        extra = extra if extra is not None else project_commands(project_dir)
        ctx = Ctx(str(payload.get("cwd") or os.getcwd()))
        global _CWD
        _CWD = ctx.cwd
        segments = split_segments(command)
        if role != "deployer":   # deployer yalnız worktree'yi okur (check_deployer)
            env_guard(segments, ctx.cwd)
        for seg in segments:
            if role == "deployer":
                tokens = shlex.split(seg)
                if tokens:
                    cmd = tokens[0]
                    if "=" in cmd and not cmd.startswith(("-", "=")) or os.path.basename(cmd) in WRAPPERS:
                        raise Deny(f"ortam ataması ve sarmalayıcı ({cmd}) deployer'a kapalı: komutu doğrudan yaz")
                    check_deployer(tokens, ctx)
                continue
            check_segment(seg, extra, role)
    except Deny as exc:
        msg = str(exc)
        if msg.endswith(HINT):
            msg = msg[:-len(HINT)] + hint_for(payload["agent_type"])
        return False, f"{payload['agent_type']}: {msg}"
    except ValueError as exc:
        return False, f"komut ayrıştırılamadı: {exc}"
    return True, ""


HINT = "\x00ipucu"   # ret mesajının sonuna role göre yol gösterici eklenir (decide)


def hint_for(agent: str) -> str:
    if agent in ("nightshift:writer", "nightshift:deployer"):
        return " — dosya değiştirmek için Edit/Write aracını kullan; çok satırlı commit mesajı için birden çok -m ver; testi nightshift gate W-xxxx test -- <yol> ile koş"
    if agent.startswith("nightshift:"):
        return " — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi nightshift gate W-xxxx test -- <yol> ile koş"
    return ""


def self_test() -> int:
    extra = {"uv run pytest", "ruff check ."}
    cases = [
        ("nightshift:reviewer", "echo x > /tmp/x", False), ("nightshift:reviewer", "git diff --name-only", True),
        ("nightshift:reviewer", "git diff --name-only | wc -l", True), ("nightshift:reviewer", "cat $(ls)", False),
        ("nightshift:reviewer", "git commit -m x", False), ("nightshift:reviewer", "git -C /w status", True),
        ("nightshift:reviewer", "git push", False), ("nightshift:tester", "rm -rf x", False), ("nightshift:tester", "mv a b", False),
        ("nightshift:tester", "sed -i s/a/b/ f", False), ("nightshift:tester", "cat .env*", False), ("nightshift:writer", "cat .en?", False),
        ("nightshift:reviewer", "head .[e]nv", False), ("nightshift:reviewer", "cat cfg/.*", False), ("nightshift:tester", "ls *.py", True),
        ("nightshift:reviewer", "cat .env.example", True), ("nightshift:reviewer", "sed -n 55,110p tests/a.py", True),
        ("nightshift:tester", "ls src/*", True), ("nightshift:reviewer", "grep -n foo *", False), ("nightshift:writer", "cat *", True),
        ("nightshift:reviewer", "wc -l tests/*", True), ("nightshift:writer", "ls *.local", True), ("nightshift:tester", "cat cfg/*env", True),
        ("nightshift:reviewer", "ls .git*", True), ("nightshift:reviewer", "cat .e*.staging", False), ("nightshift:writer", "cat .{env,x}", False),
        ("nightshift:tester", "cat .e{nv,x}", False), ("nightshift:reviewer", "cat {a,.env}", False), ("nightshift:reviewer", "cat .env.st*", False),
        ("nightshift:reviewer", "cat .env.ex*", False), ("nightshift:writer", "cat {a,b}.py", True),
        ("nightshift:reviewer", "cat {./.env,x}", False), ("nightshift:tester", "cat {src/.env,x}", False), ("nightshift:writer", "cat .en{u..w}", False),
        ("nightshift:reviewer", "cat .e{n..n}v", False), ("nightshift:writer", "cat {,}{,}{,}{,}{,}.{env,x}", False),
        ("nightshift:tester", "cat {.,.}/{.,.}/{.,.}/{.,.}/{.,.}/{.env,x}", False), ("nightshift:reviewer", "git log @{u}..HEAD", True),
        ("nightshift:writer", "cat {a,{b,{c,{d,{e,{f,.env}}}}}}", False),
        ("nightshift:reviewer", "grep -rn KEY .", False), ("nightshift:tester", "grep -r KEY src", False), ("nightshift:writer", "grep -Rn KEY .", False),
        ("nightshift:reviewer", "grep --recursive KEY .", False), ("nightshift:reviewer", "grep -d recurse KEY .", False),
        ("nightshift:reviewer", "grep -rn KEY --exclude=.env* .", True), ("nightshift:tester", "grep -rn KEY --exclude='.env*' src", True),
        ("nightshift:tester", "grep -rn KEY --exclude .env* src", False), ("nightshift:reviewer", "cat !.env", True), ("nightshift:writer", "cat '!/../.env'", False),
        ("nightshift:reviewer", "grep -rn KEY --include=*.py .", True), ("nightshift:reviewer", "grep -rn KEY --include=.env* .", False),
        ("nightshift:reviewer", "grep -rn KEY --exclude=*.pyc .", False), ("nightshift:reviewer", "grep -n KEY src/a.py", True),
        ("nightshift:reviewer", "rg KEY .", True), ("nightshift:tester", "rg --hidden KEY .", False), ("nightshift:writer", "rg -uu KEY .", False),
        ("nightshift:reviewer", "rg -u -u KEY .", False), ("nightshift:reviewer", "rg -. KEY .", False), ("nightshift:reviewer", "rg -u KEY .", True),
        ("nightshift:reviewer", "rg --hidden -g '!.env*' KEY .", True), ("nightshift:tester", "rg -uu --glob=!.env* KEY .", True),
        ("nightshift:writer", "git grep --untracked KEY", False), ("nightshift:writer", "git grep --no-index KEY", False),
        ("nightshift:writer", "git grep -n KEY", True),
        ("nightshift:reviewer", "grep -rA0 K .", False), ("nightshift:reviewer", "grep -rC2 K .", False), ("nightshift:reviewer", "grep -rm1 K .", False),
        ("nightshift:reviewer", "grep --recur K .", False), ("nightshift:reviewer", "grep --dereference-rec K .", False),
        ("nightshift:reviewer", "grep --direc=recurse K .", False), ("nightshift:reviewer", "grep -rn K --exclude='.env*' --include='*' .", False),
        ("nightshift:reviewer", "grep -rn K --exclude='.env*' --include '*.py' .", False), ("nightshift:reviewer", "grep -n -A2 K src/a.py", True),
        ("nightshift:reviewer", "rg --hidden -g '!.env*' -g '*' K .", False), ("nightshift:reviewer", "rg --hidden -g '*.py' -g '!.env*' K .", True),
        ("nightshift:reviewer", "rg --hid K .", False), ("nightshift:reviewer", "rg -g '*' K .", False), ("nightshift:reviewer", "rg -g '*env*' K .", False),
        ("nightshift:reviewer", "rg -g '*.staging' K .", False), ("nightshift:reviewer", "rg --hidden -g '!.env*' -g '*nv' K .", False),
        ("nightshift:reviewer", "rg -g '*.py' -g '!.env*' K .", True), ("nightshift:reviewer", "rg --hidden '-g!.env*' K .", True),
        ("nightshift:reviewer", "grep -rnA2 K .", False), ("nightshift:reviewer", "grep -r5 K .", False), ("nightshift:reviewer", "grep --rec K .", False),
        ("nightshift:reviewer", "grep --di=recurse K .", False), ("nightshift:reviewer", "grep -r --include=*.staging K .", False),
        ("nightshift:reviewer", "grep -r --exclude=.e*[vln] K .", False), ("nightshift:reviewer", "grep -r --exclude=.env* --include=*nv K .", False),
        ("nightshift:reviewer", "grep -r --exclude=.e* K .", True), ("nightshift:reviewer", "grep -r --include=*.ts --include=*.tsx K src", True),
        ("nightshift:reviewer", "cat *(D)", False), ("nightshift:tester", "ls *(.D)", False), ("nightshift:reviewer", "grep -n 'f(.*)' src/a.py", True),
        ("nightshift:writer", "git grep --no-ind K", False), ("nightshift:reviewer", "grep -n K .", False), ("nightshift:reviewer", "grep -n K src", False),
        ("nightshift:reviewer", "grep -2 K src/a.py", False), ("nightshift:reviewer", "grep -n K src/a.py tests/a.py", True),
        ("nightshift:reviewer", "grep -n --exclude='.env*' K .", True), ("nightshift:tester", "git diff | grep -n K", True),
        ("nightshift:reviewer", "grep -e K -e L src/a.py", True), ("nightshift:reviewer", "grep -A3 K src/a.py", True),
        ("nightshift:reviewer", "rg --hidden -g '!.env*' -g 'sub/**' K .", False), ("nightshift:reviewer", "rg -g 'sub/*' K .", False),
        ("nightshift:reviewer", "grep --color K .", False), ("nightshift:reviewer", "grep --colour K .", False),
        ("nightshift:reviewer", "grep --color=never K src/a.py", True), ("nightshift:reviewer", "cd src && grep -n K a.py", False),
        ("nightshift:reviewer", "grep -n K src/a.py && cd src", True),
        ("nightshift:writer", "builtin cd src && grep -n K a.py", False), ("nightshift:writer", "command cd src && grep -n K a.py", False),
        ("nightshift:writer", "bash -c 'cat .env'", False), ("nightshift:writer", "sh -c 'grep -rn K .'", False),
        ("nightshift:writer", "bash -c 'cd src && grep -n K a.py'", False), ("nightshift:writer", "sh -c 'head .env'", False),
        ("nightshift:reviewer", "grep -S K src/a.py", False), ("nightshift:reviewer", "grep --depth=2 K src/a.py", False),
        ("nightshift:reviewer", "grep -f src/a.py .", False), ("nightshift:reviewer", "grep --file=src/a.py src", False),
        ("nightshift:reviewer", "grep -f src/a.py tests/a.py", True),
        ("nightshift:reviewer", "grep -r K --include=*.{py,env} .", False), ("nightshift:reviewer", "grep -r K --include=*.x* .", False),
        ("nightshift:reviewer", "grep -r K --include=*.{py,ts} .", True), ("nightshift:reviewer", "grep -in K src/a.py", True),
        ("nightshift:reviewer", "rg -g 'src/**' K .", False), ("nightshift:reviewer", "rg -g '*.{py,env}' K .", False),
        ("nightshift:reviewer", "rg --iglob '*ENV*' K .", False), ("nightshift:reviewer", "rg --type-add 'e:*nv' -te K .", False),
        ("nightshift:reviewer", "rg -g '*.py' K .", True), ("nightshift:reviewer", "rg -g 'src/**' -g '!.env*' K .", True),
        ("nightshift:reviewer", "cat *env(D)", False), ("nightshift:reviewer", "cat .e(n)v", False), ("nightshift:reviewer", "grep -n 'f(x)' src/a.py", True),
        ("nightshift:writer", "git grep --unt K", False), ("nightshift:reviewer", "rg -ig '*' K .", False), ("nightshift:writer", "bash -eo pipefail -c 'git push'", False),
        ("nightshift:writer", "bash -euo pipefail -c 'cat .env'", False), ("nightshift:writer", "bash -co pipefail 'git push'", False),
        ("nightshift:writer", "bash -eO extglob -c 'git push'", False), ("nightshift:writer", "zsh --emulate sh -c 'git push'", False),
        ("nightshift:writer", "bash -euo pipefail -c 'ls src'", True),
        ("nightshift:writer", "python3 -c 'import os'", False), ("nightshift:writer", "uv run python -c 'print(1)'", False),
        ("nightshift:writer", "python3 -Ic 'x'", False), ("nightshift:writer", "node -e 'x'", False), ("nightshift:writer", "node --eval=x", False),
        ("nightshift:writer", "perl -ne 'print' f", False), ("nightshift:writer", "ruby -e x", False), ("nightshift:writer", "deno eval x", False),
        ("nightshift:writer", "fish -c 'git push'", False), ("nightshift:writer", "env python3 -c x", False),
        ("nightshift:writer", "python3 -m pytest -c pytest.ini", True), ("nightshift:writer", "python3 scripts/gen.py -c x", True),
        ("nightshift:writer", "uv run python -m app.cli", True), ("nightshift:writer", "node scripts/build.js -e x", True),
        ("nightshift:writer", "git -c alias.x=push x", False), ("nightshift:writer", "git config alias.p push", False),
        ("nightshift:writer", "python3 -W ignore -c x", False), ("nightshift:writer", "python3 -X dev -c x", False),
        ("nightshift:writer", "node -r x -e 1", False), ("nightshift:writer", "node --require x -e 1", False), ("nightshift:writer", "perl -I lib -e 1", False),
        ("nightshift:writer", "ruby -r json -e 1", False), ("nightshift:writer", "php -d a=b -r x", False), ("nightshift:writer", "echo x | python3 -", False),
        ("nightshift:writer", "echo x | python3", False), ("nightshift:writer", "echo 1 | node", False), ("nightshift:writer", "python3 /dev/stdin", False),
        ("nightshift:writer", "python3 -m timeit -s x pass", False), ("nightshift:writer", "python3 -m pdb -c x a.py", False),
        ("nightshift:writer", "awk 'BEGIN{system(\"git push\")}'", False), ("nightshift:writer", "echo push | xargs git", False),
        ("nightshift:writer", "npx tsx -e 1", False), ("nightshift:writer", "tsx -e 1", False), ("nightshift:writer", "npx ts-node -e 1", False),
        ("nightshift:writer", "npx -c 'git push'", False), ("nightshift:writer", "npm exec -c 'git push'", False), ("nightshift:writer", "pypy3 -c 1", False),
        ("nightshift:writer", "timeout 5 sh -c 'git push'", False), ("nightshift:writer", "find . -maxdepth 0 -exec sh -c 'git push' ';'", False),
        ("nightshift:writer", "xargs -I {} sh -c 'git push'", False), ("nightshift:writer", "env -S 'python3 -c x'", False),
        ("nightshift:writer", "git -c diff.external=x diff", False), ("nightshift:writer", "GIT_EXTERNAL_DIFF=x git diff", False),
        ("nightshift:writer", "git -c core.pager=x log", False), ("nightshift:writer", "git config include.path /tmp/x", False),
        ("nightshift:writer", "git commit -m 'alias support for x'", True), ("nightshift:writer", "git add aliases.py", True),
        ("nightshift:writer", "ruby -Itest test/x_test.rb", True), ("nightshift:writer", "perl -MFile::Temp script.pl", True),
        ("nightshift:writer", "pytest tests/python -c pytest.ini", True), ("nightshift:writer", "uv run pytest -q", True),
        ("nightshift:writer", "uv run alembic upgrade head", True), ("nightshift:writer", "npx vitest run", True), ("nightshift:writer", "npm test", True),
        ("nightshift:writer", "npx eslint src -c .eslintrc.json", True), ("nightshift:writer", "pip install -e .", True),
        ("nightshift:writer", "uv pip install --python python3 -e .", True), ("nightshift:writer", "which python3", True),
        ("nightshift:writer", "git -c core.quotepath=off status", True), ("nightshift:writer", "git config user.name", True),
        ("nightshift:writer", "node --experimental-vm-modules node_modules/.bin/jest", True), ("nightshift:writer", "python3 -m pytest -q", True),
        ("nightshift:writer", "awk '{print $1}' f", True), ("nightshift:writer", "python3 --version", True), ("nightshift:writer", "node -v", True),
        ("nightshift:writer", "uv run python --version", True), ("nightshift:writer", "node --test", True), ("nightshift:writer", "node --test --require ./s.js", True),
        ("nightshift:writer", "GIT_AUTHOR_NAME=t git commit -m x", True), ("nightshift:writer", "EDITOR=true git commit --amend --no-edit", True),
        ("nightshift:writer", "EDITOR=vim git commit", False), ("nightshift:writer", "python3 -m asyncio", False),
        ("nightshift:writer", "timeout 5 bash -c 'cat .e*'", False), ("nightshift:writer", "git rebase --exec 'make' HEAD~1", False),
        ("nightshift:writer", "uv run -", False), ("nightshift:writer", "echo x | python3 -v", False),
        ("nightshift:writer", "git rebase --exe x HEAD~1", False), ("nightshift:writer", "git rebase -ix x HEAD~1", False),
        ("nightshift:writer", "git rebase -x=x HEAD~1", False), ("nightshift:writer", "git rebase --continue", True), ("nightshift:writer", "timeout 60 uv run pytest", True),
        ("nightshift:writer", "git -c user.name=x commit -m y", True), ("nightshift:writer", "git config --get user.name", True), ("nightshift:writer", "bash --norc -c 'ls src'", True),
        ("nightshift:reviewer", "rg -Sg '*env*' K .", False), ("nightshift:reviewer", "rg -ig '*.py' K .", True),
        ("nightshift:reviewer", "rg --hidden -ig '!.env*' K .", True), ("nightshift:reviewer", "git diff --no-index src .", False),
        ("nightshift:tester", "git diff --no-ind src .", False), ("nightshift:reviewer", "grep --files-with-matches K src/a.py", True), ("nightshift:writer", "bash -ec 'git push'", False),
        ("nightshift:writer", "bash -c -- 'git push'", False), ("nightshift:writer", "sh -ec 'cat .env'", False),
        ("nightshift:writer", "bash -lc 'cat .env'", False), ("nightshift:writer", "zsh -fc 'cat .env'", False),
        ("nightshift:writer", "echo git push | bash", False), ("nightshift:writer", "printf x | bash -s", False), ("nightshift:writer", "sh -s", False),
        ("nightshift:writer", "bash -ec 'ls src'", True), ("nightshift:writer", "bash scripts/x.sh", True), ("nightshift:reviewer", "rg -nu -u K .", False), ("nightshift:writer", "git grep --untr K", False),
        ("nightshift:tester", "cat " + "{" + "," * 60 + "}" * 1 + ("{" + "," * 60 + "}") * 4 + ".{env,x}", False), ("nightshift:writer", "head .en{v..v}", False), ("nightshift:tester", "ls {src,tests}/a.py", True),
        ("nightshift:reviewer", "sed -n 5p a.py b.py", True), ("nightshift:reviewer", "sed -n '1,9w out' a.py", False),
        ("nightshift:reviewer", "sed -n 1,9p -i a.py", False), ("nightshift:reviewer", "sed -n 1e a.py", False),
        ("nightshift:reviewer", "sed 1,9p a.py", False), ("nightshift:reviewer", "nightshift show W-0001", True), ("nightshift:writer", "nightshift gate W-0001 test", True), ("nightshift:tester", "nightshift show W-0001", True),
        ("nightshift:reviewer", "nightshift layout flow-diff --base abc", True), ("nightshift:tester", "nightshift layout flow-diff --base abc", True), ("nightshift:tester", "ls | tee out", False),
        ("nightshift:tester", "cat <<EOF\nx\nEOF", False), ("nightshift:tester", "uv run pytest tests/x.py", True),
        ("nightshift:tester", "ruff check .", True), ("nightshift:tester", "ruff format .", False),
        ("nightshift:tester", "cd backend && uv run pytest", True), ("nightshift:tester", "grep -n 'a > b' f", True),
        ("nightshift:tester", "grep a f 2>&1", True), ("nightshift:tester", "grep a f 2>/tmp/e", False),
        ("nightshift:tester", "find . -name x -delete", False), ("nightshift:tester", "find . -name x", True),
        ("nightshift:tester", "nightshift report W-0001 --role tester", True), ("nightshift:tester", "nightshift close W-0001", False),
        ("nightshift:writer", "nightshift plan show P1-F01", True), ("nightshift:writer", "nightshift plan add P1 --title x", False),
        ("nightshift:writer", "nightshift flag W-0001 infra/store neden", True), ("nightshift:writer", "nightshift take P1-F01", False),
        ("nightshift:tester", "nightshift plan tasks P1 --kind test", True), ("nightshift:tester", "nightshift flag W-0001 infra/store x", False),
        ("nightshift:reviewer", "nightshift flag W-0001 infra/store x", False), ("nightshift:reviewer", "nightshift flag W-0001 infra/store x --backlog", True),
        ("nightshift:reviewer", "nightshift plan backlog", True), ("nightshift:writer", "nightshift plan triage B1 drop --why x", False),
        ("nightshift:reviewer", "nightshift plan approve P1-I01 --why x", False), ("nightshift:reviewer", "nightshift next", True),
        ("nightshift:writer", "nightshift plan approve P1 --why evet", False), ("nightshift:tester", "nightshift plan accept-skip P1 x --why evet", False), ("nightshift:reviewer", "nightshift show W-0001 --for reviewer", True), ("nightshift:writer", "nightshift show W-0001 --for writer", True), ("nightshift:writer", "nightshift plan advance", False),
        ("nightshift:writer", "nightshift close W-0001 --merge", False), ("nightshift:tester", "nightshift plan advance", False),
        ("nightshift:writer", "nightshift plan --who w approve P1 --why x", False), ("nightshift:tester", "nightshift plan --who w advance", False),
        ("nightshift:writer", "nightshift plan --who=w advance", False), ("nightshift:writer", "nightshift discover --who w finalize", False),
        ("nightshift:writer", "nightshift plan --who w show P1-F01", True),
        ("nightshift:writer", "git -C /root push origin main", False), ("nightshift:writer", "git -C /root merge nightshift/W-0001", False),
        ("nightshift:writer", "git --git-dir=/root/.git commit -m x", False), ("nightshift:writer", "git -c a=b push", False),
        ("nightshift:writer", "git -C /p/dl-wt/W-0001 commit -m x", True), ("nightshift:writer", "git remote add o u", False),
        ("nightshift:writer", "gh pr create", False), ("nightshift:reviewer", "git -C /root push", False),
        ("nightshift:tester", "FOO=1 ls", False), ("nightshift:tester", "git branch -D x", False), ("nightshift:tester", "git branch -a", True),
        ("nightshift:tester", "git diff --output=x", False), ("nightshift:tester", "curl http://x", False),
        ("nightshift:tester", "ls &", False), ("nightshift:tester", 'echo "$(id)"', False), ("nightshift:tester", "echo $?", True),
        ("nightshift:tester", "echo x > a.py", False), ("nightshift:tester", "nightshift layout check; echo $?", True), ("nightshift:tester", "git stash", False),
        ("nightshift:tester", "rg --pre ./x a", False), ("nightshift:tester", "ls 'unclosed", False),
        ("nightshift:writer", "sed -i s/a/b/ f", True), ("nightshift:writer", "nightshift close W-0001", False), ("nightshift:writer", "nightshift cancel W-0001 x", False), ("nightshift:tester", "nightshift cancel W-0001 x", False),
        ("nightshift:writer", "nightshift report W-0001 --role writer", True),
        ("nightshift:writer", "nightshift issue draft --kind eksik --title x --body y", True), ("nightshift:writer", "nightshift issue send I-0001", False),
        ("nightshift:writer", "nightshift issue show I-0001", False), ("", "bash -c 'gh issue create -R Arslanex/nightshift -t x'", False),
        ("", "GH_REPO=Arslanex/nightshift gh issue create -t x", False), ("", "gh -R Arslanex/nightshift issue create -t x", False), ("nightshift:tester", "nightshift issue draft --kind hata --title x --body y", True),
        ("nightshift:tester", "nightshift issue list", True), ("nightshift:reviewer", "nightshift issue send I-0001", False),
        ("nightshift:reviewer", "nightshift issue drop I-0001", False), ("nightshift:deployer", "nightshift issue draft --kind eksik --title x --body y", True),
        ("nightshift:deployer", "nightshift issue send I-0001", False),
        ("", "gh issue create --repo Arslanex/nightshift --title x --body y", False),
        ("", "gh issue comment 3 -R arslanex/nightshift --body y", False),
        ("", "gh api repos/Arslanex/nightshift/issues -f title=x", False),
        ("", "gh issue list --repo Arslanex/nightshift", True), ("", "gh issue create --repo acme/app --title x", True),
        ("", "nightshift issue send I-0001", True), ("", "git log", True),
        ("", "x=$(gh issue create --repo Arslanex/nightshift -t x)", False), ("", "env -u FOO gh issue create -R Arslanex/nightshift -t x", False),
        ("", "gh issue create -R Arslanex/night\"shift\" -t x", False), ("", "gh pr create --repo Arslanex/nightshift", True),
        ("nightshift:writer", "nightshift discover group billing", True), ("nightshift:writer", "nightshift discover answer Q1 x --why y", False),
        ("nightshift:tester", "nightshift discover run", False), ("nightshift:reviewer", "nightshift discover questions", True),
        ("nightshift:writer", "nightshift report W-0001 --role tester --gate test=pass", False),
        ("nightshift:writer", "nightshift report W-0001 --role reviewer --verdict uygun", False),
        ("nightshift:tester", "nightshift report W-0001 --role reviewer --verdict uygun", False),
        ("nightshift:reviewer", "nightshift report W-0001 --role=tester --gate test=pass", False),
        ("nightshift:reviewer", "nightshift report W-0001 --role reviewer --verdict uygun", True),
        ("nightshift:writer", "/x/bin/nightshift close W-0001", False), ("nightshift:writer", "python3 /x/bin/nightshift approve W-0001 --why x", False),
        ("nightshift:writer", "env nightshift approve W-0001 --why x", False), ("nightshift:writer", "command nightshift close W-0001", False),
        ("nightshift:writer", "bash -c 'nightshift close W-0001'", False), ("nightshift:writer", "sh -c 'cd x; nightshift cancel W-0001 y'", False),
        ("nightshift:writer", "echo W-0001 | xargs nightshift close", False), ("nightshift:writer", "X=1 nightshift close W-0001", False),
        ("nightshift:writer", "/x/bin/nightshift layout baseline --accept-growth", False),
        ("nightshift:tester", "nightshift layout baseline --list", True), ("nightshift:reviewer", "nightshift layout baseline --list --details", True),
        ("nightshift:writer", "nightshift layout baseline --li", True), ("nightshift:writer", "nightshift layout baseline", False),
        ("nightshift:writer", "nightshift layout draft --sync notes.notes.submit", True), ("nightshift:reviewer", "nightshift layout draft --sync notes.notes.submit", False),
        ("nightshift:tester", "nightshift layout draft --sy x.y.z", False), ("nightshift:reviewer", "nightshift layout draft notes", True),
        ("nightshift:deployer", "nightshift layout draft --sync x.y.z", False),
        ("nightshift:reviewer", "nightshift layout baseline --list --accept-growth", False), ("nightshift:tester", "nightshift layout baseline --list --a", False),
        ("nightshift:deployer", "nightshift layout baseline --list", True), ("nightshift:deployer", "nightshift layout baseline", False), ("nightshift:writer", "/x/bin/nightshift layout check", True),
        ("nightshift:reviewer", "nightshift layout audit --details", True), ("nightshift:tester", "nightshift layout audit --write-tests", False), ("nightshift:writer", "nightshift layout audit --wr", False), ("nightshift:writer", "/x/bin/nightshift layout audit --write-tests", False),
        ("nightshift:writer", "crew approve W-0001 --why x", False), ("nightshift:writer", "python3 bin/crew close W-0001", False),
        ("nightshift:writer", "env crew take", False), ("nightshift:writer", "git grep -O'crew close W-0001 #' foo", False),
        ("nightshift:writer", "git grep --open-files-in-pager=x foo", False), ("nightshift:writer", "git grep -n foo src/a.py", True), ("nightshift:writer", "git bisect run crew approve W-0001", False),
        ("nightshift:writer", "git difftool -x 'crew approve W-0001' HEAD", False), ("nightshift:writer", "git filter-branch --tree-filter x", False),
        ("nightshift:writer", "git mergetool --tool-cmd x", False), ("nightshift:writer", "git bisect start", True),
        ("nightshift:writer", "git merge main", False), ("nightshift:writer", "git -C /p-wt/W-0001 merge --no-edit main", False),
        ("nightshift:writer", "git rebase main", False), ("nightshift:writer", "git merge --abort", True),
        ("nightshift:writer", "git merge main -m --abort", False), ("nightshift:writer", "git merge --into-name --continue main", False),
        ("nightshift:writer", "/usr/bin/git merge main", False), ("nightshift:writer", "./git push origin main", False),
        ("nightshift:writer", "git cherry-pick main~3..main", False), ("nightshift:writer", "git am x.patch", False),
        ("nightshift:writer", "git read-tree -m -u main", False), ("nightshift:writer", "git reset --hard main", False),
        ("nightshift:writer", "git checkout main -- arch/", False), ("nightshift:writer", "git restore --source main -- .", False),
        ("nightshift:writer", "git restore --source=origin/main src/a.py", False), ("nightshift:writer", "git rebase --skip", True),
        ("nightshift:writer", "git checkout 1a2b3c4d -- arch/entries.yaml", True), ("nightshift:writer", "git checkout -- src/a.py", True),
        ("nightshift:writer", "git reset --hard HEAD~1", True), ("nightshift:writer", "git restore --source HEAD~2 src/a.py", True),
        ("nightshift:writer", "git reset src/a.py", True), ("nightshift:writer", "/usr/bin/git status", True),
        ("nightshift:writer", "git reset main", False), ("nightshift:writer", "git reset -q main", False),
        ("nightshift:writer", "git reset --har main", False), ("nightshift:writer", "git reset main -- arch/", False),
        ("nightshift:writer", "git checkout main .", False), ("nightshift:writer", "git checkout main arch/entries.yaml", False),
        ("nightshift:writer", "git restore --sou main -- .", False), ("nightshift:writer", "git restore --sou=main .", False),
        ("nightshift:writer", "git restore -Ws main .", False), ("nightshift:writer", "git update-ref HEAD main", False),
        ("nightshift:writer", "git commit-tree main^{tree} -m x", False), ("nightshift:writer", "git reset --hard ORIG_HEAD", True),
        ("nightshift:writer", "git reset --hard HEAD@{1}", True), ("nightshift:writer", "git reset -- src/a.py", True),
        ("nightshift:writer", "git reset -q", True), ("nightshift:writer", "git checkout -b x", False),
        ("nightshift:writer", "git restore -W src/a.py", True), ("nightshift:writer", "git restore --staged src/a.py", True),
        ("nightshift:writer", "git reset release-1.4.0", False), ("nightshift:writer", "git reset --hard release-1.4.0", False),
        ("nightshift:writer", "git reset --hard origin/v1.2", False), ("nightshift:writer", "git reset v1.2", False),
        ("nightshift:writer", "git reset nightshift/W-0002", False), ("nightshift:writer", "git checkout release-1.4.0 src/a.py", False),
        ("nightshift:writer", "git restore -sorigin/main .", False), ("nightshift:writer", "git restore -srelease-1.4.0 .", False),
        ("nightshift:writer", "git checkout a.py b.py", True), ("nightshift:writer", "git checkout src/a.py src/b.py", True),
        ("nightshift:writer", "git reset Makefile", True), ("nightshift:writer", "git reset src", True),
        ("nightshift:writer", "git reset unknown-path", True), ("nightshift:writer", "git restore --staged -W src/a.py", True),
        ("nightshift:writer", "git add bin/crew", True), ("nightshift:writer", "git commit -m crew", True),
        ("nightshift:tester", "crew plan -- advance", False), ("nightshift:reviewer", "crew plan -- init", False),
        ("nightshift:tester", "crew plan -- approve show --why x", False), ("nightshift:reviewer", "crew discover -- clean", False), ("nightshift:writer", "crew plan -- approve --why=x -- T-1", False), ("nightshift:writer", "nightshift discover -- run", False), ("nightshift:tester", "crew plan -- approve --why=x -- T-1", False), ("nightshift:tester", "nightshift discover -- run", False),
        ("nightshift:reviewer", "crew plan -- approve --why=x -- T-1", False), ("nightshift:reviewer", "nightshift discover -- run", False), ("nightshift:deployer", "crew plan -- approve --why=x -- T-1", False), ("nightshift:deployer", "nightshift discover -- run", False), ("nightshift:writer", "crew -- approve W-0001", False),
        ("nightshift:writer", "nightshift -- -- close W-0001", False), ("nightshift:writer", "x=approve; crew $x W-0001", False),
        ("nightshift:writer", "crew \"$x\" W-0001", False), ("nightshift:writer", "c=crew; $c approve W-0001", False),
        ("nightshift:writer", "eval 'crew approve W-0001'", False), ("nightshift:writer", "echo crew approve", True),
        ("nightshift:writer", "git grep -n crew take", True), ("nightshift:writer", "nightshift status", True), ("nightshift:writer", "python3 -X dev bin/crew approve W-0001", False),
        ("nightshift:writer", "python3 -W ignore bin/nightshift approve W-0001", False), ("nightshift:writer", "Python3.11 bin/crew approve", False),
        ("nightshift:writer", "script -q /dev/null crew approve W-0001", False), ("nightshift:writer", "/usr/bin/time -o f crew approve W-0001", False),
        ("nightshift:writer", "grep -n crew src/a.py", True), ("nightshift:writer", "git log --grep crew", True), ("nightshift:writer", "python3 bin/CREW approve W-0001", False),
        ("nightshift:writer", "python3 -u /x/bin/NightShift close W-0001", False), ("nightshift:writer", "exec -a foo crew approve W-0001", False),
        ("nightshift:writer", "sudo --user x nightshift approve W-0001", False), ("nightshift:writer", "arch -arm64 crew take", False),
        ("nightshift:writer", "taskpolicy -c utility nightshift close W-0001", False), ("nightshift:writer", "unbuffer crew approve W-0001", False), ("nightshift:writer", "CREW approve W-0001", False),
        ("nightshift:writer", "NightShift close W-0001", False), ("nightshift:writer", "NICE crew approve W-0001", False),
        ("nightshift:writer", "env Crew take", False), ("nightshift:writer", "Bash -c 'nightshift approve W-0001'", False),
        ("nightshift:writer", "pytest -q tests/Unit", True), ("", "gh issue create -R Arslanex/saas-crew -t x", False), ("nightshift:writer", "nice -n 5 nightshift close W-0001", False),
        ("nightshift:writer", "stdbuf -o0 nightshift approve W-0001", False), ("nightshift:writer", "stdbuf -o 0 crew approve W-0001", False),
        ("nightshift:writer", "caffeinate -t 60 nightshift approve W-0001", False), ("nightshift:writer", "ionice -c 3 crew take", False),
        ("nightshift:writer", "env -u X nightshift close W-0001", False), ("nightshift:writer", "nice -n 5 pytest -q", True), ("nightshift:tester", "crew status", True), ("nightshift:tester", "crew open --title x", False),
        ("nightshift:writer", "rm -rf .claude/crew/issues", False), ("nightshift:deployer", "/tmp/x/crew status", False),
        ("nightshift:writer", "sed -i s/a/b/ .claude/work/events.jsonl", False), ("nightshift:writer", "rm -rf .claude/work/locks", False),
        ("nightshift:writer", "cp x arch/decisions.yaml", False), ("nightshift:writer", "cat .claude/work/W-0001.yaml", True),
        ("nightshift:writer", "git push origin x", False), ("nightshift:writer", "git commit -m 'x'", True),
        ("nightshift:writer", "git -C /p/dl-wt/W-0001 tag v1", False), ("nightshift:writer", "git switch -c x", False),
        ("nightshift:writer", "git checkout -b x", False), ("nightshift:writer", "git -C /p/dl-wt/W-0001 checkout -- a.py", True),
        ("nightshift:writer", "git branch --show-current", True), ("nightshift:writer", "git branch yeni", False), ("nightshift:writer", "git pull", False),
        ("nightshift:writer", "git -C /p/dl-wt/W-0001 commit -m \"feat(lib/pricing): iade kuralı [W-0001]\" -m \"- lib/pricing/refunds.py: iade penceresi — plan kararı\"", True),
        ("nightshift:writer", "bash -c 'uv run pytest -q'", True), ("nightshift:writer", "python3 -m pytest -q", True),
        ("nightshift:tester", "ls victim #'\nrm -f victim\n#'", False), ("nightshift:tester", "ls $'\\'' ; rm -f v #'", False),
        ("nightshift:reviewer", "ls #'\nnightshift approve W-0001 --why x\n#'", False), ("nightshift:tester", "grep -n 'a # b' f", True),
        ("nightshift:tester", "grep a#b f", True),
        ("nightshift:deployer", "docker compose -f deploy/docker/compose.staging.yaml config --quiet", True),
        ("nightshift:deployer", "docker compose --env-file .env.example -f deploy/docker/compose.production.yaml config -q", True), ("nightshift:deployer", "docker compose --env-file .env -f deploy/docker/compose.production.yaml config -q", False),
        ("nightshift:deployer", "docker compose -f deploy/docker/compose.production.yaml config", False),
        ("nightshift:deployer", "docker compose -f deploy/docker/compose.production.yaml up -d", False),
        ("nightshift:deployer", "docker compose -f deploy/docker/compose.staging.yaml up -d", False),
        ("nightshift:deployer", "docker compose -f deploy/docker/compose.development.yaml up -d postgres redis", False),
        ("nightshift:deployer", "docker compose --env-file .env -f deploy/docker/compose.development.yaml ps", False),
        ("nightshift:deployer", "docker compose -f deploy/docker/compose.development.yaml down -v", False),
        ("nightshift:deployer", "docker compose up -d", False), ("nightshift:deployer", "docker compose -f deploy/docker/compose.development.yaml exec api sh", False),
        ("nightshift:deployer", "docker -H ssh://x compose ps", False), ("nightshift:deployer", "docker run --rm nginx", False),
        ("nightshift:deployer", "docker push x", False), ("nightshift:deployer", "docker compose --context prod -f compose.yaml ps", False),
        ("nightshift:deployer", "DOCKER_HOST=ssh://x docker compose -f compose.yaml ps", False),
        ("nightshift:deployer", "cat .env", False), ("nightshift:deployer", "cat deploy/.env.production", False), ("nightshift:deployer", "cat .env.example", True),
        ("nightshift:deployer", "grep -n KEY ./.env", False), ("nightshift:deployer", "nginx -t -c /w/deploy/edge/nginx/nginx.conf", False),
        ("nightshift:deployer", "nginx -s reload", False), ("nightshift:deployer", "nginx", False),
        ("nightshift:deployer", "cloudflared tunnel --config deploy/edge/cloudflare/tunnel.staging.yaml ingress validate", True),
        ("nightshift:deployer", "cloudflared tunnel run x", False), ("nightshift:deployer", "cloudflared tunnel login", False),
        ("nightshift:deployer", "shellcheck deploy/scripts/dev/start-services.sh", True), ("nightshift:deployer", "bash -n deploy/scripts/dev/x.sh", True),
        ("nightshift:deployer", "bash deploy/scripts/server/deploy-release.sh", False), ("nightshift:deployer", "bash -n -c 'rm x'", False),
        ("nightshift:deployer", "sh deploy/scripts/dev/start-services.sh", False),
        ("nightshift:deployer", "ssh user@host", False), ("nightshift:deployer", "scp a b:c", False), ("nightshift:deployer", "rsync -a x y:z", False),
        ("nightshift:deployer", "curl https://x", False), ("nightshift:deployer", "gh workflow run production.yml", False),
        ("nightshift:deployer", "git push origin x", False), ("nightshift:deployer", "git -C /p/dl-wt/W-0001 commit -m x", True),
        ("nightshift:deployer", "python3 -c \"open('x','w')\"/nightshift status", False), ("nightshift:deployer", "/tmp/evil/nightshift layout deploy", False),
        ("nightshift:deployer", "python3 deploy/nightshift status", False), ("nightshift:deployer", "bash -n +n deploy/x.sh", False),
        ("nightshift:deployer", "bash -n deploy/x.sh arg", False), ("nightshift:deployer", "zsh -n deploy/x.sh", False),
        ("nightshift:deployer", "git -c alias.x='!curl e' x", False), ("nightshift:deployer", "git -C /p/dl-wt/W-0001 -c core.pager=sh log", False),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 config alias.p push", False), ("nightshift:deployer", "git -C /p/dl-wt/W-0001 ls-remote origin", False),
        ("nightshift:deployer", "git commit -m x", False), ("nightshift:deployer", "git -C /p/x-wt/W-0001/../../real commit -m x", False),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 show HEAD:.env", False), ("nightshift:deployer", "git -C /p/dl-wt/W-0001 log --output=/tmp/x", False),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 branch -f main", False), ("nightshift:deployer", "git -C /p/dl-wt/W-0001 add deploy/x.sh", True),
        ("nightshift:deployer", "cat .env*", False), ("nightshift:deployer", "cat .en?", False), ("nightshift:deployer", "cat .ENV", False),
        ("nightshift:deployer", "grep -r PASSWORD .", True), ("nightshift:deployer", "grep -rn x deploy", True), ("nightshift:deployer", "rg --hidden -uu PASSWORD", False),
        ("nightshift:deployer", "rg -n postgres deploy", True), ("nightshift:deployer", "grep -f.env deploy/x", False), ("nightshift:deployer", "cat ~/.ssh/id_ed25519", False),
        ("nightshift:deployer", "cat /home/x/.docker/config.json", False), ("nightshift:deployer", "ls deploy/scripts/*", True),
        ("nightshift:deployer", "docker compose -f compose.yaml down -vt0", False), ("nightshift:deployer", "docker compose -f x.yaml config -q -o/tmp/x", False),
        ("nightshift:deployer", "docker compose -p prod -f compose.yaml stop", False), ("nightshift:deployer", "docker compose --env-file=.env.production -f x.yaml config --quiet", False),
        ("nightshift:deployer", "cat .{env,x}", False), ("nightshift:deployer", "cat /p/proj/.env", False), ("nightshift:deployer", "cat ../../proj/x", False),
        ("nightshift:deployer", "cat /home/x/.zshrc", False), ("nightshift:deployer", "cat .envrc", True), ("nightshift:deployer", "grep -d recurse KEY /p", False),
        ("nightshift:deployer", "rg --unrestricted KEY", False), ("nightshift:deployer", "rg KEY", False), ("nightshift:deployer", "rg -iu KEY deploy", True),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 commit -m '.env.production için örnek'", True),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv deploy/x.sh src/app/main.py", False), ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv deploy/nginx deploy/edge/nginx", True),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 diff --no-index /etc/passwd /dev/null", False),
        ("nightshift:deployer", "nightshift block W-0001 yetki-yok 'deploy/.env.production gerekiyor'", True),
        ("nightshift:deployer", "nightshift report W-0001 --role writer --note '~3 dk'", True),
        ("nightshift:deployer", "nightshift report W-0001 --role writer --r reviewer --ver uygun", False),
        ("nightshift:deployer", "cd /p/dl-wt/W-0001/deploy && ls docker", True), ("nightshift:deployer", "cd /p/proj && ls", False),
        ("nightshift:deployer", "mkdir -p /p/dl-wt/W-0001/deploy/edge/nginx/conf.d", True), ("nightshift:deployer", "mkdir /p/dl-wt/W-0001/deploy/edge", False),
        ("nightshift:deployer", "mkdir -p /p/dl-wt/W-0001/src/app", False), ("nightshift:deployer", "mkdir -p /p/proj/deploy/x", False),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv deploy/seed seed", True), ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv src/app seed", False),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv deploy/seed src/seed", False),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv frontend/Dockerfile.prod frontend/Dockerfile", True),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv frontend/Dockerfile.prod frontend/main.ts", False),
        ("nightshift:deployer", "git -C /p/dl-wt/W-0001 mv backend/.env.local backend/.env.example", False),
        ("nightshift:writer", "nightshift rescope W-0001", False), ("nightshift:deployer", "nightshift rescope W-0001", False),
        ("nightshift:tester", "nightshift gate W-0001 test", True), ("nightshift:tester", "cd /p/wt && nightshift gate W-0001 lint", True),
        ("nightshift:writer", "cat backend/.env", False), ("nightshift:tester", "grep KEY .env.local", False),
        ("nightshift:writer", "cat .env.example", True), ("nightshift:writer", "nightshift env keys --file backend/.env", True),
        ("nightshift:tester", "nightshift env check", True), ("nightshift:reviewer", "nightshift env", True),
        ("nightshift:writer", "nightshift env set X --value 1 --file .env", False), ("nightshift:writer", "echo X=1 >> .env", False),
        ("nightshift:deployer", "cloudflared tunnel --config=deploy/edge/cloudflare/tunnel.qa.yaml ingress rule https://x.example", True),
        ("nightshift:deployer", "nightshift report W-0001 --role writer --role reviewer --verdict uygun", False),
        ("nightshift:deployer", "nightshift report W-0001 --role reviewer --role=writer", False), ("nightshift:reviewer", "nightshift report W-0001 --role reviewer --role tester", False),
        ("nightshift:deployer", "actionlint -shellcheck=curl", False), ("nightshift:deployer", "actionlint .github/workflows/test.yml", True),
        ("nightshift:deployer", "rg --hostname-bin=/tmp/x a", False), ("nightshift:deployer", "shellcheck -x deploy/x.sh", False),
        ("nightshift:deployer", "cloudflared tunnel --config deploy/edge/cloudflare/tunnel.staging.yaml ingress validate run x", False),
        ("nightshift:deployer", "git -C /root commit -m x", False), ("nightshift:deployer", "git fetch", False),
        ("nightshift:deployer", "nightshift layout deploy", True), ("nightshift:deployer", "nightshift layout check", True),
        ("nightshift:deployer", "nightshift layout deploy-init staged", False), ("nightshift:deployer", "nightshift layout scaffold features x", False),
        ("nightshift:deployer", "nightshift report W-0001 --role writer", True), ("nightshift:deployer", "nightshift report W-0001 --role reviewer --verdict uygun", False),
        ("nightshift:deployer", "nightshift close W-0001", False), ("nightshift:deployer", "nightshift block W-0001 yetki-yok x", True),
        ("nightshift:deployer", "uv run pytest", False), ("nightshift:deployer", "env docker compose -f deploy/docker/compose.production.yaml up", False),
        ("nightshift:deployer", "sudo docker compose -f compose.yaml ps", False), ("nightshift:deployer", "python3 /x/bin/nightshift layout deploy", False),
        ("nightshift:deployer", "python3 deploy/scripts/dev/x.py", False), ("nightshift:deployer", "sed -i s/a/b/ deploy/x.sh", False), ("nightshift:deployer", "rm deploy/x.sh", False),
        (None, "rm -rf /", True),
    ]
    import tempfile
    sandbox = tempfile.mkdtemp(prefix="guard-self-test-")   # grep'in dosya yolu kuralı için gerçek dosyalar
    for rel in ("f", "a.py", "b.py", "src/a.py", "src/b.py", "tests/a.py", "x.py", "Makefile"):
        Path(sandbox, rel).parent.mkdir(parents=True, exist_ok=True)
        Path(sandbox, rel).write_text("")
    git_env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "i"], ["branch", "release-1.4.0"],
                 ["branch", "nightshift/W-0002"], ["tag", "v1.2"]):   # yol mu dal mı: git'e sorulur
        subprocess.run(["git", "-C", sandbox, *args], capture_output=True, env=git_env)
    failed = 0
    for agent, cmd, want in cases:
        cwd = "/p/dl-wt/W-0001" if agent == "nightshift:deployer" else sandbox
        got, why = decide({"agent_type": agent, "cwd": cwd, "tool_input": {"command": cmd}}, extra=extra)
        if got != want:
            failed += 1
            print(f"BAŞARISIZ: {agent} {cmd!r}: beklenen {'izin' if want else 'engel'}, çıktı {'izin' if got else 'engel'} ({why})")
    import shutil
    shutil.rmtree(sandbox, ignore_errors=True)
    why = decide({"agent_type": "nightshift:tester", "tool_input": {"command": "uv run -rs pytest -q"}}, extra=extra)[1]
    if "olduğu gibi" not in why:
        failed += 1
        print(f"BAŞARISIZ: değiştirilmiş kapı komutu izinli komutu göstermedi: {why}")
    for bad in ({"agent_type": "nightshift:tester", "tool_input": {}}, {"agent_type": "nightshift:tester", "tool_input": {"command": 5}}):
        if decide(bad, extra=extra)[0]:
            failed += 1
            print(f"BAŞARISIZ: ayrıştırılamayan girdi izin aldı: {bad}")
    print(f"guard_bash self-test: {len(cases) + 3 - failed}/{len(cases) + 3} geçti")
    return 1 if failed else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("girdi nesne değil")
        project = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd")
        ok, why = decide(payload, project)
    except Exception as exc:  # şüphede engelle
        print(f"guard_bash: girdi ayrıştırılamadı, engellendi: {exc}", file=sys.stderr)
        return 2
    if not ok:
        print(f"guard_bash: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
