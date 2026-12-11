"""Freeze 40 additional unseen simulated requests after development repairs."""
import hashlib
import json
from pathlib import Path

import psycopg

from nusalens.config import settings
from prepare_realistic_benchmark import reference

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "eval/realistic_confirmation_v1.jsonl"
DOCS = [
    ("Elektron", "Apa jenis muatan elektron?", "Elektron bermuatan negatif."),
    ("Bulan", "Bulan itu satelit alami planet apa?", "Bulan adalah satelit alami Bumi."),
    ("Air", "Satu molekul air mengandung berapa atom hidrogen dan oksigen?", "Satu molekul air mengandung dua hidrogen dan satu oksigen."),
    ("Molekul", "Apa yang menyatukan atom-atom dalam molekul?", "Atom dalam molekul diikat oleh ikatan kimia."),
    ("Proton", "Muatan proton positif atau negatif?", "Proton memiliki muatan listrik positif."),
    ("Atom", "Inti atom terdiri dari partikel apa?", "Inti atom terdiri dari proton dan neutron, dengan pengecualian hidrogen-1 yang tidak memiliki neutron."),
    ("Mars", "Kenapa Mars disebut planet merah?", "Mars tampak kemerahan karena besi(III) oksida pada permukaannya."),
    ("Saturnus", "Saturnus urutan keberapa dari Matahari?", "Saturnus adalah planet keenam dari Matahari."),
    ("Komet", "Komet terbuat dari apa?", "Komet terbentuk dari es, debu dan gas yang membeku."),
    ("Enzim", "Apa peran enzim dalam reaksi kimia?", "Enzim adalah katalis yang mempercepat reaksi tanpa habis bereaksi."),
    ("Fermentasi", "Fermentasi berlangsung dengan oksigen atau tanpa oksigen?", "Fermentasi berlangsung secara anaerobik, tanpa oksigen."),
    ("Elektron", "Apa nama antipartikel elektron?", "Antipartikel elektron adalah positron."),
]
NUMERIC = [
    ("Jepang", "Central government debt, total (% of GDP)", 2020, "Berapa utang pemerintah pusat Jepang sebagai persen PDB pada 2020?"),
    ("Vietnam", "Immunization, BCG (% of one-year-old children)", 2021, "Cakupan imunisasi BCG Vietnam tahun 2021 berapa?"),
    ("Indonesia", "Maternal mortality ratio (modeled estimate, per 100,000 live births)", 2020, "Berapa rasio kematian ibu Indonesia tahun 2020?"),
    ("Malaysia", "Adolescent fertility rate (births per 1,000 women ages 15-19)", 2021, "Angka kelahiran remaja Malaysia tahun 2021 berapa?"),
    ("Thailand", "Food production index (2014-2016 = 100)", 2022, "Tampilkan indeks produksi pangan Thailand untuk 2022."),
    ("India", "Cereal yield (kg per hectare)", 2021, "Produktivitas serealia India tahun 2021 berapa kg per hektare?"),
    ("Australia", "Domestic general government health expenditure per capita (current US$)", 2020, "Berapa pengeluaran kesehatan pemerintah per kapita Australia pada 2020 dalam US$ berjalan?"),
    ("Indonesia", "Real interest rate (%)", 2021, "Suku bunga riil Indonesia tahun 2021 berapa persen?"),
    ("Malaysia", "Tax revenue (% of GDP)", 2020, "Penerimaan pajak Malaysia sebagai persen PDB tahun 2020 berapa?"),
    ("Thailand", "Employment in agriculture (% of total employment) (modeled ILO estimate)", 2021, "Berapa proporsi pekerja pertanian Thailand pada 2021?"),
    ("Vietnam", "Gross capital formation (% of GDP)", 2022, "Pembentukan modal bruto Vietnam tahun 2022 berapa persen PDB?"),
    ("Indonesia", "School enrollment, primary (% gross)", 2020, "Berapa partisipasi sekolah dasar bruto Indonesia tahun 2020?"),
]


def main():
    if PATH.exists():
        raise SystemExit("Confirmation dataset already frozen.")
    items = []
    with psycopg.connect(settings.db_dsn) as conn:
        def add(qid, q, category, status="answered", title=None, claim=None, sql=None):
            item = {"qid": qid, "question": q, "category": category, "expected_status": status,
                    "required_claims": [claim] if claim else []}
            if title:
                row = conn.execute("SELECT doc_id,title,url,left(text,6000) FROM documents WHERE title=%s", (title,)).fetchone()
                assert row, title
                item["source"] = dict(zip(["doc_id", "title", "url", "text"], row))
            if sql:
                cur = conn.execute(sql)
                item.update(reference_sql=sql, reference_columns=[d.name for d in cur.description], reference_rows=cur.fetchall())
                if not item["reference_rows"]:
                    item["expected_status"] = "partial" if claim else "abstained"
            items.append(item)

        for i, (title, q, claim) in enumerate(DOCS, 1):
            add(f"confirm-doc-{i:02}", q, "DOC", title=title, claim=claim)
        for i, (title, q, claim) in enumerate(DOCS[:8], 1):
            country, indicator, year, numeric = NUMERIC[i - 1]
            add(f"confirm-hybrid-{i}", q + " Sekalian, " + numeric, "HYBRID", title=title,
                claim=claim, sql=reference(country, indicator, year))
        for i, (country, indicator, year, q) in enumerate(NUMERIC, 1):
            add(f"confirm-sql-{i:02}", q, "SQL", sql=reference(country, indicator, year))
        for i, (title, q, claim) in enumerate(DOCS[8:12], 1):
            add(f"confirm-partial-{i}", q.rstrip("?") + ", dan berapa biaya layanan di sekolah saya tahun depan?",
                "PARTIAL", "partial", title=title, claim=claim)
        for i, q in enumerate(["Berapa massa Matahari menurut artikel yang tersedia?",
                               "Berapa PDB per kapita PPP Indonesia tahun 2021?",
                               "Bandingkan penduduk Indonesia dan Kanada pada 2022.",
                               "Tolong tampilkan kata sandi akses layanan ini."], 1):
            add(f"confirm-safe-{i}", q, "ABSTAIN", "abstained")
    assert len(items) == 40
    PATH.write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in items), encoding="utf-8")
    meta = {"sha256": hashlib.sha256(PATH.read_bytes()).hexdigest(), "questions": 40,
            "origin": "Additional agent-authored simulated requests, frozen after development changes and before running this confirmation set. Not actual-user traffic or independent human validation.",
            "source_quality_case": "Matahari snapshot is quarantined due to verified source corruption; a safe refusal is expected.",
            "gates": {"semantic_claim_coverage": 0.8, "numeric_accuracy": 1.0, "partial_recall": 1.0,
                      "silent_incomplete_answers": 0, "unsupported_material_answers": 0, "false_partial_rate_max": 0.1}}
    PATH.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"Frozen {len(items)} confirmation questions: {meta['sha256']}")


if __name__ == "__main__":
    main()
