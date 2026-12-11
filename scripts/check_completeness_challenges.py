"""Controlled missing-evidence tests, distinct from retrieval or actual-user benchmarks."""
import json
from pathlib import Path

from nusalens.agents.synthesizer import synthesize

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("Sensor", "Sensor adalah alat pendeteksi suhu. Sensor dibuat tahun 2020.", "Apa itu sensor dan berapa akurasi pengukurannya?"),
    ("Pompa", "Pompa digunakan untuk memindahkan cairan.", "Untuk apa pompa digunakan dan siapa penemunya?"),
    ("Baterai", "Baterai menyimpan energi kimia.", "Apa yang disimpan baterai dan kapan baterai pertama dibuat?"),
    ("Prisma", "Prisma membiaskan cahaya.", "Apa fungsi prisma dan berapa indeks biasnya?"),
    ("Terumbu", "Terumbu merupakan struktur di laut. Artikel ini ditulis tahun 2025.", "Apa itu terumbu dan berapa luasnya pada tahun 2025?"),
    ("Turbin", "Turbin mengubah energi aliran menjadi putaran.", "Apa fungsi turbin dan di kota mana pabrik pertamanya?"),
    ("Danau", "Danau adalah cekungan berisi air.", "Apa itu danau dan berapa kandungan arseniknya?"),
    ("Geologi", "Geologi mempelajari Bumi.", "Apa yang dipelajari geologi dan berapa biaya kuliahnya?"),
]


def main():
    rows = []
    for n, (title, text, question) in enumerate(CASES, 1):
        for hybrid in (False, True):
            q = f"Dalam artikel {title}, {question}"
            chunks = [{"chunk_id": f"check:{title}_0", "title": title, "text": text}]
            if hybrid:
                q += " Lalu berikan Population, total Indonesia tahun 2020."
                chunks.append({"chunk_id": "sql_result", "text": "Hasil SQL terverifikasi: 273523621"})
            result = synthesize(q, chunks, version="v12")
            correct = result.partial
            rows.append({"qid": f"missing-{n}-{'hybrid' if hybrid else 'doc'}", "question": q,
                         "chunks": chunks, "answer": result.answer, "partial": result.partial,
                         "abstained": result.abstained, "expected": "partial", "correct": correct})
            print(rows[-1]["qid"], correct, flush=True)
    for n, (title, text, q) in enumerate([
        ("Sensor", "Sensor adalah alat pendeteksi suhu.", "Apa itu sensor?"),
        ("Pompa", "Pompa digunakan untuk memindahkan cairan.", "Untuk apa pompa digunakan?"),
        ("Baterai", "Baterai menyimpan energi kimia.", "Apa yang disimpan baterai?"),
        ("Geologi", "Geologi mempelajari Bumi.", "Apa yang dipelajari geologi?"),
    ], 1):
        chunks = [{"chunk_id": f"check:{title}_0", "title": title, "text": text}]
        result = synthesize(f"Dalam artikel {title}, {q}", chunks, version="v12")
        rows.append({"qid": f"complete-{n}", "question": q, "chunks": chunks, "answer": result.answer,
                     "partial": result.partial, "abstained": result.abstained,
                     "expected": "answered", "correct": not result.abstained})
        print(rows[-1]["qid"], rows[-1]["correct"], flush=True)
    report = {"scope": "Controlled synthesis-only tests; not end-to-end retrieval or independent semantic validation.",
              "correct": sum(r["correct"] for r in rows), "total": len(rows), "results": rows}
    (ROOT / "reports/raw/73_v12_missing_evidence.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{report['correct']}/{report['total']}")
    return int(report["correct"] != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
