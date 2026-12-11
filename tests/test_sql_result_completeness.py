from nusalens.agents.text2sql import verbalize


def test_answer_does_not_silently_drop_rows_after_the_first_ten():
    rows = [(year, year * 1000) for year in range(2000, 2020)]
    answer = verbalize("Tampilkan tiap tahun", ["year", "value"], rows, "SELECT year,value FROM v_indicator_series")
    assert all(f"year={year}, value={year * 1000}" in answer for year, _ in rows)


def test_single_percentage_value_keeps_metric_unit_country_and_year_visible():
    answer = verbalize("Akses listrik?", ["value"], [(100,)],
        "SELECT value FROM v_indicator_series WHERE indicator_name='Access to electricity (% of population)' "
        "AND country_name='Indonesia' AND year=2022")
    assert all(part in answer.split("SQL:")[0] for part in ["100", "%", "Indonesia", "2022"])
