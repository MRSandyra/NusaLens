import re

import httpx


class APIError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def error_message(response: httpx.Response) -> str:
    messages = {
        401: "Kunci akses API belum sesuai. Periksa pengaturan akses aplikasi.",
        403: "Anda belum memiliki akses ke layanan ini.",
        413: "Permintaan terlalu besar. Persingkat pertanyaan Anda.",
        429: "Terlalu banyak permintaan. Tunggu sebentar lalu coba lagi.",
    }
    if response.status_code in messages:
        return messages[response.status_code]
    try:
        body = response.json()
    except ValueError:
        body = {}
    detail = body.get("detail") if isinstance(body, dict) else None
    if response.status_code == 503:
        if isinstance(body, dict) and body.get("code") == "database_unavailable":
            return "Sumber data atau model bahasa belum siap. Periksa status layanan lalu coba lagi."
        if response.headers.get("Retry-After") or (isinstance(detail, str) and "busy" in detail):
            return "Layanan sedang memproses pertanyaan lain. Tunggu sebentar lalu coba lagi."
        return "Sumber data atau model bahasa belum siap. Periksa status layanan lalu coba lagi."
    if response.status_code == 422:
        return "Pertanyaan tidak valid. Isi pertanyaan dengan panjang maksimal 1.000 karakter."
    return "Layanan gagal memproses permintaan. Coba lagi beberapa saat."


class APIClient:
    def __init__(self, base_url: str, api_key: str = ""):
        self.base_url = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def _request(self, method: str, path: str, *, payload=None, timeout=120.0) -> dict:
        try:
            response = httpx.request(method, self.base_url + path, headers=self.headers,
                                     json=payload, timeout=httpx.Timeout(timeout, connect=3.0))
        except httpx.TimeoutException as exc:
            raise APIError("Layanan belum merespons. Tunggu sebentar lalu coba lagi.") from exc
        except httpx.HTTPError as exc:
            raise APIError("API tidak dapat dihubungi. Periksa apakah layanan lokal sudah berjalan.") from exc
        if response.is_error:
            raise APIError(error_message(response), response.status_code)
        try:
            body = response.json()
        except ValueError as exc:
            raise APIError("Balasan layanan tidak dapat dibaca. Coba lagi setelah memeriksa layanan.") from exc
        if not isinstance(body, dict):
            raise APIError("Format balasan layanan tidak sesuai.")
        return body

    def health(self) -> dict:
        try:
            body = self._request("GET", "/health", timeout=20.0)
            if body.get("status") not in {"ok", "degraded"}:
                raise APIError("Format status layanan tidak sesuai.")
            return body
        except APIError as exc:
            return {"status": "unavailable", "message": str(exc)}

    def ask(self, question: str) -> dict:
        question = question.strip()
        if not question or len(question) > 1000:
            raise APIError("Isi pertanyaan dengan panjang maksimal 1.000 karakter.", 422)
        body = self._request("POST", "/ask", payload={"question": question})
        required = {"route", "answer", "confidence", "abstained"}
        if (not required <= body.keys() or not isinstance(body["answer"], str)
                or not isinstance(body["confidence"], (int, float))):
            raise APIError("Jawaban layanan belum lengkap. Periksa versi API lalu coba lagi.")
        return body

    def series(self, country: str, indicator: str) -> dict:
        country_literal = country.replace("'", "''")
        indicator_literal = indicator.replace("'", "''")
        sql = ("SELECT year, value FROM v_indicator_series "
               f"WHERE country_name = '{country_literal}' AND indicator_name = '{indicator_literal}' "
               "ORDER BY year")
        return self._request("POST", "/sql", payload={"sql": sql}, timeout=15.0)


def series_filters(sql: str) -> tuple[str, str] | None:
    values = []
    for column in ("country_name", "indicator_name"):
        match = re.search(rf"\b{column}\s*=\s*'((?:[^']|'')*)'", sql, re.IGNORECASE)
        if not match:
            return None
        values.append(match.group(1).replace("''", "'"))
    return values[0], values[1]
