"""Explicit catalog aliases and bounded query intent, shared by routing and SQL planning.

Embedding neighbors are useful retrieval candidates, not permission to silently substitute
another country, metric or year. Unknown or underspecified requests must ask for clarification.
"""
import re
from dataclasses import dataclass, field

ALIASES = {
    "SP.POP.TOTL": ["jumlah penduduk", "populasi", "penduduk", "how many people"],
    "SI.POV.GINI": ["indeks gini", "rasio gini", "gini"],
    "NY.GDP.PCAP.CD": ["pdb per kapita", "gdp per capita", "pendapatan per kapita"],
    "NY.GDP.MKTP.KD.ZG": ["pertumbuhan pdb", "pertumbuhan ekonomi", "gdp growth"],
    "NY.GDP.PCAP.KD.ZG": ["pertumbuhan pdb per kapita", "pertumbuhan gdp per capita"],
    "FP.CPI.TOTL.ZG": ["inflasi", "inflation"],
    "FP.CPI.TOTL": ["indeks harga konsumen", "consumer price index"],
    "SL.UEM.TOTL.ZS": ["pengangguran", "unemployment"],
    "SP.DYN.LE00.IN": ["harapan hidup", "life expectancy"],
    "EN.POP.DNST": ["kepadatan penduduk", "padat penduduk", "population density"],
    "AG.LND.FRST.ZS": ["luas hutan", "forest area"],
    "IT.NET.USER.ZS": ["pengguna internet", "internet users"],
    "EG.ELC.ACCS.ZS": ["akses listrik", "akses terhadap listrik", "akses ke listrik"],
    "SP.POP.GROW": ["pertumbuhan penduduk", "pertumbuhan populasi", "population growth"],
    "SP.URB.TOTL.IN.ZS": ["penduduk perkotaan", "penduduk urban", "urban population"],
    "NE.EXP.GNFS.CD": ["ekspor barang dan jasa", "exports of goods and services"],
    "NE.IMP.GNFS.CD": ["impor barang dan jasa", "imports of goods and services"],
    "SP.DYN.TFRT.IN": ["fertilitas total", "angka fertilitas", "tingkat kesuburan", "fertility rate"],
    "SP.DYN.IMRT.IN": ["kematian bayi", "infant mortality"],
    "SH.DYN.MORT": ["kematian balita", "kematian bawah lima tahun"],
    "AG.LND.TOTL.K2": ["luas daratan", "luas wilayah daratan", "land area"],
    "EG.FEC.RNEW.ZS": ["konsumsi energi terbarukan", "renewable energy consumption"],
    "GC.TAX.TOTL.GD.ZS": ["penerimaan pajak", "tax revenue"],
    "NE.TRD.GNFS.ZS": ["perdagangan terhadap pdb", "trade (% of gdp)"],
    "AG.PRD.FOOD.XD": ["indeks produksi pangan", "food production index"],
    "AG.YLD.CREL.KG": ["hasil serealia", "produktivitas serealia", "cereal yield"],
    "BX.KLT.DINV.WD.GD.ZS": ["investasi asing langsung", "foreign direct investment", "fdi"],
    "CM.MKT.LCAP.GD.ZS": ["kapitalisasi pasar saham", "kapitalisasi pasar", "market capitalization"],
    "CM.MKT.TRAD.GD.ZS": ["nilai perdagangan saham", "stocks traded"],
    "EG.USE.PCAP.KG.OE": ["penggunaan energi per kapita", "energy use"],
    "EN.ATM.PM25.MC.M3": ["paparan pm2.5", "polusi pm2.5", "pm2.5 air pollution"],
    "ER.H2O.FWTL.ZS": ["pengambilan air tawar", "freshwater withdrawals"],
    "FR.INR.RINR": ["suku bunga riil", "real interest rate"],
    "FS.AST.PRVT.GD.ZS": ["kredit domestik sektor swasta", "kredit sektor swasta", "domestic credit to private sector"],
    "GC.DOD.TOTL.GD.ZS": ["utang pemerintah pusat", "hutang pemerintah pusat", "central government debt"],
    "IS.AIR.PSGR": ["penumpang angkutan udara", "penumpang pesawat", "air transport, passengers"],
    "NE.CON.PRVT.ZS": ["konsumsi rumah tangga", "households and npishs"],
    "NE.GDI.TOTL.ZS": ["pembentukan modal bruto", "gross capital formation"],
    "NV.AGR.TOTL.ZS": ["nilai tambah pertanian", "agriculture, forestry, and fishing"],
    "NV.IND.TOTL.ZS": ["nilai tambah industri", "industry (including construction)"],
    "NV.SRV.TOTL.ZS": ["nilai tambah jasa", "services, value added"],
    "NY.GDP.DEFL.ZS": ["deflator pdb", "gdp deflator"],
    "SE.PRM.ENRR": ["partisipasi sekolah dasar", "school enrollment, primary"],
    "SE.SEC.ENRR": ["partisipasi sekolah menengah", "school enrollment, secondary"],
    "SE.TER.ENRR": ["partisipasi pendidikan tinggi", "school enrollment, tertiary"],
    "SH.IMM.IBCG": ["imunisasi bcg", "immunization, bcg"],
    "SH.STA.MMRT": ["rasio kematian ibu", "maternal mortality"],
    "SH.XPD.GHED.PC.CD": ["pengeluaran kesehatan pemerintah per kapita", "domestic general government health expenditure"],
    "SI.POV.DDAY": ["kemiskinan 3 dolar", "poverty headcount ratio at $3.00"],
    "SL.AGR.EMPL.ZS": ["pekerja pertanian", "tenaga kerja pertanian", "employment in agriculture"],
    "SL.IND.EMPL.ZS": ["pekerja industri", "tenaga kerja industri", "employment in industry"],
    "SL.SRV.EMPL.ZS": ["pekerja jasa", "tenaga kerja jasa", "employment in services"],
    "SP.ADO.TFRT": ["angka kelahiran remaja", "adolescent fertility"],
}
COUNTRY_ALIASES = {"singapura": "Singapore", "filipina": "Philippines", "korsel": "Korea Selatan",
                   "south korea": "Korea Selatan", "china": "Tiongkok", "new zealand": "Selandia Baru"}
