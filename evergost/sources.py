"""Bounded, read-only retrieval from explicitly supported public sources."""

import hashlib
import json
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class SourceError(RuntimeError):
    pass


HOSTS = frozenset({
    "github.com", "api.github.com", "raw.githubusercontent.com", "arxiv.org",
    "export.arxiv.org", "huggingface.co", "www.byhand.ai", "byhand.ai",
    "www.reddit.com", "reddit.com",
})


def validate_url(url):
    if not isinstance(url, str) or not url.strip() or any(ord(c) < 33 for c in url):
        raise ValueError("Source URL must be a non-empty HTTPS URL without whitespace")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Invalid source URL") from exc
    if (parts.scheme != "https" or parts.hostname not in HOSTS or
            port not in (None, 443) or parts.username is not None or parts.password is not None):
        raise ValueError("Source must use HTTPS on a supported public host")
    return urlunsplit(("https", parts.netloc, parts.path or "/", parts.query, ""))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif not self.skip and tag == "a" and len(self.links) < 128:
            href = dict(attrs).get("href")
            if isinstance(href, str) and len(href) <= 1600:
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


class SourceClient:
    """No credentials, proxies, redirects, file access or model-selected tools."""

    def __init__(self, timeout=15, max_bytes=1_000_000, max_chars=24_000):
        if not 0 < timeout <= 120 or not 1 <= max_bytes <= 10_000_000 or not 1 <= max_chars <= max_bytes:
            raise ValueError("Invalid source limits")
        self.timeout, self.max_bytes, self.max_chars = timeout, max_bytes, max_chars
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def fetch(self, url):
        url = validate_url(url)
        req = Request(url, headers={"User-Agent": "Ever-Gost/0.2 (personal research)",
                                   "Accept": "application/json, application/atom+xml, text/html, text/plain",
                                   "Accept-Encoding": "identity"})
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                content_type = response.headers.get_content_type()
                if not (content_type.startswith("text/") or content_type in
                        ("application/json", "application/atom+xml", "application/xml")):
                    raise SourceError("Source is not a supported text document")
                raw = response.read(self.max_bytes + 1)
        except HTTPError as exc:
            raise SourceError(f"Source returned HTTP {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise SourceError("Source could not be retrieved") from exc
        if len(raw) > self.max_bytes:
            raise SourceError("Source exceeds the byte limit")
        text = raw.decode("utf-8", errors="replace")
        links = []
        if content_type == "text/html":
            parser = _PlainText()
            parser.feed(text)
            text = "\n".join(parser.parts)
            links = parser.links
        if not text.strip():
            raise SourceError("Source is empty")
        return {"url": url, "sha256": hashlib.sha256(raw).hexdigest(),
                "text": text[:self.max_chars], "truncated": len(text) > self.max_chars,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "status": "retrieved_unverified", "content_type": content_type, "links": links}


def discovery_urls(query, providers=("arxiv", "github", "huggingface")):
    """Return reproducible search requests; search results remain unverified."""
    if not isinstance(query, str) or not query.strip() or len(query) > 1000:
        raise ValueError("Search query must contain 1 to 1000 characters")
    templates = {
        "arxiv": "https://export.arxiv.org/api/query?" + urlencode({"search_query": "all:" + query, "max_results": 5}),
        "github": "https://api.github.com/search/repositories?" + urlencode({"q": query, "per_page": 5}),
        "huggingface": "https://huggingface.co/api/models?" + urlencode({"search": query, "limit": 5}),
    }
    if isinstance(providers, str) or any(p not in templates for p in providers):
        raise ValueError("Discovery supports arxiv, github and huggingface")
    return [templates[p] for p in dict.fromkeys(providers)]
