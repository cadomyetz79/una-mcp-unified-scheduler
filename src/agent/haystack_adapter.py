"""Bounded HTTP client for the frozen Haystack public /retrieve contract.

Adapted from the 2026-11-14 archived scheduler Haystack adapter.
This opt-in adapter only accepts loopback HTTP, never browser-supplied URLs.
It is not an Entra authentication adapter and never forwards user tokens.
"""

from __future__ import annotations

import json
from urllib.parse import urlsplit

import httpx2

from src.agent.knowledge_retrieval import KnowledgeHit


class HaystackRetriever:
    """Read only public source-backed hits from a trusted local lab service."""

    def __init__(self, *, base_url: str, token: str, client=None):
        if type(base_url) is not str:
            raise ValueError("Invalid Haystack URL.")
        url = urlsplit(base_url)
        if (
            url.scheme != "http"
            or url.hostname != "127.0.0.1"
            or url.port is None
            or url.username is not None
            or url.password is not None
            or url.path not in ("", "/")
            or url.query
            or url.fragment
        ):
            raise ValueError("Only explicit IPv4 loopback Haystack is allowed.")
        if (
            type(token) is not str or not token
            or len(token) > 4096 or not token.isascii()
            or not token.isprintable() or any(c.isspace() for c in token)
        ):
            raise ValueError("Invalid local service bearer token.")
        self.endpoint = base_url.rstrip("/") + "/retrieve"
        self._token = token
        self._client = client

    async def search(self, query: str, limit: int = 3) -> list[KnowledgeHit]:
        if (
            type(query) is not str or not query.strip() or len(query) > 500
            or any(ord(char) < 32 for char in query)
            or type(limit) is not int or not 1 <= limit <= 5
        ):
            raise ValueError("Invalid knowledge query.")

        async def request(client):
            try:
                async with client.stream(
                    "POST",
                    self.endpoint,
                    headers={"Authorization": "Bearer " + self._token},
                    json={"query": query.strip(), "limit": limit},
                    follow_redirects=False,
                ) as response:
                    if response.status_code != 200:
                        raise RuntimeError("Local Haystack retrieval unavailable.")
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        if len(body) + len(chunk) > 65536:
                            raise ValueError("Haystack response too large.")
                        body.extend(chunk)
            except httpx2.HTTPError:
                raise RuntimeError("Local Haystack retrieval unavailable.") from None

            try:
                payload = json.loads(body)
            except (ValueError, UnicodeDecodeError):
                raise ValueError("Invalid Haystack JSON.") from None
            rows = payload.get("hits") if type(payload) is dict else None
            if type(rows) is not list or len(rows) > limit:
                raise ValueError("Invalid Haystack hit list.")

            hits = []
            seen = set()
            for row in rows:
                if type(row) is not dict or set(row) != {
                    "source_id", "title", "excerpt"
                }:
                    raise ValueError("Invalid Haystack hit schema.")
                if any(
                    type(value) is not str or not value.strip()
                    for value in row.values()
                ):
                    raise ValueError("Invalid Haystack hit.")
                if (
                    len(row["source_id"]) > 256 or len(row["title"]) > 200
                    or len(row["excerpt"]) > 1200
                    or any(ord(ch) < 32 and ch not in "\n\t"
                           for ch in row["excerpt"])
                ):
                    raise ValueError("Oversized or malformed evidence.")
                if row["source_id"] in seen:
                    raise ValueError("Duplicate evidence identifier.")
                seen.add(row["source_id"])
                hits.append(KnowledgeHit(**row))
            return hits

        if self._client is not None:
            return await request(self._client)
        async with httpx2.AsyncClient(
            timeout=10,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            return await request(client)
