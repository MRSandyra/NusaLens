"""Verify the running local API with real dependencies and preserve a compact result."""
import json
import time
from pathlib import Path

import httpx
from nusalens.config import settings
from nusalens.ui.client import APIClient


ROOT = Path(__file__).resolve().parents[1]
headers = ({"Authorization": "Bearer " + settings.api_key.get_secret_value()}
           if settings.api_key.get_secret_value() else {})
cases = [
    ("SQL", "answered", "Berapa nilai Gini index untuk Vietnam pada tahun 2022?"),
    ("DOC", "answered", "Apa itu inflasi dan apa faktor penyebabnya?"),
    ("HYBRID", "answered", "Jelaskan apa itu kemiskinan? Lalu berikan Population, total Indonesia tahun 2022."),
    ("DOC", "partial", "Dalam artikel Inflasi, Apa itu inflasi dan berapa biaya layanan pada bulan depan di desa saya?"),
]
results = []
with httpx.Client(base_url="http://127.0.0.1:8017", headers=headers, timeout=180) as client:
    health = client.get("/health")
    health.raise_for_status()
    assert health.json()["status"] == "ok", health.json()
    invalid = client.post("/ask", json={"question": "  \n\t"})
    assert invalid.status_code == 422
    for route, status, question in cases:
        response = client.post("/ask", json={"question": question})
        response.raise_for_status()
        body = response.json()
        assert body["route"] == route, body
        assert body["status"] == status, body
        evidence = body["evidence_chunks"]
        if route in {"DOC", "HYBRID"}:
            assert evidence and all(item["text"] for item in evidence), body
            assert body["sources"], body
        if status == "partial":
            assert body["confidence"] <= 0.4 and body["abstained"]
        results.append({"question": question, "route": body["route"], "status": body["status"],
                        "confidence": body["confidence"], "evidence_ids": [c["chunk_id"] for c in evidence],
                        "source_titles": [s["title"] for s in body["sources"]], "http_status": response.status_code})
        print(f"{route} {status}: OK", flush=True)
started = time.monotonic()
trend = APIClient("http://127.0.0.1:8017", settings.api_key.get_secret_value()).series("Vietnam", "Gini index")
assert trend["columns"] == ["year", "value"] and trend["rows"]
trend_check = {"rows": len(trend["rows"]), "elapsed_s": round(time.monotonic() - started, 3)}
out = ROOT / "reports/raw/53_local_app_checks.json"
out.write_text(json.dumps({"health": "ok", "whitespace_rejected": True, "results": results,
                          "trend": trend_check},
                          ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("Local application checks passed.")