YEARS = re.compile(r"\b(?:1[5-9]\d{2}|20\d{2}|21\d{2})\b")


def contains(text, name):
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I) is not None


def is_year_range(text):
    return bool(re.search(
        r"\b(?:dari|antara|from|between)\s+(?:tahun\s+)?\d{4}\b|"
        r"\b\d{4}\s*(?:[-–—]|sampai|hingga|s\.d\.|to|through)\s*(?:tahun\s+)?\d{4}\b",
        text, re.I))


@dataclass
class IndicatorIntent:
    countries: list[str]
    indicators: list[str]
    years: list[int]
    latest: bool
    country_mentions: list[str] = field(default_factory=list)
    period_question: str = ""


def parse_intent(question, country_aliases, indicator_codes):
    country_hits = []
    for alias, canonical in {**country_aliases, **COUNTRY_ALIASES}.items():
        if canonical in country_aliases.values():
            for match in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", question, re.I):
                country_hits.append((match.start(), -len(match.group()), canonical))
    metric_hits = []
    for code, canonical in indicator_codes.items():
        for alias in [code, canonical, *ALIASES.get(code, [])]:
            for match in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", question, re.I):
                metric_hits.append((match.start(), match.end(), canonical))
    # A longer phrase such as "population growth" subsumes "population"; unrelated
    # explicitly requested metrics remain separate instead of one silently winning.
    metric_hits = [hit for hit in metric_hits if not any(
        other[0] <= hit[0] and other[1] >= hit[1] and other[1] - other[0] > hit[1] - hit[0]
        for other in metric_hits)]
    population = indicator_codes.get("SP.POP.TOTL")
    if any(hit[2] != population for hit in metric_hits):
        metric_hits = [hit for hit in metric_hits if hit[2] != population or
                       question[hit[0]:hit[1]].casefold() not in {"penduduk", "populasi", "how many people"}]
    metrics = list(dict.fromkeys(hit[2] for hit in sorted(metric_hits)))
    # ISO3 codes can occur inside World Bank identifiers: IND in SL.IND.EMPL.ZS
    # identifies the industry metric, not an additional request for India.
    country_hits = [hit for hit in country_hits if not any(
        start <= hit[0] and end >= hit[0] - hit[1] for start, end, _ in metric_hits)]
    countries = list(dict.fromkeys(hit[2] for hit in sorted(country_hits)))
    country_mentions = list(dict.fromkeys(question[start:start - negative_length]
                                         for start, negative_length, _ in country_hits))
    period_chars = list(question)
    for start, end, _ in metric_hits:
        period_chars[start:end] = " " * (end - start)
    period_question = "".join(period_chars)
    return IndicatorIntent(countries, metrics, [int(y) for y in YEARS.findall(period_question)],
                           bool(re.search(r"\b(?:terbaru|terakhir|latest|most recent)\b", question, re.I)),
                           country_mentions, period_question)


