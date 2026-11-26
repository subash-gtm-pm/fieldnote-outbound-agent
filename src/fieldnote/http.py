"""HTTP access with a fixture transport, a disk cache, and a rate limiter.

Mock mode never opens a socket. The fixture transport serves recorded API payloads
so the parsers that run in the demo are the same parsers that run live.
"""

import base64
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from fieldnote.compliance import ComplianceError, assert_public_dns, validate_public_https_url
from fieldnote.config import Settings
from fieldnote.redact import safe_url


class FetchError(Exception):
    def __init__(self, status: int, url: str):
        super().__init__(f"fetch failed status={status} url={url}")
        self.status = status
        self.url = url


@dataclass
class HttpResult:
    status: int
    url: str
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)


class Fetcher(Protocol):
    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        bucket: str = "default",
    ) -> HttpResult: ...

    def post(
        self,
        url: str,
        *,
        json_body: dict[str, object],
        headers: dict[str, str] | None = None,
        bucket: str = "default",
    ) -> HttpResult: ...


class RateLimiter:
    def __init__(self, intervals: dict[str, float], sleeper: object = time.sleep) -> None:
        self.intervals = intervals
        self.sleeper = sleeper
        self._last: dict[str, float] = {}

    def acquire(self, bucket: str) -> float:
        interval = self.intervals.get(bucket, 0.0)
        waited = 0.0
        now = time.monotonic()
        previous = self._last.get(bucket)
        if previous is not None and interval > 0:
            elapsed = now - previous
            if elapsed < interval:
                waited = interval - elapsed
                self.sleeper(waited)
        self._last[bucket] = time.monotonic()
        return waited


class FileCache:
    def __init__(self, root: object, ttl_seconds: int) -> None:
        from pathlib import Path

        self.root = Path(str(root))
        self.ttl_seconds = ttl_seconds

    def get(self, key: str) -> HttpResult | None:
        path = self._path(key)
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        age = time.time() - float(payload["saved_at"])
        if age > self.ttl_seconds:
            path.unlink(missing_ok=True)
            return None
        return HttpResult(
            status=int(payload["status"]),
            url=str(payload["url"]),
            body=base64.b64decode(payload["body_b64"]),
            headers={str(k): str(v) for k, v in payload.get("headers", {}).items()},
        )

    def set(self, key: str, result: HttpResult) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = {
            "saved_at": time.time(),
            "status": result.status,
            "url": safe_url(result.url),
            "body_b64": base64.b64encode(result.body).decode("ascii"),
            "headers": result.headers,
        }
        self._path(key).write_text(json.dumps(payload), encoding="utf-8")

    def _path(self, key: str):
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.root / f"{digest}.json"


class FixtureFetcher:
    """Serve `fixtures/routes.json` and turn readable README fixtures into GitHub's shape."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        routes_path = settings.fixtures_dir / "routes.json"
        self.routes: dict[str, str] = json.loads(routes_path.read_text(encoding="utf-8"))

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        bucket: str = "default",
    ) -> HttpResult:
        del headers, bucket
        return self._load(url)

    def post(
        self,
        url: str,
        *,
        json_body: dict[str, object],
        headers: dict[str, str] | None = None,
        bucket: str = "default",
    ) -> HttpResult:
        del json_body, headers, bucket
        return self._load(url)

    def _load(self, url: str) -> HttpResult:
        relative = self.routes.get(url)
        if relative is None:
            return HttpResult(status=404, url=safe_url(url), body=b"")
        path = self.settings.fixtures_dir / relative
        if not path.exists():
            return HttpResult(status=404, url=safe_url(url), body=b"")
        body = path.read_bytes()
        if path.suffix == ".json":
            body = _materialize_github_readme(body)
        return HttpResult(status=200, url=safe_url(url), body=body)


def _materialize_github_readme(body: bytes) -> bytes:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body
    if not isinstance(data, dict) or "content_text" not in data:
        return body
    text = str(data["content_text"])
    payload = {
        "name": "README.md",
        "encoding": "base64",
        "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
        "html_url": data.get("html_url"),
    }
    return json.dumps(payload).encode("utf-8")


class LiveFetcher:
    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
        sleeper: object = time.sleep,
        dns_check: object = assert_public_dns,
    ) -> None:
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.http_timeout_seconds)
        self.cache = FileCache(settings.cache_dir, settings.cache_ttl_seconds)
        self.limiter = RateLimiter(
            {
                "github": settings.github_min_interval_seconds,
                "apollo": settings.apollo_min_interval_seconds,
                "youtube": settings.youtube_min_interval_seconds,
                "podcast": settings.podcast_min_interval_seconds,
                "robots": 0.0,
                "default": 0.0,
            },
            sleeper=sleeper,
        )
        self.dns_check = dns_check

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        bucket: str = "default",
    ) -> HttpResult:
        self._guard(url)
        cached = self.cache.get(self._cache_key("GET", url))
        if cached is not None:
            return cached
        self.limiter.acquire(bucket)
        try:
            response = self.client.get(url, headers=headers or {})
        except httpx.HTTPError as exc:
            raise FetchError(0, safe_url(url)) from exc
        result = self._result(url, response)
        if response.status_code == 200:
            self.cache.set(self._cache_key("GET", url), result)
        return result

    def post(
        self,
        url: str,
        *,
        json_body: dict[str, object],
        headers: dict[str, str] | None = None,
        bucket: str = "default",
    ) -> HttpResult:
        self._guard(url)
        self.limiter.acquire(bucket)
        try:
            response = self.client.post(url, json=json_body, headers=headers or {})
        except httpx.HTTPError as exc:
            raise FetchError(0, safe_url(url)) from exc
        return self._result(url, response)

    def _guard(self, url: str) -> None:
        validate_public_https_url(url)
        host = httpx.URL(url).host
        if host:
            self.dns_check(host)

    @staticmethod
    def _cache_key(method: str, url: str) -> str:
        return f"{method} {safe_url(url)}"

    @staticmethod
    def _result(url: str, response: httpx.Response) -> HttpResult:
        kept = {}
        for key, value in response.headers.items():
            if key.lower() in {"etag", "retry-after", "content-type"}:
                kept[key.lower()] = value
        return HttpResult(
            status=response.status_code,
            url=safe_url(url),
            body=response.content,
            headers=kept,
        )


def make_fetcher(settings: Settings) -> Fetcher:
    if settings.data_mode == "mock":
        return FixtureFetcher(settings)
    if settings.data_mode != "live":
        raise ComplianceError(f"unknown FIELDNOTE_DATA_MODE {settings.data_mode}")
    return LiveFetcher(settings)
