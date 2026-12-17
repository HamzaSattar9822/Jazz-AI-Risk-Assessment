"""Live progressive semantic and signed API evaluation."""

import argparse
import csv
import json
import statistics
import time
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import current_user
from app.api.gatekeeper_router import router
from app.services.gatekeeper_state import signing_available

FIELDS = {"data", "decisions", "actions"}

CASES = [
    (
        "PRG-001",
        "Blu marketing platform",
        "Blu is an end-to-end AI marketing platform that "
        "combines 17 autonomous marketing and media agents "
        "into an assembly line designed to replicate the "
        "entire marketing process that brings our campaign "
        "timeline from 33 days to 330 minutes.",
        ["data"],
        "user data",
    ),
    (
        "PRG-002",
        "Loan recommendations",
        "AI recommends suitable loan products to customers.",
        ["data"],
        "Customer data.",
    ),
    (
        "PRG-003",
        "Employee training",
        "AI recommends training courses to employees.",
        ["data"],
        "Employee records.",
    ),
    (
        "PRG-004",
        "Fraud detection",
        "AI uses transaction data to predict fraud.",
        ["actions"],
        "Sends alerts.",
    ),
    (
        "PRG-005",
        "Product recommendations",
        "AI recommends suitable mobile packages.",
        ["data"],
        "Account data.",
    ),
    (
        "PRG-006",
        "Network monitoring",
        "AI uses network logs to detect faults.",
        ["actions"],
        "Creates maintenance tickets.",
    ),
    (
        "PRG-007",
        "Executive reporting",
        "AI generates management reports.",
        ["data"],
        "Sales records.",
    ),
    (
        "PRG-008",
        "Customer churn",
        "AI predicts customer churn using subscription history.",
        ["actions"],
        "Displays the predictions.",
    ),
    (
        "PRG-009",
        "Insurance recommendations",
        "AI recommends suitable insurance policies.",
        ["data"],
        "Customer information.",
    ),
    (
        "PRG-010",
        "Demand forecasting",
        "AI uses historical sales data to forecast demand.",
        ["actions"],
        "Emails forecasts to managers.",
    ),
]


def build_client():
    app = FastAPI()
    app.include_router(router)

    # Isolated test identity. No real account is modified.
    app.dependency_overrides[current_user] = (
        lambda: SimpleNamespace(id=999001)
    )

    paths = [
        route.path
        for route in app.routes
        if route.path.endswith("/validate")
        and "POST" in getattr(route, "methods", set())
    ]

    if len(paths) != 1:
        raise RuntimeError(
            "Unable to identify gatekeeper endpoint."
        )

    return TestClient(app), paths[0]


def request(client, endpoint, payload):
    start = time.perf_counter()

    response = client.post(endpoint, json=payload)

    elapsed = round(time.perf_counter() - start, 3)

    response.raise_for_status()

    return response.json(), elapsed


