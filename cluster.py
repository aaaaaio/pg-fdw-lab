"""Local, ephemeral PostgreSQL nodes. No existing cluster is touched."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

import psycopg

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".runtime"
NAME = "embedded-postgres-binaries-windows-amd64"
URL = f"https://repo.maven.apache.org/maven2/io/zonky/test/postgres/{NAME}/16.4.0/{NAME}-16.4.0.jar"
DIGEST = "5748a1b03f3771cd7a6d8aa624975e2777f62525694bf63af9640deaa48cc87a"


def binaries():
    if os.getenv("PG_BIN"):
        return Path(os.environ["PG_BIN"]).resolve()
    if os.name != "nt":
        raise RuntimeError("Set PG_BIN to PostgreSQL 16 bin with postgres_fdw installed.")
    CACHE.mkdir(exist_ok=True)
    archive = CACHE / "pg.jar"
    if not archive.exists():
        urllib.request.urlretrieve(URL, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected PostgreSQL archive digest; remove .runtime/pg.jar and retry")
    dest = CACHE / "pg16"
    if not (dest / ".ready").exists():
        with zipfile.ZipFile(archive) as jar, jar.open("postgres-windows-x86_64.txz") as stream:
            with tarfile.open(fileobj=stream, mode="r|xz") as tar:
                tar.extractall(dest, filter="data")
        (dest / ".ready").touch()
    return dest / "bin"


def connect(port, password):
    return psycopg.connect(host="127.0.0.1", port=port, user="lab", password=password,
                           dbname="postgres", sslmode="disable", autocommit=True,
                           prepare_threshold=None, connect_timeout=5)


@contextmanager
def nodes(base):
    bindir = binaries()
    password = secrets.token_hex(20)
    work = Path(tempfile.mkdtemp(prefix="fdwlab-"))
    pw = work / "password"
    pw.write_text(password, encoding="ascii")
    running = []
    try:
        for port in (base + 1, base + 2, base):
            path = work / str(port)
            subprocess.run([bindir / "initdb", "-D", path, "-U", "lab", "-A", "scram-sha-256",
                            "--pwfile", pw, "--no-locale", "-E", "UTF8"], check=True,
                           stdout=subprocess.DEVNULL)
            with (path / "postgresql.conf").open("a", encoding="ascii") as f:
                f.write(f"""
port = {port}
listen_addresses = '127.0.0.1'
shared_buffers = '128MB'
work_mem = '64MB'
max_parallel_workers_per_gather = 0
jit = off
autovacuum = off
""")
                if os.name != "nt":
                    f.write(f"unix_socket_directories = '{work.as_posix()}'\n")
            log = path / "startup.log"
            try:
                subprocess.run([bindir / "pg_ctl", "-D", path, "-l", log, "-w", "start"],
                               check=True, stdout=subprocess.DEVNULL)
            except subprocess.CalledProcessError:
                print(log.read_text(errors="replace"))
                raise
            running.append(path)
        pw.unlink()
        yield password
    finally:
        stopped = [subprocess.run([bindir / "pg_ctl", "-D", path, "-m", "fast", "-w", "stop"],
                                  stdout=subprocess.DEVNULL).returncode for path in reversed(running)]
        if any(stopped):
            print("Check node shutdown manually:", work)
        else:
            shutil.rmtree(work)
