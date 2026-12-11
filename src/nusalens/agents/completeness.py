"""Conservative semantic check with quotes that must exist in the supplied answer.

The small local verifier is fallible. Its verdict never adds answer text or facts, and
malformed output, missing quotes or model failure retain a partial warning.
"""
import re

from nusalens.config import settings
from nusalens.llm.ollama_client import extract_json, generate
from nusalens.llm.prompt_registry import load_prompt


def normalized(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def requested_value_shape_present(question, answer):
    """Necessary evidence for typed requests; model approval cannot override its absence."""
    number = r"\d|\b(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh|keempat|kelima|keenam|ketujuh)\b"
    subject = re.search(r"\b(?:peran(?:an)?|fungsi(?:nya)?|manfaat|kegunaan)\s+(.+?)"
                        r"(?=\s+(?:dalam|untuk|terhadap|pada|dan)\b|[?;,.]|$)", question, re.I)
    if subject and not re.search(rf"(?<!\w){re.escape(subject.group(1).strip())}(?!\w)", answer, re.I):
        return False
    if re.search(r"\b(?:berapa|kapan|keberapa)\b", question, re.I) and not re.search(number, answer, re.I):
        return False
    if re.search(r"\bberapa\b.*\b(?:biaya|harga|tarif)\b", question, re.I):
        return bool(re.search(r"(?:Rp\.?\s*\d|\d.*(?:rupiah|dolar|USD|US\$|euro))", answer, re.I))
    if re.search(r"\bberapa\b.*\b(?:akurasi|ketelitian|toleransi)\b", question, re.I):
        return bool(re.search(r"\d[\d.,]*\s*(?:%|persen|ppm|derajat)", answer, re.I))
    if re.search(r"\bberapa\b.*\bluas", question, re.I):
        return bool(re.search(r"\d[\d.,]*\s*(?:km|m2|m²|meter\s+persegi|hektar|ha\b)", answer, re.I))
    if re.search(r"\bsiapa\b.*\b(?:penemu|pencipta|pendiri|penulis|pengarang)", question, re.I):
        return bool(re.search(r"\b(?:oleh|penemunya|penemu|bernama|pendirinya|ditemukan|diciptakan)\s+(?:adalah\s+)?[A-Z][a-z]+", answer))
    if re.search(r"\b(?:di\s+kota\s+mana|lokasi\s+pabrik)\b", question, re.I):
        return bool(re.search(r"\b(?:di|kota|berlokasi\s+di|berada\s+di)\s+[A-Z][a-z]+", answer))
    return True


def supported_quote(question, answer, evidence):
    # Corpus articles cannot establish personal/local operational details.
    if re.search(r"\b(?:desa\s+saya|rumah\s+saya|RT\s+saya|sekolah\s+saya|"
                 r"rekening\s+saya|kantor\s+dekat|bulan\s+depan|hari\s+ini)\b", question, re.I):
        return None
    if not requested_value_shape_present(question, answer):
        return None
    prompt = load_prompt("synthesizer", "v12")["verification_template"].format(
        question=question, answer=answer, evidence=evidence)
    try:
        obj = extract_json(generate(settings.generator_model, prompt, num_predict=600,
                                   output_format="json", timeout_s=10.0, max_attempts=1, think=False)) or {}
    except Exception:
        return None
    if obj.get("supported") is not True:
        return None
    quote = obj.get("quote")
    if not isinstance(quote, str) or not 12 <= len(quote) <= 1200:
        return None
    if re.search(r"\b(?:belum\s+diketahui|tidak\s+(?:diketahui|tersedia|disebutkan))\b", quote, re.I):
        return None
    if normalized(quote) in normalized(answer) and normalized(quote) in normalized(evidence):
        return quote
    return None


def aspect_supported(question, answer, evidence):
    return supported_quote(question, answer, evidence) is not None
