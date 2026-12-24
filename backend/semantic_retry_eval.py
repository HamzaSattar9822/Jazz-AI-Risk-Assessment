"""Gatekeeper failure and recovery evaluation."""

import argparse
import json
import importlib
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch

import httpx

from semantic_progressive_eval import (
    build_client,
    request,
    save_results,
)

service = importlib.import_module(
    "app.services.gatekeeper"
)

DESCRIPTION = (
    "AI recommends suitable loan products to customers."
)

FIELDS = {"data", "decisions", "actions"}


def initial_payload():
    return {
        "description": DESCRIPTION,
        "answers": [],
    }


def assert_safe_failure(result):

    assert result.get("status") == "unavailable", (
        "Failure not reported as unavailable"
    )

    assert result.get("validated") is False, (
        "Failed request marked validated"
    )

    assert result.get("complete") is False, (
        "Failed request marked complete"
    )

    assert result.get("retryable") is True, (
        "Retry option unavailable"
    )

    assert not result.get("validationState"), (
        "Trusted state issued for failed validation"
    )


def ret001(client, endpoint):

    with patch.object(
        service.httpx,
        "post",
        side_effect=httpx.ReadTimeout(
            "Simulated LLM timeout"
        ),
    ):

        result, _ = request(
            client,
            endpoint,
            initial_payload(),
        )

        assert_safe_failure(result)


def ret002(client, endpoint):

    with patch.object(
        service.httpx,
        "post",
        side_effect=httpx.ConnectError(
            "Simulated service unavailable"
        ),
    ):

        result, _ = request(
            client,
            endpoint,
            initial_payload(),
        )

        assert_safe_failure(result)


def ret003(client, endpoint):

    malformed_response = httpx.Response(
        200,
        json={
            "choices": [{
                "message": {
                    "content": "Invalid JSON response"
                },
                "finish_reason": "stop",
            }]
        },
        request=httpx.Request(
            "POST",
            "https://example.invalid",
        ),
    )

    with patch.object(
        service.httpx,
        "post",
        return_value=malformed_response,
    ):

        result, _ = request(
            client,
            endpoint,
            initial_payload(),
        )

        assert_safe_failure(result)


def prepare_progressive(client, endpoint):

    initial, _ = request(
        client,
        endpoint,
        initial_payload(),
    )

    assert initial.get("validated"), (
        "Initial validation unavailable"
    )

    assert set(initial.get("missing", [])) == {
        "data"
    }, "Unexpected initial classification"

    assert initial.get("validationState"), (
        "Initial signed state missing"
    )

    fields = deepcopy(initial["fields"])

    question = (
        initial.get("nextQuestion")
        or fields["data"]["question"]
    )

    assert question, "Missing clarification question"

    payload = {
        "description": DESCRIPTION,
        "answers": [{
            "question": question,
            "answer": "Customer records.",
        }],
        "previous_state": {
            "token": initial["validationState"],
            "fields": fields,
        },
    }

    return payload, fields


def ret004(client, endpoint):

    payload, _ = prepare_progressive(
        client, endpoint
    )

    with patch.object(
        service.httpx,
        "post",
        side_effect=httpx.ReadTimeout(
            "Simulated clarification timeout"
        ),
    ):

        result, _ = request(
            client,
            endpoint,
            payload,
        )

        assert_safe_failure(result)


def ret005(client, endpoint):

    payload, before = prepare_progressive(
        client, endpoint
    )

    retained = deepcopy(payload)

    # First clarification attempt fails.
    with patch.object(
        service.httpx,
        "post",
        side_effect=httpx.ConnectError(
            "Simulated temporary service failure"
        ),
    ):

        failed, _ = request(
            client,
            endpoint,
            payload,
        )

        assert_safe_failure(failed)

    # The exact same request is retried after recovery.
    assert payload == retained, (
        "Original request changed before retry"
    )

    recovered, elapsed = request(
        client,
        endpoint,
        retained,
    )

    assert recovered.get("validated"), (
        "Retry validation failed"
    )

    assert recovered.get("complete"), (
        "Retry did not complete validation"
    )

    assert recovered.get("missing") == [], (
        "Fields remain missing after recovery"
    )

    assert recovered.get("validationState"), (
        "New signed state missing after recovery"
    )

    after = recovered["fields"]

    assert set(after) == FIELDS

    for field in ("decisions", "actions"):

        assert after[field]["status"] == "complete", (
            f"{field} reopened after retry"
        )

        assert (
            before[field]["value"]
            == after[field]["value"]
        ), f"{field} value changed after retry"

        assert (
            before[field]["evidence"]
            == after[field]["evidence"]
        ), f"{field} evidence changed after retry"

    assert after["data"]["status"] == "complete"

    evidence = after["data"].get("evidence", "")

    assert evidence.strip()

    assert evidence.casefold() in (
        "Customer records.".casefold()
    ), "Data evidence mismatch"

    return elapsed


CASES = [
    ("RET-001", "LLM timeout", ret001),
    ("RET-002", "Service unavailable", ret002),
    ("RET-003", "Malformed model response", ret003),
    ("RET-004", "Progressive validation failure", ret004),
    ("RET-005", "Successful recovery and retry", ret005),
]


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    out = Path(args.output)
    client, endpoint = build_client()

    rows = []

    print("BATCH 06 - Failure and retry handling")
    print("Controlled failures and live recovery")
    print("No production service interruption")
    print("No tokens saved")
    print()

    with client:

        for cid, name, check in CASES:

            row = {
                "id": cid,
                "name": name,
                "verdict": "FAIL",
            }

            try:

                elapsed = check(client, endpoint)

                if elapsed is not None:
                    row["clarification_latency"] = elapsed

                row["verdict"] = "PASS"

            except Exception as exc:

                row["error"] = type(exc).__name__

                if isinstance(exc, AssertionError):
                    row["reason"] = str(exc)

            rows.append(row)

            print(
                f"{cid} | {row['verdict']} | {name}",
                flush=True,
            )

            if row["verdict"] != "PASS":
                print(
                    row.get("reason", row.get("error")),
                    flush=True,
                )

            summary = save_results(out, rows)
            summary["batch"] = "B06"

            (out / "summary.json").write_text(
                json.dumps(summary, indent=2),
                encoding="utf-8",
            )

    print(json.dumps(summary, indent=2))

    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
