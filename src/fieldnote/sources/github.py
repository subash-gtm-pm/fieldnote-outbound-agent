"""GitHub REST API client.

Uses the official API only. HTML pages on github.com are not scraped. Unauthenticated
callers are limited to the public rate limit; a token raises that ceiling and is sent
as a bearer header, never in the URL.
"""

import base64
from typing import Any
from urllib.parse import quote

from fieldnote.config import Settings
from fieldnote.http import Fetcher, FetchError
from fieldnote.models import EvidenceItem
from fieldnote.sources.common import assign_timestamp, loads_json

GITHUB_ACCEPT = "application/vnd.github+json"
GITHUB_API_VERSION = "2022-11-28"


def user_url(login: str) -> str:
    return f"https://api.github.com/users/{quote(login)}"


def repos_url(login: str) -> str:
    return f"https://api.github.com/users/{quote(login)}/repos?per_page=5&sort=pushed&type=owner"


def readme_url(owner: str, repo: str) -> str:
    return f"https://api.github.com/repos/{quote(owner)}/{quote(repo)}/readme"


def commits_url(owner: str, repo: str) -> str:
    return f"https://api.github.com/repos/{quote(owner)}/{quote(repo)}/commits?per_page=5"


def github_headers(settings: Settings) -> dict[str, str]:
    headers = {
        "Accept": GITHUB_ACCEPT,
        "User-Agent": settings.user_agent,
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


def gather_github(
    login: str | None,
    fetcher: Fetcher,
    settings: Settings,
) -> tuple[list[EvidenceItem], list[str]]:
    if not login:
        return [], []
    headers = github_headers(settings)
    flags: list[str] = []
    try:
        user_result = fetcher.get(user_url(login), headers=headers, bucket="github")
    except FetchError:
        return [], ["github_unavailable"]
    if user_result.status == 404:
        return [], ["github_not_found"]
    if user_result.status in {403, 429}:
        return [], ["github_rate_limited"]
    if user_result.status != 200:
        return [], [f"github_error_{user_result.status}"]
    user = loads_json(user_result.body)
    if not isinstance(user, dict):
        return [], ["github_bad_payload"]

    evidence: list[EvidenceItem] = []
    bio = str(user.get("bio") or "").strip()
    profile_url = str(user.get("html_url") or f"https://github.com/{login}")
    if bio:
        evidence.append(
            _item(
                source_type="github_profile",
                url=profile_url,
                title=f"GitHub profile {login}",
                excerpt=bio,
                metadata={"login": login},
            )
        )

    try:
        repos_result = fetcher.get(repos_url(login), headers=headers, bucket="github")
    except FetchError:
        flags.append("github_repos_unavailable")
        return evidence, flags
    if repos_result.status != 200:
        flags.append("github_repos_unavailable")
        return evidence, flags
    repos = loads_json(repos_result.body)
    if not isinstance(repos, list):
        flags.append("github_bad_payload")
        return evidence, flags

    for repo in repos[:5]:
        if not isinstance(repo, dict):
            continue
        name = str(repo.get("name") or "")
        if not name:
            continue
        description = str(repo.get("description") or "").strip()
        repo_html = str(repo.get("html_url") or f"https://github.com/{login}/{name}")
        if description:
            evidence.append(
                _item(
                    source_type="github_repo",
                    url=repo_html,
                    title=f"{name} description",
                    excerpt=description,
                    metadata={"repo": name, "login": login},
                )
            )
        evidence.extend(_readme(fetcher, settings, login, name, repo_html, flags))
        evidence.extend(_commits(fetcher, settings, login, name, flags))
    return evidence, flags


def _readme(
    fetcher: Fetcher,
    settings: Settings,
    owner: str,
    repo: str,
    repo_html: str,
    flags: list[str],
) -> list[EvidenceItem]:
    try:
        result = fetcher.get(
            readme_url(owner, repo),
            headers=github_headers(settings),
            bucket="github",
        )
    except FetchError:
        flags.append("github_readme_unavailable")
        return []
    if result.status == 404:
        return []
    if result.status != 200:
        flags.append(f"github_readme_error_{result.status}")
        return []
    payload = loads_json(result.body)
    if not isinstance(payload, dict):
        return []
    text = _decode_readme(payload)
    if not text.strip():
        return []
    url = str(payload.get("html_url") or f"{repo_html}#readme")
    return [
        _item(
            source_type="github_readme",
            url=url,
            title=f"{repo} README",
            excerpt=text[:4000],
            metadata={"repo": repo, "login": owner},
        )
    ]


def _commits(
    fetcher: Fetcher,
    settings: Settings,
    owner: str,
    repo: str,
    flags: list[str],
) -> list[EvidenceItem]:
    try:
        result = fetcher.get(
            commits_url(owner, repo),
            headers=github_headers(settings),
            bucket="github",
        )
    except FetchError:
        flags.append("github_commits_unavailable")
        return []
    if result.status != 200:
        return []
    payload = loads_json(result.body)
    if not isinstance(payload, list):
        return []
    items: list[EvidenceItem] = []
    for commit in payload[:5]:
        if not isinstance(commit, dict):
            continue
        message = str((commit.get("commit") or {}).get("message") or "")
        first_line = message.splitlines()[0].strip() if message else ""
        html = str(commit.get("html_url") or "")
        if not first_line or not html:
            continue
        author = (commit.get("commit") or {}).get("author") or {}
        committed = str(author.get("date") or "")
        items.append(
            _item(
                source_type="github_commit",
                url=html,
                title=f"Commit on {repo}",
                excerpt=first_line,
                metadata={"repo": repo, "login": owner, "committed_at": committed},
            )
        )
    return items


def _decode_readme(payload: dict[str, Any]) -> str:
    if payload.get("encoding") == "base64":
        raw = str(payload.get("content") or "").replace("\n", "")
        try:
            return base64.b64decode(raw).decode("utf-8", errors="replace")
        except ValueError:
            return ""
    return str(payload.get("content") or "")


def _item(
    *,
    source_type: str,
    url: str,
    title: str,
    excerpt: str,
    metadata: dict[str, str],
) -> EvidenceItem:
    return assign_timestamp(
        EvidenceItem(
            source_type=source_type,  # type: ignore[arg-type]
            url=url,
            title=title,
            excerpt=excerpt,
            retrieved_at="",
            usable_for_personalization=True,
            metadata=metadata,
        )
    )
