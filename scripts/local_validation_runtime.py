"""Own only temporary API/proxy processes and roles; never stop shared services."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse

import httpx
import psycopg
from psycopg import sql

from nusalens.config import settings

ROOT = Path(__file__).resolve().parents[1]


def source_identity():
    base = ROOT / "src/nusalens"
    content = b"".join(p.relative_to(base).as_posix().encode() + b"\0"
                       + p.read_bytes().replace(b"\r\n", b"\n") + b"\0"
                       for p in sorted(base.rglob("*.py")))
    return {"portable_source_sha256": hashlib.sha256(content).hexdigest(),
            "settings_sha256": hashlib.sha256((ROOT / "config/settings.yaml").read_bytes()).hexdigest(),
            "prompt_sha256": hashlib.sha256((ROOT / "prompts/synthesizer/v12.yaml").read_bytes()).hexdigest(),
            "source_policy_sha256": hashlib.sha256((ROOT / "config/source_quality.yaml").read_bytes()).hexdigest()}


class FaultProxy:
    """Forward real TCP, reset links, blackhole new links, or interrupt one generation."""

    def __init__(self, host, port):
        self.target = (host, port)
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(64)
        self.listener.settimeout(.2)
        self.port = self.listener.getsockname()[1]
        self.mode = "allow"
        self.closed = threading.Event()
        self.interrupted = threading.Event()
        self.interrupt_generation = False
        self.lock = threading.Lock()
        self.sockets = set()
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    def _accept(self):
        while not self.closed.is_set():
            try:
                downstream, _ = self.listener.accept()
            except (OSError, TimeoutError):
                continue
            threading.Thread(target=self._forward, args=(downstream,), daemon=True).start()

    def _forward(self, downstream):
        upstream = None
        with self.lock:
            self.sockets.add(downstream)
        try:
            if self.mode == "blackhole":
                while self.mode == "blackhole" and not self.closed.wait(.05):
                    pass
                return
            if self.mode != "allow":
                return
            upstream = socket.create_connection(self.target, timeout=2)
            with self.lock:
                self.sockets.add(upstream)
            while not self.closed.is_set() and self.mode == "allow":
                ready, _, _ = select.select([downstream, upstream], [], [], .2)
                for current in ready:
                    data = current.recv(65536)
                    if not data:
                        return
                    if current is downstream and b"POST /api/generate " in data:
                        with self.lock:
                            interrupt = self.interrupt_generation
                            self.interrupt_generation = False
                        if interrupt:
                            self.interrupted.set()
                            return
                    (upstream if current is downstream else downstream).sendall(data)
        except (OSError, ValueError):
            pass
        finally:
            for connection in (downstream, upstream):
                if connection is not None:
                    with self.lock:
                        self.sockets.discard(connection)
                    connection.close()

    def fault(self, mode):
        assert mode in {"allow", "reset", "blackhole"}
        self.mode = mode
        if mode != "allow":
            with self.lock:
                connections = list(self.sockets)
            for connection in connections:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                connection.close()

    def close(self):
        self.closed.set()
        self.fault("reset")
        self.listener.close()
        self.thread.join(timeout=2)


class LocalRuntime:
    def __init__(self, roles, password):
        endpoint = urlparse(settings.llm_endpoint)
        if endpoint.scheme != "http" or endpoint.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("This runner requires a loopback HTTP model endpoint")
        if settings.db_host not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("This runner requires a loopback database")
        self.db = FaultProxy("127.0.0.1" if settings.db_host == "localhost" else settings.db_host, settings.db_port)
        self.model = FaultProxy("127.0.0.1" if endpoint.hostname == "localhost" else endpoint.hostname, endpoint.port or 80)
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            self.port = reservation.getsockname()[1]
        self.token = secrets.token_urlsafe(40)
        self.headers = {"Authorization": "Bearer " + self.token}
        self.url = f"http://127.0.0.1:{self.port}"
        self.process = None
        self.env = {**os.environ, "API_PUBLIC_MODE": "true", "API_KEY": self.token,
                    "API_MAX_QUEUED": "3", "API_PRELOAD_MODELS": "true", "CPU_INFERENCE_THREADS": "4",
                    "RERANKER_BATCH_SIZE": "15",
                    "API_MAX_CONCURRENT": "2", "DB_HOST": "127.0.0.1", "DB_PORT": str(self.db.port),
                    "DB_USER": roles[0], "DB_PASSWORD": password,
                    "DB_RO_USER": roles[1], "DB_RO_PASSWORD": password,
                    "LLM_ENDPOINT": f"http://127.0.0.1:{self.model.port}",
                    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONUTF8": "1"}

    def stop(self, crash=False):
        if self.process is not None:
            (self.process.kill if crash else self.process.terminate)()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
            self.process = None

    def start(self):
        self.stop()
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "nusalens.api.app:app", "--host", "127.0.0.1",
             "--port", str(self.port), "--log-level", "error", "--no-access-log"],
            cwd=ROOT, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("Isolated API failed to start")
            try:
                response = httpx.get(self.url + "/health", headers=self.headers, timeout=10)
                if response.status_code == 200 and response.json()["status"] == "ok":
                    return
            except httpx.HTTPError:
                pass
            time.sleep(.25)
        raise RuntimeError("Isolated API readiness timed out")

    def close(self):
        self.stop()
        self.db.close()
        self.model.close()


@contextmanager
def isolated_runtime(cleanup):
    suffix = secrets.token_hex(5)
    roles = [f"nusalens_ops_{suffix}", f"nusalens_ops_ro_{suffix}"]
    password = secrets.token_urlsafe(32)
    created = []
    runtime = None
    try:
        with psycopg.connect(settings.db_dsn, autocommit=True) as conn:
            for role in roles:
                conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
                created.append(role)
                conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(settings.db_name), sql.Identifier(role)))
                conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
            conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(sql.Identifier(roles[0])))
            conn.execute(sql.SQL("GRANT INSERT ON query_log TO {}").format(sql.Identifier(roles[0])))
            conn.execute(sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}").format(sql.Identifier(roles[0])))
            conn.execute(sql.SQL("GRANT SELECT ON v_indicator_series TO {}").format(sql.Identifier(roles[1])))
            conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(sql.Identifier(roles[1])))
            conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(sql.Identifier(roles[1])))
        runtime = LocalRuntime(roles, password)
        runtime.start()
        yield runtime
    finally:
        if runtime is not None:
            runtime.close()
            cleanup["owned_api_and_proxies_stopped"] = True
        with psycopg.connect(settings.db_dsn, autocommit=True) as conn:
            for role in reversed(created):
                conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
        cleanup["temporary_roles_removed"] = True
