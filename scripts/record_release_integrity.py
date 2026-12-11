"""Bind unchanged raw runs to a portable source digest without rewriting any answers."""
import hashlib
import json
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def raw_source_digest(root):
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted((root / "src/nusalens").rglob("*.py")))).hexdigest()


def portable_source_digest(root):
    base = root / "src/nusalens"
    content = b"".join(p.relative_to(base).as_posix().encode() + b"\0"
                       + p.read_bytes().replace(b"\r\n", b"\n") + b"\0"
                       for p in sorted(base.rglob("*.py")))
    return hashlib.sha256(content).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", action="append")
    parser.add_argument("--out", default="reports/raw/96_release_integrity.json")
    args = parser.parse_args()
    paths = [ROOT / path for path in (args.raw or ["reports/raw/88_v12_release_benchmark.json", "reports/raw/89_v12_confirmation.json"])]
    original = raw_source_digest(ROOT)
    assert all(json.loads(path.read_text(encoding="utf-8"))["implementation_sha256"] == original for path in paths), "Source changed since a run"
    result = {"original_implementation_sha256": original,
              "portable_implementation_sha256": portable_source_digest(ROOT),
              "raw_runs": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
              "note": "The original byte-level source digest matched both runs at recording time. This mapping normalizes only source line endings and binds module paths for cross-platform checkout verification. No raw answers or metrics were rewritten."}
    (ROOT / args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Recorded portable source identity for both unchanged benchmark runs.")


if __name__ == "__main__":
    main()
