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
    response = httpx.get(
        url,
        params=params,
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
        headers=DEFAULT_HEADERS,
    )
    response.raise_for_status()
    return response.json()
