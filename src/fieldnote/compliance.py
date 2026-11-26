"""Rules for what Fieldnote is willing to fetch.

Official APIs are allowed. Arbitrary web pages are allowed only over HTTPS, on a
public host, after robots.txt says the user agent may fetch that URL. LinkedIn
and other logged-in social networks are refused outright: their terms do not
allow this kind of collection, and a public page there is still not "public data"
for an outbound agent.
"""

import ipaddress
import socket
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

API_HOSTS = frozenset(
    {
        "api.github.com",
        "api.apollo.io",
        "www.googleapis.com",
    }
)

BLOCKED_HOST_SUFFIXES = (
    "linkedin.com",
    "facebook.com",
    "fb.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "snapchat.com",
)


class ComplianceError(Exception):
    pass


def validate_public_https_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ComplianceError("only https URLs are fetched")
    if parsed.username or parsed.password:
        raise ComplianceError("URLs must not carry credentials")
    host = parsed.hostname or ""
    if not host:
        raise ComplianceError("URL is missing a host")
    if parsed.port not in (None, 443):
        raise ComplianceError("only port 443 is fetched")
    lowered = host.casefold().rstrip(".")
    if lowered in {"localhost"} or lowered.endswith(".local") or lowered.endswith(".internal"):
        raise ComplianceError(f"refusing local host {host}")
    for suffix in BLOCKED_HOST_SUFFIXES:
        if lowered == suffix or lowered.endswith("." + suffix):
            raise ComplianceError(f"refusing host {host}; use official APIs and public feeds only")
    try:
        ip = ipaddress.ip_address(lowered)
    except ValueError:
        ip = None
    if ip is not None and not _is_public(ip):
        raise ComplianceError(f"refusing non-public address {host}")


def assert_public_dns(host: str) -> None:
    """Fail closed if a live hostname resolves to a non-public address."""
    try:
        infos = socket.getaddrinfo(host, 443)
    except socket.gaierror as exc:
        raise ComplianceError(f"dns lookup failed for {host}") from exc
    if not infos:
        raise ComplianceError(f"dns lookup returned no addresses for {host}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not _is_public(ip):
            raise ComplianceError(f"refusing non-public address for {host}")


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def robots_allowed(
    url: str,
    fetcher: object,
    user_agent: str,
    *,
    allow_if_missing: bool,
) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if host in API_HOSTS:
        return True
    robots_url = f"https://{host}/robots.txt"
    if url.split("?", 1)[0] == robots_url:
        return True
    get = fetcher.get
    result = get(robots_url, headers={"User-Agent": user_agent}, bucket="robots")
    if result.status == 404:
        return allow_if_missing
    if result.status != 200:
        return False
    parser = RobotFileParser()
    parser.parse(result.body.decode("utf-8", errors="replace").splitlines())
    return bool(parser.can_fetch(user_agent, url))
