"""Read-only, bounded follow-up of public references found in retrieved sources.

This is evidence-linked document exploration, not a general browsing/action tool.
No new model-generated search query or personal memory is sent to a provider.
"""
import re
from urllib.parse import urljoin, urlsplit

from .sources import validate_url

MAX_ROUNDS = 2
MAX_PER_ROUND = 2
MAX_TOTAL = 8
MAX_CANDIDATES = 24
_URL = re.compile(r"""https?://[^\s<>"'\\]+""")


def public_reference(value, origin):
    """Recognize ordinary public document links, excluding queries and actions."""
    if not isinstance(value, str) or not 1 <= len(value) <= 1600:
        return None
    try:
        full = urljoin(origin, value.strip())
        parts = urlsplit(full)
        if parts.scheme == "http" and parts.hostname == "arxiv.org":
            full = "https:" + full[5:]
        url = validate_url(full)
        parts = urlsplit(url)
        path = parts.path
        if parts.query or any(s in (".", "..") for s in path.split("/")):
            return None
        host = parts.hostname
        if host == "github.com":
            pattern = r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/(?:blob|tree)/[A-Za-z0-9_./-]+|/(?:issues|pull)/[0-9]+)?/?"
        elif host == "arxiv.org":
            pattern = r"/(?:abs|html)/[A-Za-z0-9./-]+"
        elif host == "huggingface.co":
            pattern = r"/(?:papers/[A-Za-z0-9.-]+|(?:datasets/)?[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/(?:blob|tree)/[A-Za-z0-9_./-]+)?)/?"
        elif host in ("reddit.com", "www.reddit.com"):
            pattern = r"/r/[A-Za-z0-9_]+/comments/[A-Za-z0-9]+(?:/[A-Za-z0-9_-]+)?/?"
        elif host in ("byhand.ai", "www.byhand.ai"):
            pattern = r"/(?:blog|articles|posts)/[A-Za-z0-9_/-]+/?"
        else:
            return None
        return url if re.fullmatch(pattern, path) else None
    except (ValueError, UnicodeError):
        return None


def candidates(sources, attempted):
    """Return exact link/source pairs, with a fixed maximum candidate count."""
    seen = set(attempted)
    output = []
    for source in sources:
        origin = source["url"]
        raw_links = source.get("links", [])
        if not isinstance(raw_links, list):
            raw_links = []
        raw_links = raw_links[:128] + [m.group().rstrip(".,;:)]}") for m in _URL.finditer(source.get("text", "")[:24000])]
        for value in raw_links:
            url = public_reference(value, origin)
            if url is not None and url not in seen:
                seen.add(url)
                output.append({"url": url, "found_in": origin})
                if len(output) >= MAX_CANDIDATES:
                    return output
    return output


def validate_selection(result, available, remaining):
    urls = result.get("followup_urls", [])
    if not isinstance(urls, list) or len(urls) > min(MAX_PER_ROUND, remaining):
        raise ValueError("Invalid follow-up URL count")
    if any(not isinstance(u, str) for u in urls) or len(set(urls)) != len(urls):
        raise ValueError("Follow-up URLs must be unique strings")
    permitted = {item["url"] for item in available}
    if not set(urls) <= permitted:
        raise ValueError("Follow-up URL was not discovered in retrieved public evidence")
    return urls
