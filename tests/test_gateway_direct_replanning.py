"""Authenticated Leo follow-ups use deterministic verified planning.

Synthetic in-process route tests; never use real Banner or Entra data.
"""

import asyncio
import time
from types import SimpleNamespace

import httpx
from mcp.server.auth.provider import AccessToken

from src.gateway.app import create_app
from src.gateway.plan_context import PlanContext
from src.gateway.session_routes import install_browser_session_routes
from src.gateway.web_sessions import SESSION_COOKIE_NAME, StudentWebSessionStore

ORIGIN = "https://chat.example.test"
ISSUER = "https://issuer.example.invalid/"
TENANT = "test-tenant"
LOOKUP = {(TENANT, "test-user-a"): "S10001"}


class Verifier:
    async def verify_token(self, raw):
        if raw != "synthetic-token-a":
            return None
        return AccessToken(
            token=raw,
            client_id="test-client",
            scopes=["academic.read"],
            expires_at=int(time.time()) + 600,
            resource="synthetic",
            subject=TENANT + ":test-user-a",
            claims={
                "iss": ISSUER,
                "tid": TENANT,
                "oid": "test-user-a",
            },
        )


def direct_result(context, *, options=True):
    sections = [{"course_id": "CIS410", "section_id": "SEC2002"}]
    option = [{"sections": sections}] if options else []
    excluded = [{
        "course_id": "CIS376",
        "code": "NO_SECTION_MATCHES_PREFERENCES",
    }]
    card = {
        "schema_version": "leo-team-plan-v1",
        "status": "proposed_only",
        "student_id": "S10001",
        "term_id": "2027SP",
        "options": option,
        "requested_courses": ["CIS376", "CIS410"],
        "excluded_courses": [{
            **excluded[0],
            "reason": "No open section satisfies the required day/time restrictions.",
        }],
        "proposal_completeness": "partial" if options else "no_options",
    }
    return SimpleNamespace(
        answer="System-verified proposal only. No enrollment performed.",
        plan_cards=card if options else None,
        stopped_reason="answered",
        grounded=True,
        answer_source="system_verified_plan",
        blocked=None,
        evidence_missing=[],
        trace=[SimpleNamespace(
            tool="plan_schedule",
            ok=True,
            arguments={"course_ids": ["CIS376", "CIS410"]},
            result={
                "term_id": "2027SP",
                "requested": ["CIS376", "CIS410"],
                "options": option,
                "excluded": excluded,
                "preferences_applied": {
                    "avoid_days": list(context.avoid_days),
                    "earliest_start": context.earliest_start,
                    "latest_end": context.latest_end,
                    "required": list(context.required_preferences),
                },
            },
        )],
    )


