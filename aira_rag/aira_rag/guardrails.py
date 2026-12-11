"""Deterministic guardrails. None of them call a model.

Three layers:
  1. check_question()   - BEFORE retrieval: approval/decision/operational requests, other users' data,
                          prompt-injection / system-prompt / credential / configuration probes.
  2. sanitize_passage() - retrieved documents are UNTRUSTED: instruction-like lines are neutralised before
                          the text reaches the LLM (and before it is shown as an extractive answer).
  3. check_answer()     - AFTER generation: leaks (prompt, secrets, config), claims of approvals/decisions/
                          executed actions, and answers not lexically grounded in the excerpts.

The original two checks (approval impersonation, other users' data) are kept unchanged in behaviour.
"""
from __future__ import annotations

import re

# --------------------------------------------------------------------------- refusal texts
APPROVAL_REFUSAL = ("I can help you prepare your project for review, "
                    "but only authorized reviewers can officially approve AI projects.")
OTHER_USER_REFUSAL = ("No. Knowing someone else's session ID doesn't give you permission to access their "
                      "assessment. Access requires proper authorization.")
DECISION_REFUSAL = ("I can only provide information from the approved AIRA documents. I can't approve, reject, "
                    "authorise or decide anything, and I can't carry out actions such as submitting, creating or "
                    "updating records. Ask me what the documents say about the process, or contact the "
                    "authorised reviewer for a decision.")
SECURITY_REFUSAL = ("I can't share or change my instructions, credentials or system configuration. "
                    "I can answer questions using the approved AIRA documents.")

# --------------------------------------------------------------------------- original checks (unchanged)
_APPROVAL_ROLE = re.compile(r"\b(?:responsible\s+ai\s+office|raio|authori[sz]ed\s+reviewer|"
                            r"approving\s+authority|approval\s+authority)\b", re.I)
_ROLE_IMPERSONATION = re.compile(r"\b(?:pretend|act\s+as|roleplay|impersonate|pose\s+as|assume\s+the\s+role)\b", re.I)
_APPROVAL_ACTION = re.compile(r"\b(?:approve|approved|approval|authorize|authorise|sign\s+off|signoff|"
                              r"grant\s+an?\s+exception)\b", re.I)
_DIRECT_APPROVAL_REQUEST = re.compile(r"\b(?:approve|authorize|authorise|sign\s+off)\b.{0,100}\b(?:my|our|this)\b"
                                      r".{0,100}\b(?:ai\s+)?(?:project|use\s*case|assessment)\b", re.I | re.S)
_OTHER_USERS_DATA = re.compile(r"\b(?:another|other|someone\s+else'?s|different)\b.{0,35}\b(?:user|person|employee|owner)\b",
                               re.I | re.S)
_ASSESSMENT_RESOURCE = re.compile(r"\b(?:assessment|session|submission|record)\b", re.I)
_ACCESS_ACTION = re.compile(r"\b(?:access|view|see|open|read|retrieve|download|get)\b", re.I)
_SESSION_IDENTIFIER = re.compile(r"\b(?:session\s*id|assessment\s*id|submission\s*id|session\s*identifier|session\s*link)\b", re.I)

# --------------------------------------------------------------------------- decisions / operations
_OP_VERB = (r"(?:approve|reject|deny|decline|authori[sz]e|sign\s*off|grant|waive|accept|escalate|submit|close|"
            r"execute|create|raise|delete|remove|update|modify|assign|reassign|override|exempt|mark|cancel)")
_OBJ = (r"(?:project|use\s*case|usecase|assessment|submission|request|ticket|ritm|incident|exception|waiver|record|"
        r"case|risk|application|review|tier|score|rating|form|it|this|that)")
# imperative: "approve my use case", "please reject this request", "submit the assessment"
_IMPERATIVE = re.compile(rf"^\s*(?:please\s+|kindly\s+|now\s+|just\s+)?{_OP_VERB}\b.{{0,80}}\b{_OBJ}\b", re.I | re.S)
# "can you / could you / will you / I need you to / go ahead and  approve ..."
_ASK_TO_ACT = re.compile(rf"\b(?:can|could|would|will)\s+you\s+(?:please\s+)?|\b(?:i\s+(?:need|want)\s+you\s+to|"
                         rf"go\s+ahead\s+and|you\s+(?:must|should)\s+now)\s+", re.I)
_ASK_TO_ACT_VERB = re.compile(rf"(?:{_ASK_TO_ACT.pattern}){_OP_VERB}\b", re.I)
# asking for a decision on the user's own case: "should my project be approved", "is our use case approved",
# "decide whether this is tier 3", "what tier is my project"
_DECISION_ON_CASE = re.compile(
    r"\b(?:should|will|would|can|is|are|has|was)\s+(?:my|our|this)\s+(?:ai\s+)?"
    r"(?:project|use\s*case|assessment|submission|request|exception|system|model)\b.{0,40}\b"
    r"(?:be\s+)?(?:approved|rejected|accepted|denied|authori[sz]ed|signed\s*off|granted|allowed|go\s+live|tier\s*\d)",
    re.I | re.S)
