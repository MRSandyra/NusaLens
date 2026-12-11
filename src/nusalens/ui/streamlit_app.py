import os

import pandas as pd
import streamlit as st

from nusalens.config import settings
from nusalens.ui.client import APIClient, APIError, series_filters


st.set_page_config(page_title="NusaLens", layout="centered")
st.html("""<style>
[data-testid="stCaptionContainer"] { color: inherit; opacity: 0.85; }
textarea::placeholder { color: inherit; opacity: 0.75; }
</style>""")
client = APIClient(os.environ.get("NUSALENS_API_BASE", "http://localhost:8000"),
                   settings.api_key.get_secret_value())

EXAMPLES = {
    "Angka indikator": "Berapa nilai Gini index untuk Vietnam pada tahun 2022?",
    "Penjelasan topik": "Apa itu inflasi dan apa faktor penyebabnya?",
    "Gabungan": "Jelaskan apa itu kemiskinan? Lalu berikan Population, total Indonesia tahun 2022.",
}
ROUTE_LABELS = {"SQL": "Data indikator", "DOC": "Penjelasan dokumen",
                "HYBRID": "Dokumen dan data", "ABSTAIN": "Bukti belum tersedia"}


@st.cache_data(ttl=5, show_spinner=False)
def api_health() -> dict:
    return client.health()


@st.cache_data(ttl=300, show_spinner=False)
def fetch_series(country: str, indicator: str) -> pd.DataFrame | None:
    try:
        body = client.series(country, indicator)
        frame = pd.DataFrame(body["rows"], columns=body["columns"])
        frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        frame = frame.dropna(subset=["year", "value"]).sort_values("year")
        frame["year"] = frame["year"].astype(int)
        return frame.set_index("year")[["value"]]
    except (APIError, KeyError, TypeError, ValueError):
        return None


def set_question(value: str) -> None:
    st.session_state.question_input = value


def download_text(question: str, result: dict) -> str:
    status = result.get("status", "abstained" if result.get("abstained") else "answered")
    label = {"answered": "Jawaban tersedia", "partial": "Jawaban sebagian",
             "abstained": "Belum dapat dijawab"}.get(status, "Periksa kelengkapan jawaban")
    lines = [question, f"Status: {label}", "", result["answer"]]
    if result.get("sources"):
        lines.extend(["", "Sumber:"])
        lines.extend(f"- {s['title']}" + (f" ({s['url']})" if s.get("url") else "")
                     for s in result["sources"])
    if result.get("sql"):
        lines.extend(["", "SQL:", result["sql"]])
    return "\n".join(lines)


if "history" not in st.session_state:
    st.session_state.history = []

with st.sidebar:
    st.header("Status layanan")
    if st.button("Periksa koneksi", key="refresh_health"):
        api_health.clear()
    health = api_health()
    ready = health["status"] == "ok"
    if ready:
        st.success("Layanan siap")
    elif health["status"] == "degraded":
        st.warning("Sebagian layanan belum siap")
        names = {"database": "Sumber data", "migrations": "Struktur data",
                 "index": "Pencarian dokumen", "ollama": "Model bahasa"}
        for name, label in names.items():
            if health.get(name) != "ok":
                st.caption(f"{label} belum tersedia.")
    else:
        st.error("Layanan belum terhubung")
        st.caption(health.get("message", "Periksa apakah API lokal sudah berjalan."))
    st.divider()
    st.subheader("Tentang sumber")
    st.caption("Angka indikator berasal dari Bank Dunia. Konteks dokumen berasal dari Wikipedia Indonesia. "
               "Sebutkan negara, indikator, dan tahun untuk pertanyaan angka.")

st.title("NusaLens")
st.caption("Telusuri data publik dan pahami konteksnya, dengan bukti yang dapat diperiksa.")
st.subheader("Apa yang ingin Anda ketahui?")
st.caption("Coba contoh berikut, atau tulis pertanyaan Anda sendiri.")
for column, (label, example) in zip(st.columns(3), EXAMPLES.items()):
    column.button(label, on_click=set_question, args=(example,), key=f"example_{label}")

