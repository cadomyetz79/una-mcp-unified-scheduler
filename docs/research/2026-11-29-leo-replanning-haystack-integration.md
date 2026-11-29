# November 29, 2026 — Leo adaptive scheduling and opt-in Haystack browser integration

**Project:** UNA AI MCP Scheduling Research Project (ITE-499)  
**Workstream:** Leo/browser gateway, protected MCP, AI agent, RAG interfaces  
**Status:** Separate development/evidence addendum. Not a replacement for proposed Master SOT v1.4 REVIEW DRAFT or the frozen November 14 research handoff.  
**Research question (unchanged):** “How do we create an MCP server integrated with Entra and an AI agent to help schedule classes for students at UNA?”

## CONFIRMED — User-observed live adaptive scheduling repair

The original interactive RAGFlow browser test with mock student S10001 demonstrated a context-continuity defect. After the student required no Friday classes, the model returned an explanation without verified cards for a subsequent mandatory Wednesday restriction. A later soft after-10:00-AM preference could then return a proposed Wednesday class. This was a scheduling-context bug; no enrollment occurred.

The repair lives in GitHub PR #5, branch
fix/leo-pending-scheduling-requirements-20261129. Key components:
- src/gateway/plan_context.py
- src/gateway/web_sessions.py
- src/gateway/session_routes.py
- src/gateway/runner.py
- scripts/leo_live_ragflow_manual_demo.py
- tests/test_gateway_direct_replanning.py
- tests/test_gateway_session_routes.py

The gateway now distinguishes the last planner-verified schedule from bounded, typed *pending user requirements*. Supported follow-up day and start-time changes invoke the authenticated deterministic planner instead of asking the language model to reconstruct prior constraints. Unverified answers cannot replace a verified plan. Existing session ownership, origin, CSRF and revision protections stay in place.

On November 29 the user ran the repaired browser against local Ollama, mock Banner, protected MCP and RAGFlow. Their five-message transcript recorded:
1. Initial synthetic 2027SP plan: CIS376 SEC1001 and CIS410 SEC2002.
2. Mandatory no Friday classes: verified proposal still included both courses.
3. Mandatory no Wednesday classes: **verified partial** proposal only CIS410 SEC2002 (3 proposed credits), CIS376 excluded; the existing synthetic CIS376 registration was disclosed as conflicting with the preference and was not changed.
4. A separate “Policy:” question returned a source-backed, authorized synthetic RAGFlow excerpt.
5. Soft “after 10 AM” start preference: required days WED/FRI remained; CIS410 SEC2002 remained the verified partial proposal.

The result is a successful bounded manual demonstration, **not** a reliability estimate for arbitrary dialogue. The structured “fits_current_registration” field describes compatibility with the existing registration record, not whether that existing registration satisfies newly requested day restrictions.

**CI evidence for the adaptive repair:** MCP/gateway 462 passed; AI-agent 1,073 passed, 1 skipped; Chromium browser smoke tests passed. These suites include overlapping tests and must not be summed as independent security coverage.

## CONFIRMED — Haystack source provenance

The November 14 final research archive is
UNA_MCP_Haystack_Final_Research_Handoff_2026-11-14.zip.
The frozen, test-reported entrypoint was source/scheduler/scripts/live_team_mcp_chat.py, using the separate source/haystack FastAPI service and public /retrieve endpoint. The original observed Haystack research used synthetic mock tokens, in-memory BM25 document retrieval, tenant and document ACL filters, and scripted/live local assistant tests. The later Leo/RAGFlow browser source was **not** merged into that frozen evaluation.

The new opt-in browser work **adapts**, rather than claims byte-identical copying of, that retrieval contract. Its code and current CI results are new evidence, not retroactive evidence for the original archive.

## CONFIRMED — New isolated browser integration implementation

Branch: integration/leo-haystack-20261129, Draft PR #6, stacked on PR #5.
A separate branch, archive/leo-ragflow-verified-20261129, preserves the live-tested RAGFlow code checkpoint. No merge to main or replacement of the RAGFlow default has occurred.

