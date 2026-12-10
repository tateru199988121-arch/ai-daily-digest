"""HTTP 設定以假的 send 驗證；AST 只檢查規格禁止的 import。"""

import ast
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, 0
        elif isinstance(node, ast.ImportFrom):
            yield node.lineno, node.module or "", node.level


def test_only_http_module_imports_httpx():
    """範例 10：逐檔 AST 檢查，sources/http.py 以外 import httpx 或 httpx 子模組應為零筆。"""
    sources_root = PROJECT_ROOT / "sources"
    violations = []
    for path in sorted(sources_root.rglob("*.py")):
        if path == sources_root / "http.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for lineno, module, level in _imports(tree):
            if level == 0 and module.split(".")[0] == "httpx":
                violations.append(f"{path.relative_to(PROJECT_ROOT)}:{lineno}: {module}")
    assert violations == []


def test_ai_filter_imports_only_standard_library():
    """範例 10：ai_filter 每個絕對 import 的根模組皆須屬標準庫；相對匯入也非標準庫。"""
    path = PROJECT_ROOT / "core" / "ai_filter.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    violations = [
        (lineno, module, level)
        for lineno, module, level in _imports(tree)
        if level != 0 or module.split(".")[0] not in sys.stdlib_module_names
    ]
    assert violations == []


def test_import_scan_detects_aliases_from_imports_and_nested_imports():
    """AST 掃描需抓一般/別名/from/巢狀 import，共三個 httpx 與一個標準庫 re。"""
    tree = ast.parse(
        "import httpx as client\n"
        "from httpx import Client\n"
        "def f():\n    import httpx._client\n"
        "import re\n"
    )
    assert sorted(module for _, module, _ in _imports(tree)) == [
        "httpx", "httpx", "httpx._client", "re",
    ]


@pytest.fixture
def http_probe(monkeypatch):
    import httpx

    calls = []
    response = {"status": 200, "text": ""}

    def blocked(*args, **kwargs):
        raise AssertionError("離線 HTTP 測試不准連網")

    def fake_send(client, request, **kwargs):
        calls.append({
            "method": request.method,
            "url": str(request.url),
            "params": dict(request.url.params),
            "user_agent": request.headers.get("User-Agent"),
            "timeout": request.extensions.get("timeout"),
            "follow_redirects": client.follow_redirects or kwargs.get("follow_redirects") is True,
        })
        return httpx.Response(response["status"], text=response["text"], request=request)

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)
    monkeypatch.setattr(httpx.Client, "send", fake_send)
    return calls, response


def _assert_http_settings(call):
    assert call["method"] == "GET"
    assert call["user_agent"] == "ai-daily-digest/0.1"
    assert call["follow_redirects"] is True
    assert call["timeout"] == {"connect": 20, "read": 20, "write": 20, "pool": 20}


def test_http_get_text_settings_without_network(http_probe):
    """假回應原文照回傳；GET 設定需 20 秒、跟隨轉址和指定 User-Agent，實際 send 已替換。"""
    from sources.http import get_text

    calls, response = http_probe
    response["text"] = "手寫的 feed 內容"
    assert get_text("https://example.com/feed") == "手寫的 feed 內容"
    assert len(calls) == 1
    assert calls[0]["url"] == "https://example.com/feed"
    _assert_http_settings(calls[0])


@pytest.mark.parametrize(
    ("body", "expected", "params", "query"),
    [('{"hits": []}', {"hits": []}, {"limit": 100}, {"limit": "100"}),
     ('[{"paper": {"id": "2612.00001"}}]', [{"paper": {"id": "2612.00001"}}], None, {})],
)
def test_http_get_json_settings_and_payloads(http_probe, body, expected, params, query):
    """手寫 JSON 分別還原 dict/list；參數 100 轉查詢字串 '100'，None 無查詢；設定同 get_text。"""
    from sources.http import get_json

    calls, response = http_probe
    response["text"] = body
    if params is None:
        result = get_json("https://example.com/api")
    else:
        result = get_json("https://example.com/api", params=params)
    assert result == expected
    assert len(calls) == 1
    assert calls[0]["params"] == query
    _assert_http_settings(calls[0])


@pytest.mark.parametrize("status", [301, 404, 500])
@pytest.mark.parametrize("function_name", ["get_text", "get_json"])
def test_http_non_2xx_raises(http_probe, status, function_name):
    """301、404、500 都不在 [200,300)，兩個 HTTP 介面都應丟例外而不回傳內容。"""
    from sources import http

    calls, response = http_probe
    response.update(status=status, text="{}")
    with pytest.raises(Exception):
        getattr(http, function_name)("https://example.com/error")
    assert len(calls) == 1
