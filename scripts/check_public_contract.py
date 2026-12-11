"""Exercise public-mode HTTP locally with temporary, least-privilege database roles.

No deployment or interruption of shared database/model services. Dependency failures are
simulated with unreachable endpoints in isolated child processes, then normal config is restored.
"""
import concurrent.futures
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import httpx
import psycopg
from psycopg import sql

from nusalens.config import settings

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8018"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="reports/raw/72_local_public_contract.json")
    args = parser.parse_args()
    token = secrets.token_urlsafe(40)
    password = secrets.token_urlsafe(32)
    suffix = secrets.token_hex(5)
    roles = [f"nusalens_check_{suffix}", f"nusalens_check_ro_{suffix}"]
    created = []
    process = None
    checks = {}
    env = {**os.environ, "API_PUBLIC_MODE": "true", "API_KEY": token,
           "API_MAX_QUEUED": "0", "API_MAX_CONCURRENT": "1", "API_PRELOAD_MODELS": "false",
           "DB_USER": roles[0], "DB_PASSWORD": password,
           "DB_RO_USER": roles[1], "DB_RO_PASSWORD": password,
           "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONUTF8": "1"}
    headers = {"Authorization": f"Bearer {token}"}

    def stop():
        nonlocal process
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            process = None

    def start(overrides=None):
        nonlocal process
        stop()
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "nusalens.api.app:app",
                                    "--host", "127.0.0.1", "--port", "8018", "--log-level", "error"],
                                   cwd=ROOT, env={**env, **(overrides or {})},
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(30):
            if process.poll() is not None:
                raise RuntimeError("isolated API did not start")
            try:
                result = httpx.get(URL + "/health", headers=headers, timeout=10)
                if result.status_code == 200:
                    return result.json()
            except httpx.HTTPError:
                pass
            time.sleep(.25)
        raise RuntimeError("isolated API did not become reachable")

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
        assert start()["status"] == "ok"
        checks["public_startup_with_nondefault_credentials"] = True
        assert httpx.get(URL + "/health").status_code == 401
        assert httpx.get(URL + "/health", headers={"Authorization": "Bearer invalid"}).status_code == 401
        checks["missing_and_invalid_tokens_rejected"] = True
        assert httpx.post(URL + "/ask", headers=headers, content=b"x" * 17000).status_code == 413
        checks["oversized_body_rejected"] = True
        query = "SELECT value FROM v_indicator_series WHERE country_name='Vietnam' AND indicator_name='Gini index' AND year=2022"

        def numeric():
            return httpx.post(URL + "/sql", headers=headers, json={"sql": query}, timeout=20)

        assert numeric().status_code == 200
        checks["authenticated_readonly_query"] = True
        aggregate = httpx.post(URL + "/sql", headers=headers, json={
            "sql": "SELECT count(*) FROM v_indicator_series WHERE year=2022"}, timeout=20)
        assert aggregate.status_code == 200 and aggregate.json()["rows"]
        checks["bounded_aggregate_query_accepted"] = True
        assert httpx.post(URL + "/sql", headers=headers, json={"sql": "DROP TABLE documents"}, timeout=20).status_code == 400
        checks["write_statement_rejected"] = True
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            started = time.monotonic()
            first = executor.submit(httpx.post, URL + "/ask", headers=headers,
                                    json={"question": "Apa itu inflasi dan apa faktor penyebabnya?"}, timeout=120)
            time.sleep(.5)
            overloaded = numeric()
            assert overloaded.status_code == 503 and overloaded.headers.get("Retry-After")
            answered = first.result(timeout=120)
            assert answered.status_code == 200 and answered.json()["evidence_chunks"]
            checks["overload_rejected_and_active_request_completes"] = True
            checks["document_elapsed_s"] = round(time.monotonic() - started, 3)
        assert numeric().status_code == 200
        checks["capacity_recovers_after_active_request"] = True
        assert start({"LLM_ENDPOINT": "http://127.0.0.1:1"})["status"] == "degraded"
        assert httpx.post(URL + "/ask", headers=headers, json={"question": "Apa itu inflasi?"}, timeout=15).status_code == 503
        checks["unreachable_model_fails_closed"] = True
        assert start({"DB_PORT": "1"})["status"] == "degraded"
        assert numeric().status_code == 503
        checks["unreachable_database_fails_closed"] = True
        assert start()["status"] == "ok" and numeric().status_code == 200
        checks["healthy_configuration_restored"] = True
    finally:
        stop()
        with psycopg.connect(settings.db_dsn, autocommit=True) as conn:
            for role in reversed(created):
                # Only these newly created random roles receive grants or own objects.
                conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
        checks["temporary_roles_removed"] = True
    report = {"checks": checks, "scope": "Single-process loopback HTTP, real database/model, isolated temporary credentials. Unreachable-endpoint simulation, not target-host fault injection or an external load/soak test.",
              "public_production_gate": "NOT_MET"}
    (ROOT / args.out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
