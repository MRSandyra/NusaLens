import pytest
import json
from pathlib import Path

from nusalens.agents.indicator_intent import parse_intent, plan_sql
from nusalens.agents.query_parts import document_question, sql_question, anchor_document_question
from nusalens.agents.router import RuleRouter

COUNTRIES = {"indonesia": "Indonesia", "vietnam": "Vietnam", "new zealand": "Selandia Baru"}
METRICS = {"SP.POP.TOTL": "Population, total", "SP.POP.GROW": "Population growth (annual %)",
           "NY.GDP.PCAP.CD": "GDP per capita (current US$)", "SI.POV.GINI": "Gini index"}


def intent(q):
    return parse_intent(q, COUNTRIES, METRICS)


def test_growth_metric_is_not_replaced_by_population_level():
    parsed = intent("Pertumbuhan penduduk Vietnam 2021 berapa persen?")
    assert parsed.indicators == ["Population growth (annual %)"]


def test_people_in_a_denominator_do_not_add_a_second_population_indicator():
    catalog = {**METRICS, "EG.ELC.ACCS.ZS": "Access to electricity (% of population)"}
    parsed = parse_intent("Berapa persen penduduk Indonesia mendapat akses listrik pada 2022?", COUNTRIES, catalog)
    assert parsed.indicators == [catalog["EG.ELC.ACCS.ZS"]]


def test_natural_hybrid_tail_can_start_with_a_metric_name():
    q = "Kenapa gunung berapi meletus? Sekalian, inflasi Thailand 2022 berapa?"
    assert document_question(q, hybrid=True) == "Kenapa gunung berapi meletus"
    assert sql_question(q, hybrid=True) == "inflasi Thailand 2022 berapa?"


def test_an_article_comma_and_document_imperative_are_not_a_sql_request():
    q = "Dalam artikel Karbohidrat, Sebutkan contoh monosakarida."
    assert sql_question(q, hybrid=True) == q


@pytest.mark.parametrize("question", ["Berapa jumlah penduduk Indonesia?", "Berapa PDB Indonesia 2022?",
    "Bandingkan penduduk Indonesia dan Kanada 2022", "PDB per kapita PPP Indonesia 2022"])
def test_missing_filters_unknown_comparison_and_wrong_price_basis_need_clarification(question):
    sql, message = plan_sql(question, intent(question))
    assert sql is None and message


@pytest.mark.parametrize("question", [
    "Berapa jumlah penduduk Indonesia dan Kanada pada tahun 2022?",
    "Berapa PDB per kapita Indonesia pada Januari 2022?",
    "Jumlah penduduk provinsi di Indonesia pada tahun 2022",
    "PDB per kapita Indonesia 2022 dalam rupiah",
    "Jumlah penduduk Indonesia 2022 dalam juta jiwa",
    "Persentase jumlah penduduk Indonesia tahun 2022",
    "Jumlah penduduk Indonesia tahun fiskal 2022/23",
    "How many people lived in New Zealand and Canada in 2019?",
    "Jumlah penduduk Indonesia May 2022",
    "Jumlah penduduk Indonesia tahun 2022 dalam US$",
    "Jumlah penduduk Indonesia tahun 2020-22",
    "Jumlah penduduk Indonesia tahun 2022 dalam %",
])
def test_unsupported_country_granularity_currency_and_units_are_not_silently_ignored(question):
    sql, message = plan_sql(question, intent(question))
    assert sql is None and message


def test_dash_year_range_keeps_the_intermediate_year():
    q = "Tampilkan jumlah penduduk Indonesia 2020–2022"
    sql, message = plan_sql(q, intent(q))
    assert message is None and "BETWEEN 2020 AND 2022" in sql


def test_indicator_reference_years_are_not_used_as_requested_periods():
    catalog = {"AG.PRD.FOOD.XD": "Food production index (2014-2016 = 100)"}
    q = "Food production index (2014-2016 = 100) Indonesia tahun 2020 dan 2022"
    parsed = parse_intent(q, COUNTRIES, catalog)
    assert parsed.years == [2020, 2022]
    sql, message = plan_sql(q, parsed)
    assert message is None and "year IN (2020, 2022)" in sql
    assert "BETWEEN" not in sql