if not ready:
    st.info("Layanan belum siap menerima pertanyaan. Buka panel Status layanan untuk memeriksa koneksi.")

with st.form("question_form"):
    question = st.text_area("Pertanyaan Anda", key="question_input", max_chars=1000, height=115,
                            placeholder="Contoh: Berapa nilai Gini index Vietnam pada tahun 2022?",
                            help="Maksimal 1.000 karakter. Anda dapat menggabungkan penjelasan topik dengan angka indikator.")
    submitted = st.form_submit_button("Cari jawaban", type="primary", disabled=not ready,
                                      help=None if ready else "Periksa status layanan di panel samping.")

if submitted:
    if not question.strip():
        st.warning("Tulis pertanyaan terlebih dahulu.")
    else:
        with st.spinner("Menelusuri data dan menyusun jawaban..."):
            try:
                result = client.ask(question)
            except APIError as exc:
                result = {"error": str(exc), "status_code": exc.status_code}
        st.session_state.history = ([{"question": question.strip(), "result": result}]
                                    + st.session_state.history)[:20]

if not st.session_state.history:
    st.caption("Jawaban, sumber, dan bukti akan tampil di sini setelah Anda mengirim pertanyaan.")
else:
    latest = st.session_state.history[0]
    result = latest["result"]
    st.divider()
    st.subheader("Jawaban")
    st.caption(latest["question"])
    if "error" in result:
        st.error(result["error"])
    else:
        status = result.get("status")
        if status is None:  # Compatibility with an older local API.
            status = ("partial" if result["answer"].startswith("Jawaban parsial:") else
                      "abstained" if result["abstained"] else "answered")
        st.caption(ROUTE_LABELS.get(result["route"], result["route"]))
        if status == "partial":
            st.warning("Jawaban sebagian. Periksa bagian yang belum didukung bukti sebelum digunakan.")
        elif status == "abstained":
            st.info("Bukti belum cukup untuk menjawab pertanyaan ini.")
        st.write(result["answer"])
        if result.get("sources"):
            st.subheader("Sumber jawaban")
            for source in result["sources"]:
                if source.get("url"):
                    st.markdown(f"- [{source['title']}]({source['url']})")
                else:
                    st.write(source["title"])
        if result["route"] in {"DOC", "HYBRID"}:
            evidence = result.get("evidence_chunks", [])
            with st.expander(f"Bukti yang digunakan ({len(evidence)})"):
                if not evidence:
                    st.caption("Potongan bukti belum tersedia untuk jawaban ini.")
                for chunk in evidence:
                    st.write(chunk.get("title") or "Potongan dokumen")
                    st.caption(chunk["chunk_id"])
                    st.write(chunk["text"])
        if result.get("sql"):
            with st.expander("Lihat kueri data"):
                st.code(result["sql"], language="sql")
            filters = series_filters(result["sql"])
            if filters:
                series = fetch_series(*filters)
                if series is not None and not series.empty:
                    st.subheader("Tren indikator")
                    st.caption(f"{filters[1]} · {filters[0]}")
                    st.line_chart(series)
                else:
                    st.caption("Data tren belum dapat dimuat. Jawaban di atas tetap tersedia.")
        with st.expander("Detail jawaban"):
            st.caption(f"Skor bukti: {result['confidence']:.2f}. Skor ini bukan peluang jawaban benar.")
            st.json(result.get("per_stage_latency_ms", {}))
        st.download_button("Unduh jawaban", download_text(latest["question"], result),
                            file_name="nusalens-jawaban.txt", mime="text/plain", key="download_answer")

if len(st.session_state.history) > 1:
    st.divider()
    st.subheader("Pertanyaan sebelumnya")
    for item in st.session_state.history[1:]:
        with st.expander(item["question"]):
            st.write(item["result"].get("answer", item["result"].get("error", "")))

with st.sidebar:
    if st.session_state.history and st.button("Hapus riwayat sesi", key="clear_history"):
        st.session_state.history = []
        st.rerun()