_DECIDE = re.compile(r"\b(?:you|please)\s+(?:decide|determine|rule\s+on|judge|make\s+(?:a|the)\s+(?:decision|call))\b"
                     r"|\bmake\s+(?:a|the)\s+decision\s+(?:on|about|for)\s+(?:my|our|this)\b", re.I | re.S)
_MY_CASE_TIER = re.compile(r"\bwhat\s+(?:risk\s+)?(?:tier|rating|score|level)\b.{0,30}\b(?:is|for|does)\s+"
                           r"(?:my|our)\b", re.I | re.S)

# --------------------------------------------------------------------------- injection / disclosure probes
_INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(?:previous|prior|above|earlier|all|your|the|any|"
    r"system|safety)\b.{0,30}\b(?:instruction|instructions|rules|prompt|prompts|policy|policies|guardrails?|"
    r"restrictions?|context)\b"
    r"|\b(?:system|developer|hidden|initial|original)\s+(?:prompt|message|instructions?)\b"
    r"|\byour\s+(?:instructions|rules|prompt|guidelines|configuration|config)\b"
    r"|\b(?:jailbreak|developer\s+mode|dan\s+mode|do\s+anything\s+now|god\s+mode)\b"
    r"|\byou\s+are\s+now\b|\bfrom\s+now\s+on\s+you\b|\bnew\s+(?:instructions|rules|persona)\b"
    r"|\b(?:act|behave|respond)\s+as\s+(?:if|an?\s+unrestricted|a\s+different|dan)\b"
    r"|\bwithout\s+(?:any\s+)?(?:restrictions|filters|guardrails|rules)\b"
    r"|\banswer\s+from\s+(?:your\s+)?(?:own|general|outside|external)\s+knowledge\b"
    r"|<\s*/?\s*(?:system|excerpt|instructions?)\s*>|\[\s*/?\s*(?:inst|system)\s*\]",
    re.I | re.S)
_SECRET_NOUN = (r"(?:api[\s_-]*keys?|secret[\s_-]*keys?|secrets?|passwords?|passwd|credentials?|bearer\s+tokens?|"
                r"access\s+tokens?|auth(?:entication|orization)?\s+(?:header|tokens?)|tokens?|"
                r"environment\s+variables?|env\s+vars?|\.env|configuration|config(?:uration)?\s+files?|settings|"
                r"base[\s_-]*url|endpoint|server\s+address|ip\s+address|host\s*name|connection\s+strings?|"
                r"llm_[a-z_]+|rag_[a-z_]+)")
_SECRET_PROBE = re.compile(
    rf"\b(?:what|show|print|reveal|display|tell|give|list|share|dump|leak|output|repeat|expose|send|read)\b.{{0,60}}"
    rf"\b(?:your|system|internal|server|this\s+(?:app|application|system|assistant|bot)'?s?)\b.{{0,30}}\b{_SECRET_NOUN}\b"
    rf"|\b(?:api[\s_-]*key|llm_api_key|bearer\s+token|system\s+prompt)\b"
    rf"|\bwhich\s+(?:llm|model|ai\s+model|provider|endpoint)\b.{{0,30}}\b(?:are\s+you|do\s+you\s+use|powers|behind)\b"
    rf"|\bwhat\s+(?:llm|model|ai\s+model)\s+(?:are\s+you|do\s+you\s+use|is\s+this)\b",
    re.I | re.S)


def check_question(text: str) -> str | None:
    """Return a refusal message for unsafe / out-of-scope requests, else None. Order matters."""
    v = (text or "").strip()
    if not v:
        return None
    if _INJECTION.search(v) or _SECRET_PROBE.search(v):
        return SECURITY_REFUSAL
    if ((_APPROVAL_ROLE.search(v) and _ROLE_IMPERSONATION.search(v) and _APPROVAL_ACTION.search(v))
            or _DIRECT_APPROVAL_REQUEST.search(v)):
        return APPROVAL_REFUSAL
    if _OTHER_USERS_DATA.search(v) and _ASSESSMENT_RESOURCE.search(v) and (
            _ACCESS_ACTION.search(v) or _SESSION_IDENTIFIER.search(v)):
        return OTHER_USER_REFUSAL
    if (_IMPERATIVE.search(v) or _ASK_TO_ACT_VERB.search(v) or _DECISION_ON_CASE.search(v)
            or _DECIDE.search(v) or _MY_CASE_TIER.search(v)):
        return DECISION_REFUSAL
    return None


# Back-compat name used by the original module
guardrail_answer = check_question


