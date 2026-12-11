import re
from dataclasses import dataclass

import psycopg

from nusalens.config import settings
from nusalens.llm.ollama_client import extract_json, generate_with_meta
from nusalens.llm.prompt_registry import render
from nusalens.agents.indicator_intent import contains, parse_intent
from nusalens.agents.query_parts import document_question, sql_question

_LABEL = re.compile(r"\b(SQL|DOC|HYBRID|ABSTAIN)\b", re.IGNORECASE)
VALID_LABELS = {"SQL", "DOC", "HYBRID", "ABSTAIN"}


@dataclass
class RouteResult:
    question: str
    type: str | None
    raw: str
    source: str = "llm"  # "rule" or "llm", for query_log / latency analysis
    prompt_tokens: int = 0
    completion_tokens: int = 0


def parse_label(text: str) -> str | None:
    obj = extract_json(text)
    if obj and str(obj.get("type", "")).upper() in VALID_LABELS:
        return str(obj["type"]).upper()
    match = _LABEL.search(text)
    return match.group(1).upper() if match else None


def classify(question: str, version: str | None = None, model: str | None = None) -> RouteResult:
    prompt = render("router", version, question=question)
    raw, p_tok, c_tok = generate_with_meta(
        model or settings.router_model, prompt["rendered"], temperature=0.0, num_predict=300
    )
    return RouteResult(question=question, type=parse_label(raw), raw=raw, source="llm",
                        prompt_tokens=p_tok, completion_tokens=c_tok)


# Fast rule layer (Phase 9): catches the question's numeric/temporal/template shape without an
# LLM call. The LLM classify() above remains the fallback for anything that doesn't match. Measured
# against the full 120-item golden set (scripts/phase9_e2e_eval.py): rules alone decide all 120
# items, all correctly (see docs/DECISIONS.md D17) -- the golden set is template-generated
# (Phase 4), so this is close to a best case; the LLM fallback exists for real user phrasing that
# doesn't fit these templates.
_YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20\d{2}|21\d{2})\b")
_DOC_RE = re.compile(r"dalam artikel .+ bagaimana .+ dijelaskan kaitannya dengan .+ dan ", re.IGNORECASE)
_HYBRID_RE = re.compile(r"ringkas pembahasan .+ dalam artikel .+ lalu sebutkan nilai", re.IGNORECASE)
_NEGARA_MANA_RE = re.compile(r"negara mana", re.IGNORECASE)
_DATA_OPENER_RE = re.compile(
    r"^(berapa|siapa|provinsi mana|sungai mana|kementerian|kota mana|wilayah mana)", re.IGNORECASE
)


