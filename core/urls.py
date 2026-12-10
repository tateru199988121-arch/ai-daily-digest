from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def canonical_url(url: str) -> str:
    parts = urlsplit(url)
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host in {"twitter.com", "mobile.twitter.com"}:
        host = "x.com"
    params = [
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if not name.lower().startswith("utm_")
        and name.lower() != "fbclid"
        and not (host == "x.com" and name in {"s", "t"})
    ]
    params.sort(key=lambda pair: pair[0])
    return urlunsplit(("https", host, parts.path.rstrip("/"), urlencode(params), ""))
