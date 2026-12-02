"""Tools the agent can call, plus the ToolBox that validates/dispatches them.

Every tool:
  * declares `required` / `params` so bad LLM-generated args are caught before running,
  * raises ToolError (with a `kind` and a `transient` flag) instead of leaking raw exceptions,
  * has a `check()` that validates the *result* (empty / malformed responses count as failures).
"""
from __future__ import annotations

import ast
import ipaddress
import math
import operator
import re
import socket
import urllib.parse
from html import unescape
from html.parser import HTMLParser

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; CompetitiveAgent/1.0; +research-demo)"}


class ToolError(Exception):
    """kind: timeout | network | bad_response | empty | invalid_args | blocked | not_found | unknown_tool"""

    def __init__(self, message: str, kind: str = "error", transient: bool = False):
        super().__init__(message)
        self.kind = kind
        self.transient = transient


class Tool:
    name = ""
    description = ""
    required: tuple[str, ...] = ()
    params: tuple[str, ...] = ()

    def run(self, **kwargs) -> dict:  # pragma: no cover - interface
        raise NotImplementedError

    def check(self, result: dict) -> None:
        """Raise ToolError if the result is unusable."""


# --------------------------------------------------------------------------- calculator
_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ToolError("exponent too large", "invalid_args")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ToolError("unsupported expression (only numbers and + - * / % ** are allowed)", "invalid_args")


class Calculator(Tool):
    name = "calculator"
    description = "Evaluate an arithmetic expression, e.g. '(38*1000000)/(4.2*1000000)'. Numbers and + - * / % ** only."
    required = ("expression",)
    params = ("expression",)

    def run(self, expression: str) -> dict:
        cleaned = str(expression).replace(",", "").replace("$", "").strip()
        try:
            value = _eval(ast.parse(cleaned, mode="eval"))
        except ZeroDivisionError:
            raise ToolError("division by zero", "invalid_args")
        except SyntaxError:
            raise ToolError(f"cannot parse expression: {expression!r}", "invalid_args")
        except OverflowError:
            raise ToolError("numeric overflow", "invalid_args")
        return {"expression": cleaned, "value": value}

    def check(self, result: dict) -> None:
        v = result.get("value")
        if not isinstance(v, (int, float)) or isinstance(v, bool) or math.isnan(v) or math.isinf(v):
            raise ToolError("calculator produced a non-finite value", "bad_response")


# --------------------------------------------------------------------------- web search
_A_RESULT = re.compile(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_A_SNIPPET = re.compile(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', re.S)
_TAG = re.compile(r"<[^>]+>")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(_TAG.sub("", s))).strip()


def parse_ddg(html: str) -> list[dict]:
    """Parse DuckDuckGo's HTML endpoint. Redirect links (//duckduckgo.com/l/?uddg=...) are unwrapped."""
    links = _A_RESULT.findall(html)
    snippets = _A_SNIPPET.findall(html)
    out = []
    for i, (href, title) in enumerate(links):
        if href.startswith("//"):
            href = "https:" + href
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        if "uddg" in q:
            href = q["uddg"][0]
        if not href.startswith("http"):
            continue
        out.append({"title": _clean(title), "url": href, "snippet": _clean(snippets[i]) if i < len(snippets) else ""})
    return out


class WebSearch(Tool):
    name = "web_search"
    description = "Search the web. Returns up to 5 results with title, url, snippet."
    required = ("query",)
    params = ("query", "max_results")

    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout

    def run(self, query: str, max_results: int = 5) -> dict:
        engine, note = "duckduckgo", ""
        try:
            r = requests.get("https://html.duckduckgo.com/html/", params={"q": query}, headers=UA, timeout=self.timeout)
            r.raise_for_status()
            results = parse_ddg(r.text)[:max_results]
            if not results:  # DDG often serves a bot-check page: fall back to Wikipedia's search API
                note = f"duckduckgo returned no parseable results (HTTP {r.status_code}, {len(r.text)} bytes)"
                engine, results = "wikipedia", self._wikipedia(query, max_results)
        except requests.Timeout:
            raise ToolError("search request timed out", "timeout", transient=True)
        except requests.RequestException as e:
            raise ToolError(f"search request failed: {e}", "network", transient=True)
        return {"query": query, "results": results, "engine": engine, "note": note}

    @staticmethod
    def shorten(query: str, keep: int = 3) -> str:
        """Wikipedia's search is keyword-AND: long queries match nothing. Keep only the first few
        'content' words (drops years and generic filler)."""
        filler = {"vs", "versus", "and", "the", "of", "for", "in", "on", "a", "an", "to", "with", "competitors",
                  "competitive", "landscape", "overview", "alternatives", "market", "share", "company", "analysis"}
        words = [w for w in re.findall(r"[A-Za-z0-9][\w\-']*", query)
                 if w.lower() not in filler and not re.fullmatch(r"(19|20)\d\d", w)]
        return " ".join(words[:keep])

    def _wikipedia(self, query: str, n: int) -> list[dict]:
        seen: dict[str, dict] = {}
        for q in dict.fromkeys([query, self.shorten(query, 4), self.shorten(query, 2)]):  # long -> short, de-duplicated
            if not q or len(seen) >= min(3, n):
                continue
            r = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": n},
                headers=UA, timeout=self.timeout,
            )
            r.raise_for_status()
            for h in r.json().get("query", {}).get("search", []):
                url = f"https://en.wikipedia.org/?curid={h['pageid']}"
                seen.setdefault(url, {"title": h["title"], "url": url, "snippet": _clean(h.get("snippet", ""))})
        return list(seen.values())[:n]

    def check(self, result: dict) -> None:
        res = result.get("results")
        if not isinstance(res, list):
            raise ToolError("malformed search response (results is not a list)", "bad_response")
        if not res:
            raise ToolError("search returned no results", "empty")
        for item in res:
            if not isinstance(item, dict) or not str(item.get("url", "")).startswith("http"):
                raise ToolError("malformed search response (bad result item)", "bad_response")


