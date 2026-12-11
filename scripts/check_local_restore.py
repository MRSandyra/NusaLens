"""Encrypt a consistent real DB dump and restore it only into a new temporary DB."""
import hashlib
import argparse
import json
import secrets
import subprocess
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from local_validation_runtime import ROOT, source_identity
from nusalens.config import settings
from nusalens.warehouse.migrations.runner import MIGRATIONS_DIR

BLOCK = 1024 * 1024


def migration_identity():
    return hashlib.sha256(b"".join(p.name.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n")
                                   for p in sorted(MIGRATIONS_DIR.glob("*.sql")))).hexdigest()


def encrypt(source, destination, key):
    nonce = secrets.token_bytes(12)
    worker = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    with source.open("rb") as reader, destination.open("xb") as writer:
        writer.write(nonce)
        while chunk := reader.read(BLOCK):
            writer.write(worker.update(chunk))
        writer.write(worker.finalize())
        writer.write(worker.tag)


def decrypt(source, destination, key, corrupt_tag=False):
    with source.open("rb") as reader:
        nonce = reader.read(12)
        reader.seek(-16, 2)
        tag = reader.read(16)
        if corrupt_tag:
            tag = bytes([tag[0] ^ 1]) + tag[1:]
        remaining = reader.tell() - 28
        reader.seek(12)
        worker = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
        with destination.open("xb") as writer:
            while remaining:
                chunk = reader.read(min(BLOCK, remaining))
                if not chunk:
                    raise ValueError("Truncated encrypted dump")
                writer.write(worker.update(chunk))
                remaining -= len(chunk)
            writer.write(worker.finalize())


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        while chunk := reader.read(BLOCK):
            digest.update(chunk)
    return digest.hexdigest()


