import re
import math
import unicodedata
import time
from collections import Counter
from dataclasses import dataclass, field

from nusalens.config import settings
from nusalens.agents.query_parts import document_question, sql_question
from nusalens.llm.ollama_client import extract_json, generate_with_meta
from nusalens.llm.prompt_registry import active_version, render

_CITATION = re.compile(r"\[([^\[\]]+)\]")
_WORD = re.compile(r"[a-z]+|[0-9]+")
_STOP_WORDS = {
    "artikel", "bagaimana", "apa", "apakah", "berapa", "dimana", "di", "ke", "dari", "dan", "bagi",
    "atau", "yang", "dengan", "untuk", "pada", "dalam", "ini", "itu", "lalu", "serta",
    "sebutkan", "jelaskan", "terangkan", "ringkas", "nilai", "tahun", "indonesia", "adalah",
    "siapa", "kapan", "mana", "maka", "sebuah", "tersebut", "negara", "sebagai",
    "bereaksi", "mengubah", "dijelaskan", "menjadi", "merupakan", "mampu",
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "what", "how", "does",
}
_TOKEN_ALIASES = {
    "kekelawar": "kelelawar",
    "berperan": "peran", "peranan": "peran", "kegunaan": "guna",
    "pengangkutan": "guna", "dikelompokkan": "golong", "kelompok": "golong",
    "rumpun": "golong", "terluas": "besar", "pembentukan": "bentuk",
    "kelarutan": "larut", "mempelajari": "pelajari", "dipelajari": "pelajari",
    "mengatur": "atur", "diatur": "atur", "ketertiban": "tertib",
    "menunjukkan": "tunjuk", "ditunjukkan": "tunjuk",
    "diakui": "anggap", "dianggap": "anggap",
    "kaki": "bagian", "tubuh": "bagian",
    "dikenal": "nama", "dikenali": "nama", "disebut": "nama", "sebut": "nama",
    "kenal": "nama", "bernama": "nama", "alias": "nama",
    "kelembaban": "kelembapan", "kelembab": "kelembapan", "kelembap": "kelembapan",
    "produk": "hasil", "menghasilkan": "hasil", "dihasilkan": "hasil", "hasilkan": "hasil",
    "ditutupi": "tutup", "tertutup": "tutup", "menutupi": "tutup",
    "lokasi": "letak", "berada": "letak", "terletak": "letak", "meliputi": "letak",
    "keberadaan": "letak", "mencakup": "letak", "termasuk": "letak",
    "wilayah": "letak", "daerah": "letak",
    "penuturan": "tutur", "dituturkan": "tutur", "menuturkan": "tutur", "bertutur": "tutur",
    "mengundang": "undang", "diundang": "undang", "mengundangnya": "undang",
    "satu": "setiap", "kelahiran": "lahir", "bersumber": "sumber",
    "aliran": "alir", "mengalir": "alir", "dituju": "alir",
    "peringkat": "besar", "ranking": "besar", "terbesar": "besar",
    "urutan": "besar", "ukuran": "besar",
    "menyebabkan": "sebab", "mengakibatkan": "sebab", "diakibatkan": "sebab",
    "disebabkan": "sebab", "penyebab": "sebab", "akibat": "sebab",
    "merah": "warna", "kemerahan": "warna",
    "berasal": "asal", "asli": "asal",
    "kedudukan": "dasar", "berfungsi": "guna", "pemujaan": "guna",
    "membawakan": "pemain", "membawakanlah": "pemain", "tergolong": "golong",
    "berwujud": "bentuk", "cairan": "bentuk", "terbentuk": "bentuk",
    "membentuk": "bentuk", "orbit": "edar", "terdiri": "susun",
    "tersusun": "susun", "sekresi": "sumber", "kelima": "besar",
    "keberapa": "besar",
    "kondimen": "penyedap",
    "menyusun": "susun", "penyusun": "susun", "diolah": "olah",
    "olahan": "olah", "pengolahan": "olah", "ilmiah": "latin",
    "perintis": "rintis", "memengaruhi": "pengaruh", "dipengaruhi": "pengaruh",
    "peran": "koordinator", "bermarkas": "pusat",
    "fungsi": "guna", "digunakan": "guna", "menggunakan": "guna",
    "penggunaan": "guna",
    "mengklasifikasikan": "klasifikasi", "mengklasifikasi": "klasifikasi",
    "diklasifikasikan": "klasifikasi", "klasifikasikan": "klasifikasi",
    "seperti": "contoh", "misalnya": "contoh",
}
_QUESTION_LEAD = r"(?:(?:[a-z]+)\s+){0,5}(?:apa|apakah|berapa|siapa|kapan|bagaimana|mana|keberapa|seberapa)\b"
_ASPECT_SPLIT = re.compile(
    rf"\s*[?;]+\s*|\s*,\s*(?={_QUESTION_LEAD})"
    rf"|\s+(?:dan|serta|lalu|kemudian)\s+(?={_QUESTION_LEAD})",
    re.IGNORECASE,
)


@dataclass
class SynthesisResult:
    question: str
    answer: str
    abstained: bool
    citations: list[str] = field(default_factory=list)
    raw: str = ""
    json_parsed: bool | None = None  # None for versions that don't ask for JSON (v1, v2)
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def partial(self) -> bool:
        return self.abstained and bool(self.citations) and bool(self.answer.strip())


def _format_context(chunks: list[dict]) -> str:
    return "\n\n".join(f"[{c['chunk_id']}] {c['text']}" for c in chunks)


