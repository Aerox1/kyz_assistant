"""Thin async wrapper around the Retell v2 REST API.

Docs: https://docs.retellai.com/api-references
Only the endpoints we use are modeled — intentionally minimal.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from assistant.config import settings

log = logging.getLogger(__name__)

_BASE = "https://api.retellai.com"


class RetellError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"Retell API error {status}: {body[:500]}")
        self.status = status
        self.body = body


def _headers() -> dict[str, str]:
    if not settings.retell_api_key:
        raise RetellError(0, "RETELL_API_KEY is not configured")
    return {
        "Authorization": f"Bearer {settings.retell_api_key}",
        "Content-Type": "application/json",
    }


async def _request(method: str, path: str, *, json: Any = None, timeout: float = 30.0) -> dict[str, Any]:
    url = f"{_BASE}{path}"
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.request(method, url, headers=_headers(), json=json)
    if resp.status_code >= 400:
        raise RetellError(resp.status_code, resp.text)
    if not resp.content:
        return {}
    try:
        return resp.json()
    except Exception:
        return {"raw": resp.text}


# ---------- Agents ----------

async def get_agent(agent_id: str) -> dict[str, Any]:
    return await _request("GET", f"/get-agent/{agent_id}")


async def update_agent(agent_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    return await _request("PATCH", f"/update-agent/{agent_id}", json=patch)


async def list_agents() -> list[dict[str, Any]]:
    res = await _request("GET", "/list-agents")
    return res if isinstance(res, list) else res.get("agents", [])


# ---------- Retell LLM (underlying response engine) ----------

async def get_retell_llm(llm_id: str) -> dict[str, Any]:
    return await _request("GET", f"/get-retell-llm/{llm_id}")


async def update_retell_llm(llm_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    return await _request("PATCH", f"/update-retell-llm/{llm_id}", json=patch)


# ---------- Phone calls ----------

async def create_phone_call(
    *,
    from_number: str,
    to_number: str,
    override_agent_id: Optional[str] = None,
    dynamic_vars: Optional[dict[str, str]] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"from_number": from_number, "to_number": to_number}
    if override_agent_id:
        body["override_agent_id"] = override_agent_id
    if dynamic_vars:
        body["retell_llm_dynamic_variables"] = dynamic_vars
    if metadata:
        body["metadata"] = metadata
    return await _request("POST", "/v2/create-phone-call", json=body)


async def get_call(call_id: str) -> dict[str, Any]:
    return await _request("GET", f"/v2/get-call/{call_id}")
