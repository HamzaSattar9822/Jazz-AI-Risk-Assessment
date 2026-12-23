# JazzWorld AI Approval API

Python API for the Responsible AI Office approval portal. It accepts a request in conversation or as the portal's submission payload, blocks near-duplicates, notifies the requester and Governance & Compliance, and scores residual risk with methodology **AIRA-DDA-3.0**.

> Full product docs, architecture diagrams, and the live demo link are in the [root README](../README.md).

The scoring math, screening questions, early flags, reviewer routing, and **90%** duplicate rule are the same ones embedded in `Ai_risk_assessment_icon_toggle.html`.

## Run

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Docs: http://127.0.0.1:8000/docs  
Main portal: http://127.0.0.1:8000/  
Adaptive Step-3 intake (C1–C8 + F1–F9): http://127.0.0.1:8000/adaptive  

Adaptive APIs (auth required): `GET /api/v1/adaptive/questions`, `POST /api/v1/adaptive/evaluate`.  
Evaluate returns branching, review signals, and a screening bridge — it does **not** invent a residual risk score.

Demo sign-in:

| Username / email | Password | Role |
| --- | --- | --- |
| `Admin` or `admin@jazz.example` | `RAI-jazz` | Admin — submissions inbox |
| `ayesha.khan@jazz.example` | `JazzDemo-2026` | Requester (Technology) |
| `fatima.ali@jazz.example` | `JazzDemo-2026` | Requester (Technology) |
| `rahim.qureshi@jazz.example` | `JazzDemo-2026` | RAIO reviewer |
| `sana.malik@jazz.example` | `JazzDemo-2026` | Governance & Compliance |

Change `JWT_SECRET` before any shared deployment. These accounts exist so the service can be tried locally.

## What a request goes through

1. The requester describes the use case. Extraction uses Jazz AIOps Qwen (`LLM_BASE_URL`) when configured; otherwise the keyword extractor fills the same slots as the portal prototype. Keywords still fill any fields the model omits.
2. The requester confirms or corrects each answer. "Not sure" on the three screening questions is kept on the record and treated as "Yes" for routing and weights.
3. Early flags and indicative reviewers are calculated on the server (RAIO, privacy, cybersecurity, legal, architecture, procurement).
4. Submit checks every stored request, not just one browser. At 80% similarity or above the API returns `409` and does not save the request.
5. The requester and `GOVERNANCE_EMAIL` each get a notice with the reference (`SYRA-YYYYMMDD-XXXXX`) and the full request. Mail goes through the Outlook framework in `app/mail/` (`MAIL_PROVIDER=auto|smtp|graph|log`). Until SMTP or Graph credentials are set, notices are stored with status `logged`.

## Outlook mail (submit notifications)

On submit (and on decision), the API emails the requester and governance contact.

| Mode | When to use | Config |
| --- | --- | --- |
| `log` | Local demo | Default if nothing else is set |
| `smtp` | Outlook / Microsoft 365 SMTP | `SMTP_HOST=smtp.office365.com`, user, password, from |
| `graph` | Production (recommended) | Entra app with `Mail.Send` + `GRAPH_*` values |

Check: `GET /api/v1/mail/status` · Test send: `POST /api/v1/mail/test` `{"to":"you@jazz.com.pk"}` (reviewer login). See `.env.example`.
6. Step 3 V1.1 captures facts only. A complete V3.1 assessment needs 25 impact ratings, 10 likelihood ratings, five self-attested controls, required facts, material scenarios, and attestation. Official residual risk, final tier, and approval level are calculated only by the deterministic **AIRA-DDA-3.0** engine — never by the LLM. Final tier is the highest of aggregate residual, material scenario, and escalation. AI-suggested values cannot become official inputs until marked `HUMAN_CONFIRMED` / `HUMAN_ENTERED` / `HUMAN_EDITED` and `humanReview.status = APPROVED`.
7. The reviewer records approved, approved with conditions, rejected, or needs information. The requester is notified of that outcome.

Risk bands: 1–25 Low / self-review, 26–59 Medium / Head of Department L5, 60–79 High / Functional Head L6, 80–100 Critical / Executive AI Council or CXOs. Final tier can be higher than the residual band when a material scenario or escalation rule applies.

Official calculator: `POST /api/v1/methodology/assess` (returns scores, weights, contradictions, treatment requirements, and a calculation trace).

## Portal contract

`POST /api/v1/submissions` accepts the JSON body the prototype already builds (`referenceId`, `category`, `screening`, `aiSystem`, `conditionalInformation`, and the rest). Send `Authorization: Bearer <accessToken>` from `POST /api/v1/auth/login`. The sign-in cookie `aira_session` is also accepted when the browser calls this host with credentials.

Routing, flags, and the weight profile in the response are recomputed here. A `governance` object sent by the browser is stored as `submittedGovernance` and is not the routing that reviewers see.

Set the prototype endpoint with:

```html
<script>
  window.JazzWorldConfig = {
    submissionEndpoint: "http://127.0.0.1:8000/api/v1/submissions"
  };
</script>
```

The prototype page does not sign in, so that call succeeds only after the portal sends the bearer token or cookie above.

## Useful routes

- `POST /api/v1/intake/sessions` — start from a description
- `POST /api/v1/intake/sessions/{id}/confirm` — accept inferred answers
- `POST /api/v1/intake/sessions/{id}/answers` — answer or edit one slot
- `POST /api/v1/intake/sessions/{id}/submit`
- `GET /api/v1/submissions` and `GET /api/v1/submissions/{reference}`
- `POST /api/v1/submissions/{reference}/assessment` — reviewer scores
- `POST /api/v1/submissions/{reference}/decision`
- `GET /api/v1/methodology` — factor names for the score form

## Tests

```bash
pytest
```

Score tests compare this engine with results produced by the prototype's JavaScript methodology.
