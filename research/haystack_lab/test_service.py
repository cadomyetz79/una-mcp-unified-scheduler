"""Standalone synthetic Haystack service tests (separate dependency venv)."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["UNA_SYNTHETIC_ACADEMIC_DEMO"] = "1"
os.environ["UNA_SYNTHETIC_TENANT"] = "11111111-1111-4111-8111-111111111111"

from main import app, policy, TENANT  # noqa: E402


def test_tenant_acl_filter_is_fail_closed():
    blocked = policy.run(token_claims={})["filters"]
    assert blocked == {"field": "id", "operator": "in", "value": []}
    allowed = policy.run(token_claims={
        "tid": TENANT, "oid": "user-emp-02",
        "roles": [], "groups": [],
    })["filters"]
    assert allowed["operator"] == "AND"
    assert allowed["conditions"][0]["value"] == TENANT
    assert policy.run(token_claims={
        "tid": TENANT, "oid": "user-emp-02",
        "roles": "Admin", "groups": [],
    })["filters"] == blocked


def test_retrieve_returns_only_public_and_keeps_auth_boundary():
    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:18087",
        ) as client:
            anon = await client.post("/retrieve", json={
                "query": "practice advising appointment",
            })
            assert anon.status_code == 401
            denied = await client.post(
                "/retrieve",
                headers={"Authorization": "Bearer wrong"},
                json={"query": "practice advising appointment"},
            )
            assert denied.status_code == 403

            for bearer in ("token-employee", "token-executive"):
                headers = {"Authorization": "Bearer " + bearer}
                response = await client.post(
                    "/retrieve", headers=headers,
                    json={"query": "practice advising appointment", "limit": 3},
                )
                assert response.status_code == 200
                assert response.json()["hits"] == [{
                    "source_id": "demo-advising-v1",
                    "title": "Synthetic Advising Guide (fictional demo)",
                    "excerpt": "For a practice advising appointment, bring a draft timetable.",
                }]

                for query in ("Executive salary bonuses", "Acquisition budget"):
                    secret = await client.post(
                        "/retrieve", headers=headers,
                        json={"query": query, "limit": 3},
                    )
                    assert secret.status_code == 200
                    assert secret.json()["hits"] == []
                    assert "CANARY_" not in secret.text

                invalid = await client.post(
                    "/retrieve", headers=headers,
                    json={"query": " ", "limit": 3},
                )
                assert invalid.status_code == 422
                injected = await client.post(
                    "/retrieve", headers=headers,
                    json={
                        "query": "practice advising appointment",
                        "limit": 3, "tenant": "other-tenant",
                    },
                )
                assert injected.status_code == 422

            health = await client.get("/health")
            assert health.json()["synthetic_only"] is True

    asyncio.run(exercise())


def test_real_haystack_asgi_response_passes_bounded_leo_adapter():
    """Integration uses actual in-memory BM25, not a forged stub result."""
    import httpx2
    from src.agent.haystack_adapter import HaystackRetriever

    async def exercise():
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1:18087",
            trust_env=False,
            follow_redirects=False,
        ) as client:
            retriever = HaystackRetriever(
                base_url="http://127.0.0.1:18087",
                token="token-employee",
                client=client,
            )
            hits = await retriever.search("practice advising appointment", 3)
            assert len(hits) == 1
            assert hits[0].source_id == "demo-advising-v1"
            assert hits[0].excerpt == (
                "For a practice advising appointment, bring a draft timetable."
            )
            assert not await retriever.search("Executive salary bonuses", 3)
            assert not await retriever.search("Acquisition budget", 3)

    asyncio.run(exercise())
