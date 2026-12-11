import re


_HYBRID_SQL_TAIL = re.compile(
    r"[,;.!?]\s*(?:dan\s+)?(?:lalu|kemudian|sekalian|selanjutnya)\s+"
    r"(?:berikan|sebutkan|cantumkan|tampilkan)\b.*$",
    re.IGNORECASE,
)
_LEGACY_HYBRID_SQL_TAIL = re.compile(r"\s+lalu\s+sebutkan\s+nilai\b.*$", re.IGNORECASE)
_HYBRID_SQL_START = re.compile(
    r"(?:[;.!?]\s*(?:(?:dan\s+)?(?:lalu|kemudian|sekalian|selanjutnya)\s+)?"
    r"|,\s*(?:dan\s+)?(?:lalu|kemudian|sekalian|selanjutnya)\s+)"
    r"(?:berikan|sebutkan|cantumkan|tampilkan)\b",
    re.IGNORECASE,
)
_NATURAL_SQL_TAIL = re.compile(
    r"(?:[.;!?]\s*|\s+)(?:sekalian|lalu|kemudian|selanjutnya)\s*,?\s+",
    re.IGNORECASE,
)


def _natural_sql_tail(question):
    match = _NATURAL_SQL_TAIL.search(question)
    if match and re.search(r"\b(?:\d{4}|terbaru|latest|berikan|tampilkan|sebutkan)\b",
                           question[match.end():], re.I):
        return match
    return None


def document_question(question: str, *, hybrid: bool = False) -> str:
    """Return only the document part of a HYBRID question for retrieval/synthesis."""
    if not hybrid:
        return question.strip()
    match = (_HYBRID_SQL_TAIL.search(question) or _LEGACY_HYBRID_SQL_TAIL.search(question)
             or _natural_sql_tail(question))
    if not match:
        return question.strip()
    return question[:match.start()].rstrip(" ,;\t\n")


def sql_question(question: str, *, hybrid: bool = False) -> str:
    """Return only the indicator request from a HYBRID question for text-to-SQL."""
    if not hybrid:
        return question.strip()
    match = _HYBRID_SQL_START.search(question)
    if match:
        tail = question[match.end():].strip(" \t\r\n,;.")
        return f"Berikan {tail}" if tail else question.strip()
    natural = _natural_sql_tail(question)
    if natural:
        return question[natural.end():].strip()
    legacy = _LEGACY_HYBRID_SQL_TAIL.search(question)
    if legacy:
        return question[legacy.start():].strip()
    return question.strip()


def anchor_document_question(question: str, titles: list[str]) -> str:
    """Anchor a named indexed topic without requiring users to know the article template."""
    if re.search(r"\bdalam\s+artikel\s+", question, re.IGNORECASE):
        return question
    explicit = re.match(r'\s*(?:menurut|berdasarkan)\s+artikel\s+([^,;?!]+),\s*(.+)', question, re.I | re.S)
    if explicit:
        title, rest = explicit.groups()
        canonical = next((t for t in titles if t.casefold() == title.strip().casefold()), None)
        if canonical:
            return f'Dalam artikel {canonical}, {rest}'
    functional_subject = re.search(
        r"\b(?:peran(?:an)?|fungsi(?:nya)?|manfaat|kegunaan)\s+(.+?)"
        r"(?=\s+(?:dalam|untuk|terhadap|pada|dan)\b|[?;,.]|$)", question, re.I)
    if functional_subject:
        subject = functional_subject.group(1).strip()
        named = [title for title in titles if re.search(rf"(?<!\w){re.escape(title)}(?!\w)", subject, re.I)]
        if named:
            return f"Dalam artikel {max(named, key=len)}, {question}"
    matches=[]
    generic={'bahasa','artikel','nilai','data','informasi','fungsi','jenis','ringkasan','proses','pengertian','laporan',
             'bahan','sumber','energi','hubungan','molekul','muatan','satuan','partikel','unsur','inti',
             'reaksi','cahaya','komputer','tumbuhan','penyebab','kata'}
    focus = re.split(r"\b(?:mengandung|tersusun|terdiri|bergerak|berlangsung|diukur|dibentuk|dihasilkan|terbuat)\b",
                     question, maxsplit=1, flags=re.I)[0]
    for title in titles:
        if len(title) >= 3:
            match=re.search(rf"(?<!\w){re.escape(title)}(?!\w)",question,re.I)
            if match:
                explicit_context = bool(re.search(
                    rf"\b(?:dalam|tentang|termasuk)\s+{re.escape(title)}(?!\w)", question, re.I))
                # Prefer a topic in the grammatical subject and discount incidental
                # generic nouns. Longest matching titles win at the same position.
                matches.append((not explicit_context,
                                not bool(re.search(rf"(?<!\w){re.escape(title)}(?!\w)",focus,re.I)),
                                title.casefold() in generic,match.start(),-len(title),title))
    if matches:
        title=min(matches)[5]
        return f"Dalam artikel {title}, {question}"
    return question
