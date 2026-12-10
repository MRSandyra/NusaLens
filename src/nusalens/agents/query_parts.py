import re


_HYBRID_SQL_TAIL = re.compile(
    r"[,;.!?]\s*(?:dan\s+)?(?:lalu|kemudian|sekalian|selanjutnya)\s+"
    r"(?:berikan|sebutkan|cantumkan|tampilkan)\b.*$",
    re.IGNORECASE,
)
_LEGACY_HYBRID_SQL_TAIL = re.compile(r"\s+lalu\s+sebutkan\s+nilai\b.*$", re.IGNORECASE)
_HYBRID_SQL_START = re.compile(
    r"[,;.!?]\s*(?:(?:dan\s+)?(?:lalu|kemudian|sekalian|selanjutnya)\s+)?"
    r"(?:berikan|sebutkan|cantumkan|tampilkan)\b",
    re.IGNORECASE,
)


def document_question(question: str, *, hybrid: bool = False) -> str:
    """Return only the document part of a HYBRID question for retrieval/synthesis."""
    if not hybrid:
        return question.strip()
    match = _HYBRID_SQL_TAIL.search(question) or _LEGACY_HYBRID_SQL_TAIL.search(question)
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
    matches=[]
    generic={'bahasa','artikel','nilai','data','informasi','fungsi','jenis','ringkasan','proses','pengertian','laporan'}
    for title in titles:
        if len(title) >= 3:
            match=re.search(rf"(?<!\w){re.escape(title)}(?!\w)",question,re.I)
            if match:
                matches.append((title.casefold() in generic,match.start(),-len(title),title))
    if matches:
        title=min(matches)[3]
        return f"Dalam artikel {title}, {question}"
    return question