def test_from_country_is_not_a_request_for_a_year_range():
    q = "Tampilkan jumlah penduduk dari Indonesia tahun 2020 dan 2022"
    sql, message = plan_sql(q, intent(q))
    assert message is None and "year IN (2020, 2022)" in sql


def test_every_catalog_code_and_label_keeps_only_the_requested_country_metric_and_year():
    catalog = json.loads((Path(__file__).resolve().parents[1] / "eval/catalog_contract.json").read_text(encoding="utf-8"))
    aliases = {value.lower(): row["name"] for row in catalog["countries"]
               for value in [row["iso3"], row["name"], row["english"]]}
    for country in catalog["countries"]:
        for code, label in catalog["indicators"].items():
            for metric in [code, label]:
                q = f"Berikan {metric} untuk {country['iso3']} tahun 2022"
                parsed = parse_intent(q, aliases, catalog["indicators"])
                assert parsed.countries == [country["name"]], q
                assert parsed.indicators == [label], q
                assert parsed.years == [2022], q


def test_range_and_multiple_countries_are_preserved():
    q = "Bandingkan jumlah penduduk Indonesia dan Vietnam dari 2020 sampai 2022"
    sql, message = plan_sql(q, intent(q))
    assert message is None
    assert "country_name IN ('Indonesia', 'Vietnam')" in sql
    assert "year BETWEEN 2020 AND 2022" in sql
    assert "SELECT country_name, year, value" in sql


def test_latest_is_labeled_with_its_actual_available_year():
    sql, message = plan_sql("Jumlah penduduk Indonesia terbaru", intent("Jumlah penduduk Indonesia terbaru"))
    assert message is None
    assert sql.startswith("SELECT year, value")
    assert sql.endswith("ORDER BY year DESC LIMIT 1")


def test_large_country_year_request_is_not_silently_truncated():
    from nusalens.agents.indicator_intent import IndicatorIntent
    parsed = IndicatorIntent(["Indonesia", "Vietnam", "Thailand", "Malaysia"], ["Population, total"], [1960, 2024], False)
    sql, message = plan_sql("Penduduk empat negara dari 1960 sampai 2024", parsed)
    assert sql is None and "200 baris" in message


def test_natural_hybrid_with_comma_keeps_the_two_requests_separate():
    q = "Apa itu gravitasi? Sekalian, harapan hidup Vietnam 2020 berapa?"
    assert document_question(q, hybrid=True) == "Apa itu gravitasi"
    assert sql_question(q, hybrid=True) == "harapan hidup Vietnam 2020 berapa?"


def router():
    r = RuleRouter.__new__(RuleRouter)
    r.country_aliases, r.indicator_codes = COUNTRIES, METRICS
    r.countries = [v.lower() for v in COUNTRIES.values()]
    r.indicators = [v.lower() for v in METRICS.values()]
    r.document_titles = ["fotosintesis", "gunung berapi", "gravitasi"]
    return r


@pytest.mark.parametrize("question", ["Selain tumbuhan, siapa yang bisa melakukan fotosintesis?",
    "Apa bahaya debu gunung berapi untuk pesawat jet?"])
def test_document_question_does_not_generate_an_unrequested_numeric_answer(question):
    assert router().classify(question) == "DOC"


def test_functional_subject_is_not_replaced_by_its_broader_context():
    q = "Apa peran enzim dalam reaksi kimia?"
    assert anchor_document_question(q, ["reaksi kimia", "enzim"]).startswith("Dalam artikel enzim,")


def test_natural_numeric_alias_uses_sql_and_unknown_country_abstains():
    assert router().classify("Penduduk Indonesia tahun 2021 ada berapa?") == "SQL"
    assert router().classify("Berapa jumlah penduduk Wakanda pada 2021?") == "ABSTAIN"
