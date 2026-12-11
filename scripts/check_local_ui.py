"""Capture a local UI preview; requires the local API/UI and Playwright."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/figures"
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
    page.goto("http://127.0.0.1:8517")
    page.get_by_role("heading", name="NusaLens", exact=True).wait_for(timeout=30000)
    page.get_by_text("Layanan siap", exact=True).wait_for(timeout=30000)
    page.screenshot(path=str(OUT / "20_ui_desktop_empty.png"), full_page=True)
    page.get_by_label("Pertanyaan Anda", exact=True).fill("Apa itu inflasi dan apa faktor penyebabnya?")
    page.get_by_role("button", name="Cari jawaban", exact=True).click()
    page.get_by_role("heading", name="Jawaban", exact=True).wait_for(timeout=180000)
    page.get_by_text("Unduh jawaban", exact=True).wait_for(timeout=15000)
    page.screenshot(path=str(OUT / "20_ui_desktop_answer.png"), full_page=True)
    page.get_by_text("Bukti yang digunakan", exact=False).first.click()
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT / "20_ui_evidence.png"), full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_text("Bukti yang digunakan", exact=False).first.click()
    page.wait_for_timeout(400)
    page.get_by_test_id("stMain").evaluate("element => element.scrollTo(0, 0)")
    page.wait_for_timeout(100)
    page.screenshot(path=str(OUT / "20_ui_mobile.png"), full_page=True)
    overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    print(f"mobile_horizontal_overflow={overflow}")
    if overflow:
        raise RuntimeError("mobile page overflows horizontally")
    page.set_viewport_size({"width": 1440, "height": 1100})
    page.get_by_test_id("stMain").evaluate("element => element.scrollTo(0, 0)")
    page.get_by_label("Pertanyaan Anda", exact=True).fill("Berapa nilai Gini index untuk Vietnam pada tahun 2022?")
    page.get_by_role("button", name="Cari jawaban", exact=True).click()
    page.get_by_role("heading", name="Tren indikator", exact=True).wait_for(timeout=120000)
    chart = page.get_by_test_id("stVegaLiteChart")
    chart.locator("canvas, svg").first.wait_for(timeout=30000)
    page.get_by_role("button", name="Unduh jawaban", exact=True).wait_for()
    chart.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    page.screenshot(path=str(OUT / "20_ui_sql_chart.png"), full_page=True)
    browser.close()
print("Captured desktop, answer/evidence, and mobile previews.")