def manifest(conn):
    result = {}
    names = [row[0] for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
    for name in names:
        row = conn.execute(sql.SQL("SELECT count(*), md5(COALESCE(string_agg(h, '' ORDER BY h), '')) "
                                   "FROM (SELECT md5(row_to_json(t)::text) AS h FROM public.{} t) q").format(sql.Identifier(name))).fetchone()
        result[name] = {"rows": row[0], "all_rows_multiset_md5": row[1]}
    indexes = conn.execute("SELECT count(*), count(*) FILTER (WHERE indisvalid) FROM pg_index i "
                           "JOIN pg_class t ON t.oid=i.indrelid JOIN pg_namespace n ON n.oid=t.relnamespace "
                           "WHERE n.nspname='public'").fetchone()
    return {"tables": result, "indexes": {"total": indexes[0], "valid": indexes[1]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="reports/raw/103_local_backup_restore.json")
    args = parser.parse_args()
    output = ROOT / args.out
    if output.exists():
        raise SystemExit("Preserve existing restore evidence")
    suffix = secrets.token_hex(6)
    database = "nusalens_restore_" + suffix
    directory = ROOT / "data/local_recovery" / suffix
    directory.mkdir(parents=True, exist_ok=False)
    paths = [directory / name for name in ["source.dump", "encrypted.aesgcm", "verified.dump", "tampered.dump"]]
    original, encrypted, verified, tampered = paths
    key = secrets.token_bytes(32)  # Kept in memory only; this is a drill, not retained backup/key storage.
    created = False
    checks = {}
    result = {"scope": "Consistent pg17 snapshot, authenticated encryption and full restore on the same local cluster into a newly created database. Not cross-host disaster recovery or retained backup/key management.",
              "identity": source_identity(), "migrations_sha256": migration_identity(),
              "budgets": {"restore_and_verification_max_s": 300, "snapshot_row_loss_allowed": 0},
              "checks": checks, "public_production_gate": "NOT_MET"}
    try:
        # Resolve the known project container by its configured loopback published port.
        probe = subprocess.run(["docker", "ps", "--format", "{{json .}}"], capture_output=True, check=True, text=True)
        containers = [json.loads(line) for line in probe.stdout.splitlines() if line.strip()]
        matches = [row["Names"] for row in containers if f"127.0.0.1:{settings.db_port}->5432" in row["Ports"]]
        assert len(matches) == 1, "Expected exactly one loopback project database container"
        prefix = ["docker", "exec", matches[0]]
        began = time.monotonic()
        with psycopg.connect(settings.db_dsn, autocommit=True) as snapshot:
            snapshot.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
            snapshot.execute("SET LOCAL statement_timeout = '120s'")
            snapshot_id = snapshot.execute("SELECT pg_export_snapshot()").fetchone()[0]
            result["source_manifest"] = manifest(snapshot)
            with original.open("xb") as writer:
                command = prefix + ["pg_dump", "-U", settings.db_user, "-d", settings.db_name,
                                    "--format=custom", "--compress=1", "--no-owner", "--no-privileges", "--snapshot", snapshot_id]
                subprocess.run(command, stdout=writer, stderr=subprocess.PIPE, check=True)
        result["dump_s"] = round(time.monotonic() - began, 3)
        result["dump_bytes"] = original.stat().st_size
        expected_hash = file_hash(original)
        encrypt(original, encrypted, key)
        result["encrypted_sha256"] = file_hash(encrypted)
        original.unlink()
        decrypt(encrypted, verified, key)
        checks["authenticated_decryption_matches_original_dump"] = file_hash(verified) == expected_hash
        try:
            decrypt(encrypted, tampered, key, corrupt_tag=True)
        except InvalidTag:
            checks["tampered_backup_rejected"] = True
        else:
            checks["tampered_backup_rejected"] = False
        began = time.monotonic()
        assert recheck_name(database)
        with psycopg.connect(settings.db_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(database)))
            created = True
        with verified.open("rb") as reader:
            subprocess.run(prefix[:2] + ["-i"] + prefix[2:] + ["pg_restore", "-U", settings.db_user, "-d", database,
                           "--no-owner", "--no-privileges", "--single-transaction", "--exit-on-error"],
                           stdin=reader, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        restored_dsn = conninfo_to_dict(settings.db_dsn)
        restored_dsn["dbname"] = database
        with psycopg.connect(make_conninfo(**restored_dsn)) as restored:
            restored.execute("SET LOCAL statement_timeout = '120s'")
            result["restored_manifest"] = manifest(restored)
            value = restored.execute("SELECT value FROM v_indicator_series WHERE country_name='Indonesia' "
                                     "AND indicator_name='Population, total' AND year=2021").fetchone()
            checks["restored_indicator_query_correct"] = bool(value) and float(value[0]) == 276758053.0
        result["restore_and_verification_s"] = round(time.monotonic() - began, 3)
        checks["all_public_table_rows_and_values_match_snapshot"] = result["source_manifest"]["tables"] == result["restored_manifest"]["tables"]
        indexes = result["restored_manifest"]["indexes"]
        checks["all_restored_indexes_valid"] = indexes["total"] == indexes["valid"] and indexes == result["source_manifest"]["indexes"]
        checks["restore_within_local_budget"] = result["restore_and_verification_s"] <= 300
    except Exception as exc:
        result["error_type"] = type(exc).__name__
    finally:
        if created:
            assert recheck_name(database)
            with psycopg.connect(settings.db_dsn, autocommit=True) as admin:
                admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
            checks["only_temporary_restore_database_removed"] = True
        for path in paths:
            assert path.resolve().is_relative_to((ROOT / "data/local_recovery").resolve())
            path.unlink(missing_ok=True)
        directory.rmdir()
        checks["temporary_backup_files_removed"] = True
        checks["application_source_unchanged"] = source_identity() == result["identity"]
        result["local_backup_restore_gate"] = "PASS" if "error_type" not in result and all(checks.values()) else "NOT_MET"
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return int(result["local_backup_restore_gate"] != "PASS")


def recheck_name(name):
    return name.startswith("nusalens_restore_") and len(name) == len("nusalens_restore_") + 12 and all(
        c in "0123456789abcdef" for c in name[len("nusalens_restore_"):]) and name != settings.db_name


if __name__ == "__main__":
    raise SystemExit(main())
