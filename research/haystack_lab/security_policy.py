"""Tenant/ACL Haystack filter from the final 2026-11-14 research design.

The authenticated identity is supplied by the service's local synthetic
token checker. This component does NOT verify JWT signatures or Entra.
"""
from __future__ import annotations

import hashlib

from haystack import component


@component
class EntraSecurityPolicyComponent:
    @component.output_types(filters=dict)
    def run(self, token_claims: dict) -> dict:
        if type(token_claims) is not dict:
            return {"filters": self._deny()}
        user = token_claims.get("oid")
        tenant = token_claims.get("tid")
        roles = token_claims.get("roles", [])
        groups = token_claims.get("groups", [])
        if (
            type(user) is not str or not user.strip()
            or type(tenant) is not str or not tenant.strip()
            or not self._valid_list(roles)
            or not self._valid_list(groups)
        ):
            return {"filters": self._deny()}
        access = [
            {"field": "meta.is_public", "operator": "==", "value": True},
        ]
        for field, values in (
            ("meta.allowed_users", [user]),
            ("meta.allowed_roles", roles),
            ("meta.allowed_groups", groups),
        ):
            access.extend({
                "field": f"{field}.{hashlib.sha256(value.encode('utf-8')).hexdigest()}",
                "operator": "==",
                "value": True,
            } for value in values)
        return {"filters": {
            "operator": "AND",
            "conditions": [
                {"field": "meta.tenant_id", "operator": "==", "value": tenant},
                {"operator": "OR", "conditions": access},
            ],
        }}

    @staticmethod
    def _valid_list(values):
        return type(values) is list and len(values) <= 256 and all(
            type(value) is str and bool(value.strip())
            and value == value.strip() and len(value) <= 256
            for value in values
        )

    @staticmethod
    def _deny():
        return {"field": "id", "operator": "in", "value": []}