def plan_sql(question, intent):
    """Return a bounded plan or a useful clarification, never invent a missing filter."""
    if re.search(r"\b(?:bulanan|harian|kuartal|triwulan|semester|monthly|daily|quarterly|fiskal|fiscal|"
                 r"januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember|"
                 r"january|february|march|june|july|august|october|december)\b|\b\d{4}\s*/\s*\d{2,4}\b|\b\d{4}\s*[-–—]\s*\d{2}\b", question, re.I):
        return None, "Data yang tersedia berperiode tahun kalender. Data bulanan, kuartal dan tahun fiskal belum didukung."
    if re.search(r"\bMay\s+\d{4}\b", question, re.I):
        return None, "Data bulanan belum didukung; sebutkan tahun kalender."
    geography = re.sub(r"\bnegara\s+kota\b", "negara", question, flags=re.I)
    if re.search(r"\b(?:provinsi|kabupaten|kecamatan|desa|kota|province|district|city)\b", geography, re.I):
        return None, "Indikator ini tersedia pada tingkat negara, bukan provinsi, kabupaten atau kota."
    if not intent.countries or len(intent.indicators) != 1:
        return None, "Sebutkan negara dan satu indikator secara jelas; misalnya PDB per kapita atau pertumbuhan PDB."
    if not intent.years and not intent.latest:
        return None, "Sebutkan tahun yang diminta, atau tulis 'data terbaru yang tersedia'."
    if re.search(r"\b(?:rupiah|IDR|EUR|yen|juta|miliar|triliun|million|billion)\b", question, re.I):
        return None, "Konversi mata uang atau skala angka belum didukung. Mintalah nilai dalam satuan asli indikator."
    if re.search(r"\b(?:persen|persentase|proporsi|percent|percentage)\b|%", question, re.I) and "%" not in intent.indicators[0]:
        return None, "Indikator yang dipilih tidak berupa persentase. Sebutkan indikator persentase yang dimaksud."
    if re.search(r"\bdalam\s+(?:US\$(?!\w)|(?:USD|dolar)\b)", question, re.I) and "US$" not in intent.indicators[0]:
        return None, "Satuan mata uang yang diminta tidak cocok dengan indikator yang dipilih."
    if "%" in intent.indicators[0] and re.search(r"\b(?:km2|km²|kilometer\s+persegi|hektar)\b", question, re.I):
        return None, "Indikator yang dipilih berupa persentase, bukan luas absolut."
    if re.search(r"\bPPP\b", question, re.I) and "PPP" not in intent.indicators[0]:
        return None, "Basis PPP tidak tersedia untuk indikator yang dipilih."
    # A conjunction can contain an unsupported country. Do not silently keep only
    # the recognized member (e.g. Indonesia and Canada) even without 'compare'.
    for country in intent.country_mentions or intent.countries:
        following = re.search(rf"(?<!\w){re.escape(country)}(?!\w)\s+(?:dan|and|versus|vs\.?)\s+([^,;?.\d]+)", question, re.I)
        if following:
            other = re.split(r"\b(?:tahun|pada|dari|antara|dan|untuk|in|for|from|between|and)\b", following.group(1), maxsplit=1, flags=re.I)[0].strip()
            if other and not any(contains(other, known) for known in [*intent.countries, *intent.country_mentions]):
                return None, "Salah satu negara yang diminta belum dikenali dalam katalog. Sebutkan negara yang tersedia."
    if re.search(r"\b(?:ppp|konstan|constant|riil|real gdp)\b", question, re.I) and "current US$" in intent.indicators[0]:
        return None, "Basis harga yang diminta tidak cocok dengan indikator dolar AS berjalan yang tersedia."
    if re.search(r"\b(?:bandingkan|compare|kedua negara)\b", question, re.I) and len(intent.countries) < 2:
        return None, "Sebutkan dua negara yang tersedia dalam katalog untuk perbandingan."
    if len(intent.years) > 2:
        return None, "Gunakan satu tahun atau satu rentang tahun untuk permintaan ini."
    span = (abs(intent.years[-1] - intent.years[0]) + 1
            if len(intent.years) == 2 and is_year_range(intent.period_question or question) else len(intent.years) or 1)
    if len(intent.countries) * span > 200:
        return None, "Permintaan melebihi 200 baris. Persempit rentang tahun atau jumlah negara."
    if re.search(r"\b(?:ramal|prediksi|forecast|besok|bulan depan|tahun depan)\w*\b", question, re.I):
        return None, "Data historis tidak dapat dipakai sebagai ramalan. Sebutkan periode data yang tersedia."
    def quote(value):
        return "'" + value.replace("'", "''") + "'"
    where = f"indicator_name = {quote(intent.indicators[0])}"
    if len(intent.countries) == 1:
        where += f" AND country_name = {quote(intent.countries[0])}"
    else:
        where += " AND country_name IN (" + ", ".join(map(quote, intent.countries)) + ")"
    columns = ["country_name"] if len(intent.countries) > 1 else []
    if intent.latest:
        if intent.years or len(intent.countries) != 1:
            return None, "Pilih satu negara tanpa tahun tertentu untuk meminta data terbaru."
        return f"SELECT year, value FROM v_indicator_series WHERE {where} ORDER BY year DESC LIMIT 1", None
    if len(intent.years) == 2:
        low, high = sorted(intent.years)
        if is_year_range(intent.period_question or question):
            where += f" AND year BETWEEN {low} AND {high}"
        else:
            where += f" AND year IN ({low}, {high})"
        columns.append("year")
    else:
        where += f" AND year = {intent.years[0]}"
    # Aggregation/difference/ranking require a separately specified supported operation.
    # Never disguise raw rows as a calculated average, total, rank or change.
    if re.search(r"\b(?:rata-rata|rata rata|selisih|kenaikan|penurunan|total gabungan|tertinggi|terendah|average|difference|sum)\b", question, re.I):
        return None, "Perhitungan agregat ini belum didukung. Mintalah nilai per negara dan tahun terlebih dahulu."
    columns.append("value")
    order = " ORDER BY " + ", ".join(columns[:-1]) if len(columns) > 1 else ""
    return f"SELECT {', '.join(columns)} FROM v_indicator_series WHERE {where}{order}", None
