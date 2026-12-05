"""
Meowdy bootstrap 🐾

For hosts whose installer doesn't clone the repository (e.g. some Pterodactyl panels):
upload just this file, set the startup file to `bootstrap.py`, and start the server.

On every start it:
1. downloads Meowdy into this folder if it isn't there yet, or if the folder holds a
   different repository (e.g. an old Vocard); your settings.json files are kept,
2. installs the requirements after a fresh download (the panel skipped them because
   requirements.txt didn't exist yet),
3. runs start.py.

Updates on later starts are done by the panel's own `git pull` (Auto Update on).
"""
import os
import subprocess
import sys
import sysconfig

REPO = "https://github.com/xjuanfxx/Meowdy"
BRANCH = "main"
ROOT = os.path.dirname(os.path.abspath(__file__))


def log(msg: str) -> None:
    print(f"[meowdy-bootstrap] {msg}", flush=True)


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, check=check, text=True, capture_output=True)


def origin_url() -> str:
    result = git("config", "--get", "remote.origin.url", check=False)
    return result.stdout.strip()


def same_repo(url: str) -> bool:
    norm = lambda u: u.lower().rstrip("/").removesuffix(".git")
    return norm(url) == norm(REPO)


def download() -> None:
    """Puts the latest Meowdy in this folder. Tracked files are replaced; untracked and
    git-ignored files (settings.json, logs, .local...) are left alone."""
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        log("Meowdy is not downloaded yet, downloading...")
        git("init", "-q")
        git("remote", "add", "origin", REPO)
    else:
        log(f"This folder holds another repository ({origin_url() or 'no origin'}), switching to Meowdy...")
        git("remote", "set-url", "origin", REPO, check=False) if origin_url() else git("remote", "add", "origin", REPO)

    git("fetch", "-q", "--depth", "1", "origin", f"+{BRANCH}:refs/remotes/origin/{BRANCH}")
    git("reset", "-q", "--hard", f"origin/{BRANCH}")
    git("branch", "-M", BRANCH)
    git("branch", "-q", "-u", f"origin/{BRANCH}")
    log("Meowdy downloaded!")


def install_requirements() -> None:
    req = os.path.join(ROOT, "requirements.txt")
    if os.environ.get("MEOWDY_SKIP_PIP") == "1" or not os.path.isfile(req):
        return
    log("Installing requirements (first start only, this can take a minute)...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-U", "--use-pep517", "--prefix", ".local", "-r", req], cwd=ROOT, check=True)


def main() -> None:
    fresh = False
    try:
        if not os.path.isdir(os.path.join(ROOT, ".git")) or not same_repo(origin_url()):
            download()
            fresh = True
    except FileNotFoundError:
        log("git is not installed on this host, cannot download Meowdy.")
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        log(f"Download failed: {' '.join(e.cmd)}\n{e.stderr}")
        sys.exit(1)

    if fresh:
        install_requirements()

    start = os.path.join(ROOT, "start.py")
    if not os.path.isfile(start):
        log("start.py not found after downloading, something went wrong.")
        sys.exit(1)

    # Make sure the packages installed with --prefix .local are importable (Pterodactyl already
    # finds them through HOME=/home/container, other hosts may not).
    local = os.path.join(ROOT, ".local")
    site_dirs = {sysconfig.get_path(k, vars={"base": local, "platbase": local}) for k in ("purelib", "platlib")}
    extra = [d for d in site_dirs if os.path.isdir(d)]
    if extra:
        os.environ["PYTHONPATH"] = os.pathsep.join(extra + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p])

    # Replace this process with start.py
    os.execv(sys.executable, [sys.executable, start])


if __name__ == "__main__":
    main()
