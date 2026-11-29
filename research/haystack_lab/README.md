# Opt-in Leo Haystack retrieval lab

This **local, synthetic-only** retrieval service adapts the November 14 frozen Haystack `/retrieve` implementation. It is NOT the frozen commit itself and is not a production Entra implementation. It uses the archived public-only BM25 retrieval design, tenant/role/ACL metadata filters, and synthetic source text.

It intentionally offers only `POST /retrieve`, not the model-based `/query` endpoint. Source-backed results are screened again by Leo against an exact academic demo source allowlist. `token-employee` and `token-executive` are fixed development tokens and MUST NOT be used on a public interface. Run through the opt-in localhost launcher; the server refuses startup unless `UNA_SYNTHETIC_ACADEMIC_DEMO=1`.

The final November 14 research archive remains the authority for the original research evaluation and evidence. This new browser integration must be evaluated separately and must not inherit claims about the November 14 test suite.

For a manual service-only run, create an isolated Python 3.12 venv, install `requirements.txt`, and run:

```bash
UNA_SYNTHETIC_ACADEMIC_DEMO=1 \
UNA_SYNTHETIC_TENANT=11111111-1111-4111-8111-111111111111 \
python -m uvicorn main:app --app-dir research/haystack_lab \
  --host 127.0.0.1 --port 18087
```

No real student data, institution documentation, Entra credentials, or Banner integration are included.
