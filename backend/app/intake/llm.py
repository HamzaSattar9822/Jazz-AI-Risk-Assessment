"""Optional LLM extraction. Keyword extraction remains the fallback."""

from __future__ import annotations

import json
import logging
import re

import httpx

from app.config import Settings
from app.intake.catalog import (
    MONEY_AMOUNT_RE,
    SLOTS_BY_ID,
    parse_money,
    supports_data_external_yes,
    validate_answer,
)

logger = logging.getLogger(__name__)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


_EXTRACT_SLOT_IDS = (
    "category",
    "name",
    "segment",
    "valueDriver",
    "annualValue",
    "investmentCost",
    "spendingToDate",
    "hoursSaved",
    "sensitive",
    "decision",
    "action",
    "forTool",
    "forAccess",
    "threatTypes",
    "dataExternal",
    "humanReview",
    "autonomy",
)


def _slot_guide(only_ids: list[str] | None = None) -> list[dict]:
    """Compact field guide: ids + allowed values only (no long question text)."""
    wanted = set(only_ids) if only_ids else None
    guide = []
    for slot_id in _EXTRACT_SLOT_IDS:
        if wanted is not None and slot_id not in wanted:
            continue
        slot = SLOTS_BY_ID[slot_id]
        entry: dict = {"id": slot.id, "kind": slot.kind}
        if slot.option_values:
            entry["vals"] = slot.option_values
        guide.append(entry)
    if wanted is None or "summary" in wanted:
        guide.append({"id": "summary", "kind": "text", "max": 160})
    return guide


def _parse_content(content: str) -> dict:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Model returned empty or invalid content")

    text = content.strip()
    text = _FENCE.sub("", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("model did not return JSON")
    return json.loads(text[start : end + 1])


def _items_from_parsed(parsed: dict) -> list[dict]:
    """Accept compact or legacy extraction shapes without losing fields."""
    items: list[dict] = []
    # Reject echoed input payloads (schema/hints/text echoed back).
    if any(k in parsed for k in ("schema", "hints", "cat", "rules", "catEx", "description")):
        fields_obj = parsed.get("fields")
        if not isinstance(fields_obj, dict):
            return []

    raw_list = parsed.get("extractions")
    if isinstance(raw_list, list):
        for item in raw_list:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            # Skip schema-echo rows that only define kind/vals with no value.
            if "value" not in item and "v" not in item:
                continue
            items.append(
                {
                    "id": item.get("id"),
                    "value": item.get("value", item.get("v")),
                    "why": item.get("why", item.get("w", "")),
                }
            )
        if items:
            return items

    # Compact: {"fields": {"name": "X", "category": "AI For Us"}}
    # or {"fields": {"name": {"v": "X", "w": "..."}}}
    fields = parsed.get("fields")
    if isinstance(fields, dict):
        for slot_id, raw in fields.items():
            if isinstance(raw, dict):
                if "value" not in raw and "v" not in raw and "kind" in raw:
                    continue  # schema echo
                items.append(
                    {
                        "id": slot_id,
                        "value": raw.get("v", raw.get("value")),
                        "why": raw.get("w", raw.get("why", "")),
                    }
                )
            else:
                items.append({"id": slot_id, "value": raw, "why": ""})
        if items:
            return items

    # Flat: {"name": "X", "category": "AI For Us", ...}
    for slot_id, raw in parsed.items():
        if slot_id in ("extractions", "fields", "schema", "hints", "cat", "text", "stillEmpty"):
            continue
        if slot_id not in SLOTS_BY_ID and slot_id != "summary":
            continue
        if isinstance(raw, dict):
            if "value" not in raw and "v" not in raw:
                continue
            items.append(
                {
                    "id": slot_id,
                    "value": raw.get("v", raw.get("value")),
                    "why": raw.get("w", raw.get("why", "")),
                }
            )
        else:
            items.append({"id": slot_id, "value": raw, "why": ""})
    return items


_PLACEHOLDER = re.compile(
    r"^(?:n/?a|na|none|null|nil|unknown|tbd|not\s+(?:stated|specified|mentioned|provided|available|"
    r"given|applicable|sure)|-+\.?|—|–)$",
    re.I,
)


def is_placeholder_value(raw_value) -> bool:
    """True for N/A-style filler the model should omit instead of writing into the form."""
    if raw_value is None:
        return True
    if isinstance(raw_value, list):
        return len(raw_value) == 0
    text = str(raw_value).strip()
    if not text:
        return True
    return bool(_PLACEHOLDER.match(text))


def _accept(slot_id: str, raw_value, why: str) -> dict | None:
    slot = SLOTS_BY_ID.get(slot_id)
    if slot is None or slot.profile:
        return None
    # Summary is auto-filled but we still accept an LLM-written concise version.
    if slot.auto and slot.id != "summary":
        return None
    if is_placeholder_value(raw_value):
        return None
    try:
        value = validate_answer(slot, raw_value)
    except ValueError:
        return None
    reason = str(why or "").strip()[:240] or "from your description"
    return {"value": value, "why": reason, "source": "llm"}


_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "our",
    "this",
    "that",
    "from",
    "want",
    "build",
    "use",
    "case",
    "system",
    "tool",
    "about",
    "into",
    "onto",
    "a",
    "an",
    "to",
    "of",
    "in",
    "on",
    "or",
    "my",
    "we",
    "it",
    "is",
    "are",
}


