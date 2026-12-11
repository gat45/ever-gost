"""Public-source transport tests without contacting third-party websites."""
import hashlib
import unittest
from email.message import Message
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from evergost.sources import SourceClient, SourceError, _NoRedirect, discovery_urls, validate_url


URL = "https://arxiv.org/abs/2304.03442"


class Response:
    def __init__(self, body=b"synthetic", content_type="text/plain"):
        self.body = body
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.read_size = None

    def read(self, size):
        self.read_size = size
        return self.body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


class Opener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return self.response


class SourceTests(unittest.TestCase):
    def test_supported_urls_and_fragments(self):
        self.assertEqual(validate_url(URL + "#notes"), URL)
        for host in ("github.com", "api.github.com", "huggingface.co", "www.byhand.ai", "reddit.com"):
            self.assertEqual(validate_url("https://" + host), "https://" + host + "/")

    def test_local_credentials_unsafe_hosts_and_protocols_rejected(self):
        values = ("http://arxiv.org/x", "https://127.0.0.1/x", "https://localhost/x",
                  "https://arxiv.org.attacker.invalid/x", "https://example.com/x",
                  "file:///tmp/x", "https://name:password@arxiv.org/x",
                  "https://arxiv.org:8080/x", "https://arxiv.org/x\nHeader:value", "", None)
        for value in values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_url(value)

    def test_plaintext_hash_and_response_read_limit(self):
        response = Response(b"synthetic evidence")
        client = SourceClient(max_bytes=100, max_chars=50)
        client.opener = Opener(response)
        result = client.fetch(URL)
        self.assertEqual(result["sha256"], hashlib.sha256(response.body).hexdigest())
        self.assertEqual(result["text"], "synthetic evidence")
        self.assertEqual(result["status"], "retrieved_unverified")
        self.assertEqual(response.read_size, 101)
        request, timeout = client.opener.requests[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(timeout, client.timeout)
        self.assertFalse(any(key.lower() == "authorization" for key in request.headers))

    def test_html_script_style_and_noscript_excluded(self):
        html = (b"<h1>Title</h1><script>hidden script</script>"
                b"<style>hidden style</style><noscript>hidden fallback</noscript>"
                b"<p>Evidence &amp; limits</p>")
        client = SourceClient()
        client.opener = Opener(Response(html, "text/html"))
        result = client.fetch(URL)
        self.assertIn("Title", result["text"])
        self.assertIn("Evidence & limits", result["text"])
        self.assertNotIn("hidden", result["text"])

    def test_truncation_marked_and_hash_covers_raw_document(self):
        body = b"abcdefghijklmnopqrstuvwxyz"
        client = SourceClient(max_bytes=100, max_chars=10)
        client.opener = Opener(Response(body))
        result = client.fetch(URL)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["text"], "abcdefghij")
        self.assertEqual(result["sha256"], hashlib.sha256(body).hexdigest())

    def test_oversize_empty_or_binary_rejected(self):
        for response in (Response(b"x" * 101), Response(b"   "), Response(b"%PDF", "application/pdf")):
            client = SourceClient(max_bytes=100, max_chars=50)
            client.opener = Opener(response)
            with self.subTest(response=response), self.assertRaises(SourceError):
                client.fetch(URL)

    def test_http_timeout_connection_and_redirect_fail_closed(self):
        for error in (HTTPError(URL, 403, "Forbidden", {}, None),
                      HTTPError(URL, 302, "Redirect", {"Location": "https://localhost/"}, None),
                      URLError("synthetic connection failure"), TimeoutError()):
            client = SourceClient()
            client.opener = Opener(error=error)
            with self.subTest(error=error), self.assertRaises(SourceError):
                client.fetch(URL)
        self.assertIsNone(_NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://localhost/"))

    def test_numeric_limits_reject_invalid_bounds(self):
        for kwargs in ({"timeout": 0}, {"timeout": 121}, {"max_bytes": 0},
                       {"max_bytes": 10_000_001}, {"max_chars": 0},
                       {"max_bytes": 100, "max_chars": 101}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SourceClient(**kwargs)

    def test_discovery_encodes_query_and_deduplicates_providers(self):
        urls = discovery_urls("memory & feedback", ["github", "arxiv", "github", "huggingface"])
        self.assertEqual(len(urls), 3)
        self.assertEqual(parse_qs(urlsplit(urls[0]).query)["q"], ["memory & feedback"])
        self.assertEqual(parse_qs(urlsplit(urls[1]).query)["search_query"], ["all:memory & feedback"])
        for kwargs in ({"query": ""}, {"query": "x" * 1001}, {"query": "ok", "providers": "github"},
                       {"query": "ok", "providers": ["unknown"]}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                discovery_urls(**kwargs)


if __name__ == "__main__":
    unittest.main()