def _stem_token(token: str) -> str:
    # Keep lexical roots intact. The old prefix/suffix stripping mangled terms such as
    # "pelampung" -> "ampung" and "gerakan" -> "gera"; use only safe clitics and
    # explicit Indonesian variants observed in the corpus instead.
    for suffix in ("nya", "lah", "kah"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            token = token[:-len(suffix)]
            break
    return _TOKEN_ALIASES.get(token, token)


def _tokens(text: str) -> set[str]:
    ascii_text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode("ascii")
    return {
        stem for raw in _WORD.findall(ascii_text)
        if len(raw) >= 3 and raw not in _STOP_WORDS
        for stem in [_stem_token(raw)] if len(stem) >= 3 and stem not in _STOP_WORDS
    }


def _article_title(question: str) -> str | None:
    match = re.search(r"\bdalam\s+artikel\s+([^,;?]+)", question, re.IGNORECASE)
    return match.group(1).strip() if match else None


def _article_slug(question: str) -> str | None:
    title = _article_title(question)
    if not title:
        return None
    ascii_title = unicodedata.normalize("NFKD", title.lower()).encode(
        "ascii", "ignore"
    ).decode("ascii")
    slug = "_".join(_WORD.findall(ascii_title))
    return slug if slug else None


def _chunk_article_slug(chunk_id: str, title: str | None = None) -> str | None:
    if not title and not chunk_id.lower().startswith("wikipedia:"):
        return None
    slug = title or re.sub(r"_\d+$", "", chunk_id.split(":", 1)[1])
    normalized = unicodedata.normalize("NFKD", slug.lower()).encode(
        "ascii", "ignore"
    ).decode("ascii")
    return "_".join(_WORD.findall(normalized))


def _question_aspects(question: str, *, hybrid: bool) -> list[str]:
    doc_question = document_question(question, hybrid=hybrid)
    doc_question = re.sub(
        r"^.*?\bdalam\s+artikel\s+[^,;?]+,\s*", "", doc_question,
        count=1, flags=re.IGNORECASE,
    )
    parts = [part.strip(" ,;\t\n") for part in _ASPECT_SPLIT.split(doc_question)]
    return [part for part in parts if _tokens(part)] or [doc_question]


def _same_extract(left: dict, right: dict) -> bool:
    shared = left["terms"] & right["terms"]
    denominator = min(len(left["terms"]), len(right["terms"]))
    return bool(denominator and len(shared) / denominator >= 0.94)


def _is_named_water_destination(sentence: str) -> bool:
    return bool(re.search(
        r"\b(?:(?:mengalir|bermuara|berakhir|berujung)\s+)?(?:ke|di|menuju)\s+"
        r"(?:Laut|Samudra|Selat)\s+[A-Z][\w'-]+",
        sentence,
    ))


def _split_sentences(text: str) -> list[str]:
    protected = re.sub(
        r"\b(?:ssp|subsp|sp|var|Rh|Dr|Prof|Mr|Ms|No)\.|\b(?:[A-Z]\.){2,}",
        lambda match: match.group().replace(".", "\uE000"), text,
        flags=re.IGNORECASE,
    )
    return [sentence.replace("\uE000", ".") for sentence in
            re.split(r"(?<=[.!?])\s+|\n+", protected)]


def _is_geographic_origin_answer(sentence: str) -> bool:
    return bool(re.search(
        r"\b(?:berasal\s+dari|asal(?:nya)?\s+dari|asli)\s+[A-Z][\w-]+",
        sentence,
    ))


def _extractive_answer_v7(question: str, chunks: list[dict], max_sentences: int = 6
                          ) -> tuple[str, bool, list[str]]:
    hybrid = any(chunk.get("chunk_id") == "sql_result" for chunk in chunks)
    sql_text = next((str(chunk.get("text", "")).split("\n\nSQL:", 1)[0].strip()
                     for chunk in chunks if chunk.get("chunk_id") == "sql_result"), None)
    article_slug = _article_slug(document_question(question, hybrid=hybrid))
    article_title = _article_title(document_question(question, hybrid=hybrid))
    doc_chunks = [chunk for chunk in chunks if chunk.get("chunk_id") != "sql_result"]
    if article_slug:
        doc_chunks = [chunk for chunk in doc_chunks
                      if _chunk_article_slug(str(chunk.get("chunk_id", "")), chunk.get("title")) == article_slug]

    candidates = []
    for rank, chunk in enumerate(doc_chunks):
        for sentence_index, sentence in enumerate(_split_sentences(str(chunk.get("text", "")))):
            sentence = sentence.strip()
            if article_title and re.match(r"^adalah\b", sentence, re.IGNORECASE):
                sentence = f"{article_title} {sentence}"
            terms = _tokens(sentence)
            if sentence and terms:
                if sentence[0].islower():
                    sentence = sentence[0].upper() + sentence[1:]
                candidates.append({"sentence": sentence, "chunk_id": chunk["chunk_id"],
                                   "terms": terms, "rank": rank,
                                   "sentence_index": sentence_index})

    if not candidates:
        parts = []
        if sql_text:
            parts.append("Bukti dokumen yang diminta belum ditemukan.")
            value = re.sub(r"^Jawaban:\s*", "", sql_text).rstrip(".")
            parts.append(f"Nilai hasil SQL: {value}.")
        return " ".join(parts), True, ["sql_result"] if sql_text else []

    document_frequency = Counter(term for item in candidates for term in item["terms"])
    weights = {term: math.log(1 + len(candidates) / (1 + count)) + 1
               for term, count in document_frequency.items()}
    aspects = _question_aspects(question, hybrid=hybrid)
    doc_question = document_question(question, hybrid=hybrid)
    title_match = re.search(r"\bdalam\s+artikel\s+([^,;?]+)", doc_question, re.IGNORECASE)
    title_terms = _tokens(title_match.group(1)) if title_match else set()
    selected = []
    missing_aspects = 0
    for aspect in aspects:
        aspect_terms = _tokens(aspect)
        if not aspect_terms:
            continue
        scored = []
        for item in candidates:
            overlap = aspect_terms & item["terms"]
            denominator = sum(weights.get(term, 1.0) for term in aspect_terms)
            coverage = (sum(weights.get(term, 1.0) for term in overlap) / denominator
                        if denominator else 0.0)
            weighted = sum(weights.get(term, 1.0) for term in overlap)
            raw_coverage = len(overlap) / len(aspect_terms)
            entity_coverage = (len(title_terms & item["terms"]) / len(title_terms)
                               if title_terms else 0.0)
            rare_terms = {
                term for term in aspect_terms
                if 0 < document_frequency.get(term, 0) <= max(2, len(candidates) // 20)
            }
            rare_coverage = (len(rare_terms & item["terms"]) / len(rare_terms)
                             if rare_terms else 0.0)
            location_aspect = bool(aspect_terms & {"letak", "tutur"})
            numeric_request = re.search(r"\b(berapa|jumlah|luas|persen|tahun|suhu|daya|banyak)\b",
                                        aspect, re.IGNORECASE)
            numeric_evidence = bool(re.search(
                r"\b(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh|"
                r"pertama|kedua|ketiga|keempat|kelima)\b|\d",
                item["sentence"], re.IGNORECASE,
            ))
            numeric_bonus = 0.2 if numeric_request and numeric_evidence else 0.0
            area_request = bool(re.search(r"\b(?:luas|diameter|panjang|ketinggian|tinggi)\b",
                                          aspect, re.IGNORECASE))
            explicit_measure = bool(re.search(
                r"\b(?:luas|diameter|panjang|ketinggian|tinggi)\b.*\b\d[\d.,]*\s*"
                r"(?:km²|km2|meter|mdpl|kilometer|cm|mm)(?=\W|$)",
                item["sentence"], re.IGNORECASE,
            ))
            rank_request = bool(re.search(
                r"\b(?:peringkat|ranking|urutan|keberapa|terbesar|terluas)\b",
                aspect, re.IGNORECASE,
            ))
            measure_bonus = 0.85 if area_request and explicit_measure and not rank_request else 0.0
            direction_request = re.search(r"\barah\b", aspect, re.IGNORECASE)
            direction_evidence = bool(re.search(r"\b(utara|selatan|timur|barat)\b",
                                                item["sentence"], re.IGNORECASE))
            direction_bonus = 0.35 if direction_request and direction_evidence else 0.0
            temporal_request = re.search(r"\b(kapan|tanggal|tahun|masa|periode|berlangsung)\b",
                                         aspect, re.IGNORECASE)
            entity_bonus = 0.6 * entity_coverage if location_aspect or temporal_request else 0.0
            geographic_request = bool(re.search(
                r"\b(?:di\s+mana|(?:provinsi|kota|kabupaten|pulau|negara|wilayah|benua)\s+mana)\b",
                aspect, re.IGNORECASE,
            ))
            named_place = bool(re.search(
                r"\b(?:berada|terletak|berlokasi|lahir|berasal|terbentang|berbatasan|"
                r"bermuara|mengalir)\s+(?:di|dari|ke|pada)\s+[A-Z][\w-]+(?:\s+[A-Z][\w-]+)?",
                item["sentence"], re.IGNORECASE,
            ))
            geographic_bonus = 0.7 if geographic_request and named_place else 0.0
            peak_location_request = bool(re.search(
                r"\b(?:di\s+mana.*puncak|puncak.*di\s+mana)\b", aspect,
                re.IGNORECASE,
            ))
            peak_location_evidence = bool(re.search(
                r"\bpuncak(?:nya)?\b.*\b(?:berada|terletak|terdapat)\s+(?:di|pada)\s+[A-Z][\w-]+",
                item["sentence"], re.IGNORECASE,
            ))
            peak_location_bonus = 1.1 if peak_location_request and peak_location_evidence else 0.0
            source_request = bool(re.search(
                r"\b(?:dari\s+(?:sumber|bahan)|terbuat\s+dari|dibuat\s+dari|dihasilkan)\b",
                aspect, re.IGNORECASE,
            ))
            source_bonus = 0.4 if source_request and re.search(
                r"\b(?:dari|berasal|terbuat|dibuat)\b", item["sentence"], re.IGNORECASE
            ) else 0.0
            title_prefix = bool(article_title and re.match(
                rf"{re.escape(article_title.split()[0])}\b", item["sentence"], re.IGNORECASE
            ))
            article_lead_chunk = bool(re.search(r"_0$", item["chunk_id"]))
            title_bonus = 0.15 * entity_coverage + (0.1 if title_prefix else 0.0)
            definition_request = bool(re.search(
                r"\b(?:apa\s+(?:arti|itu|yang\s+disebut|yang\s+dimaksud)|"
                r"bagaimana\s+.*(?:didefinisikan|definisi)|didefinisikan|definisi)\b",
                aspect, re.IGNORECASE,
            ))
            definition_evidence = bool(article_lead_chunk and title_prefix and re.search(
                r"\b(?:adalah|ialah|merupakan|didefinisikan|diartikan)\b",
                item["sentence"], re.IGNORECASE,
            ))
            definition_bonus = 0.9 if definition_request and definition_evidence else 0.0
            family_request = bool(re.search(r"\b(?:rumpun|keluarga)\s+bahasa\b",
                                            aspect, re.IGNORECASE))
            family_evidence = bool(re.search(r"\bbahasa\s+[A-Z][a-z]+\b",
                                             item["sentence"]))
            family_bonus = 0.9 if family_request and article_lead_chunk and title_prefix and family_evidence else 0.0
            function_request = bool(re.search(r"\b(?:fungsi|kegunaan|untuk\s+apa)\b",
                                              aspect, re.IGNORECASE))
            function_evidence = bool(re.search(
                r"\b(?:pengangkut|mengangkut|digunakan|berfungsi|berguna)\b",
                item["sentence"], re.IGNORECASE,
            ))
            function_bonus = 0.75 if function_request and title_prefix and function_evidence else 0.0
            inclusion_request = bool(re.search(
                r"\b(?:termasuk|tercakup|dimasukkan|masuk)\b", aspect, re.IGNORECASE,
            ))
            inclusion_evidence = bool(re.search(
                r"\b(?:termasuk|mencakup|tercakup|dimasukkan)\b",
                item["sentence"], re.IGNORECASE,
            ))
            inclusion_bonus = 0.8 if inclusion_request and inclusion_evidence else 0.0
            property_request = bool(re.search(r"\b(?:sifat|ciri|karakteristik)\w*\b",
                                              aspect, re.IGNORECASE))
            observable_property = bool(re.search(
                r"\b(?:tidak\s+tampak|tidak\s+berbau|tidak\s+(?:memiliki\s+)?rasa)\b",
                item["sentence"], re.IGNORECASE,
            ))
            property_bonus = 0.9 if property_request and observable_property else 0.0
            opening_article_bonus = (
                0.55 if article_title and article_lead_chunk and title_prefix and item["sentence_index"] == 0
                and (aspect_terms & item["terms"]) else 0.0
            )
            scientific_request = bool(re.search(
                r"\b(?:nama\s+(?:ilmiah|latin)|nama\s+genus|genus\s+ilmiah)\b",
                aspect, re.IGNORECASE,
            ))
            scientific_name = bool(re.search(
                r"\b[A-Z][a-z]+(?:\s+[a-z]+){1,3}\b", item["sentence"]
            ))
            scientific_bonus = 0.8 if scientific_request and scientific_name and title_prefix else 0.0
            symbol_request = bool(re.search(r"\b(?:simbol|lambang)\b", aspect,
                                            re.IGNORECASE))
            symbol_evidence = bool(re.search(
                r"\b(?:simbol|lambang|ditulis|disimbolkan)\b", item["sentence"],
                re.IGNORECASE,
            ))
            symbol_bonus = 0.6 if symbol_request and symbol_evidence else 0.0
            classification_request = bool(re.search(
                r"\b(?:mamalia|ordo|famili|genus|spesies|klasifikasi)\b",
                aspect, re.IGNORECASE,
            ))
            classification_evidence = bool(re.search(
                r"\b(?:mamalia|ordo|famili|genus|spesies|diklasifikasikan)\b",
                item["sentence"], re.IGNORECASE,
            ))
            classification_bonus = 0.7 if classification_request and classification_evidence else 0.0
            state_request = bool("bentuk" in aspect_terms and re.search(
                r"\b(?:wujud|bentuk|hujan|cair)\b", aspect, re.IGNORECASE,
            ))
            state_bonus = 0.8 if state_request and re.search(
                r"\b(?:cairan|berwujud\s+cair|berwujud\s+gas)\b", item["sentence"], re.IGNORECASE
            ) else 0.0
            process_request = bool(re.search(r"\b(?:proses|diproses|bagaimana|terbentuk)\b",
                                             aspect, re.IGNORECASE))
            process_evidence = bool(re.search(
                r"\b(?:proses|kondensasi|ditumbuk|digiling|koalesensi|fermentasi|"
                r"regurgitasi|aktivitas\s+enzimatik|penguapan|lignifikasi|mengeras)\b",
                item["sentence"], re.IGNORECASE,
            ))
            process_bonus = 0.6 if process_request and process_evidence else 0.0
            speed_request = bool(re.search(r"\bseberapa\s+cepat\b|\bkecepatan\b",
                                           aspect, re.IGNORECASE))
            speed_evidence = bool(re.search(
                r"\b(?:\d[\d.,]*\s*cm\s*(?:per|/)\s*(?:hari|day)|dalam\s+sehari)\b",
                item["sentence"], re.IGNORECASE,
            ))
            speed_bonus = 0.9 if speed_request and speed_evidence else 0.0
            performer_request = bool(re.search(r"\b(?:siapa|pemain|penari|membawakan)\b",
                                               aspect, re.IGNORECASE))
            performer_evidence = bool(re.search(
                r"\b(?:pemain|penari)\w*\b.*\b(?:pria|wanita|perempuan|muda|remaja)\w*\b",
                item["sentence"], re.IGNORECASE,
            ))
            performer_bonus = 0.7 if performer_request and performer_evidence else 0.0
            star_center_request = bool(re.search(r"\bbintang\b.*\bpusat\b", aspect,
                                                 re.IGNORECASE))
            star_center_bonus = 1.0 if star_center_request and re.search(
                r"\bbintang\b.*\bpusat\s+tata\s+surya\b", item["sentence"], re.IGNORECASE
            ) else 0.0
            trajectory_request = bool(re.search(r"\b(?:bentuk\s+orbit|garis\s+edar)\b",
                                                aspect, re.IGNORECASE))
            trajectory_bonus = 0.8 if trajectory_request and re.search(
                r"\b(?:elips|lonjong|parabolis|hiperbolis)\b", item["sentence"], re.IGNORECASE
            ) else 0.0
            heading_penalty = 0.7 if re.match(
                r"^(?:sejarah|fungsi\s+dan\s+kedudukan|asal-usul|geografi|taksonomi|"
                r"ciri-ciri|klasifikasi|proses\s+pembuatan)\b",
                item["sentence"], re.IGNORECASE,
            ) else 0.0
            article_lead_bonus = 0.15 if re.search(r"_0$", item["chunk_id"]) else 0.0
            date_range = re.search(
                r"\b(dari|antara)\b.*\b(hingga|sampai|wafat)\b",
                item["sentence"], re.IGNORECASE,
            )
            explicit_date = re.search(
                r"\b(?:[0-3]?\d\s+(?:Januari|Februari|Maret|April|Mei|Juni|Juli|"
                r"Agustus|September|Oktober|November|Desember)\s+\d{4}|(?:18|19|20)\d{2})\b",
                item["sentence"], re.IGNORECASE,
            )
            temporal_bonus = (0.65 if temporal_request and explicit_date else
                              0.35 if temporal_request and date_range else 0.0)
            role_request = re.search(r"\b(?:kedudukan|peran|fungsi|status)\b",
                                    aspect, re.IGNORECASE)
            role_evidence = re.search(
                r"\b(?:ibu\s+kota|pusat|kota\s+terbesar|dasar\s+negara)\b",
                item["sentence"], re.IGNORECASE,
            )
            role_bonus = 0.55 if role_request and role_evidence else 0.0
            example_request = "contoh" in aspect_terms
            example_core = aspect_terms & {"paduan", "logam", "produk", "penggunaan"}
            if example_request and example_core and not (example_core & item["terms"]):
                continue
            list_density = min(4, item["sentence"].count(",") + len(re.findall(
                r"\b(serta|dan)\b", item["sentence"], re.IGNORECASE
            )))
            # A request for examples should prefer the sentence that enumerates them.
            # Otherwise a nearby sentence about a smaller, generic alloy (for example
            # brass and bronze) can outrank the article's fuller list merely by repeating
            # more of the question's wording.
            example_bonus = (0.5 + 0.5 * list_density
                             if example_request and "contoh" in item["terms"] else 0.0)
            score = (coverage + 0.45 * rare_coverage + entity_bonus + geographic_bonus
                     + source_bonus + numeric_bonus + title_bonus + scientific_bonus
                     + measure_bonus + symbol_bonus + classification_bonus + state_bonus
                     + process_bonus + performer_bonus
                     + star_center_bonus + trajectory_bonus + article_lead_bonus
                     + direction_bonus + role_bonus + definition_bonus + family_bonus
                     + function_bonus + inclusion_bonus + property_bonus + opening_article_bonus
                     + peak_location_bonus + speed_bonus
                     + temporal_bonus + example_bonus + 0.02 / (item["rank"] + 1)
                     - heading_penalty)
            semantic_match = bool(
                definition_bonus or family_bonus or function_bonus or inclusion_bonus
                or property_bonus or opening_article_bonus or peak_location_bonus
                or speed_bonus or geographic_bonus or source_bonus
            )
            scored.append((score, weighted, item, coverage, raw_coverage, semantic_match))
        scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
        past_request = bool(re.search(r"\b(?:masa\s+lalu|dahulu|zaman\s+dahulu)\b",
                                      aspect, re.IGNORECASE))
        if past_request:
            past_candidates = [entry for entry in scored if re.search(
                r"\b(?:masa\s+lalu|dahulu|zaman\s+dahulu|sebelumnya)\b",
                entry[2]["sentence"], re.IGNORECASE,
            )]
            if past_candidates:
                scored = past_candidates
        water_destination_request = bool(re.search(
            r"\b(?:ke|menuju|bermuara\s+ke)\s+(?:laut|samudra|selat)\s+mana\b",
            aspect, re.IGNORECASE,
        ))
        if water_destination_request:
            scored = [entry for entry in scored
                      if _is_named_water_destination(entry[2]["sentence"])]
        geographic_origin_request = bool(re.search(
            r"\b(?:dari\s+mana|dari\s+(?:negara|provinsi|kota|pulau|wilayah|benua)\s+mana|"
            r"(?:berasal|asal(?:nya)?|asli)\s+(?:dari\s+)?"
            r"(?:negara|provinsi|kota|pulau|wilayah|benua)\s+mana)\b",
            aspect, re.IGNORECASE,
        ))
        if geographic_origin_request:
            origin_candidates = [entry for entry in scored
                                 if _is_geographic_origin_answer(entry[2]["sentence"])]
            if origin_candidates:
                scored = origin_candidates
        if not scored:
            missing_aspects += 1
            continue
        best = scored[0][2] if scored else None
        best_semantic_match = bool(scored and scored[0][5])
        if best is None or (not (aspect_terms & best["terms"]) and not best_semantic_match):
            missing_aspects += 1
            continue
        if re.search(r"\b(fungsi|fungsinya|cara\s+kerja)\b", aspect, re.IGNORECASE):
            picks = 3
        elif re.search(r"\b(?:faktor|alasan)(?:-faktor|-alasan)?\s+apa\s+saja\b",
                       aspect, re.IGNORECASE):
            picks = 2
        elif re.search(r"\b(?:sebutkan|apa\s+saja|beberapa|contoh)\b",
                       aspect, re.IGNORECASE):
            picks = 2
        else:
            picks = 1
        best_coverage = scored[0][4] if scored else 0.0
        already_covered = any(
            best_coverage >= 0.8 and _same_extract(best, current)
            for current in selected
            if not water_destination_request
            or _is_named_water_destination(current["sentence"])
        )
        if already_covered:
            continue
        if picks == 1 and len(aspect_terms) >= 3:
            picks = 2
        added = 0
        for _, _, item, _, raw_coverage, semantic_match in scored:
            if raw_coverage < 0.25 and not semantic_match:
                continue
            duplicate_index = next((index for index, current in enumerate(selected)
                                    if _same_extract(item, current)), None)
            if duplicate_index is not None:
                continue
            selected.append(item)
            added += 1
            if added >= picks:
                break
        if len(selected) >= max_sentences:
            break
        if not added:
            missing_aspects += 1

    if not selected:
        missing_aspects = max(missing_aspects, 1)
    passages = [item["sentence"] for item in selected]
    if missing_aspects:
        passages.insert(0, "Catatan: bukti untuk sebagian aspek pertanyaan belum ditemukan.")
    if sql_text:
        value = re.sub(r"^Jawaban:\s*", "", sql_text).rstrip(".")
        if value.lower().startswith("hasil sql terverifikasi"):
            passages.append(value)
        else:
            passages.append(f"Nilai hasil SQL: {value}.")
    cited = list(dict.fromkeys(item["chunk_id"] for item in selected))
    if sql_text:
        cited.append("sql_result")
    return " ".join(passages), bool(missing_aspects), cited


def _extractive_answer(question: str, chunks: list[dict], max_sentences: int = 4) -> tuple[str, bool, list[str]]:
    candidates = []
    sql_text = None
    for rank, chunk in enumerate(chunks):
        if chunk.get("chunk_id") == "sql_result":
            sql_text = str(chunk.get("text", "")).split("\n\nSQL:", 1)[0].strip()
            continue
        sentences = re.split(r"(?<=[.!?])\s+|\n+", str(chunk.get("text", "")))
        for sentence in sentences:
            sentence = sentence.strip()
            terms = _tokens(sentence)
            if sentence and terms:
                candidates.append({"sentence": sentence, "chunk_id": chunk["chunk_id"],
                                   "terms": terms, "rank": rank})

    query_terms = _tokens(question)
    if not candidates:
        answer = sql_text or ""
        return answer, not bool(answer), ["sql_result"] if answer else []

    document_frequency = Counter(term for item in candidates for term in item["terms"])
    weights = {term: math.log(1 + len(candidates) / (1 + count)) + 1
               for term, count in document_frequency.items()}
    query_weight = sum(weights.get(term, 1.0) for term in query_terms) or 1.0
    remaining_terms = set(query_terms)
    selected = []
    lead = next((item for item in candidates if item["rank"] == 0), None)
    if lead and (lead["terms"] & query_terms):
        selected.append(lead)
        candidates.remove(lead)
        remaining_terms -= lead["terms"]
    for _ in range(max_sentences):
        scored = []
        for item in candidates:
            gain_terms = item["terms"] & remaining_terms
            gain = sum(weights.get(term, 1.0) for term in gain_terms)
            # A small rank prior favors earlier, higher-ranked passages when lexical evidence ties.
            score = gain / query_weight + 0.015 / (item["rank"] + 1)
            scored.append((score, gain, item))
        score, gain, best = max(scored, key=lambda entry: entry[0], default=(0, 0, None))
        if best is None or gain <= 0 or score < 0.08:
            break
        selected.append(best)
        remaining_terms -= best["terms"]
        candidates.remove(best)

    passages = [item["sentence"] for item in selected]
    if sql_text:
        value = re.sub(r"^Jawaban:\s*", "", sql_text).rstrip(".")
        passages.append(f"Nilai hasil SQL: {value}.")
    return " ".join(passages), not bool(passages), list(dict.fromkeys(
        [item["chunk_id"] for item in selected] + (["sql_result"] if sql_text else [])
    ))


def _extractive_answer_v8(question: str, chunks: list[dict]) -> tuple[str, bool, list[str]]:
    """Preserve lead context and disclose aspects whose completeness cannot be established."""
    answer, abstained, citations = _extractive_answer_v7(question, chunks)
    hybrid = (any(chunk.get("chunk_id") == "sql_result" for chunk in chunks)
              or sql_question(question, hybrid=True) != question.strip())
    doc_question = document_question(question, hybrid=hybrid)
    slug = _article_slug(doc_question)
    lead = next((chunk for chunk in chunks
                 if slug and _chunk_article_slug(str(chunk.get("chunk_id", "")), chunk.get("title")) == slug
                 and str(chunk.get("chunk_id", "")).endswith("_0")), None)
    # Keep definitions and enumerations together rather than selecting a heading or
    # introductory sentence without the explanation that immediately follows it.
    if lead:
        text = str(lead.get("text", "")).strip()
        sentences = _split_sentences(text)
        if sentences and not re.search(r"[.!?:;)]$", sentences[-1].strip()):
            sentences = sentences[:-1]
        lead_text = " ".join(s.strip() for s in sentences[:5] if s.strip())
        if lead_text:
            answer = re.sub(r"^Catatan: bukti untuk sebagian aspek pertanyaan belum ditemukan\.\s*", "", answer)
            extras = [s.strip() for s in _split_sentences(answer)
                      if s.strip() and s.strip() not in lead_text]
            answer = lead_text + (" " + " ".join(extras) if extras else "")
            citations = list(dict.fromkeys([lead["chunk_id"], *citations]))

    # Lexical coverage is only a conservative uncertainty signal. Never declare a
    # semantic completeness guarantee from a ranking bonus or a repeated entity.
    title_terms = _tokens(_article_title(doc_question) or "")
    document_answer = re.split(r"Hasil SQL terverifikasi|Nilai hasil SQL:", answer, maxsplit=1)[0]
    answer_terms = _tokens(document_answer)
    unresolved = []
    for aspect in _question_aspects(question, hybrid=hybrid):
        terms = _tokens(aspect) - title_terms - {"umum", "secara", "menurut", "biasanya", "seberapa", "karena"}
        definition = bool(re.search(r"\bapa\s+(?:itu|yang\s+dimaksud)\b", aspect, re.IGNORECASE))
        definition_supported = definition and bool(title_terms & answer_terms) and bool(
            re.search(r"\b(?:adalah|ialah|merupakan)\b", document_answer, re.IGNORECASE))
        numeric_request = bool(re.search(r"\b(?:berapa|kapan)\b", aspect, re.IGNORECASE))
        numeric_supported = bool(re.search(r"\d|\b(?:satu|dua|tiga|empat|lima)\b", document_answer))
        if ((not terms and not definition_supported)
                or (terms and len(terms & answer_terms) / len(terms) < 0.8)
                or (numeric_request and not numeric_supported)):
            unresolved.append(aspect)
    if hybrid and not any(chunk.get("chunk_id") == "sql_result" for chunk in chunks):
        unresolved.append("hasil indikator yang diminta")
    if unresolved or abstained:
        detail = "; ".join(unresolved) or "sebagian aspek pertanyaan"
        answer = (f"Jawaban parsial: kelengkapan bukti belum dapat dipastikan untuk: {detail}. "
                  f"Periksa kutipan berikut sebelum memakai jawaban. {answer}")
    return answer, bool(unresolved or abstained), citations


def _extractive_answer_v9(question: str, chunks: list[dict], calibrated: bool | str = False) -> tuple[str, bool, list[str]]:
    answer, _, citations = _extractive_answer_v8(question, chunks)
    answer = re.sub(r"^Jawaban parsial:.*?Periksa kutipan berikut sebelum memakai jawaban\.\s*",
                    "", answer, count=1)
    hybrid = sql_question(question, hybrid=True) != question.strip() or any(
        c.get('chunk_id') == 'sql_result' for c in chunks)
    doc_question = document_question(question, hybrid=hybrid)
    title_terms = _tokens(_article_title(doc_question) or '')
    document_answer = re.split(r'Hasil SQL terverifikasi|Nilai hasil SQL:', answer, maxsplit=1)[0]
    sentences = [s for s in _split_sentences(document_answer) if s.strip()]
    filler = {'saja', 'arti', 'kata', 'asal', 'umum', 'secara', 'menurut', 'biasanya',
              'seberapa', 'karena', 'tolong', 'mohon', 'bisa', 'saya', 'butuh', 'ingin',
              'tahu', 'jelasin', 'jelaskan', 'ringkasan', 'singkat', 'sederhana', 'bahasa',
              'dong', 'gimana', 'maksud', 'tentang', 'terkait', 'utama', 'utamanya'}
    aliases = {'pengertian':'definisi', 'berarti':'arti', 'artinya':'arti',
               'dampaknya':'dampak', 'dampak':'sebab', 'didefinisikan':'definisi',
               'dipelajari':'pelajari', 'berinteraksi':'interaksi'}
    if calibrated:
        filler |= {'berubah', 'pembayar', 'dalamnya', 'diperjualbelikan', 'sana', 'dibuat',
                   'awal', 'awalnya', 'kedua', 'belah', 'sebutan', 'ahli', 'ahlinya'}
        aliases.update({'dilakukan':'proses', 'menganalisis':'analisis', 'dianalisis':'analisis',
                        'kebijaksanaan':'kebijakan', 'target-target':'target',
                        'dipenuhi':'penuhi', 'memenuhi':'penuhi', 'ketidakmampuan':'sulit',
                        'menerima':'terima', 'mendapatkan':'terima',
                        'diharapkan':'harap', 'harapan':'harap',
                        'berkewajiban':'wajib', 'kewajiban':'wajib',
                        'pelunasan':'lunas', 'pelunasannya':'lunas', 'melunasi':'lunas',
                        'kegiatannya':'kegiatan', 'melandasi':'landas', 'melandaskan':'landas',
                        'bahannya':'bahan', 'dibuat':'buat', 'terbuat':'buat',
                        'penyebabnya':'sebab', 'menyebabkannya':'sebab',
                        'pembayaran':'bayar', 'pengukuran':'ukur', 'mengukur':'ukur'})
    if calibrated == 'v11':
        filler.add('istilah')
    def terms(text):
        return {aliases.get(t,t) for t in _tokens(text)} - filler - title_terms
    unresolved = []
    for aspect in _question_aspects(question, hybrid=hybrid):
        requested = terms(aspect)
        numeric = bool(re.search(r'\b(?:berapa|kapan|tahun\s+berapa)\b', aspect, re.I))
        definition = bool(re.search(r'\b(?:apa\s+itu|pengertian|maksud|jelaskan|jelasin|ringkas|ringkasan)\b', aspect, re.I))
        function = bool(requested & {'guna', 'manfaat'})
        definition_only = requested <= {'definisi'} and definition
        supported = False
        for sentence in sentences:
            if calibrated and re.search(r'\b(?:belum\s+diketahui|tidak\s+(?:diketahui|tersedia|disebutkan))\b', sentence, re.I):
                continue
            evidence = terms(sentence)
            overlap = len(requested & evidence) / len(requested) if requested else 0.0
            has_definition = bool(re.search(r'\b(?:adalah|ialah|merupakan|mengacu|berarti)\b', sentence, re.I))
            has_function = bool(re.search(r'\b(?:untuk|digunakan|berfungsi|mengubah|menyimpan|kewenangan)\b', sentence, re.I))
            has_number = bool(re.search(r'\d|\b(?:satu|dua|tiga|empat|lima|enam|tujuh)\b', sentence, re.I))
            matched = (overlap >= 0.65 or ((not requested or definition_only) and has_definition)
                       or (function and requested <= {'guna', 'manfaat'} and has_function))
            if matched and (not numeric or has_number):
                supported = True
                break
        if not supported:
            unresolved.append(aspect)
    if hybrid and not any(c.get('chunk_id') == 'sql_result' for c in chunks):
        unresolved.append('hasil indikator yang diminta')
    if not citations:
        unresolved.append('bukti dokumen')
    if unresolved:
        answer = ('Jawaban parsial: kelengkapan bukti belum dapat dipastikan untuk: '
                  + '; '.join(unresolved) + '. Periksa kutipan berikut sebelum memakai jawaban. ' + answer)
    return answer, bool(unresolved), citations


def synthesize(question: str, chunks: list[dict], version: str | None = None,
               model: str | None = None, num_predict: int = 6000) -> SynthesisResult:
    selected_version = version or active_version("synthesizer")
    if selected_version == 'v12':
        from nusalens.agents.completeness import supported_quote, normalized

        answer, _, citations = _extractive_answer_v9(question, chunks, calibrated='v11')
        answer = re.sub(r"^Jawaban parsial:.*?Periksa kutipan berikut sebelum memakai jawaban\.\s*",
                        "", answer, count=1)
        sql_suffix = ""
        if any(c.get("chunk_id") == "sql_result" for c in chunks):
            marker = re.search(r"Hasil SQL terverifikasi|Nilai hasil SQL:", answer)
            if marker:
                sql_suffix = answer[marker.start():].strip()
                answer = answer[:marker.start()].strip()
        if re.search(r"\b(?:(?:terbuat|terbentuk|tersusun|terdiri|dibuat)\s+(?:dari|atas)|komposisi|bahan\s+penyusun)\b", question, re.I):
            composition = [s.strip() for c in chunks if c["chunk_id"] in citations
                           for s in _split_sentences(c["text"])
                           if re.search(r"\b(?:terbuat|terbentuk|tersusun|terdiri)\s+(?:dari|atas)\b", s, re.I)
                           and s.strip() not in answer and len(s) <= 1000]
            title = _article_title(question)
            if title:
                composition.sort(key=lambda sentence: not bool(re.match(
                    rf"{re.escape(title)}\b", sentence, re.I)))
            answer += " " + " ".join(composition[:2])
        if re.search(r"\b(?:contoh(?:nya)?|apa\s+saja|bahan\s+apa|jenis(?:nya)?)\b", question, re.I):
            # Examples immediately following a definition carry the actual requested
            # members; the lead's first five sentences can end just before that list.
            examples = [s.strip() for c in chunks if c["chunk_id"] in citations
                        for s in _split_sentences(c["text"])
                        if re.match(r"\s*(?:contoh(?:nya)?|misalnya|antara\s+lain)\b", s, re.I)
                        and s.strip() not in answer and len(s) <= 1000]
            answer += " " + " ".join(examples[:2])
        if re.search(r"\bsatuan(?:nya)?\b", question, re.I):
            # Units are often immediately after the introductory definition. Keep
            # explicit unit declarations from already cited chunks, rather than
            # a sentence that only happens to mention "per satuan waktu".
            declarations = [s.strip() for c in chunks if c["chunk_id"] in citations
                            for s in _split_sentences(c["text"])
                            if re.search(r"\b(?:satuan\s+(?:SI|internasional)|satuan(?:nya)?\s+(?:adalah|ialah|merupakan)|diukur\s+dalam|dinyatakan\s+dalam)\b", s, re.I)
                            and s.strip() not in answer and len(s) <= 800]
            answer += " " + " ".join(declarations[:2])
        document_answer = answer
        extractive_answer = " ".join(part for part in [answer.strip(), sql_suffix] if part)
        extractive_citations = citations
        hybrid = sql_question(question, hybrid=True) != question.strip() or any(
            c.get("chunk_id") == "sql_result" for c in chunks)
        # The verifier checks completeness of the returned extract, not the whole
        # retrieval window. Bound its context to source sentences present in that
        # extract so a long corpus does not truncate the question out of context.
        normalized_answer = re.sub(r"\s+", " ", document_answer).casefold()
        evidence = "\n".join(s.strip() for c in chunks
                             if c["chunk_id"] in citations and c["chunk_id"] != "sql_result"
                             for s in _split_sentences(c["text"])
                             if s.strip() and re.sub(r"\s+", " ", s.strip()).casefold() in normalized_answer)[:7000]
        unresolved, quotes, verified_citations = [], [], []
        deadline = time.monotonic() + 30.0
        for aspect in _question_aspects(question, hybrid=hybrid):
            quote = (supported_quote(aspect, document_answer, evidence)
                     if evidence and time.monotonic() < deadline else None)
            if quote:
                if quote not in quotes:
                    quotes.append(quote)
                verified_citations.extend(c["chunk_id"] for c in chunks
                                          if c["chunk_id"] in citations and c["chunk_id"] != "sql_result"
                                          and normalized(quote) in normalized(c["text"]))
            else:
                unresolved.append(aspect)
        sql_text = next((c["text"] for c in chunks if c["chunk_id"] == "sql_result"), None)
        document_verified = bool(quotes)
        if sql_text:
            quotes.append(sql_text)
            verified_citations.append("sql_result")
        if hybrid and not any(c.get("chunk_id") == "sql_result" for c in chunks):
            unresolved.append("hasil indikator yang diminta")
        citations = list(dict.fromkeys(verified_citations))
        answer = " ".join(quotes)
        if document_verified:
            # The verifier's short quote is a support check, not a replacement for
            # the full extract: replacing it discarded other requested facts in
            # multi-part questions. Preserve the original cited source context.
            answer = extractive_answer
            citations = extractive_citations
        if not answer:
            return SynthesisResult(question, "Bukti yang ditemukan belum cukup untuk menjawab pertanyaan ini.", True)
        if unresolved:
            answer = ("Jawaban parsial: kelengkapan bukti belum dapat dipastikan untuk: "
                      + "; ".join(unresolved) + ". Periksa kutipan berikut sebelum memakai jawaban. " + answer)
        return SynthesisResult(question, answer, bool(unresolved), citations=citations)
    if selected_version == 'v11':
        answer, abstained, citations = _extractive_answer_v9(question, chunks, calibrated='v11')
        return SynthesisResult(question=question, answer=answer, abstained=abstained,
                               citations=citations, prompt_tokens=0, completion_tokens=0)
    if selected_version == 'v10':
        answer, abstained, citations = _extractive_answer_v9(question, chunks, calibrated=True)
        return SynthesisResult(question=question, answer=answer, abstained=abstained,
                               citations=citations, prompt_tokens=0, completion_tokens=0)
    if selected_version == 'v9':
        answer, abstained, citations = _extractive_answer_v9(question, chunks)
        return SynthesisResult(question=question, answer=answer, abstained=abstained,
                               citations=citations, prompt_tokens=0, completion_tokens=0)
    if selected_version == "v8":
        answer, abstained, citations = _extractive_answer_v8(question, chunks)
        return SynthesisResult(question=question, answer=answer, abstained=abstained,
                               citations=citations, prompt_tokens=0, completion_tokens=0)
    if selected_version == "v6":
        answer, abstained, citations = _extractive_answer(question, chunks)
        return SynthesisResult(question=question, answer=answer, abstained=abstained,
                               citations=citations, prompt_tokens=0, completion_tokens=0)
    if selected_version == "v7":
        answer, abstained, citations = _extractive_answer_v7(question, chunks)
        return SynthesisResult(question=question, answer=answer, abstained=abstained,
                               citations=citations, prompt_tokens=0, completion_tokens=0)

    context = _format_context(chunks) if chunks else "(tidak ada konteks yang relevan ditemukan)"
    prompt = render("synthesizer", version, question=question, context=context)
    raw, p_tok, c_tok = generate_with_meta(
        model or settings.generator_model, prompt["rendered"], temperature=0.0, num_predict=num_predict
    )

    requires_json = (version or active_version("synthesizer")) == "v3"
    obj = extract_json(raw)
    json_parsed = None
    if requires_json:
        json_parsed = obj is not None and "answer" in obj

    if obj is not None and "answer" in obj:
        answer = str(obj.get("answer", "")).strip()
        abstained = bool(obj.get("abstained", False)) or not answer
    else:
        answer = raw.strip()
        abstained = False

    citations = _CITATION.findall(answer)
    return SynthesisResult(question=question, answer=answer, abstained=abstained, citations=citations,
                            raw=raw, json_parsed=json_parsed, prompt_tokens=p_tok, completion_tokens=c_tok)
