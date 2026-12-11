import re
from dataclasses import dataclass

import psycopg
import sqlglot
import yaml
from sqlglot import exp

from nusalens.config import PROJECT_ROOT

_DENYLIST = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|GRANT|REVOKE|TRUNCATE|CREATE|COPY|CALL|DO|SET|SHOW)\b|\bpg_",
    re.IGNORECASE,
)

# The public SQL surface is deliberately narrower than the database role.  The role is a
# second line of defence; this allow-list makes it impossible for an API/MCP caller to read
# system catalogs or arbitrary public tables through a syntactically-valid SELECT.
_ALLOWED_RELATIONS = {"v_indicator_series"}
_ALLOWED_FUNCTIONS = {"COUNT", "SUM", "AVG", "MIN", "MAX", "ROUND", "ABS", "COALESCE", "NULLIF", "CAST"}


def _load_sql_guard_config() -> dict:
    path = PROJECT_ROOT / "config" / "settings.yaml"
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return cfg.get("sql_guard", {})


@dataclass
class ValidationResult:
    ok: bool
    sql: str
    reason: str = ""
    explain_cost: float | None = None


def validate_sql(raw_sql: str, dsn_for_explain: str) -> ValidationResult:
    cfg = _load_sql_guard_config()
    default_limit = int(cfg.get("default_limit", 200))
    max_explain_cost = float(cfg.get("max_explain_cost", 1_000_000))

    sql = raw_sql.strip().rstrip(";").strip()
    if not sql:
        return ValidationResult(False, sql, "empty SQL")

    if _DENYLIST.search(sql):
        return ValidationResult(False, sql, "keyword denylist match")
    if re.search(r"\bLIMIT\s+ALL\b", sql, re.I):
        return ValidationResult(False, sql, f"LIMIT must not exceed {default_limit}")

    try:
        statements = sqlglot.parse(sql, read="postgres")
    except Exception as exc:
        return ValidationResult(False, sql, f"sqlglot parse error: {exc}")

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return ValidationResult(False, sql, f"expected exactly one statement, got {len(statements)}")

    parsed = statements[0]
    if not isinstance(parsed, exp.Select):
        return ValidationResult(False, sql, f"expected a SELECT, got {type(parsed).__name__}")

    relations = {table.name.lower() for table in parsed.find_all(exp.Table)}
    if not relations:
        return ValidationResult(False, sql, "query must read from v_indicator_series")
    disallowed = relations - _ALLOWED_RELATIONS
    if disallowed:
        return ValidationResult(False, sql, f"disallowed relation(s): {', '.join(sorted(disallowed))}")
    if any(table.db.lower() not in ("", "public") or table.catalog for table in parsed.find_all(exp.Table)):
        return ValidationResult(False, sql, "only the public indicator view is allowed")
    for function in parsed.find_all(exp.Func):
        if isinstance(function, exp.Connector):
            continue  # SQLGlot models AND/OR as Func subclasses; they are Boolean syntax.
        name = function.name.upper() if isinstance(function, exp.Anonymous) else function.sql_name().upper()
        if name not in _ALLOWED_FUNCTIONS:
            return ValidationResult(False, sql, f"unsupported function: {name}")

    if parsed.args.get("limit") is None:
        parsed = parsed.limit(default_limit)
    else:
        limit = parsed.args["limit"].expression
        if not isinstance(limit, exp.Literal) or not limit.is_int or not 1 <= int(limit.this) <= default_limit:
            return ValidationResult(False, sql, f"LIMIT must be an integer between 1 and {default_limit}")
    bounded_sql = parsed.sql(dialect="postgres")

    try:
        with psycopg.connect(dsn_for_explain) as conn, conn.cursor() as cur:
            cur.execute("SELECT set_config('statement_timeout', %s, true)",
                        (f"{int(cfg.get('statement_timeout_ms', 5000))}ms",))
            cur.execute(f"EXPLAIN (FORMAT JSON) {bounded_sql}")
            plan = cur.fetchone()[0]
    except Exception as exc:
        return ValidationResult(False, bounded_sql, f"EXPLAIN failed: {exc}")

    total_cost = plan[0]["Plan"]["Total Cost"]
    if total_cost > max_explain_cost:
        return ValidationResult(False, bounded_sql, f"estimated cost {total_cost} exceeds {max_explain_cost}", total_cost)

    return ValidationResult(True, bounded_sql, "ok", total_cost)


def execute_readonly(sql: str, dsn_ro: str, *, dsn_for_explain: str | None = None) -> tuple[list[str], list[tuple]]:
    """Validate then execute one bounded read-only query.

    This function is the only dynamic-SQL execution boundary.  It intentionally validates again
    even when a caller validated to prepare a friendly API error: no future caller can bypass the
    AST, allow-list, cost, timeout, and read-only-role guardrails by calling this helper directly.
    """
    result = validate_sql(sql, dsn_for_explain or dsn_ro)
    if not result.ok:
        raise ValueError(f"unsafe SQL rejected: {result.reason}")
    with psycopg.connect(dsn_ro) as conn, conn.cursor() as cur:
        cur.execute("SELECT set_config('statement_timeout', %s, true)",
                    (f"{int(_load_sql_guard_config().get('statement_timeout_ms', 5000))}ms",))
        cur.execute(result.sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    return cols, rows