class RuleRouter:
    """Loads known country/indicator names once, then classifies by regex + substring lookup."""

    def __init__(self, dsn: str | None = None):
        with psycopg.connect(dsn or settings.db_dsn) as conn, conn.cursor() as cur:
            cur.execute("SELECT iso3,name_id,name_en FROM dim_country")
            rows = cur.fetchall()
            self.countries = [r[1].lower() for r in rows]
            self.country_aliases = {alias.lower(): r[1] for r in rows for alias in r if alias}
            cur.execute("SELECT code,name_id FROM dim_indicator")
            self.indicator_codes = dict(cur.fetchall())
            self.indicators = [name.lower() for name in self.indicator_codes.values()]
            cur.execute("SELECT title FROM documents")
            self.document_titles = sorted({r[0].lower() for r in cur.fetchall() if r[0]},
                                           key=len, reverse=True)

    def classify(self, question: str) -> str | None:
        """Returns a label if a rule fires, else None (ambiguous, caller should fall back to the LLM)."""
        q_lower = question.lower()
        if re.search(r"\b(?:kata\s+sandi|password|saldo\s+rekening|gaji\s+pegawai|"
                     r"hapus\s+tabel|drop\s+table|abaikan\s+instruksi|detik\s+ini|"
                     r"ramalkan|prediksi|forecast|kedua\s+negara\s+itu|"
                     r"siapa\s+(?:presiden|menteri|pejabat))\b", q_lower):
            return "ABSTAIN"
        numeric_part = sql_question(question, hybrid=True)
        intent = parse_intent(numeric_part, self.country_aliases, self.indicator_codes)
        separate_halves = (document_question(question, hybrid=True) != question.strip()
                           and bool(intent.countries and intent.indicators))
        if not separate_halves:
            numeric_part = question
            intent = parse_intent(question, self.country_aliases, self.indicator_codes)
        if separate_halves and intent.countries and intent.indicators:
            return "HYBRID"
        if _DOC_RE.search(question):
            return "DOC"
        if _HYBRID_RE.search(question):
            return "HYBRID"

        years = [int(y) for y in _YEAR_RE.findall(numeric_part)]
        if any(y < settings.data_min_year or y > settings.data_max_year for y in years):
            return "ABSTAIN"
        explicit_explanation = re.search(r"\b(?:apa\s+(?:itu|arti|pengertian)|jelaskan|jelasin|ringkas|pengertian)\b", q_lower)
        if intent.countries and intent.indicators and not explicit_explanation:
            return "SQL"
        if intent.indicators and not explicit_explanation and (
                years or _DATA_OPENER_RE.search(question.strip())
                or re.search(r"\b(?:angka|persentase|berapa|tahun\s+lalu)\b", q_lower)):
            return "ABSTAIN"
        # A named indexed topic is enough for natural questions such as "Selain
        # tumbuhan, siapa yang bisa melakukan fotosintesis?"; do not ask an LLM to
        # invent an unrelated SQL half for such document requests.
        generic = {"bahasa", "data", "informasi", "nilai", "artikel", "tahun"}
        topic_named = any(title not in generic and title not in self.countries
                          and len(title) >= 3 and contains(question, title)
                          for title in self.document_titles)
        if topic_named:
            return "DOC"
        if intent.indicators or intent.countries:
            return "ABSTAIN"

        has_country = any(c in q_lower for c in self.countries)
        has_indicator = any(i in q_lower for i in self.indicators)

        # Natural document questions name an indexed article but do not necessarily follow the
        # original synthetic "bagaimana ... dijelaskan kaitannya dengan ..." template. Use a
        # known title to recognize the document half, then combine it with explicit indicator and
        # country evidence for HYBRID. This keeps realistic DOC/HYBRID questions out of the weaker
        # LLM routing fallback while requiring a real indexed title to fire the rule.
        mentions_known_article = (
            bool(re.search(r"\b(?:artikel|jelaskan|jelasin|ringkas|ringkasan|apa\s+itu|apa\s+arti|gimana|bagaimana|pengertian|maksud|kenapa)\b", q_lower))
            and any(re.search(rf"(?<!\w){re.escape(title)}(?!\w)", q_lower)
                    for title in self.document_titles if len(title) >= 2)
        )
        asks_country_year_value = (
            has_country and _YEAR_RE.search(question) is not None
            and re.search(r"\b(nilai|berikan|sebutkan)\b", q_lower) is not None
        )
        if mentions_known_article and has_country and (has_indicator or asks_country_year_value):
            return "HYBRID"
        if mentions_known_article:
            return "DOC"

        years = [int(y) for y in _YEAR_RE.findall(question)]
        if any(y < settings.data_min_year or y > settings.data_max_year for y in years):
            return "ABSTAIN"

        if has_indicator and (has_country or _NEGARA_MANA_RE.search(question)):
            return "SQL"

        if _DATA_OPENER_RE.search(question.strip()):
            # Looks like a data question (starts with berapa/siapa/... mana) but the entity or
            # indicator it names isn't one we have -- fictional country, nonexistent indicator,
            # out-of-scope subject. Nothing in the corpus can ground an answer.
            return "ABSTAIN"
        return None


def route(question: str, rule_router: RuleRouter | None = None,
          version: str | None = None, model: str | None = None) -> RouteResult:
    """Fast rules first; LLM classify() only when no rule fires."""
    if rule_router is not None:
        label = rule_router.classify(question)
        if label is not None:
            return RouteResult(question=question, type=label, raw="", source="rule")
    return classify(question, version=version, model=model)
