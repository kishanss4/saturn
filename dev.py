"""Run SATURN on this machine.

    python dev.py up       start everything (first run also sets it up)
    python dev.py test     run the tests and the linter
    python dev.py stop     stop the database

The public site (Vercel, with its database on Neon) is served from the same code:

    python dev.py publish  copy this machine's analysed products to the online database
    python dev.py online   analyse for the public site: this machine's worker takes its jobs

SATURN uses its own PostgreSQL cluster in var/, on port 54329, so it does not
touch any other database on this machine.
"""

import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VAR = ROOT / "var"
DATA = VAR / "postgres"
ENV = ROOT / ".env"
PORT = "54329"
WINDOWS = os.name == "nt"
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def run(*command, **options) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in command], check=True, **options)


def pg(tool: str) -> str:
    path = shutil.which(tool)
    if not path and WINDOWS:
        candidate = Path.home() / "scoop/apps/postgresql/current/bin" / f"{tool}.exe"
        path = str(candidate) if candidate.exists() else None
    if not path:
        sys.exit(f"PostgreSQL is missing ({tool} not found). On Windows: scoop install postgresql")
    return path


def ensure_environment() -> None:
    if not PYTHON.exists():
        sys.exit("Create the environment first. The steps are in README.md under 'Set up'.")


def password() -> str:
    for line in ENV.read_text(encoding="utf8").splitlines():
        if line.startswith("DATABASE_URL="):
            return line.split("://saturn:", 1)[1].split("@", 1)[0]
    sys.exit(".env has no DATABASE_URL.")


def add_missing_settings() -> None:
    if "CAPTURE_TOKEN=" not in ENV.read_text(encoding="utf8"):
        with ENV.open("a", encoding="utf8") as file:
            file.write(f"CAPTURE_TOKEN={secrets.token_urlsafe(24)}\n")


def start_database() -> None:
    if not ENV.exists():
        if DATA.exists():
            sys.exit("var/postgres exists but .env, which holds its password, does not. Restore .env.")
        ENV.write_text(
            f"DATABASE_URL=postgresql+psycopg://saturn:{secrets.token_hex(16)}@127.0.0.1:{PORT}/saturn\n"
            f"AUTHOR_HASH_KEY={secrets.token_hex(32)}\n"
            "DEVICE=auto\n",
            encoding="utf8",
        )
    add_missing_settings()
    if not (DATA / "PG_VERSION").exists():
        DATA.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory() as folder:
            secret = Path(folder) / "password"
            secret.write_text(password(), encoding="ascii")
            run(pg("initdb"), "-D", DATA, "-U", "saturn", "-A", "scram-sha-256", "-E", "UTF8",
                "--locale=C", f"--pwfile={secret}", stdout=subprocess.DEVNULL)
    running = subprocess.run([pg("pg_ctl"), "-D", str(DATA), "status"], stdout=subprocess.DEVNULL)
    if running.returncode:
        run(pg("pg_ctl"), "-D", DATA, "-l", VAR / "postgres.log", "-w",
            "-o", f"-p {PORT} -c listen_addresses=127.0.0.1", "start", stdout=subprocess.DEVNULL)
    for name in ("saturn", "saturn_test"):
        create_database(name)


def create_database(name: str) -> None:
    login = {**os.environ, "PGPASSWORD": password()}
    base = [pg("psql"), "-h", "127.0.0.1", "-p", PORT, "-U", "saturn", "-d", "postgres", "-tAc"]
    exists = run(*base, f"SELECT 1 FROM pg_database WHERE datname = '{name}'", env=login,
                 capture_output=True, text=True)
    if not exists.stdout.strip():
        # A plain C locale would make search case-sensitive for every alphabet but the Latin one.
        run(*base, f"CREATE DATABASE {name} TEMPLATE template0 LOCALE_PROVIDER builtin "
            "BUILTIN_LOCALE 'C.UTF-8'", env=login, stdout=subprocess.DEVNULL)


