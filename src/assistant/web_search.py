"""Web-search adapter. Enables the agent's `web_search` tool.

Provider priority: Tavily > Brave. Enable by setting TAVILY_API_KEY or
BRAVE_SEARCH_API_KEY in .env. If neither is set, is_configured() returns
False and the tool should degrade gracefully (e.g. file a feature request).

Output shape is provider-agnostic:
    {"title": str, "url": str, "snippet": str, "source_domain": str}
"""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import httpx

from assistant.config import settings

log = logging.getLogger(__name__)


class WebSearchError(Exception):
    pass


def is_configured() -> bool:
    return bool(settings.tavily_api_key or settings.brave_search_api_key)


def provider_name() -> str:
    if settings.tavily_api_key:
        return "tavily"
    if settings.brave_search_api_key:
        return "brave"
    return "none"


async def search(query: str, *, max_results: int = 5) -> list[dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        raise WebSearchError("empty query")
    max_results = max(1, min(10, int(max_results)))
    if settings.tavily_api_key:
        return await _tavily(q, max_results)
    if settings.brave_search_api_key:
        return await _brave(q, max_results)
    raise WebSearchError(
        "web search is disabled — admin must set TAVILY_API_KEY or BRAVE_SEARCH_API_KEY"
    )


async def _tavily(q: str, max_results: int) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": settings.tavily_api_key,
                "query": q,
                "max_results": max_results,
                "search_depth": "basic",
                "include_answer": True,
            },
        )
        if r.status_code >= 400:
            raise WebSearchError(f"tavily {r.status_code}: {r.text[:200]}")
        data = r.json() or {}
    out: list[dict[str, Any]] = []
    answer = (data.get("answer") or "").strip()
    if answer:
        out.append({
            "title": "Direct answer (synthesized)",
            "url": "",
            "snippet": answer[:800],
            "source_domain": "tavily",
        })
    for item in (data.get("results") or [])[:max_results]:
        out.append({
            "title": (item.get("title") or "").strip(),
            "url": (item.get("url") or "").strip(),
            "snippet": (item.get("content") or "").strip()[:500],
            "source_domain": _domain(item.get("url") or ""),
        })
    return out


async def _brave(q: str, max_results: int) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": q, "count": max_results},
            headers={
                "X-Subscription-Token": settings.brave_search_api_key,
                "Accept": "application/json",
            },
        )
        if r.status_code >= 400:
            raise WebSearchError(f"brave {r.status_code}: {r.text[:200]}")
        data = r.json() or {}
    web = (data.get("web") or {}).get("results") or []
    out: list[dict[str, Any]] = []
    for item in web[:max_results]:
        out.append({
            "title": (item.get("title") or "").strip(),
            "url": (item.get("url") or "").strip(),
            "snippet": (item.get("description") or "").strip()[:500],
            "source_domain": _domain(item.get("url") or ""),
        })
    return out


def _domain(url: str) -> str:
    if not url:
        return ""
    try:
        return (urlparse(url).netloc or "").removeprefix("www.")
    except Exception:
        return ""
