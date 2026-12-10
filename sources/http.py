import httpx

DEFAULT_TIMEOUT = 20.0
DEFAULT_HEADERS = {"User-Agent": "ai-daily-digest/0.1"}


def get_text(url: str) -> str:
    response = httpx.get(
        url,
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
        headers=DEFAULT_HEADERS,
    )
    response.raise_for_status()
    return response.text


def get_json(url: str, params: dict | None = None) -> dict | list:
    return get_json_with_headers(url, params=params)


def get_json_with_headers(
    url: str,
    params: dict | None = None,
    headers: dict[str, str] | None = None,
) -> dict | list:
    merged_headers = dict(DEFAULT_HEADERS)
    if headers:
        merged_headers.update(headers)
    response = httpx.get(
        url,
        params=params,
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
        headers=merged_headers,
    )
    response.raise_for_status()
    return response.json()