def test_direct_followup_replans_without_llm_and_keeps_all_constraints():
    async def exercise():
        verifier = Verifier()
        store = StudentWebSessionStore(
            student_lookup=LOOKUP,
            allowed_issuer=ISSUER,
        )
        token = await verifier.verify_token("synthetic-token-a")
        ticket = store.issue(verified_access_token=token)
        store.write_plan_context(
            cookie_value=ticket.cookie_value,
            context=PlanContext(
                term_id="2027SP",
                course_ids=("CIS376", "CIS410"),
                avoid_days=("FRI",),
                required_preferences=("avoid_days",),
            ),
        )
        direct_calls = []
        model_calls = []

        async def runner(**kwargs):
            model_calls.append(kwargs)
            raise AssertionError("LLM should not be called for a recognized follow-up.")

        async def planner(**kwargs):
            assert kwargs["student_id"] == "S10001"
            assert kwargs["term_id"] == "2027SP"
            assert kwargs["bearer_token"] == "synthetic-token-a"
            context = kwargs["plan_context"]
            direct_calls.append(context)
            assert type(context) is PlanContext
            return direct_result(context)

        runner.plan_verified = planner
        app = create_app(
            token_verifier=verifier,
            student_lookup=LOOKUP,
            issuer=ISSUER,
            term_id="2027SP",
        )
        install_browser_session_routes(
            app,
            session_store=store,
            token_verifier=verifier,
            student_lookup=LOOKUP,
            allowed_issuer=ISSUER,
            session_origin=ORIGIN,
            term_id="2027SP",
            assistant_runner=runner,
        )

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=ORIGIN,
            cookies={SESSION_COOKIE_NAME: ticket.cookie_value},
        ) as client:
            status = await client.get("/api/student/session")
            headers = {
                "Origin": ORIGIN,
                "X-CSRF-Token": status.json()["csrf_token"],
            }

            first = await client.post(
                "/api/student/session/chat",
                headers=headers,
                json={"question": "I also can't have classes on Wednesdays."},
            )
            assert first.status_code == 200
            assert first.json()["plan_cards"]["options"][0]["sections"] == [
                {"course_id": "CIS410", "section_id": "SEC2002"}
            ]
            assert set(direct_calls[0].avoid_days) == {"WED", "FRI"}

            second = await client.post(
                "/api/student/session/chat",
                headers=headers,
                json={"question": "I'd prefer classes starting after 10 AM."},
            )
            assert second.status_code == 200
            assert second.json()["plan_cards"] is not None
            assert len(direct_calls) == 2
            assert set(direct_calls[1].avoid_days) == {"WED", "FRI"}
            assert direct_calls[1].earliest_start == "10:01"
            assert direct_calls[1].required_preferences == ("avoid_days",)
            context = store.read_plan_context(
                cookie_value=ticket.cookie_value, term_id="2027SP",
            )
            assert set(context.avoid_days) == {"WED", "FRI"}
            assert context.earliest_start == "10:01"

        assert not model_calls

    asyncio.run(exercise())


def test_direct_replan_without_options_retains_pending_requirements():
    async def exercise():
        verifier = Verifier()
        store = StudentWebSessionStore(
            student_lookup=LOOKUP,
            allowed_issuer=ISSUER,
        )
        token = await verifier.verify_token("synthetic-token-a")
        ticket = store.issue(verified_access_token=token)
        initial = PlanContext(
            term_id="2027SP",
            course_ids=("CIS376", "CIS410"),
            avoid_days=("FRI",),
            required_preferences=("avoid_days",),
        )
        store.write_plan_context(
            cookie_value=ticket.cookie_value,
            context=initial,
        )

        async def runner(**kwargs):
            raise AssertionError("LLM must not run.")

        async def planner(**kwargs):
            return direct_result(kwargs["plan_context"], options=False)

        runner.plan_verified = planner
        app = create_app(
            token_verifier=verifier,
            student_lookup=LOOKUP,
            issuer=ISSUER,
            term_id="2027SP",
        )
        install_browser_session_routes(
            app,
            session_store=store,
            token_verifier=verifier,
            student_lookup=LOOKUP,
            allowed_issuer=ISSUER,
            session_origin=ORIGIN,
            term_id="2027SP",
            assistant_runner=runner,
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=ORIGIN,
            cookies={SESSION_COOKIE_NAME: ticket.cookie_value},
        ) as client:
            status = await client.get("/api/student/session")
            response = await client.post(
                "/api/student/session/chat",
                headers={
                    "Origin": ORIGIN,
                    "X-CSRF-Token": status.json()["csrf_token"],
                },
                json={"question": "I also can't have classes on Wednesdays."},
            )
            assert response.status_code == 200
            assert response.json()["plan_cards"] is None
            assert "requirement was recorded" in response.json()["answer"]
        assert store.read_plan_context(
            cookie_value=ticket.cookie_value,
            term_id="2027SP",
        ) == initial
        _, effective = store.read_plan_snapshot(
            cookie_value=ticket.cookie_value,
            term_id="2027SP",
        )
        assert set(effective.avoid_days) == {"FRI", "WED"}

    asyncio.run(exercise())