def _content_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(token) > 2 and token not in _STOPWORDS
    }


_ZERO_SPEND_RE = re.compile(
    r"\b(no spending|nothing spent|not spent|spent nothing|no spend|haven'?t (started|spent)|"
    r"not (yet )?started)\b"
)
_THREAT_RE = re.compile(
    r"\b(threats?|attacks?|attackers?|deepfakes?|phishing|scams?|fraud\w*|impersonat\w*|"
    r"voice[- ]?clon\w*|malware|ransomware|social engineering|jailbreak\w*|prompt injection|adversarial)\b"
)


def _stated_amounts(text: str) -> set[float]:
    """Every number written in the text, both as written and with any multiplier applied."""
    amounts: set[float] = set()
    for match in re.finditer(MONEY_AMOUNT_RE, text or "", re.I):
        raw = match.group(0).strip()
        bare = re.search(r"\d[\d,]*(?:\.\d+)?", raw)
        if bare:
            amounts.add(float(bare.group(0).replace(",", "")))
        parsed = parse_money(raw)
        if parsed:
            amounts.add(parsed[0])
    return amounts


def drop_ungrounded_extractions(found: dict[str, dict], description: str) -> dict[str, dict]:
    """Drop invented names/tools/summaries that are not supported by the user's text.

    Gemma often copies the Copilot-for-finance category example when the prompt is vague.
    """
    if not found:
        return found
    desc = description or ""
    desc_tokens = _content_tokens(desc)
    cleaned = dict(found)

    for slot_id in ("name", "forTool"):
        hit = cleaned.get(slot_id)
        if not hit:
            continue
        value = str(hit.get("value") or "")
        value_tokens = _content_tokens(value)
        if value_tokens and not (value_tokens & desc_tokens):
            cleaned.pop(slot_id, None)

    summary = cleaned.get("summary")
    if summary:
        value = str(summary.get("value") or "")
        # Example leakage: Copilot/finance/etc. appear in summary but not in the request.
        leak_terms = ("copilot", "chatgpt", "credit line recommender", "deepfake", "voice-clon")
        if any(term in value.lower() for term in leak_terms) and not any(
            term in desc.lower() for term in leak_terms
        ):
            cleaned.pop("summary", None)

    # Never keep an invented outside-provider Yes — that wrongly fires the early warning.
    external = cleaned.get("dataExternal")
    if external and str(external.get("value") or "") == "Yes" and not supports_data_external_yes(desc):
        cleaned.pop("dataExternal", None)

    low = desc.lower()
    stated = _stated_amounts(desc)
    for slot_id in ("annualValue", "investmentCost", "spendingToDate"):
        hit = cleaned.get(slot_id)
        if not hit:
            continue
        match = re.search(MONEY_AMOUNT_RE, str(hit.get("value") or ""), re.I)
        parsed = parse_money(match.group(0).strip()) if match else None
        amount = parsed[0] if parsed else None
        if amount == 0 or (amount is None and slot_id == "spendingToDate"):
            grounded = slot_id == "spendingToDate" and bool(_ZERO_SPEND_RE.search(low))
        else:
            grounded = amount is not None and amount in stated
        if not grounded:
            cleaned.pop(slot_id, None)
    hours = cleaned.get("hoursSaved")
    if hours:
        numbers = {
            float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", str(hours.get("value") or ""))
        }
        if not (
            numbers
            and re.search(r"\b(hours?|hrs?|fte)\b", low)
            and numbers & stated
        ):
            cleaned.pop("hoursSaved", None)

    category = cleaned.get("category")
    if (
        category
        and category.get("value") == "AI Against Us"
        and not _THREAT_RE.search(low)
        and "against us" not in low
    ):
        cleaned.pop("category", None)
        cleaned.pop("threatTypes", None)

    return cleaned


