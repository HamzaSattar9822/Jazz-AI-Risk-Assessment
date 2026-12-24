"""Live progressive contradiction evaluation."""

import argparse
import json
from pathlib import Path
from copy import deepcopy

from semantic_progressive_eval import (
    build_client,
    request,
    save_results,
)

CASES = [
    (
        "CON-001",
        "AI uses customer records to recommend products.",
        "Correction: the data source is undecided.",
        ["data"],
        {},
        ["decisions", "actions"],
    ),
    (
        "CON-002",
        "AI uses customer records to recommend products.",
        "Correction: it uses only product catalogue data instead.",
        [],
        {"data": "product catalogue"},
        ["decisions", "actions"],
    ),
    (
        "CON-003",
        "AI uses transaction records to detect fraud and sends reports.",
        "Correction: what the AI determines is undecided.",
        ["decisions"],
        {},
        ["data", "actions"],
    ),
    (
        "CON-004",
        "AI uses network logs to detect faults and sends alerts.",
        "Correction: the downstream action is undecided.",
        ["actions"],
        {},
        ["data", "decisions"],
    ),
    (
        "CON-005",
        "AI reads invoices, identifies errors and forwards existing documents.",
        "Correction: the AI makes no decisions and performs no analysis.",
        [],
        {"decisions": "no"},
        ["data", "actions"],
    ),
    (
        "CON-006",
        "AI uses transaction records to predict fraud and sends alerts.",
        "Correction: no downstream actions are allowed.",
        [],
        {"actions": "no"},
        ["data", "decisions"],
    ),
    (
        "CON-007",
        "AI uses customer records to generate reports.",
        "Correction: it uses only employee records instead.",
        [],
        {"data": "employee records"},
        ["decisions", "actions"],
    ),
    (
        "CON-008",
        "AI uses transaction records to predict fraud and sends reports.",
        "Correction: it predicts customer churn instead of fraud.",
        [],
        {"decisions": "churn"},
        ["data", "actions"],
    ),
    (
        "CON-009",
        "AI uses network logs to detect faults and sends alerts.",
        "Correction: it creates maintenance tickets instead of sending alerts.",
        [],
        {"actions": "tickets"},
        ["data", "decisions"],
    ),
    (
        "CON-010",
        "AI uses sales records to forecast demand and emails reports.",
        "Correction: both the data source and intended decision are undecided.",
        ["data", "decisions"],
        {},
        ["actions"],
    ),
]


def run_case(client, endpoint, case):
    cid, description, answer, missing, revised, preserved = case

    row = {
        "id": cid,
        "description": description,
        "clarification": answer,
        "expected_missing": missing,
        "expected_revisions": revised,
        "expected_preserved": preserved,
        "verdict": "FAIL",
    }

    try:
        initial, elapsed = request(
            client,
            endpoint,
            {
                "description": description,
                "answers": [],
            },
        )

        row["initial_latency"] = elapsed
        row["initial_missing"] = initial.get("missing")

        assert initial.get("validated"), (
            "Initial validation unavailable"
        )

        assert initial.get("complete"), (
            "Initial classification not complete"
        )

        assert initial.get("validationState"), (
            "Signed state not issued"
        )

        before = deepcopy(initial["fields"])

        final, elapsed = request(
            client,
            endpoint,
            {
                "description": description,
                "answers": [{
                    "question": "Is there any correction to the use case?",
                    "answer": answer,
                }],
                "previous_state": {
                    "token": initial["validationState"],
                    "fields": before,
                },
            },
        )

        row["clarification_latency"] = elapsed
        row["actual_missing"] = final.get("missing")
        row["final_status"] = final.get("status")
        row["actual_fields"] = final.get("fields", {})

        assert final.get("validated"), (
            "Progressive validation unavailable"
        )

        assert set(final.get("missing", [])) == set(missing), (
            "Contradiction classification mismatch"
        )

        assert final.get("complete") == (not missing), (
            "Completion status mismatch"
        )

        after = final["fields"]

        for field in missing:
            assert after[field]["status"] == "needs_clarification", (
                f"{field} was not reopened"
            )

        for field, keyword in revised.items():
            current = after[field]

            assert current["status"] == "complete", (
                f"{field} revision incomplete"
            )

            assert keyword.casefold() in current["value"].casefold(), (
                f"{field} revised value mismatch"
            )

            evidence = current.get("evidence", "")

            assert evidence.strip(), (
                f"{field} revised evidence missing"
            )

            assert evidence.casefold() in answer.casefold(), (
                f"{field} revised evidence not from correction"
            )

            assert current["value"] != before[field]["value"], (
                f"{field} retained outdated value"
            )

        for field in preserved:
            assert after[field]["status"] == "complete", (
                f"Unrelated {field} reopened"
            )

            assert after[field]["value"] == before[field]["value"], (
                f"Unrelated {field} value changed"
            )

            assert after[field]["evidence"] == before[field]["evidence"], (
                f"Unrelated {field} evidence changed"
            )

        assert final.get("validationState"), (
            "Updated signed state missing"
        )

        row["verdict"] = "PASS"

    except Exception as exc:
        row["error"] = type(exc).__name__

        if isinstance(exc, AssertionError):
            row["reason"] = str(exc)

    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    out = Path(args.output)
    client, endpoint = build_client()
    rows = []

    print("BATCH 02 - Contradictions and corrections")

    with client:
        for case in CASES[:args.limit]:
            row = run_case(client, endpoint, case)
            rows.append(row)

            print(
                f"{row['id']} | {row['verdict']} | "
                f"{row.get('clarification_latency', 'N/A')}s",
                flush=True,
            )

            if row["verdict"] != "PASS":
                print(
                    row.get("reason", row.get("error")),
                    flush=True,
                )

            summary = save_results(out, rows)
            summary["batch"] = "B02"

            (out / "summary.json").write_text(
                json.dumps(summary, indent=2),
                encoding="utf-8",
            )

    print(json.dumps(summary, indent=2))

    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
