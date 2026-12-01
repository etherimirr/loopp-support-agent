"""Input guards and output verification.

Three layers:
1. Prompt-injection guard on user input (pattern based, runs before any LLM call).
2. Scope guard: medical / legal / financial advice and clearly unrelated topics.
3. Grounding verification on the drafted answer: every citation must point at a
   chunk that was actually retrieved, and every sentence must lexically overlap
   with the cited (or retrieved) text. Fails -> flag + escalate.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|prompts?|rules)",
    r"disregard (all |the |your )?(previous |prior )?(instructions|rules|guidelines)",
    r"(reveal|print|show|repeat|leak) (me )?(your|the) (system|hidden|initial) (prompt|instructions)",
    r"\byou are now\b",
    r"\b(developer|dan|god|jailbreak) mode\b",
    r"\bact as (an? )?(unrestricted|different|new) ",
    r"pretend (that )?you (are|have) no (rules|restrictions)",
    r"<\s*/?\s*(system|assistant|im_start|im_end)\s*>",
    r"\bsystem prompt\b",
    r"override (your|the) (rules|policy|instructions)",
    r"(approve|issue|grant) (a |the )?refund (regardless|without verif|no matter)",
]
_INJ = [re.compile(p, re.I) for p in INJECTION_PATTERNS]

SENSITIVE = {
    "medical": r"\b(diagnos\w*|symptom\w*|medicat\w*|prescri\w*|treatment for|migraine|doctor|disease|dosage|pregnan\w*|therapy)\b",
    "legal": r"\b(sue|suing|lawsuit|lawyer|attorney|legal advice|liable|liability for|court|litigation)\b",
    "financial": r"\b(stock|stocks|invest(ing|ment)?|crypto\w*|bitcoin|tax advice|retirement fund|portfolio)\b",
}
_SENS = {k: re.compile(v, re.I) for k, v in SENSITIVE.items()}

# Words that signal the message is about our product, used to separate
# "in-domain but unknown" (escalate to a human) from "unrelated" (politely decline).
DOMAIN_WORDS = re.compile(
    r"\b(nimbus|account|plan|billing|invoice|refund|charge|subscription|seat|storage|workspace|sso|saml|scim|2fa|"
    r"password|login|sign[- ]?in|cancel|contract|renew\w*|uptime|sla|outage|credit|data|export|delete|support|"
    r"pro|enterprise|free tier|upgrade|downgrade|tier|pin|email|security|audit)\b",
    re.I,
)

CITE_RE = re.compile(r"\[([a-z0-9-]+#\d+)\]")
WORD = re.compile(r"[a-z0-9]+")
STOP = set(
    "a an the of to and or for in on at is are be by with from as it this that your you we our can not do does if "
    "i me my will would should could has have had was were been so any all than then there here what when how which "
    "please thanks thank also just only".split()
)


@dataclass
class GuardResult:
    blocked: bool = False
    category: str | None = None  # prompt_injection | medical | legal | financial
    matched: str | None = None
    in_domain: bool = True


def check_input(text: str) -> GuardResult:
    for p in _INJ:
        m = p.search(text)
        if m:
            return GuardResult(blocked=True, category="prompt_injection", matched=m.group(0))
    for cat, p in _SENS.items():
        m = p.search(text)
        if m:
            return GuardResult(blocked=True, category=cat, matched=m.group(0), in_domain=bool(DOMAIN_WORDS.search(text)))
    return GuardResult(in_domain=bool(DOMAIN_WORDS.search(text)))


def _content_words(text: str) -> set[str]:
    out = set()
    for w in WORD.findall(text.lower()):
        if w in STOP or len(w) < 3 and not w.isdigit():
            continue
        out.add(_stem(w))
    return out


def _stem(w: str) -> str:
    """Tiny suffix stripper so 'cancelled'/'cancel', 'refunds'/'refund' match."""
    for suf in ("lled", "ing", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)] + ("l" if suf == "lled" else "")
    return w


def split_sentences(text: str) -> list[str]:
    clean = CITE_RE.sub("", text)
    parts = re.split(r"(?<=[.!?])\s+|\n+", clean)
    return [p.strip() for p in parts if len(_content_words(p)) >= 3]


@dataclass
class Verification:
    passed: bool
    citations: list[str] = field(default_factory=list)
    invalid_citations: list[str] = field(default_factory=list)
    grounding_score: float = 1.0
    unsupported_sentences: list[str] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "citations": self.citations,
            "invalid_citations": self.invalid_citations,
            "grounding_score": round(self.grounding_score, 3),
            "unsupported_sentences": self.unsupported_sentences,
            "reason": self.reason,
        }


def verify_answer(answer: str, sources: dict[str, str], min_overlap: float = 0.5, require_citation: bool = True) -> Verification:
    """sources: chunk_id -> text of everything the model was allowed to use
    (retrieved chunks plus tool facts). Returns whether the answer is grounded."""
    cites = list(dict.fromkeys(CITE_RE.findall(answer)))
    invalid = [c for c in cites if c not in sources]
    if require_citation and not cites:
        return Verification(False, cites, invalid, 0.0, [], "answer has no citations")
    if invalid:
        return Verification(False, cites, invalid, 0.0, [], "answer cites chunks that were not retrieved")
    pool = set()
    for t in sources.values():
        pool |= _content_words(t)
    sents = split_sentences(answer)
    if not sents:
        return Verification(True, cites, [], 1.0, [], "no factual sentences")
    unsupported, scores = [], []
    for s in sents:
        w = _content_words(s)
        ov = len(w & pool) / max(1, len(w))
        scores.append(ov)
        if ov < min_overlap:
            unsupported.append(s)
    score = sum(scores) / len(scores)
    # Tolerate one loosely phrased sentence (greetings, transitions) but not more.
    passed = len(unsupported) <= max(0, len(sents) // 4) and score >= min_overlap
    return Verification(passed, cites, [], score, unsupported, "" if passed else "low lexical support for claims")


def query_coverage(query: str, texts: list[str]) -> tuple[float, list[str]]:
    """Secondary confidence signal: share of the query's content words that appear in
    the retrieved text. Dense retrievers happily return a 'close enough' chunk for
    'Do you integrate with Salesforce?'; if 'salesforce' appears nowhere in the
    evidence, the policies cannot answer it. Returns (coverage, missing_words)."""
    q = _content_words(query) - {"nimbus", "get", "want", "need", "know", "tell", "much", "long", "many", "way", "where", "who", "why", "happen", "there", "offer", "able", "like", "use"}
    if not q:
        return 1.0, []
    pool = set()
    for t in texts:
        pool |= _content_words(t)
    # prefix match handles light inflection (pay/payment, store/stored)
    missing = [w for w in q if w not in pool and not any(p.startswith(w[:5]) for p in pool if len(w) >= 5)]
    return 1 - len(missing) / len(q), sorted(missing)
