#!/usr/bin/env python3
"""Create 3 scored demo submissions for the admin inbox (localhost)."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.methodology.engine import CONTROL_FACTORS, IMPACT_FACTORS, LIKELIHOOD_FACTORS  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
DAY = datetime.now(timezone.utc).strftime("%Y%m%d")


def call(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE.rstrip("/") + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def login(email: str) -> str:
    password = "RAI-jazz" if email.lower() in {"admin", "admin@jazz.example"} else "JazzDemo-2026"
    return call("POST", "/api/v1/auth/login", body={"email": email, "password": password})[
        "accessToken"
    ]


def uniform(score: int) -> dict:
    return {
        "impact": {g: {n: score for n in names} for g, names in IMPACT_FACTORS.items()},
        "likelihood": {g: {n: score for n in names} for g, names in LIKELIHOOD_FACTORS.items()},
        "controls": {n: score for n in CONTROL_FACTORS},
    }


CASES = [
    {
        "referenceId": f"SYRA-{DAY}-DEMO1",
        "score": 2,
        "payload": {
            "referenceId": f"SYRA-{DAY}-DEMO1",
            "category": "AI By Us",
            "screening": {"data": "Yes", "decision": "Yes", "action": "No"},
            "aiSystem": {
                "name": "Churn prediction assistant",
                "businessOwner": "Fatima Ali",
                "businessUnit": "Technology",
                "summary": "Predict prepaid churn and recommend retention offers.",
                "description": "We are building a model that scores prepaid subscribers for likely churn and recommends retention bundles for CRM agents to review before any offer is sent.",
            },
            "conditionalInformation": {
                "data": {"externalProcessing": "No"},
                "decision": {"humanReview": "Always"},
                "businessValue": {
                    "segment": "Consumer-Facing AI",
                    "valueDriver": "Revenue Uplift",
                    "annualValue": "USD 120,000",
                    "investmentCost": "USD 40,000",
                    "spendingToDate": "USD 8,000",
                    "hoursSaved": "900",
                },
            },
        },
    },
    {
        "referenceId": f"SYRA-{DAY}-DEMO2",
        "score": 3,
        "payload": {
            "referenceId": f"SYRA-{DAY}-DEMO2",
            "category": "AI For Us",
            "screening": {"data": "Yes", "decision": "No", "action": "No"},
            "aiSystem": {
                "name": "NOC alarm summarizer",
                "businessOwner": "Fatima Ali",
                "businessUnit": "Technology",
                "summary": "Summarize NOC alarms into plain-language incident briefs.",
                "description": "We want to roll out an enterprise LLM assistant that reads network alarm streams and drafts incident summaries for NOC shift leads, who review every brief before it is shared.",
            },
            "conditionalInformation": {
                "aiForUs": {
                    "toolOrPlatform": "Azure OpenAI",
                    "accessMethod": "JazzWorld enterprise / corporate account",
                },
                "data": {"externalProcessing": "Yes"},
                "businessValue": {
                    "segment": "Internal Operations",
                    "valueDriver": "Efficiency",
                    "annualValue": "USD 75,000",
                    "investmentCost": "USD 25,000",
                    "spendingToDate": "USD 5,000",
                    "hoursSaved": "1500",
                },
            },
        },
    },
    {
        "referenceId": f"SYRA-{DAY}-DEMO3",
        "score": 4,
        "payload": {
            "referenceId": f"SYRA-{DAY}-DEMO3",
            "category": "AI Against Us",
            "screening": {"data": "Yes", "decision": "Yes", "action": "Yes"},
            "aiSystem": {
                "name": "Deepfake payment fraud watch",
                "businessOwner": "Fatima Ali",
                "businessUnit": "Cybersecurity",
                "summary": "Assess executive voice-clone payment fraud risk.",
                "description": "We have seen voice-cloned calls impersonating executives and asking finance to approve urgent payments. This request assesses the AI-enabled deepfake fraud threat against payment processes.",
            },
            "conditionalInformation": {
                "aiAgainstUs": {"threatTypes": ["Deepfake / impersonation", "Fraud / scam"]},
                "data": {"externalProcessing": "No"},
                "decision": {"humanReview": "Always"},
                "action": {"autonomy": "Advisory only - it cannot take action"},
                "businessValue": {
                    "segment": "Corporate AI",
                    "valueDriver": "Governance",
                    "annualValue": "USD 30,000",
                    "investmentCost": "USD 10,000",
                    "spendingToDate": "USD 1,000",
                    "hoursSaved": "200",
                },
            },
        },
    },
]


def main() -> None:
    requester = login("fatima.ali@jazz.example")
    reviewer = login("rahim.qureshi@jazz.example")
    admin = login("Admin")
    me = call("GET", "/api/v1/auth/me", token=admin)
    print("admin", me.get("email"), me.get("role"), me.get("roles"))

    for case in CASES:
        ref = case["referenceId"]
        try:
            created = call("POST", "/api/v1/submissions", token=requester, body=case["payload"])
            print("created", created.get("referenceId"), created.get("duplicateCheck"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode()
            if exc.code in (409, 422) and "already" in detail.lower():
                print("exists", ref)
            else:
                # Reference collision: continue to assessment if already present
                print("create_status", exc.code, detail[:200])
        assessed = call(
            "POST",
            f"/api/v1/submissions/{ref}/assessment",
            token=reviewer,
            body={
                "scores": uniform(case["score"]),
                "notes": f"Demo RAIO score (uniform {case['score']}).",
                "humanReview": {"status": "APPROVED", "reviewedBy": "rahim.qureshi@jazz.example"},
            },
        )
        result = (assessed.get("assessment") or {}).get("result") or {}
        gov = result.get("residualRiskGovernance") or {}
        print(
            "scored",
            ref,
            "score=",
            result.get("residualRiskScore"),
            "tier=",
            gov.get("tier"),
            "severity=",
            gov.get("severity"),
        )

    listed = call("GET", "/api/v1/submissions", token=admin)
    print("admin_list_count", len(listed.get("requests") or []))
    for row in listed.get("requests") or []:
        print(
            row.get("referenceId"),
            "sim=",
            row.get("similarity"),
            "risk=",
            row.get("residualRiskScore"),
            "tier=",
            row.get("residualRiskTier"),
            "by=",
            row.get("requesterEmail"),
        )


if __name__ == "__main__":
    main()
