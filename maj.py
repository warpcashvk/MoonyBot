"""Mise à jour de MoonyBot depuis son dépôt GitHub, à chaque démarrage.

Réglages dans le .env du VPS (voir MISE-A-JOUR.txt) :
    GITHUB_REPO=compte/depot
    GITHUB_TOKEN=jeton en lecture seule (inutile si le dépôt est public)
Sans GITHUB_REPO, rien n'est téléchargé.

Ne touche jamais à data/ (données des joueurs), logs/ ni .env.
En cas de problème (GitHub en panne, jeton expiré, code cassé), le bot démarre avec les fichiers déjà en place.
N'utilise que la bibliothèque standard : ce fichier s'exécute avant tout le reste.
"""
import io
import os
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

BASE = Path(__file__).resolve().parent
CODE_DIRS = ("core", "cogs", "dash", "assets")      # un fichier supprimé du dépôt y est supprimé aussi
PROTECTED = {"data", "logs", "transfert-vps"}       # jamais écrits, même s'ils arrivent dans le dépôt
REQUIRED = ("bot.py", "maj.py", "requirements.txt", "core/config.py", "core/db.py", "cogs/__init__.py")
MAX_SIZE = 50_000_000
MAX_SECONDS = 60


def say(text: str):
    print(f"[mise à jour] {text}", flush=True)


def read_env() -> dict:
    """Lit le .env sans dépendre de python-dotenv. Les variables du système passent en premier."""
    values = {}
    try:
        for line in (BASE / ".env").read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                values[key.strip()] = value.strip().strip("\"'")
    except OSError:
        pass
    return {k: os.getenv(k) or values.get(k, "") for k in ("GITHUB_REPO", "GITHUB_TOKEN", "GITHUB_BRANCH")}


def download(repo: str, token: str, branch: str) -> bytes:
    url = f"https://api.github.com/repos/{repo}/tarball/{branch}" if token else \
        f"https://github.com/{repo}/archive/refs/heads/{branch}.tar.gz"
    req = urllib.request.Request(url, headers={"User-Agent": "MoonyBot"})
    if token:
        req.add_unredirected_header("Authorization", f"Bearer {token}")   # jamais transmis après une redirection
    limit, chunks, size = time.monotonic() + MAX_SECONDS, [], 0
    with urllib.request.urlopen(req, timeout=15) as r:
        while chunk := r.read(65536):
            size += len(chunk)
            if size > MAX_SIZE:
                raise ValueError("archive trop grosse")
            if time.monotonic() > limit:
                raise TimeoutError("téléchargement trop long")
            chunks.append(chunk)
    return b"".join(chunks)


def fetch(repo: str, token: str, branch: str) -> bytes:
    """Avec le jeton s'il y en a un, sinon (ou s'il est refusé) comme dépôt public."""
    if token:
        try:
            return download(repo, token, branch)
        except urllib.error.HTTPError as e:
            if e.code not in (401, 403, 404):
                raise
            say(f"Jeton GitHub refusé ({e.code}), essai sans jeton.")
    return download(repo, "", branch)


def allowed(path: PurePosixPath) -> bool:
    if not path.parts or path.is_absolute() or any(p == ".." or "\\" in p or ":" in p for p in path.parts):
        return False
    first = path.parts[0].lower()
    return not first.startswith(".") and first not in PROTECTED and "__pycache__" not in path.parts


def unpack(archive: bytes) -> dict[str, bytes]:
    """Contenu du dépôt en mémoire : {chemin: octets}. Liens et chemins interdits ignorés."""
    files, total = {}, 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            path = PurePosixPath(*PurePosixPath(member.name).parts[1:])   # retire le dossier racine de GitHub
            if member.isreg() and allowed(path):
                total += member.size
                if total > MAX_SIZE:
                    raise ValueError("dépôt trop gros")
                files[path.as_posix()] = tar.extractfile(member).read()
    return files


def check(files: dict[str, bytes]):
    missing = [name for name in REQUIRED if name not in files]
    if missing:
        raise ValueError("fichiers absents du dépôt : " + ", ".join(missing))
    for name, content in files.items():
        if name.endswith(".py"):
            compile(content, name, "exec")   # erreur de syntaxe : mise à jour refusée


def current(name: str) -> bytes | None:
    try:
        return (BASE / name).read_bytes()
    except OSError:
        return None


def write(name: str, content: bytes):
    target = BASE / name
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".nouveau")
    temp.write_bytes(content)
    os.replace(temp, target)


def install(requirements: bytes):
    """Installe les bibliothèques avant de changer le code. En cas d'échec, rien n'est modifié."""
    say("Nouvelles bibliothèques à installer...")
    temp = BASE / "requirements.nouveau.txt"
    try:
        temp.write_bytes(requirements)
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(temp)], check=True, timeout=600)
    finally:
        temp.unlink(missing_ok=True)


def apply(files: dict[str, bytes]) -> int:
    changed = {n: c for n, c in files.items() if current(n) != c}
    removed = [p.relative_to(BASE).as_posix() for d in CODE_DIRS for p in (BASE / d).rglob("*")
               if p.is_file() and "__pycache__" not in p.parts and p.relative_to(BASE).as_posix() not in files]
    if not changed and not removed:
        return 0
    if "requirements.txt" in changed:
        install(files["requirements.txt"])
    before = {n: current(n) for n in (*changed, *removed)}
    try:
        for name, content in changed.items():
            write(name, content)
        for name in removed:
            (BASE / name).unlink()
    except OSError:
        for name, content in before.items():   # tout remettre comme avant
            try:
                if content is None:
                    (BASE / name).unlink(missing_ok=True)
                elif current(name) != content:
                    write(name, content)
            except OSError as e:
                say(f"Impossible de remettre {name} : {e}")
        raise
    return len(before)


def update() -> bool:
    """Vrai si des fichiers ont changé. Ne lève jamais d'erreur : le bot doit toujours pouvoir démarrer."""
    env = read_env()
    if not env["GITHUB_REPO"]:
        return False
    if (BASE / ".git").exists():
        say("Dossier de développement (.git présent) : mise à jour ignorée.")
        return False
    try:
        files = unpack(fetch(env["GITHUB_REPO"], env["GITHUB_TOKEN"], env["GITHUB_BRANCH"] or "main"))
        check(files)
        count = apply(files)
    except urllib.error.HTTPError as e:
        hint = " (dépôt introuvable ou privé sans jeton valable ?)" if e.code in (401, 403, 404) else ""
        say(f"GitHub a répondu {e.code}{hint}. Démarrage avec les fichiers actuels.")
        return False
    except Exception as e:
        say(f"Échec : {type(e).__name__}: {e}. Démarrage avec les fichiers actuels.")
        return False
    say(f"{count} fichier(s) mis à jour." if count else "Déjà à jour.")
    return count > 0


def run():
    """Met à jour, puis relance bot.py une seule fois si des fichiers ont changé."""
    if os.environ.pop("MOONYBOT_MAJ_FAITE", None):
        return
    if update():
        os.environ["MOONYBOT_MAJ_FAITE"] = "1"
        try:
            os.execv(sys.executable, [sys.executable, *sys.argv])
        except OSError as e:
            os.environ.pop("MOONYBOT_MAJ_FAITE", None)
            say(f"Relance impossible ({e}), le bot continue.")