def up() -> None:
    ensure_environment()
    start_database()
    run(PYTHON, "-m", "saturn.cli", "migrate", cwd=ROOT / "backend")
    commands = {
        "api": ([PYTHON, "-m", "uvicorn", "saturn.api.main:api", "--host", "127.0.0.1", "--port", "8000"],
                ROOT / "backend"),
        "worker": ([PYTHON, "-m", "saturn.cli", "worker"], ROOT / "backend"),
    }
    frontend = ROOT / "frontend"
    if frontend.exists():
        npm = shutil.which("npm") or sys.exit("Node.js is missing.")
        if not (frontend / "node_modules").exists():
            run(npm, "ci", cwd=frontend)
        vite = frontend / "node_modules" / "vite" / "bin" / "vite.js"
        commands["web"] = ([shutil.which("node"), vite, "--host", "127.0.0.1"], frontend)

    processes = {
        name: subprocess.Popen([str(c) for c in command], cwd=folder)
        for name, (command, folder) in commands.items()
    }
    print("\nSATURN is starting at http://127.0.0.1:5173  (Ctrl+C stops it)\n", flush=True)
    try:
        while True:
            for name, process in processes.items():
                if process.poll() is not None:
                    sys.exit(f"The {name} process stopped with code {process.returncode}.")
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping. The database keeps running; use 'python dev.py stop' to stop it.")
    finally:
        for process in processes.values():
            if process.poll() is None:
                process.terminate()


def setting(name: str) -> str:
    for line in ENV.read_text(encoding="utf8").splitlines():
        if line.startswith(f"{name}=") and line.split("=", 1)[1].strip():
            return line.split("=", 1)[1].strip()
    sys.exit(f"Set {name} in .env first.")


def online_url() -> tuple[str, str]:
    """The online database as libpq and as SQLAlchemy want it."""
    url = setting("ONLINE_DATABASE_URL").replace("postgresql+psycopg://", "postgresql://")
    if "-pooler" in url:
        sys.exit("Use Neon's direct connection string: the worker cannot listen for jobs through the pooler.")
    return url, url.replace("postgresql://", "postgresql+psycopg://", 1)


def publish() -> None:
    """Replace the online database with a copy of this one. Jobs and their history stay behind."""
    ensure_environment()
    start_database()
    libpq, _ = online_url()
    local = f"postgresql://saturn:{password()}@127.0.0.1:{PORT}/saturn"
    with tempfile.TemporaryDirectory() as folder:
        dump = Path(folder) / "saturn.dump"
        run(pg("pg_dump"), "--format=custom", "--no-owner", "--no-acl",
            "--exclude-table-data=procrastinate_*", f"--file={dump}", local)
        run(pg("pg_restore"), "--clean", "--if-exists", "--no-owner", "--no-acl", "--single-transaction",
            f"--dbname={libpq}", dump)
    print("The online database now holds a copy of this machine's products.")


def online() -> None:
    """The worker, taking jobs from the online database, so the public site can analyse."""
    ensure_environment()
    _, url = online_url()
    print("Taking jobs for the public site. Ctrl+C stops; queued jobs wait for the next start.", flush=True)
    try:
        run(PYTHON, "-m", "saturn.cli", "worker", cwd=ROOT / "backend", env={**os.environ, "DATABASE_URL": url})
    except KeyboardInterrupt:
        pass


def test() -> None:
    ensure_environment()
    start_database()
    url = f"postgresql+psycopg://saturn:{password()}@127.0.0.1:{PORT}/saturn_test"
    run(PYTHON, "-m", "ruff", "check", ".", cwd=ROOT / "backend")
    run(PYTHON, "-m", "pytest", "-q", *sys.argv[2:], cwd=ROOT / "backend",
        env={**os.environ, "TEST_DATABASE_URL": url})


def stop() -> None:
    run(pg("pg_ctl"), "-D", DATA, "-m", "fast", "stop")


if __name__ == "__main__":
    commands = {"up": up, "test": test, "stop": stop, "publish": publish, "online": online}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    try:
        commands[sys.argv[1]]()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)  # the command has already printed what went wrong
