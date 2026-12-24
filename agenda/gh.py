"""Small helpers over the `gh` CLI for the files the daily run on GitHub and the Mac pass each other as release
assets (home.py, telegram.py): the Mac with the owner's session, GitHub's runner with its own token."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

REPO = "MiguelSR/agenda-cultural"
# launchd starts the Mac's hourly job without Homebrew's folder in the path (2026-12-24)
GH = shutil.which("gh") or next((p for p in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh") if Path(p).exists()), "gh")


def run(*args, check: bool = True) -> str:
    r = subprocess.run([GH, *args], capture_output=True, text=True, timeout=600)
    if check and r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r.stdout


def assets(release: str, prefix: str = "") -> list[str]:
    out = run("release", "view", release, "-R", REPO, "--json", "assets", "-q", ".assets[].name", check=False)
    return sorted(a for a in out.split() if a.startswith(prefix))


def download(release: str, name: str, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    run("release", "download", release, "-R", REPO, "-p", name, "-D", str(dest), "--clobber")
    return dest / name


def upload(release: str, path: Path, notes: str) -> None:
    """Upload as a new asset (its name must be new), creating the release the first time; tried three times."""
    if not run("release", "view", release, "-R", REPO, check=False):
        run("release", "create", release, "-R", REPO, "--latest=false", "--title", release.title(), "--notes", notes)
    for i in range(3):
        try:
            run("release", "upload", release, str(path), "-R", REPO, "--clobber")
            return
        except RuntimeError:
            if i == 2:
                raise
            time.sleep(30 * (i + 1))


def delete(release: str, name: str) -> None:
    run("release", "delete-asset", release, name, "-R", REPO, "-y", check=False)


def secret_from_file(name: str, path: Path) -> None:
    """A repository secret from a file, through stdin: the value is never on a command line or printed."""
    with open(path, "rb") as f:
        r = subprocess.run([GH, "secret", "set", name, "-R", REPO], stdin=f, capture_output=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f"gh secret set {name}: {r.stderr.decode()[:200]}")


def secret_from_text(name: str, value: str) -> None:
    r = subprocess.run([GH, "secret", "set", name, "-R", REPO], input=value.encode(), capture_output=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f"gh secret set {name}: {r.stderr.decode()[:200]}")


def cloud_setup() -> None:
    """Run by the owner on the Mac, once (and again after `igapi setup` or `telegram setup`, which do it themselves):
    the secrets the daily run on GitHub needs. Nothing is shown; each goes from here to GitHub's encrypted secrets."""
    import getpass
    from .config import DATA
    for name, f in (("IGAPI_CONFIG", DATA / "igapi" / "config.json"), ("TELEGRAM_CONFIG", DATA / "telegram" / "config.json")):
        if f.exists():
            secret_from_file(name, f)
            print(f"✓ {name} subido a GitHub")
        else:
            print(f"· {name}: no hay {f} en este Mac")
    print("\nAhora el token de tu suscripción de Claude para GitHub. En otra terminal ejecuta:\n"
          "    claude setup-token\n"
          "y pega aquí el token que te da (empieza por sk-ant-oat…; no se ve al pegarlo).")
    tok = getpass.getpass("Token: ").strip()
    if tok:
        secret_from_text("CLAUDE_CODE_OAUTH_TOKEN", tok)
        print("✓ CLAUDE_CODE_OAUTH_TOKEN subido a GitHub")
        import datetime as dt  # valid a year: agenda/tokens.py warns a week before
        run("variable", "set", "CLAUDE_TOKEN_SET", "-R", REPO, "--body", dt.date.today().isoformat())
    else:
        print("· sin token de Claude: el proceso diario sigue en este Mac")
        return
    run("variable", "set", "DAILY_RUN_ON_GITHUB", "-R", REPO, "--body", "1")
    print("✓ Desde mañana el proceso diario va en GitHub; este Mac solo lee las cuentas personales de Instagram.")


def clock_setup() -> None:
    """Run by the owner on the Mac, once: the token Cloudflare's clock (bot/worker.js `scheduled`) uses to start the
    daily run, the 9:00 send and the inbox's poll on time. GitHub's own schedule came hours late or not at all
    (2026-12-19). The token goes from here to the Worker's secrets; nothing is shown."""
    import getpass
    import subprocess
    from .config import ROOT
    print("Crea un token que solo pueda arrancar los procesos de este repositorio:\n"
          "  https://github.com/settings/personal-access-tokens/new\n"
          f"  · Repository access: Only select repositories → {REPO.split('/')[1]}\n"
          "  · Permissions → Repository permissions → Actions: Read and write\n"
          "  · Expiration: la más larga que te deje (una semana antes te aviso por Telegram)\n"
          "y pégalo aquí (empieza por github_pat_…; no se ve al pegarlo).")
    tok = getpass.getpass("Token: ").strip()
    if not tok:
        print("· sin token: los procesos siguen dependiendo del reloj de GitHub")
        return
    subprocess.run(["npx", "wrangler", "secret", "put", "GH_DISPATCH"], input=tok.encode(), cwd=ROOT / "bot", check=True,
                   stdout=subprocess.DEVNULL)
    print("✓ El reloj de Cloudflare arranca ya el proceso diario (5:30), el envío de Telegram (9:00) y el buzón (cada hora).")
