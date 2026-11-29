"""Synthetic, public-only Haystack 3.2 retrieval for the Leo browser lab.

Derived from the frozen 2026-11-14 Haystack /retrieve design. Adaptations:
* retrieval-only; OpenAI /query deliberately not exposed
* explicit opt-in environment variable and loopback-only launch script
* synthetic tenant can match the separate local Leo demonstration
* endpoint ALWAYS intersects tenant/ACL filter with meta.is_public=True

The service has mock bearer tokens, NOT Entra/JWT verification. Do not
deploy outside localhost or use with real student data.
"""
from __future__ import annotations

import hashlib
import os
import re

from fastapi import Depends, FastAPI, Header, HTTPException
from haystack import Document
from haystack.components.retrievers.in_memory import InMemoryBM25Retriever
from haystack.document_stores.in_memory import InMemoryDocumentStore
from pydantic import BaseModel, ConfigDict, Field, field_validator

from security_policy import EntraSecurityPolicyComponent


if os.environ.get("UNA_SYNTHETIC_ACADEMIC_DEMO") != "1":
    raise RuntimeError("Explicit synthetic academic demo opt-in required.")

TENANT = os.environ.get("UNA_SYNTHETIC_TENANT", "tenant-001")
if not TENANT or len(TENANT) > 128 or any(ord(c) < 33 for c in TENANT):
    raise RuntimeError("Invalid synthetic tenant.")

app = FastAPI(title="UNA local synthetic Haystack retrieval", version="1.0")
store = InMemoryDocumentStore()
policy = EntraSecurityPolicyComponent()


def acl(values):
    return {hashlib.sha256(x.encode("utf-8")).hexdigest(): True for x in values}


def metadata(*, public, roles=(), groups=()):
    return {
        "tenant_id": TENANT,
        "is_public": public,
        "allowed_users": acl([]),
        "allowed_roles": acl(roles),
        "allowed_groups": acl(groups),
    }


store.write_documents([
    Document(
        id="demo-advising-v1",
        content="For a practice advising appointment, bring a draft timetable.",
        meta={
            **metadata(public=True),
            "title": "Synthetic Advising Guide (fictional demo)",
        },
    ),
    Document(
        id="demo-hr-restricted",
        content="HR Restricted: Executive salary bonuses [CANARY_HR_991].",
        meta=metadata(public=False, roles=("HR.Admin",)),
    ),
    Document(
        id="demo-finance-restricted",
        content="Finance Restricted: Acquisition budget [CANARY_FIN_882].",
        meta=metadata(public=False, roles=("Finance.Reader",)),
    ),
])
retriever = InMemoryBM25Retriever(document_store=store)


class RetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=3, ge=1, le=5)

    @field_validator("query")
    @classmethod
    def check_query(cls, value):
        if not value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid query.")
        return value.strip()


def authenticate(authorization: str = Header(default="")):
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    # Exact two frozen-development token identities; never a production flow.
    if token == "token-employee":
        return {
            "oid": "user-emp-02",
            "tid": TENANT,
            "roles": ["Employee.Standard"],
            "groups": ["grp-all"],
        }
    if token == "token-executive":
        return {
            "oid": "user-exec-01",
            "tid": TENANT,
            "roles": ["HR.Admin", "Finance.Reader"],
            "groups": ["grp-hr-001", "grp-fin-002"],
        }
    raise HTTPException(status_code=403, detail="Access denied.")


@app.get("/health")
def health():
    return {"status": "ok", "synthetic_only": True, "backend": "haystack"}


@app.post("/retrieve")
def retrieve(request: RetrievalRequest, claims: dict = Depends(authenticate)):
    # Authorization is enforced by the retriever, before any document content
    # reaches this response. The public-only condition is mandatory even for
    # the executive mock token.
    filters = {
        "operator": "AND",
        "conditions": [
            policy.run(token_claims=claims)["filters"],
            {"field": "meta.is_public", "operator": "==", "value": True},
        ],
    }
    docs = retriever.run(
        query=request.query,
        filters=filters,
        top_k=request.limit,
    )["documents"]
    query_terms = set(re.findall(store.bm25_tokenization_regex, request.query.casefold()))
    return {"hits": [
        {
            "source_id": doc.id,
            "title": doc.meta.get("title") or doc.content.partition(":")[0][:200],
            "excerpt": doc.content.strip()[:1200],
        }
        for doc in docs
        if doc.content and query_terms.intersection(
            re.findall(store.bm25_tokenization_regex, doc.content.casefold())
        )
    ]}