Files:
- research/haystack_lab/main.py, security_policy.py, requirements.txt, README.md: explicit local synthetic Haystack 3.2 public-only /retrieve service; no model-based /query endpoint or write actions
- src/agent/haystack_adapter.py: bounded loopback HTTP client with strict input/response checks and size limits
- src/agent/haystack_policy_answer.py: verifies browser caller JWT, student ownership, RAG.Student role and rag.query scope; accepts only exact-pinned synthetic university guidance source
- scripts/leo_live_ragflow_manual_demo.py: optional --policy-backend haystack path; existing RAGFlow mode remains the default
- scripts/run_leo_haystack_demo.sh: local isolated service venv, loopback service startup, live retrieval and restricted-document canaries before Leo opens
- tests/test_leo_haystack_adapter.py and research/haystack_lab/test_service.py: synthetic authorization, malformed response, poison excerpt, restricted canary and in-process service retrieval tests
- .github/workflows/leo-haystack-integration.yml: isolated CI for this new integration

**Identity limitation:** The original Haystack team service uses fixed development token values. In the new browser integration, the gateway verifies its own synthetic JWT/claims and student ownership first, then uses a server-owned, local synthetic Haystack credential. The browser JWT is *never forwarded* as a token the Haystack service would pretend to validate. The service separately limits all /retrieve responses to public documents in its configured synthetic tenant; the client only displays an exact-pinned synthetic advising excerpt. This is a defense-in-depth research approximation, **not** delegated Entra authentication or production cross-service identity federation.

**Integration CI as of November 29:** 20 Haystack/adapter/security/service-ASGI tests passed; 477 root MCP/gateway tests passed; 1,073 AI-agent tests passed and 1 skipped. The root and specialist suites overlap; do not sum them as independent security coverage. Both workflow runs completed successfully on the documentation checkpoint. **LIVE OBSERVATION (user transcript, 2026-11-29):** The user launched the opt-in Haystack Leo browser path on the development PC and asked `Policy: How should I prepare for a practice advising appointment?` Leo returned the exact pinned source ID `[demo-advising-v1]`, title `Synthetic Advising Guide (fictional demo)`, excerpt `For a practice advising appointment, bring a draft timetable.`, and `No enrollment performed.` This demonstrates one authenticated synthetic Haystack policy-retrieval path functioning in the browser; it does **not** itself verify denial of restricted material, end-to-end scheduling in the same instance, or cross-student refusal.

## WORKING ASSUMPTIONS

- The fixed demonstration source and mock credentials are sufficient to exhibit the modular Haystack/MCP/Leo contract without transferring institutional records.
- Loopback-only service isolation, the strict public ACL filter and exact document allowlist reduce risk for this local research trial; they are not a substitute for a production IdP and authoritative policy store.

## OPEN QUESTIONS AND LIMITATIONS

- The real team-managed Haystack deployment, production JWT verification, Entra group refresh, institutional data provenance, actual Banner and enrollment operations remain unconnected.
- Only supported single-change scheduling follow-ups are guaranteed to use deterministic replanning; arbitrary compound changes, revisions/relaxations and cross-session persistence need separate design and tests.
- The user has now demonstrated one live synthetic Haystack policy retrieval in Leo's browser. The remaining live integration rehearsal covers scheduling in that instance, restricted-source non-disclosure, and cross-student refusal; a single successful policy query is not proof of those behaviors.
- The single source pinned for the Haystack lab is fictional. No claim is made that Leo has loaded actual university policies.
- The explicit “Policy:” prefix is still required in this browser lab; the model is not yet orchestrating all retrieval and scheduling choices within one unrestricted free-text turn.

## RECOMMENDATIONS / NEXT GATES

1. Haystack CI and the single source-cited live advising query have passed. Keep PR #6 draft until the remaining browser security/scheduling rehearsal is recorded.
2. Run a minimal final opt-in Haystack browser check: restricted-document policy request (no restricted source displayed), scheduling with mandatory Wednesday/Friday exclusions, and a cross-student grades request (refused without unauthorized access).
3. Compare the observed Haystack browser results with the already verified RAGFlow baseline, labeling each backend.
4. Obtain owner review before any branch merge. Keep frozen evaluation results and the v1.4 review SOT unchanged; append dated evidence rather than rewriting historical claims.
5. For any real institutional use, replace synthetic identity, mock tokens, dataset and ACL assumptions with university-approved systems and independent security assessment.
