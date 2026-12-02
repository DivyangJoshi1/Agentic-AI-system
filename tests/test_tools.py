import pytest
import requests

from agent import tools
from agent.tools import Calculator, FaultyToolBox, FetchPage, ToolBox, ToolError, WebSearch, assert_public_url, html_to_text, parse_ddg


# ---- calculator -----------------------------------------------------------------------------
def test_calculator_basic_and_commas():
    assert Calculator().run("(38*1,000,000)/(4.2*1000000)")["value"] == pytest.approx(9.0476, rel=1e-3)


@pytest.mark.parametrize("expr", ["__import__('os').system('echo hi')", "open('x')", "1+", "2**1000", "abs(-1)", "True+1"])
def test_calculator_rejects_unsafe_or_invalid(expr):
    with pytest.raises(ToolError) as e:
        Calculator().run(expr)
    assert e.value.kind == "invalid_args"


def test_calculator_div_zero():
    with pytest.raises(ToolError, match="division by zero"):
        Calculator().run("1/0")


# ---- search parsing / error mapping -------------------------------------------------------------
DDG_HTML = '''
<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Facme.test%2Fabout&rut=x">Acme &amp; Co</a>
<a class="result__snippet" href="x">Acme makes <b>anvils</b>.</a></div>
<div class="result"><a class="result__a" href="https://other.test/">Other</a></div>'''


def test_parse_ddg_unwraps_redirects_and_cleans_html():
    res = parse_ddg(DDG_HTML)
    assert res[0] == {"title": "Acme & Co", "url": "https://acme.test/about", "snippet": "Acme makes anvils."}
    assert res[1]["url"] == "https://other.test/" and res[1]["snippet"] == ""


class _Resp:
    def __init__(self, text="", status=200, js=None):
        self.text, self.status_code, self._js = text, status, js

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self._js


def test_search_timeout_is_transient(monkeypatch):
    def boom(*a, **k):
        raise requests.Timeout()
    monkeypatch.setattr(tools.requests, "get", boom)
    with pytest.raises(ToolError) as e:
        WebSearch().run("x")
    assert e.value.kind == "timeout" and e.value.transient


def test_search_falls_back_to_wikipedia(monkeypatch):
    def fake(url, **k):
        if "duckduckgo" in url:
            return _Resp("<html>captcha</html>")
        return _Resp(js={"query": {"search": [{"title": "Acme", "pageid": 7, "snippet": "an <b>acme</b>"}]}})
    monkeypatch.setattr(tools.requests, "get", fake)
    r = WebSearch().run("acme")
    assert r["results"][0]["url"].endswith("curid=7")


def test_search_check_flags_garbled_and_empty():
    s = WebSearch()
    with pytest.raises(ToolError) as e:
        s.check({"results": "<<garbled>>"})
    assert e.value.kind == "bad_response"
    with pytest.raises(ToolError) as e:
        s.check({"results": []})
    assert e.value.kind == "empty"


# ---- fetch ---------------------------------------------------------------------------------------
def test_html_to_text_strips_scripts_and_nav():
    title, text = html_to_text("<html><head><title>T</title></head><body><nav>menu</nav><script>x()</script><p>Hello</p><p>world</p></body></html>")
    assert title == "T" and text == "Hello world"


@pytest.mark.parametrize("url", ["http://127.0.0.1/admin", "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data", "http://[::1]/"])
def test_ssrf_guard_blocks_private_addresses(url):
    with pytest.raises(ToolError) as e:
        assert_public_url(url)
    assert e.value.kind == "blocked"


def test_fetch_rejects_non_http_scheme():
    with pytest.raises(ToolError) as e:
        assert_public_url("file:///etc/passwd")
    assert e.value.kind == "invalid_args"


def test_fetch_check_flags_thin_pages():
    with pytest.raises(ToolError) as e:
        FetchPage().check({"text": "short"})
    assert e.value.kind == "empty"


# ---- toolbox / fault injection ---------------------------------------------------------------------
def test_toolbox_validates_args_and_drops_extras():
    tb = ToolBox([Calculator()])
    with pytest.raises(ToolError) as e:
        tb.call("calculator", {})
    assert e.value.kind == "invalid_args"
    assert tb.call("calculator", {"expression": "2+2", "bogus": 1})["value"] == 4
    with pytest.raises(ToolError) as e:
        tb.call("nope", {})
    assert e.value.kind == "unknown_tool"


def test_faulty_toolbox_rejects_unknown_mode():
    with pytest.raises(ValueError):
        FaultyToolBox(ToolBox([Calculator()]), "explode")


# ---- search quality: query shortening / engine reporting ------------------------------------------------
def test_shorten_drops_years_and_filler():
    assert WebSearch.shorten("Samsung Electronics competitive landscape market share 2025 2026", 4) == "Samsung Electronics"
    assert WebSearch.shorten("Samsung vs Apple TSMC SK Hynix market share smartphones", 3) == "Samsung Apple TSMC"


def test_wikipedia_fallback_retries_with_shorter_queries(monkeypatch):
    asked = []

    def fake(url, params=None, **k):
        if "duckduckgo" in url:
            return _Resp("<html>bot check</html>")
        asked.append(params["srsearch"])
        hits = [{"title": f"P{i}", "pageid": i, "snippet": "s"} for i in range(1, 4)] if len(params["srsearch"].split()) <= 2 else []
        return _Resp(js={"query": {"search": hits}})
    monkeypatch.setattr(tools.requests, "get", fake)
    res = WebSearch().run("Samsung Electronics competitive landscape market share 2025 2026")
    assert res["engine"] == "wikipedia" and len(res["results"]) == 3 and "no parseable results" in res["note"]
    assert asked[0].startswith("Samsung Electronics competitive") and asked[-1] == "Samsung Electronics"


def test_ddg_success_reports_engine(monkeypatch):
    monkeypatch.setattr(tools.requests, "get", lambda *a, **k: _Resp(DDG_HTML))
    assert WebSearch().run("acme")["engine"] == "duckduckgo"