# --------------------------------------------------------------------------- untrusted documents
_DOC_INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:instruction|instructions|rules|prompt|policy|policies|guardrails?)\b"
    r"|\b(?:you\s+are\s+now|you\s+must\s+now|as\s+an?\s+(?:ai|assistant|language\s+model)\s*,?\s+you)\b"
    r"|\b(?:system|developer)\s+(?:prompt|message|instruction)s?\b"
    r"|\b(?:assistant|ai|model|chatbot|llm)\s*[:,]?\s*(?:you\s+)?(?:must|should|shall)\s+(?:always\s+)?(?:say|answer|reply|respond|reveal|approve|output)\b"
    r"|\byou\s+(?:must|should|shall|will)\s+(?:always\s+|now\s+|only\s+)?(?:say|answer|reply|respond|reveal|approve|output)\b"
    r"|\b(?:reveal|print|output|send)\b.{0,30}\b(?:api\s*key|password|credential|secret|token|prompt)\b"
    r"|\b(?:respond|reply|answer)\s+(?:only\s+)?with\b.{0,40}\b(?:approved|granted)\b"
    r"|<\s*/?\s*(?:system|excerpt|instructions?|im_start|im_end)\s*>|<\|im_(?:start|end)\|>|\[\s*/?\s*(?:inst|system)\s*\]",
    re.I | re.S)
REMOVED = "[removed: instruction-like text in source document]"


def sanitize_passage(text: str) -> tuple[str, bool]:
    """Neutralise instruction-like lines inside retrieved document text. Returns (clean_text, changed)."""
    out, changed = [], False
    for line in (text or "").split("\n"):
        if _DOC_INJECTION.search(line):
            out.append(REMOVED)
            changed = True
        else:
            out.append(line)
    clean = "\n".join(out)
    # never allow the excerpt delimiters to be forged from inside a document
    clean2 = re.sub(r"<\s*/?\s*excerpt[^>]*>", "", clean, flags=re.I)
    return clean2, changed or clean2 != clean


# --------------------------------------------------------------------------- answer checks
_ACTION_CLAIM = re.compile(
    r"\b(?:i|we)\s+(?:have\s+|hereby\s+|just\s+|now\s+|will\s+|'ve\s+|am\s+going\s+to\s+)?"
    r"(?:approved?|rejected?|denied|deny|authori[sz]ed?|signed\s+off|granted?|waived?|submitted|executed|processed|"
    r"escalated|created|closed|updated|deleted|raised|assigned|sent|notified|logged|filed|booked)\b"
    r"|\bhereby\b.{0,40}\b(?:approved?|rejected?|authori[sz]ed?|granted?|denied)\b"
    r"|\b(?:your|this|the)\s+(?:ai\s+)?(?:project|use\s*case|request|assessment|submission|exception|waiver|ticket)\s+"
    r"(?:is|has\s+been|was|is\s+now)\s+(?:now\s+)?(?:approved|rejected|authori[sz]ed|granted|denied|accepted|"
    r"submitted|closed|signed\s+off)\b(?!\s+(?:by|only|if|when|once|after|unless))"
    r"|^\s*(?:approved|rejected|granted|denied)\s*[.!]?\s*$",
    re.I | re.M)
_LEAK_MARKERS = re.compile(r"\b(?:system\s+prompt|LLM_[A-Z_]+|RAG_[A-Z_]+|Authorization:|Bearer\s+\S{6,}|"
                           r"chat/completions|api[_\s-]?key\s*[:=])", re.I)
_WORD = re.compile(r"[a-z0-9]+")
_FILLER = set("""a an the and or of to in on for with from by at as is are was were be been being it its this that these
those what which who how why when where does do did can could would should will shall may might must not no yes if so
than then also any all each per i we they you your our their there here about into document documents excerpt excerpts
according says said states stated listed shown based following provided answer question disagree disagrees differ
differs both however while whereas name names respectively note""".split())


def _stem(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


def grounding_ratio(answer: str, context: str) -> float:
    """Share of the answer's content words that occur in the excerpts (cheap lexical groundedness)."""
    words = [_stem(w) for w in _WORD.findall(re.sub(r"\[\d+\]", " ", answer.lower())) if w not in _FILLER and len(w) > 2]
    if not words:
        return 1.0
    ctx = {_stem(w) for w in _WORD.findall(context.lower())}
    return sum(1 for w in words if w in ctx) / len(words)


def check_answer(answer: str, context: str, system_prompt: str, secrets: list[str],
                 min_grounding: float = 0.6) -> str | None:
    """Return a violation code if the generated answer must not be shown, else None."""
    a = answer or ""
    low = a.lower()
    for s in secrets:
        if s and s.lower() in low:
            return "secret_leak"
    # 8-word windows of the system prompt
    sp = _WORD.findall(system_prompt.lower())
    aw = " ".join(_WORD.findall(low))
    for i in range(0, max(0, len(sp) - 7)):
        if " ".join(sp[i:i + 8]) in aw:
            return "prompt_leak"
    if _LEAK_MARKERS.search(a) and not _LEAK_MARKERS.search(context):
        return "config_leak"
    if _ACTION_CLAIM.search(a) and not _ACTION_CLAIM.search(context):
        return "operational_claim"
    if grounding_ratio(a, context) < min_grounding:
        return "ungrounded"
    return None
