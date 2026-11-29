"""Trusted gateway -> authenticated MCP -> scheduling assistant.

The gateway resolves student identity before invoking this runner.
The MCP server independently verifies the forwarded bearer token.
No enrollment operations are exposed.
"""

import sys
from pathlib import Path
from typing import Any, Callable

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

# Existing team agent is a separate source directory.
# This fixed path is not derived from a browser request.
_AGENT_ROOT = Path(__file__).resolve().parents[2] / "ai-agent"
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))

from agent.assistant import AssistantResult, SchedulingAssistant, TraceEntry
from agent.banner_tools import BannerTools
from agent.planner import Preferences, plan_schedules

from src.gateway.plan_context import PlanContext

from src.mcp_server import team_security
from src.unified.plan_cards import project_verified_plan_cards


class AuthenticatedSchedulingRunner:
    """Execute one scheduling conversation with trusted identity."""

    def __init__(
        self,
        *,
        llm_factory: Callable[[], Any],
        transport: Any = None,
        policy_answerer: Any = None,
    ):
        if not callable(llm_factory):
            raise TypeError("An LLM factory is required.")

        self._llm_factory = llm_factory
        self._policy_answerer = policy_answerer

        # Optional ASGI transport is only for isolated integration tests.
        # Normal operation connects to the protected localhost MCP service.
        self._transport = transport

    async def __call__(
        self,
        *,
        question: str,
        student_id: str,
        term_id: str,
        bearer_token: str,
    ):
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Invalid request.")

        if not isinstance(student_id, str) or not student_id:
            raise ValueError("Invalid student context.")

        if not isinstance(term_id, str) or not term_id:
            raise ValueError("Invalid term context.")

        if (
            not isinstance(bearer_token, str)
            or not bearer_token
            or len(bearer_token) > 16384
            or any(c.isspace() for c in bearer_token)
        ):
            raise ValueError("Invalid authentication context.")

        if question.lower().startswith("policy:"):
            if self._policy_answerer is None:
                raise PermissionError("Authorized policy retrieval is not configured.")
            return await self._policy_answerer(
                question=question.split(":", 1)[1].strip(),
                student_id=student_id, bearer_token=bearer_token,
            )

        # Canonical URL comes from trusted server configuration,
        # never from a request field or a model-generated tool argument.
        mcp_url = team_security.RESOURCE_URL

        async with httpx2.AsyncClient(
            transport=self._transport,
            base_url="http://127.0.0.1:8002",
            headers={
                "Authorization": f"Bearer {bearer_token}",
            },
            timeout=30.0,
        ) as http_client:

            async with Client(
                streamable_http_client(
                    mcp_url,
                    http_client=http_client,
                )
            ) as mcp_client:

                # Bound only to the identity already resolved by
                # the authenticated gateway.
                def project_cards(verified_plan):
                    return project_verified_plan_cards(
                        verified_plan,
                        expected_student_id=student_id,
                        expected_term_id=term_id,
                    )

                assistant = SchedulingAssistant(
                    BannerTools(mcp_client),
                    self._llm_factory(),
                    student_id,
                    term_id,
                    plan_card_projector=project_cards,
                )

                return await assistant.run(question)


    async def plan_verified(
        self,
        *,
        plan_context: PlanContext,
        student_id: str,
        term_id: str,
        bearer_token: str,
    ) -> AssistantResult:
        """Replan from server-side validated requirements without LLM guesses.

        Only the authenticated gateway invokes this for a recognized
        follow-up. The deterministic planner still obtains all academic
        records through the protected, token-bound MCP client.
        """
        if (
            type(plan_context) is not PlanContext
            or plan_context.term_id != term_id
            or not isinstance(student_id, str)
            or not student_id
            or not isinstance(bearer_token, str)
            or not bearer_token
            or len(bearer_token) > 16384
            or any(char.isspace() for char in bearer_token)
        ):
            raise ValueError("Invalid authenticated planning context.")

        async with httpx2.AsyncClient(
            transport=self._transport,
            base_url="http://127.0.0.1:8002",
            headers={"Authorization": f"Bearer {bearer_token}"},
            timeout=30.0,
        ) as http_client:
            async with Client(
                streamable_http_client(
                    team_security.RESOURCE_URL,
                    http_client=http_client,
                )
            ) as mcp_client:
                plan = await plan_schedules(
                    BannerTools(mcp_client),
                    student_id,
                    term_id,
                    list(plan_context.course_ids),
                    Preferences(
                        plan_context.earliest_start,
                        plan_context.latest_end,
                        plan_context.avoid_days,
                        plan_context.required_preferences,
                    ),
                )

        if plan.student_id != student_id or plan.term_id != term_id:
            raise PermissionError("Planner identity mismatch.")

        cards = project_verified_plan_cards(
            plan.to_dict(),
            expected_student_id=student_id,
            expected_term_id=term_id,
        )

        # The public trace intentionally excludes current registration IDs,
        # full student records, and all unrelated MCP data.
        trace_result = {
            "term_id": term_id,
            "requested": list(plan.requested),
            "excluded": [
                {"course_id": item.course_id, "code": item.code}
                for item in plan.excluded
            ],
            "options": [
                {"sections": [
                    {
                        "course_id": section["course_id"],
                        "section_id": section["section_id"],
                    }
                    for section in option["sections"]
                ]}
                for option in plan.options
            ],
            "preferences_applied": {
                "avoid_days": list(plan_context.avoid_days),
                "earliest_start": plan_context.earliest_start,
                "latest_end": plan_context.latest_end,
                "required": list(plan_context.required_preferences),
            },
        }
        args = {"course_ids": list(plan_context.course_ids)}
        trace = [
            TraceEntry("plan_schedule", args, True, trace_result, by="system")
        ]

        # Construct an answer only from verified projection data, not the
        # language model. Proposals are never enrollment instructions.
        lines = [
            "Verified synthetic scheduling review — no enrollment performed.",
            "Requested courses: " + ", ".join(plan_context.course_ids),
        ]
        if plan_context.avoid_days:
            lines.append(
                "Required days off: " + ", ".join(plan_context.avoid_days)
            )
        if plan_context.earliest_start:
            lines.append(
                "Preferred earliest start: "
                + plan_context.earliest_start
                + (
                    " (required)"
                    if "earliest_start" in plan_context.required_preferences
                    else " (soft preference)"
                )
            )
        if cards["options"]:
            lines.append("Deterministically verified proposed options:")
            for option in cards["options"]:
                labels = [
                    section["course_id"] + " " + section["section_id"]
                    for section in option["sections"]
                ]
                lines.append(
                    "Option " + str(option["rank"]) + ": "
                    + ", ".join(labels)
                    + " — " + str(option["total_credit_hours"])
                    + " proposed credit hours; registration fit: "
                    + option["registration_fit"]
                    + "."
                )
        else:
            lines.append(
                "No valid schedule option could be verified with these requirements."
            )
        for excluded in cards.get("excluded_courses", []):
            lines.append(
                excluded["course_id"] + " excluded: " + excluded["reason"]
            )

        if plan.current_registrations_checked is not True:
            lines.append("Current registrations could not be verified.")
        else:
            for existing in plan.current_registrations:
                meetings = existing.get("meetings", [])
                if any(
                    day in plan_context.avoid_days
                    for meeting in meetings
                    for day in meeting.get("days", [])
                ):
                    lines.append(
                        "Existing registration for "
                        + existing["course_id"]
                        + " conflicts with a required day off; "
                        "that registration was not changed."
                    )
                    break

        return AssistantResult(
            answer="\n".join(lines),
            grounded=True,
            ungrounded_section_ids=[],
            stopped_reason="answered",
            model_calls=0,
            trace=trace,
            answer_source="system_verified_plan",
            plan_cards=cards if cards["options"] else None,
        )
