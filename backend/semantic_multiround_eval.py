"""Live multi-round progressive semantic evaluation."""

import argparse
import json
from pathlib import Path
from copy import deepcopy

from semantic_progressive_eval import (
    build_client,
    request,
    save_results,
)

FIELDS = {"data", "decisions", "actions"}

CASES = [
    (
        "MUL-001",
        "AI improves customer service.",
        ["data", "decisions", "actions"],
        [
            ("Customer records.", ["decisions", "actions"]),
            ("Recommends suitable packages.", []),
        ],
    ),
    (
        "MUL-002",
        "AI uses transaction records.",
        ["decisions", "actions"],
        [
            ("Predicts fraud.", ["actions"]),
            ("Sends alerts.", []),
        ],
    ),
    (
        "MUL-003",
        "AI improves network performance.",
        ["data", "decisions", "actions"],
        [
            ("Network logs.", ["decisions", "actions"]),
            ("Predicts equipment failures.", ["actions"]),
            ("Creates maintenance tickets.", []),
        ],
    ),
    (
        "MUL-004",
        "AI sends emails to employees.",
        ["data", "decisions"],
        [
            ("Employee records.", ["decisions"]),
            ("Identifies overdue training.", []),
        ],
    ),
    (
        "MUL-005",
        "AI recommends suitable loan products.",
        ["data"],
        [
            ("Not decided yet.", ["data"]),
            ("Customer data.", []),
        ],
    ),
    (
        "MUL-006",
        "AI uses sales records.",
        ["decisions", "actions"],
        [
            ("Forecasts demand.", ["actions"]),
            ("Not decided yet.", ["actions"]),
            ("Displays forecasts.", []),
        ],
    ),
    (
        "MUL-007",
        "AI improves operational efficiency.",
        ["data", "decisions", "actions"],
        [
            ("Internal records.", ["decisions", "actions"]),
            ("Identifies process delays.", ["actions"]),
            ("Emails reports.", []),
        ],
    ),
    (
        "MUL-008",
        "AI accesses account records.",
        ["decisions", "actions"],
        [
            ("Not decided yet.", ["decisions", "actions"]),
            ("Recommends repayment plans.", []),
        ],
    ),
    (
        "MUL-009",
        "AI identifies suspicious activity.",
        ["data", "actions"],
        [
            ("Transaction records.", ["actions"]),
            ("Routes cases to fraud officers.", []),
        ],
    ),
    (
        "MUL-010",
        "AI improves business operations.",
        ["data", "decisions", "actions"],
        [
            ("Sales data.", ["decisions", "actions"]),
            ("Predicts demand.", ["actions"]),
            ("Emails forecasts to managers.", []),
            (
                "Correction: it uses only inventory records instead.",
                []
            ),
        ],
    ),
]


def run_case(client, endpoint, case):
    cid, description, initial_missing, rounds = case

    row = {
        "id": cid,
        "description": description,
        "expected_initial_missing": initial_missing,
        "rounds": [],
        "verdict": "FAIL",
    }

    history = []

    try:
        current, elapsed = request(
            client,
            endpoint,
            {
                "description": description,
                "answers": [],
            },
        )

        row["initial_latency"] = elapsed
        row["actual_initial_missing"] = current.get("missing")

        assert current.get("validated"), (
            "Initial validation unavailable"
        )

        assert set(current.get("missing", [])) == set(
            initial_missing
        ), "Initial classification mismatch"

        assert current.get("validationState"), (
            "Initial signed state missing"
        )

        for index, (answer, expected) in enumerate(rounds, 1):

            before = deepcopy(current["fields"])

            question = (
                current.get("nextQuestion")
                or "Is there any correction to the use case?"
            )

            history.append({
                "question": question,
                "answer": answer,
            })

            result, elapsed = request(
                client,
                endpoint,
                {
                    "description": description,
                    "answers": history,
                    "previous_state": {
                        "token": current["validationState"],
                        "fields": before,
                    },
                },
            )

            detail = {
                "round": index,
                "question": question,
                "answer": answer,
                "expected_missing": expected,
                "actual_missing": result.get("missing"),
                "latency": elapsed,
                "status": result.get("status"),
                "fields": result.get("fields", {}),
                "signed_state_received": bool(
                    result.get("validationState")
                ),
                "verdict": "FAIL",
            }

            row["rounds"].append(detail)

            assert result.get("validated"), (
                f"Round {index}: validation unavailable"
            )

            assert set(result.get("missing", [])) == set(
                expected
            ), f"Round {index}: classification mismatch"

            assert result.get("complete") == (not expected), (
                f"Round {index}: incorrect completion status"
            )

            assert result.get("validationState"), (
                f"Round {index}: signed state missing"
            )

            after = result["fields"]

            for field in FIELDS:

                # The final round of MUL-010 explicitly
                # corrects the previously confirmed data.
                if (
                    cid == "MUL-010"
                    and index == 4
                    and field == "data"
                ):
                    assert after[field]["status"] == "complete"

                    assert "inventory" in (
                        after[field]["value"].casefold()
                    ), "Corrected data not recognised"

                    assert after[field]["evidence"].strip()

                    assert (
                        after[field]["evidence"].casefold()
                        in answer.casefold()
                    ), "Correction evidence mismatch"

                    continue

                if before[field]["status"] == "complete":

                    assert after[field]["status"] == "complete", (
                        f"Round {index}: {field} reopened"
                    )

                    assert (
                        before[field]["value"]
                        == after[field]["value"]
                    ), f"Round {index}: {field} value changed"

                    assert (
                        before[field]["evidence"]
                        == after[field]["evidence"]
                    ), f"Round {index}: {field} evidence changed"

            detail["verdict"] = "PASS"
            current = result

        row["final_missing"] = current.get("missing")

        assert current.get("complete"), (
            "Final validation incomplete"
        )

        row["verdict"] = "PASS"

    except Exception as exc:

        row["error"] = type(exc).__name__

        if isinstance(exc, AssertionError):
            row["reason"] = str(exc)

    latencies = [
        item["latency"]
        for item in row["rounds"]
    ]

    if latencies:
        row["clarification_latency"] = round(
            sum(latencies) / len(latencies), 3
        )

    return row


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    out = Path(args.output)
    client, endpoint = build_client()
    rows = []

    print("BATCH 03 - Multiple clarification rounds")

    with client:
        for case in CASES[:args.limit]:

            row = run_case(client, endpoint, case)
            rows.append(row)

            print(
                f"{row['id']} | {row['verdict']} | "
                f"Rounds: {len(row['rounds'])} | "
                f"Average: "
                f"{row.get('clarification_latency', 'N/A')}s",
                flush=True,
            )

            if row["verdict"] != "PASS":
                print(
                    row.get("reason", row.get("error")),
                    flush=True,
                )

            summary = save_results(out, rows)
            summary["batch"] = "B03"

            all_rounds = [
                item
                for result in rows
                for item in result["rounds"]
            ]

            summary["rounds_executed"] = len(all_rounds)

            summary["rounds_passed"] = sum(
                item["verdict"] == "PASS"
                for item in all_rounds
            )

            summary["average_round_latency"] = round(
                sum(item["latency"] for item in all_rounds)
                / len(all_rounds), 3
            ) if all_rounds else None

            summary["maximum_round_latency"] = max(
                (item["latency"] for item in all_rounds),
                default=None,
            )

            (out / "summary.json").write_text(
                json.dumps(summary, indent=2),
                encoding="utf-8",
            )

    print(json.dumps(summary, indent=2))

    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