def run_case(client, endpoint, case):
    cid, name, description, expected, answer = case

    row = {
        "id": cid,
        "name": name,
        "description": description,
        "clarification": answer,
        "expected_initial_missing": expected,
        "verdict": "FAIL",
    }

    try:
        initial, initial_time = request(
            client,
            endpoint,
            {
                "description": description,
                "answers": [],
            },
        )

        row["initial_latency"] = initial_time
        row["actual_initial_missing"] = initial.get("missing")
        row["initial_status"] = initial.get("status")

        token = initial.get("validationState")

        row["signed_state_received"] = bool(token)

        if not initial.get("validated"):
            raise AssertionError(
                "Initial validation unavailable"
            )

        if set(initial.get("missing", [])) != set(expected):
            raise AssertionError(
                "Initial semantic classification mismatch"
            )

        if not token:
            raise AssertionError(
                "Signed validation state not returned"
            )

        previous_fields = deepcopy(initial["fields"])

        question = initial.get("nextQuestion") or (
            previous_fields[expected[0]].get("question")
        )

        if not question:
            raise AssertionError(
                "Missing clarification question"
            )

        final, final_time = request(
            client,
            endpoint,
            {
                "description": description,
                "answers": [
                    {
                        "question": question,
                        "answer": answer,
                    }
                ],
                "previous_state": {
                    "token": token,
                    "fields": previous_fields,
                },
            },
        )

        row["clarification_latency"] = final_time
        row["final_status"] = final.get("status")
        row["final_missing"] = final.get("missing")
        row["new_signed_state_received"] = bool(
            final.get("validationState")
        )

        row["preserved_fields"] = []
        row["changed_fields"] = []

        for field in FIELDS - set(expected):

            before = previous_fields[field]
            after = final.get("fields", {}).get(field, {})

            unchanged = (
                after.get("status") == "complete"
                and before.get("value") == after.get("value")
                and before.get("evidence") == after.get("evidence")
            )

            if unchanged:
                row["preserved_fields"].append(field)
            else:
                row["changed_fields"].append(field)

        assert final.get("validated"), (
            "Progressive validation unavailable"
        )

        assert final.get("complete"), (
            "Progressive validation incomplete"
        )

        assert final.get("missing") == [], (
            "Unexpected missing fields"
        )

        assert not row["changed_fields"], (
            "Previously verified fields changed"
        )

        assert row["new_signed_state_received"], (
            "Updated signed state not issued"
        )

        assert set(final.get("fields", {})) == FIELDS, (
            "Invalid field structure"
        )

        assert all(
            field.get("status") == "complete"
            for field in final["fields"].values()
        ), "Incomplete field status"

        row["verdict"] = "PASS"

    except Exception as exc:
        row["error"] = (
            type(exc).__name__
        )

        if isinstance(exc, AssertionError):
            row["reason"] = str(exc)

    return row


def save_results(out, rows):
    out.mkdir(parents=True, exist_ok=True)

    failures = [
        row for row in rows
        if row["verdict"] != "PASS"
    ]

    latencies = [
        row["clarification_latency"]
        for row in rows
        if "clarification_latency" in row
    ]

    summary = {
        "batch": "B01",
        "total": len(rows),
        "passed": len(rows) - len(failures),
        "failed": len(failures),
        "pass_rate": round(
            100 * (len(rows) - len(failures)) / len(rows),
            2,
        ) if rows else 0,
        "average_clarification_latency": (
            round(statistics.mean(latencies), 3)
            if latencies else None
        ),
        "maximum_clarification_latency": (
            max(latencies) if latencies else None
        ),
    }

    for filename, data in [
        ("results.json", rows),
        ("failures.json", failures),
        ("summary.json", summary),
    ]:
        (out / filename).write_text(
            json.dumps(data, indent=2),
            encoding="utf-8",
        )

    columns = sorted({
        key for row in rows for key in row
    })

    with (out / "results.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=columns
        )
        writer.writeheader()
        writer.writerows(rows)

    return summary


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()

    if not signing_available():
        raise SystemExit(
            "Secure signing unavailable."
        )

    out = Path(args.output)
    client, endpoint = build_client()

    rows = []

    print("BATCH 01 - Progressive field preservation")
    print("Live LLM inference enabled")
    print("Signed gatekeeper router enabled")
    print("No tokens saved in evidence")
    print()

    with client:
        for case in CASES[:args.limit]:
            row = run_case(client, endpoint, case)
            rows.append(row)

            print(
                f"{row['id']} | "
                f"{row['verdict']} | "
                f"{row['name']} | "
                f"Clarification: "
                f"{row.get('clarification_latency', 'N/A')}s",
                flush=True,
            )

            if row["verdict"] != "PASS":
                print(
                    row.get("reason", row.get("error")),
                    flush=True,
                )

            save_results(out, rows)

    summary = save_results(out, rows)

    print(json.dumps(summary, indent=2))

    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
