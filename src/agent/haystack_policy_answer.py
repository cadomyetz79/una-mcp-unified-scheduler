"""Opt-in authorization-checked Haystack evidence branch for the synthetic Leo lab.

The frozen Haystack service has demo-only fixed tokens. We *never* forward
the browser's JWT as though the service could validate it. The gateway
first verifies the student's JWT/role/scope/ownership, then the server's
own local mock credential queries the separate public-only retriever.

The one approved synthetic source is exact-pinned. This is deliberately a
narrow research adapter, not production multi-tenant identity federation.
"""

from __future__ import annotations

from types import SimpleNamespace

from src.mcp_server.entra_rbac_acl import (
    AuthorizationDenied,
    from_verified_access_token,
)
from src.mcp_server.student_access import resolve_authenticated_student_id


# This is the November 14 final Haystack archive's public academic demo
# corpus, enabled only by UNA_SYNTHETIC_ACADEMIC_DEMO=1 in the service.
_ALLOWED_PUBLIC_SOURCES = {
    "demo-advising-v1": (
        "Synthetic Advising Guide (fictional demo)",
        "For a practice advising appointment, bring a draft timetable.",
    ),
}


class AuthorizedHaystackPolicyAnswerer:
    """Read-only, bounded policy evidence under the caller's verified identity."""

    def __init__(
        self,
        *,
        verifier,
        tenant: str,
        issuer: str,
        audience: str,
        student_lookup,
        retriever,
    ):
        if (
            verifier is None or retriever is None
            or not all(type(x) is str and x for x in (tenant, issuer, audience))
        ):
            raise ValueError("Trusted Haystack policy configuration required.")
        self.verifier = verifier
        self.tenant = tenant
        self.issuer = issuer
        self.audience = audience
        self.student_lookup = dict(student_lookup)
        self.retriever = retriever

    async def _identity(self, bearer_token, student_id):
        token = await self.verifier.verify_token(bearer_token)
        user = from_verified_access_token(
            token,
            expected_tenant=self.tenant,
            expected_issuer=self.issuer,
            expected_audience=self.audience,
        )
        if (
            "RAG.Student" not in user.roles
            or "rag.query" not in user.scopes
            or resolve_authenticated_student_id(
                access_token=token,
                student_lookup=self.student_lookup,
                allowed_issuer=self.issuer,
            ) != student_id
        ):
            raise AuthorizationDenied("Academic policy access denied.")
        return user

    async def __call__(
        self, *, question, student_id, bearer_token, **unused
    ):
        if (
            type(question) is not str
            or not question.strip() or len(question) > 500
            or any(ord(c) < 32 for c in question)
        ):
            raise ValueError("Invalid policy query.")

        user = await self._identity(bearer_token, student_id)
        hits = await self.retriever.search(question, limit=3)
        if await self._identity(bearer_token, student_id) != user:
            raise AuthorizationDenied("Policy identity changed during retrieval.")

        # Backend-provided IDs/titles/text are untrusted even after the
        # Haystack service applied pre-retrieval public/tenant filters.
        accepted = []
        seen = set()
        for hit in hits:
            expected = _ALLOWED_PUBLIC_SOURCES.get(hit.source_id)
            if (
                expected is not None
                and hit.source_id not in seen
                and (hit.title, hit.excerpt) == expected
            ):
                accepted.append(hit)
                seen.add(hit.source_id)

        if not accepted:
            answer = "No authorized synthetic university policy evidence was retrieved."
        else:
            answer = (
                "Verified synthetic Haystack policy excerpts "
                "(not an eligibility or registration decision):\n"
                + "\n".join(
                    f"[{hit.source_id}] {hit.title}: {hit.excerpt}"
                    for hit in accepted
                )
            )

        return SimpleNamespace(
            answer=answer + "\nNo enrollment performed.",
            plan_cards=None,
            stopped_reason="answered",
            grounded=True,
            answer_source="system",
            trace=[],
            sources=[hit.source_id for hit in accepted],
        )