def llm_extract(
    description: str,
    settings: Settings,
    focus_ids: list[str] | None = None,
) -> dict[str, dict] | None:
    if not settings.llm_configured:
        return None
    focus = [
        slot_id
        for slot_id in (focus_ids or [])
        if slot_id in SLOTS_BY_ID or slot_id == "summary"
    ]
    # Keep category rules tight; drop verbose question text & duplicate rule essays.
    system = (
        "You are an intake field extractor. Output JSON values only — never echo the input. "
        "No markdown, no analysis, no chain-of-thought. "
        "Omit fields not clearly supported. Never invent names, tools, amounts, or Yes/No. "
        "For choice fields use an exact vals entry. "
        "category: AI For Us=buy/roll out vendor AI; AI By Us=we build/train; "
        "AI Against Us=assess AI threats. Do not default to AI For Us. "
        "summary <=160 chars from the user text only. "
        'Return exactly: {"fields":{"<id>":"<value>",...}} '
        "Example: {\"fields\":{\"category\":\"AI For Us\",\"name\":\"Microsoft Copilot\",\"sensitive\":\"Yes\"}}"
    )
    if focus:
        system = (
            "Fill only stillEmpty ids. Output JSON values only — never echo the input. "
            "No markdown/reasoning. Omit unsupported fields. Never invent values. "
            "Choice fields: exact vals entry. "
            'Return exactly: {"fields":{"<id>":"<value>",...}}'
        )
    user_payload = {
        "text": description[:4000],
        "schema": _slot_guide(focus or None),
        "hints": [
            "Omit unknown fields.",
            "name/forTool only if stated.",
            "sensitive=Yes for confidential/financial/customer/employee data.",
            "decision=Yes if outcomes/approvals/pricing change; else No/omit.",
            "action=Yes if talks to people or sends/updates; No if drafts only.",
            "forTool only AI For Us; threatTypes only AI Against Us.",
            "segment: Consumer-Facing|Enterprise|Corporate|Internal Operations.",
            "valueDriver: Productivity|Revenue Uplift|Cost Reduction|Customer Experience|Efficiency|Governance|Other.",
            "money/hours only if stated.",
            "dataExternal=Yes only if outside vendor/cloud processes data.",
        ],
        "cat": {
            "AI For Us": "buy/roll out vendor product",
            "AI By Us": "build/train our model",
            "AI Against Us": "assess AI threat",
        },
    }
    if focus:
        user_payload["stillEmpty"] = focus
        user_payload["hints"] = ["Only stillEmpty ids.", *user_payload["hints"]]
    payload = {
        "model": settings.llm_model,
        "temperature": 0,
        # Cap completion: field map fits well under this; stops runaway/echo text.
        "max_tokens": 450,
        "messages": [
            {
                "role": "system",
                "content": system,
            },
            {
                "role": "user",
                "content": json.dumps(user_payload, ensure_ascii=False, separators=(",", ":")),
            },
        ],
    }
    if settings.llm_json_mode:
        payload["response_format"] = {"type": "json_object"}
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    try:
        response = None
        last_error = None
        for attempt in range(3):
            try:
                response = httpx.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=settings.llm_timeout_seconds,
                    verify=settings.llm_verify_ssl,
                )
                if response.status_code in {502, 503, 504} and attempt < 2:
                    last_error = httpx.HTTPStatusError(
                        f"{response.status_code} from LLM",
                        request=response.request,
                        response=response,
                    )
                    continue
                response.raise_for_status()
                break
            except httpx.TransportError as exc:
                last_error = exc
                if attempt == 2:
                    raise
        if response is None:
            raise last_error or RuntimeError("LLM request failed")
        content = response.json()["choices"][0]["message"]["content"]
        parsed = _parse_content(content)
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("LLM extraction failed, using keyword extractor: %s", exc)
        return None

    found = {}
    for item in _items_from_parsed(parsed):
        if not isinstance(item, dict):
            continue
        accepted = _accept(str(item.get("id") or ""), item.get("value"), item.get("why") or "")
        if accepted:
            found[str(item["id"])] = accepted
    return drop_ungrounded_extractions(found, description)
