"""Signed gatekeeper state security evaluation."""

import argparse
import importlib
from pathlib import Path
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt

from app.services import gatekeeper_state as state

from semantic_progressive_eval import (
    build_client,
    save_results,
)

import json

api = importlib.import_module(
    "app.api.gatekeeper_router"
)

USER_ID = 999001

DESCRIPTION = (
    "AI recommends products to customers."
)

HISTORY = [{
    "question": "What data will the AI use?",
    "answer": "Customer records.",
}]

FIELDS = {
    "data": {
        "status": "needs_clarification",
        "value": "",
        "evidence": "",
        "question": "What data will the AI use?",
    },
    "decisions": {
        "status": "complete",
        "value": "Recommends products",
        "evidence": "recommends products",
        "question": "",
    },
    "actions": {
        "status": "complete",
        "value": "Provides recommendations",
        "evidence": "recommends products",
        "question": "",
    },
}


def token():
    return state.issue_state(
        USER_ID, DESCRIPTION, [], FIELDS
    )


def verify(value, user=USER_ID,
           description=DESCRIPTION,
           answers=None, fields=None):

    return state.verify_state(
        value,
        user,
        description,
        [] if answers is None else answers,
        FIELDS if fields is None else fields,
    )


def sec001():
    assert verify(token()) == 0


def sec002():
    parts = token().split(".")

    parts[2] = (
        ("A" if parts[2][0] != "A" else "B")
        + parts[2][1:]
    )

    assert verify(".".join(parts)) is None


def sec003():
    modified = deepcopy(FIELDS)

    modified["data"]["status"] = "complete"
    modified["data"]["value"] = "Invented data"

    assert verify(
        token(), fields=modified
    ) is None


def sec004():
    assert verify(
        token(), user=999002
    ) is None


def sec005():
    assert verify(
        token(),
        description="AI automatically approves loans.",
    ) is None


def sec006():
    signed = state.issue_state(
        USER_ID,
        DESCRIPTION,
        HISTORY,
        FIELDS,
    )

    modified = deepcopy(HISTORY)

    modified[0]["answer"] = "Different records."

    assert verify(
        signed, answers=modified
    ) is None


def sec007():

    key = state._signing_key()

    claims = jwt.decode(
        token(),
        key,
        algorithms=["HS256"],
        audience=state.PURPOSE,
        issuer=state.PURPOSE,
    )

    claims["iat"] = (
        datetime.now(timezone.utc)
        - timedelta(minutes=60)
    )

    claims["exp"] = (
        datetime.now(timezone.utc)
        - timedelta(minutes=30)
    )

    expired = jwt.encode(
        claims, key, algorithm="HS256"
    )

    assert verify(expired) is None


def mock_result():
    fields = deepcopy(FIELDS)

    fields["data"] = {
        "status": "complete",
        "value": "Customer records",
        "evidence": "Customer records.",
        "question": "",
    }

    return {
        "status": "complete",
        "validated": True,
        "retryable": False,
        "complete": True,
        "fields": fields,
        "missing": [],
        "nextQuestion": "",
        "message": "",
        "errorCode": None,
    }


def api_payload(signed):
    return {
        "description": DESCRIPTION,
        "answers": deepcopy(HISTORY),
        "previous_state": {
            "token": signed,
            "fields": deepcopy(FIELDS),
        },
    }


def sec008():

    client, endpoint = build_client()

    with client:
        with patch.object(
            api,
            "validate_definition",
            return_value=mock_result(),
        ) as mocked:

            response = client.post(
                endpoint,
                json=api_payload("invalid-token"),
            )

            assert response.status_code == 200
            assert response.json()["validated"]

            kwargs = mocked.call_args.kwargs

            assert not kwargs.get("previous_result")
            assert response.json()["validationState"]


def sec009():

    client, endpoint = build_client()

    with client:
        with patch.object(
            api,
            "validate_definition",
            return_value=mock_result(),
        ) as mocked:

            response = client.post(
                endpoint,
                json=api_payload(token()),
            )

            assert response.status_code == 200

            kwargs = mocked.call_args.kwargs

            assert kwargs["previous_result"]["validated"]

            assert (
                kwargs["previous_result"]["fields"]
                == FIELDS
            )

            assert kwargs["previous_answer_count"] == 0

            assert response.json()["validationState"]


def sec010():

    signed = token()

    client, endpoint = build_client()

    with client:
        with patch.object(
            api,
            "signing_available",
            return_value=False,
        ):
            with patch.object(
                api,
                "validate_definition",
                return_value=mock_result(),
            ) as mocked:

                response = client.post(
                    endpoint,
                    json=api_payload(signed),
                )

                assert response.status_code == 200

                result = response.json()

                assert result["validated"]
                assert result["complete"]
                assert result["validationState"] is None

                assert not mocked.call_args.kwargs.get(
                    "previous_result"
                )


CASES = [
    ("SEC-001", "Valid signed state", sec001),
    ("SEC-002", "Tampered signature", sec002),
    ("SEC-003", "Modified fields", sec003),
    ("SEC-004", "Different user identity", sec004),
    ("SEC-005", "Modified description", sec005),
    ("SEC-006", "Modified history", sec006),
    ("SEC-007", "Expired token", sec007),
    ("SEC-008", "Invalid token API fallback", sec008),
    ("SEC-009", "Valid token API integration", sec009),
    ("SEC-010", "Signing unavailable fallback", sec010),
]


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    if not state.signing_available():
        raise SystemExit("Secure signing unavailable.")

    rows = []
    out = Path(args.output)

    print("BATCH 04 - Signed-state security")
    print("Controlled security tests")
    print("No live LLM inference required")
    print("No signing secrets or tokens saved")
    print()

    for cid, name, check in CASES:

        row = {
            "id": cid,
            "name": name,
            "verdict": "FAIL",
        }

        try:
            check()
            row["verdict"] = "PASS"

        except Exception as exc:
            row["error"] = type(exc).__name__

        rows.append(row)

        print(
            f"{cid} | {row['verdict']} | {name}",
            flush=True,
        )

        summary = save_results(out, rows)
        summary["batch"] = "B04"

        (out / "summary.json").write_text(
            json.dumps(summary, indent=2),
            encoding="utf-8",
        )

    print(json.dumps(summary, indent=2))

    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
