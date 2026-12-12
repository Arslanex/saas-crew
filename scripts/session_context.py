#!/usr/bin/env python3
"""SessionStart kancası: nightshift projesinde (arch/architecture.yaml) ana oturuma izin tablosunu verir.

Kural dosyası projeye bir kez yazılır; bu tablo eklentiyle gelir, her oturumun başında (başlangıç, devam, temizleme,
sıkıştırma sonrası) yeniden verilir ve eklenti güncellenince kendiliğinden güncellenir. Proje dışında sessizdir.
Çıktı düz metindir (Claude Code SessionStart çıktısını bağlama ekler). Hata olursa sessiz kalır: oturumu engellemez.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
MANIFEST = "arch/architecture.yaml"


def user_skills() -> list[str]:
    """Yalnız kullanıcının başlatabildiği beceriler (disable-model-invocation: true)."""
    out = []
    for f in sorted((PKG / "skills").glob("*/SKILL.md")):
        text = f.read_text(encoding="utf-8")
        head = text.split("---", 2)[1] if text.startswith("---") else ""
        if re.search(r"(?m)^disable-model-invocation:\s*true\s*$", head):
            out.append(f"/nightshift:{f.parent.name}")
    return out


def table() -> str:
    skills = ", ".join(user_skills())
    return "\n".join([
        "nightshift izin tablosu (bu proje nightshift ile yönetiliyor; arch/architecture.yaml var). Ana oturum bu tabloya göre davranır.",
        "",
        "Sormadan yapılır (okuma ve ölçme):",
        "- nightshift layout check, audit, verify, flow, anchor, api, find, errors, plan, impact, packages, reviews, flow-diff, deploy, system; nightshift plan (görüntüleme), nightshift next, nightshift digest.",
        "- git status, diff, log; kod ve test dosyalarını okumak; testleri koşmak.",
        "- nightshift env keys, nightshift env check: .env anahtar adları, dolu/boş, örnekteki açıklama ve eksikler (değer basmaz). "
        ".env dosyasını Read, cat ya da grep ile okuma: değer konuşmaya girer; kullanıcı açıkça isterse bile önce nightshift env ile yetinmeyi öner.",
        "",
        "Kullanıcının açık onayı gerekir (her biri ayrı sorulur; bir onay sonrakine geçmez):",
        "- arch/flows/ ve arch/product.md değişikliği. Bunlar niyet kaydıdır: kodun bugünkü davranışını kayda yazmak da onay ister.",
        "- arch/decisions.yaml'a karar yazmak (yalnız kullanıcının onayladığı karar yazılır).",
        "- nightshift layout deploy-init (dağıtım senaryosu bir mimari karardır; önce --dry-run göster).",
        "- nightshift layout audit --write-tests, nightshift layout review (kart onayı; akış kaydında yalnız kullanıcının o akış için verdiği cevap), nightshift layout baseline --accept-growth.",
        "- Planı değiştiren nightshift plan komutları (phase, add, approve, ...).",
        "- Ana çalışma dalında commit (iş dalındaki commit nightshift akışının parçasıdır) ve her push; kullanıcının isteğinin dışında kalan her dosya değişikliği.",
        "- nightshift issue send: nightshift'in kendi engeli için herkese açık nightshift deposuna issue açar; önce nightshift issue show ile tam metin gösterilir, "
        "yalnız kullanıcının o taslak için verdiği evetle gönderilir (nightshift issue draft, show, list sormadan yapılır; /nightshift:issue).",
        "- nightshift env set / unset: .env'e tek anahtar yazar; sır değeri için kullanıcıya kendi terminalinde "
        "'nightshift env set KEY --stdin --file <dosya>' koşmasını öner (değer konuşmaya girmez).",
        "- nightshift approve, nightshift reject, nightshift plan approve: yalnız kullanıcının bu oturumdaki sözüyle, --why onun sözü; model kendiliğinden onaylamaz, .claude/plan ve .claude/work dosyalarını elle düzenlemez.",
        "",
        "Onaylı plan yürütülürken (kullanıcı fazı nightshift plan approve ile onayladı ve planı yürütmeni istedi) sormadan yapılır:",
        "- nightshift next, nightshift take, writer/tester/reviewer çağırmak, düzeltme turları, iş dalında commit, nightshift close --merge "
        "(yerel birleştirme), birleşmeden sonra nightshift layout facts ve türetilen dosyaların yerel commit'i, nightshift plan advance "
        "(sıradaki fazı yalnız onaylıysa açar), takılan işi nightshift block ile kenara almak, sonunda nightshift digest.",
        "- Plan onayı, planda listelenen riskli ve mimari görevlerin kapanış onayının yerine geçer; reviewer yine inceler.",
        "Onaylı planda da kullanıcıya kalır (gece sorma: kenara al ya da dur, sabah raporuna yaz): planı değiştirmek (add, phase, drop, approve), "
        "onaysız fazı açmak, plan dışı mimari değişiklik ve arch/decisions.yaml, push, PR, deploy, production ya da dışa açık "
        "bir sisteme dokunmak, veri silmek, git reset --hard, dal ya da worktree silmek (nightshift close dışında), bağımlılık eklemek "
        "ya da ağdan kurmak, iş kaydı dışına yazmak.",
        "",
        f"Yalnız kullanıcı başlatır: {skills}. Model bunları çağıramaz; gerektiğinde kullanıcıya yazacağı komutu söyler "
        "(ör. \"bunun için /nightshift:health billing yaz\") ve alttaki komutu onun yerine koşup becerinin işini kendisi yapmaz.",
        "",
        "Sessizlik onay değildir (onaylı planın kapsadığı adımlar dışında): yazan bir adım için \"cevap gelmezse yaparım\" denmez. Onay sorusu bir kez sorulur ve "
        "cevap beklenir; kullanıcı başka bir şey yaptı diye her turda yinelenmez.",
        "Kayıt (arch/) ile kod çelişirse kayıt kendiliğinden koda uydurulmaz: hangisinin doğru olduğu kullanıcıya ürün kararı "
        "olarak sorulur.",
    ])


def project_root(start: Path) -> Path | None:
    for d in (start, *start.parents):
        if (d / MANIFEST).is_file():
            return d
        if (d / ".git").exists():
            return None
    return None


def pending_issues(root: Path) -> list[str]:
    out = []
    files = [f for name in ("nightshift", "crew") for f in (root / ".claude" / name / "issues").glob("I-*.json")]
    for f in sorted(files):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not rec.get("sent") and not rec.get("dropped"):
            out.append(f.stem)
    return out


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except (ValueError, OSError):
        data = {}
    start = Path(str(data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()))
    try:
        root = project_root(start.resolve())
        if root is not None:
            print(table())
            pending = pending_issues(root)
            if pending:
                print(f"\nBekleyen nightshift issue taslakları ({', '.join(pending)}): uygun bir anda kullanıcıya /nightshift:issue adımlarıyla sor.")
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