# --------------------------------------------------------------------------- page fetch
class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in self.SKIP:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip and data.strip():
            self.parts.append(data.strip())


def html_to_text(html: str) -> tuple[str, str]:
    p = _TextExtractor()
    p.feed(html)
    return p.title.strip(), re.sub(r"\s+", " ", " ".join(p.parts)).strip()


def assert_public_url(url: str) -> None:
    """SSRF guard: http(s) only, and the host must not resolve to a private/loopback address."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ToolError(f"invalid URL: {url!r}", "invalid_args")
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except socket.gaierror:
        raise ToolError(f"DNS lookup failed for {p.hostname}", "network", transient=True)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ToolError(f"refusing to fetch non-public address {ip}", "blocked")


class FetchPage(Tool):
    name = "fetch_page"
    description = "Download a web page and return its readable text (truncated)."
    required = ("url",)
    params = ("url",)

    def __init__(self, timeout: float = 10.0, char_limit: int = 6000):
        self.timeout = timeout
        self.char_limit = char_limit

    def run(self, url: str) -> dict:
        assert_public_url(url)
        try:
            r = requests.get(url, headers=UA, timeout=self.timeout)
            if r.status_code == 404:
                raise ToolError("HTTP 404", "not_found")
            if r.status_code >= 500 or r.status_code == 429:
                raise ToolError(f"HTTP {r.status_code}", "network", transient=True)
            r.raise_for_status()
        except requests.Timeout:
            raise ToolError("page request timed out", "timeout", transient=True)
        except requests.RequestException as e:
            raise ToolError(f"page request failed: {e}", "network", transient=True)
        title, text = html_to_text(r.text)
        return {"url": url, "title": title or url, "text": text[: self.char_limit]}

    def check(self, result: dict) -> None:
        if len(result.get("text", "")) < 200:
            raise ToolError("page has too little readable text", "empty")


# --------------------------------------------------------------------------- toolbox
class ToolBox:
    def __init__(self, tools: list[Tool]):
        self.tools = {t.name: t for t in tools}

    def describe(self) -> list[dict]:
        return [{"name": t.name, "description": t.description, "args": list(t.params), "required": list(t.required)}
                for t in self.tools.values()]

    def call(self, name: str, args: dict) -> dict:
        tool = self.tools.get(name)
        if tool is None:
            raise ToolError(f"unknown tool {name!r}", "unknown_tool")
        missing = [a for a in tool.required if args.get(a) in (None, "")]
        if missing:
            raise ToolError(f"missing required args: {missing}", "invalid_args")
        result = tool.run(**{k: v for k, v in args.items() if k in tool.params})  # drop hallucinated extra args
        tool.check(result)
        return result


class FaultyToolBox:
    """Wraps a ToolBox and deliberately injects failures, to demonstrate recovery on demand.

    modes (comma-separated):
      timeout       first fetch_page call raises a transient timeout           -> recovered by retry/backoff
      empty_page    first call to the 2nd distinct URL returns an empty page   -> recovered by switching URL
      bad_response  first web_search returns a garbled payload                 -> recovered by reformulating the query
      permanent     every fetch_page call fails with a network error           -> exercises circuit breaker + degraded report
    """

    MODES = {"timeout", "empty_page", "bad_response", "permanent"}

    def __init__(self, inner: ToolBox, modes: str):
        self.inner = inner
        self.modes = {m.strip() for m in modes.split(",") if m.strip() and m.strip() != "none"}
        unknown = self.modes - self.MODES
        if unknown:
            raise ValueError(f"unknown failure mode(s): {sorted(unknown)}; choose from {sorted(self.MODES)}")
        self.tools = inner.tools
        self._seen_urls: list[str] = []
        self._fired: set[str] = set()

    def describe(self):
        return self.inner.describe()

    def call(self, name: str, args: dict) -> dict:
        if name == "fetch_page":
            url = args.get("url")
            if url not in self._seen_urls:
                self._seen_urls.append(url)
            idx = self._seen_urls.index(url)
            if "permanent" in self.modes:
                raise ToolError("[injected] connection refused", "network", transient=True)
            if "timeout" in self.modes and idx == 0 and "timeout" not in self._fired:
                self._fired.add("timeout")
                raise ToolError("[injected] page request timed out", "timeout", transient=True)
            if "empty_page" in self.modes and idx == 1 and "empty_page" not in self._fired:
                self._fired.add("empty_page")
                self.tools[name].check({"url": url, "title": "", "text": ""})  # raises 'empty'
        if name == "web_search" and "bad_response" in self.modes and "bad_response" not in self._fired:
            self._fired.add("bad_response")
            self.tools[name].check({"query": args.get("query"), "results": "<<garbled>>"})  # raises 'bad_response'
        return self.inner.call(name, args)
