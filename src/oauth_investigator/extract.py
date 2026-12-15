"""Deterministic obligation extraction: the evidence firewall.

No model, no memory, no inference. A requirement exists only if a sentence in a
page we actually fetched passes every gate below, in this order:

1. **Docs-host allowlist** - the page must be the provider's own documentation
   surface (``policy.is_docs_host``). Marketing pages are excluded entirely.
2. **Complete sentence** - fragments split by HTML tags are rejoined until the
   sentence ends; a quote that still does not end in terminal punctuation is
   dropped rather than shipped half-finished.
3. **Not page chrome** - navigation, "copy page", "on this page", timestamps.
4. **Not negated or conditional** - "App Review is not required" and "If you
   cannot submit an App Review request..." both look like gates and are not.
5. **Obligation grammar** - the sentence must state a demand (must, required,
   ensure, submit, verify...). Descriptive copy cannot qualify.
6. **Not generic OAuth mechanics** - redirect URIs, client secrets, scopes,
   token refresh and PKCE are true of every OAuth provider, so they evidence
   nothing about this one. They are counted separately, never listed as demands.
7. **Wait not borrowed** - a wait is read only from the gate's own sentence (or
   the sentence immediately after it, when that sentence is about the same gate),
   never from token lifetimes, "updated 26 days ago", or another provider.

Every rejection is recorded with a reason code so the firewall can be audited
instead of trusted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote, urlparse

from .contracts import (
    WAIT_NOT_STATED,
    EvidenceQuote,
    FetchedPage,
    Requirement,
    ReviewGate,
    WaitClaim,
)
from .policy import is_docs_host

MAX_QUOTE_CHARS = 420
MIN_QUOTE_CHARS = 40

# ---------------------------------------------------------------- sentences

_BLOCK_BREAK = re.compile(r"\n+")
_TERMINAL = re.compile(r"[.!?:]$")
_MD_LINK = re.compile(r"!?\[([^\]]{0,160})\]\([^)]{0,400}\)")
_MD_EMPHASIS = re.compile(r"(\*\*|__|`|\*|_)")


def strip_markup(text: str) -> str:
    """Turn markdown into the prose a reader sees.

    Needed twice over: a quote has to read as a sentence, and a text-fragment
    link only lands if it matches the rendered page, where "[label](url)" has
    already become "label".
    """
    cleaned = _MD_LINK.sub(r"\1", text)
    # Zero-width characters are how docs sites separate a heading from the
    # paragraph that follows it; left in place they fuse two statements.
    cleaned = cleaned.replace("\u200b", "\n").replace("\u200c", " ").replace("\u200d", " ").replace("\ufeff", " ")
    cleaned = _MD_EMPHASIS.sub("", cleaned)
    cleaned = cleaned.replace("\u2019", "'").replace("\u2018", "'")
    cleaned = cleaned.replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"[ \t]+", " ", cleaned).strip()


def _looks_like_heading(line: str) -> bool:
    """A short, comma-free, unpunctuated line is a heading, not a wrapped sentence.

    Without this, "Testing updates on a published app" fuses with the paragraph
    under it and the quote starts with a heading.
    """
    if _TERMINAL.search(line):
        return False
    if "," in line or ";" in line:
        return False
    # A line with an obligation or a finite verb is a sentence that wrapped, not
    # a heading. Without this, "The privacy policy must disclose" read as a heading.
    if OBLIGATION.search(line) or re.search(r"\b(is|are|was|were|will|can|may|should|has|have|includes?)\b", line, re.IGNORECASE):
        return False
    return len(line) <= 70 and len(line.split()) <= 10


def _join_wrapped_lines(text: str) -> str:
    """Rejoin sentences that HTML block tags or hard wrapping split apart.

    This is the fix for a real failure: Google's privacy-policy quote used to
    stop at "...the manner in which your application" because the sentence
    continued after a tag boundary.
    """
    lines = [line.strip() for line in _BLOCK_BREAK.split(text) if line.strip()]
    merged: List[str] = []
    for line in lines:
        if (
            merged
            and not _TERMINAL.search(merged[-1])
            and not _looks_like_heading(merged[-1])
            and not re.match(r"^(#|\||>|[-*]\s)", line)
        ):
            merged[-1] = merged[-1] + " " + line
        else:
            merged.append(line)
    return "\n".join(merged)


def split_sentences(text: str) -> List[str]:
    """Sentence split that refuses to hand back half a sentence."""
    text = strip_markup(_join_wrapped_lines(text))
    out: List[str] = []
    for block in text.split("\n"):
        block = block.strip()
        if not block or block.startswith(("#", "|", ">", "- ", "* ")):
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", block)
        for part in parts:
            sentence = re.sub(r"\s+", " ", part).strip()
            if not sentence:
                continue
            if not _TERMINAL.search(sentence):
                # No terminal punctuation: still a fragment. Drop it.
                continue
            out.append(sentence)
    return out


# ---------------------------------------------------------------- patterns

NAV_NOISE = re.compile(
    r"(skip to (?:main )?content|copy page|on this page|table of contents|previous page|next page|"
    r"did this page help|was this helpful|search or ask|sign in to (?:composio|continue)|"
    r"outlined_flag|best practice|see also|page summary|edit this page|report an issue|"
    r"developer documentation resources|all docs|back to top)",
    re.IGNORECASE,
)

NEGATION = re.compile(
    r"\b(not required|no longer required|isn'?t required|aren'?t required|does not require|"
    r"doesn'?t require|do not require|do not need|don'?t need|won'?t require|not necessary|"
    r"no review (?:is )?needed|without (?:an? )?(?:app )?review|exempt(?:ed)? from|waived)\b",
    re.IGNORECASE,
)

# Cross-references and UI navigation are not obligations, even when they contain
# a verb that looks like one ("see Verify your site ownership").
LEAD_IN = re.compile(
    r"^(for more information|for details|see |read |learn more|refer to|note:|tip:|"
    r"read on|check out|visit )",
    re.IGNORECASE,
)
UI_CHROME = re.compile(
    r"(click (?:on )?the|select the|links? to (?:what|the)|button|dropdown|tab |"
    r"same card|on this page|fill in the form|^on the .{0,50}page|top right corner|sidebar)",
    re.IGNORECASE,
)
# A gate sentence that is really about end users accepting the consent screen.
USER_ACCEPTANCE = re.compile(r"end users? (?:not )?(?:accepting|approv)", re.IGNORECASE)
# "This value must be kept secure" - we cannot tell which value from the sentence.
ANAPHORA = re.compile(r"^(this|these|it|they|that) (value|key|token|secret|field|setting|step)\b", re.IGNORECASE)
API_CALL = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+/", re.IGNORECASE)
TABLE_JUNK = re.compile(
    r"(possible values:|required boolean|\bboolean\b.*\brequired\b|\bstring\b.*\brequired\b|"
    r"\bnull\b.*\brequired\b)",
    re.IGNORECASE,
)
LIST_MERGE = re.compile(r"\b[A-Z][A-Za-z ]{2,20}\s\d{1,2}:\s")
# Example credentials in docs (Slack's xoxb- tokens, GitHub ghp_, OpenAI sk-)
# are not evidence and must not be republished.
TOKEN_SHAPED = re.compile(
    r"(xox[baprs]-[A-Za-z0-9-]{6,}|gh[pousr]_[A-Za-z0-9]{16,}|sk-[A-Za-z0-9]{16,}|"
    r"AKIA[0-9A-Z]{12,}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,})"
)
MARKETING_MAIL = re.compile(r"\b(newsletter|marketing email|review email|email campaign|follow-up emails?)\b", re.IGNORECASE)
CONDITIONAL_LEAD = re.compile(r"^(however|in addition|also|that said|but|additionally|and)[,;]?\s+", re.IGNORECASE)

CONDITIONAL_START = re.compile(r"^(if|when|where|unless|should you|in case|assuming)\b", re.IGNORECASE)
CONDITIONAL_HEDGE = re.compile(r"\b(you may have reached|may not need|might not need|could avoid)\b", re.IGNORECASE)

TIMESTAMP = re.compile(
    r"(\bupdated\s+\d+\s+(?:days?|hours?|weeks?)\s+ago\b|\blast updated\b|\b\d+\s+(?:days?|weeks?)\s+ago\b|"
    r"\bposted on\b|\bpublished on\b)",
    re.IGNORECASE,
)

# An obligation is a demand, not any verb that appears near the topic. Bare
# "complete" and "provide" used to let "can take several weeks to complete" pass
# as a scope requirement; they now need an object.
OBLIGATION = re.compile(
    r"\b(must|required|requires|require|need to|needs to|you need|ensure|submit|verify|"
    r"provide (?:a|an|the|your)|upload|apply for|agree to|mandatory|has to|have to|"
    r"be sure to|make sure)\b",
    re.IGNORECASE,
)

# A review gate is a provider gate. "waiting for a user to give their approval" is
# the consent screen, which every OAuth provider has, and is not evidence.
# The noun has to name a review, verification or audit process. Bare "marketplace",
# "listing" or "verified" matched sentences about deleting a listing and about a
# domain record, neither of which is a gate.
PROVIDER_GATE_NOUN = re.compile(
    r"(app review|review process|review(?:ed)? by|submit(?:ted)? for review|marketplace review|"
    r"listing review|security review|security assessment|penetration test|\baudit\b|\bcasa\b|"
    r"brand verification|business verification|app verification|verification process|"
    r"verification (?:takes|usually|may take|typically takes)|review team|approval process|"
    r"review criteria|review guidelines|manual review)",
    re.IGNORECASE,
)
# Instructions about what NOT to do are real, but they are not the affirmative
# demand a requirement needs, and they read as the opposite of one.
NEGATIVE_INSTRUCTION = re.compile(r"^(please )?(do not|don'?t|never|avoid)\b", re.IGNORECASE)

# "Once your app is listed..." describes life after approval, not the gate.
POST_APPROVAL = re.compile(
    r"(post-approval|once (?:your app is|approved|listed)|after (?:approval|your app is listed)|"
    r"if your app is (?:already )?approved)",
    re.IGNORECASE,
)

USER_CONSENT = re.compile(
    r"(\buser'?s? (?:approval|consent)\b|give their approval|user consent|"
    r"waiting for a user|approve the (?:app|access) on behalf of)",
    re.IGNORECASE,
)

# Standard OAuth mechanics. True of every provider, so they are not evidence
# about any provider. Kept as one named list so the ledger can point at it.
GENERIC_OAUTH = re.compile(
    r"(redirect\s*(?:uri|url)|callback\s*(?:uri|url)|call\s*back\s*url|client[ _-]?(?:id|secret)|"
    r"authorization code|exchange (?:the |your )?code|code_verifier|code_challenge|\bpkce\b|"
    r"refresh token|access token (?:expires|expiry|lifetime)|token (?:expires|expiry|lifetime)|"
    r"response_type|grant_type|\bstate parameter\b|base64|bearer token|"
    r"authorization endpoint|token endpoint|authorize endpoint|"
    r"\bscopes?\b|permissions?|https://|localhost|127\.0\.0\.1)",
    re.IGNORECASE,
)

GATE_LANGUAGE = re.compile(
    r"\b(review|reviewed|verification|verify|approval|approve|audit|assessment|listing|"
    r"app review|marketplace)\b",
    re.IGNORECASE,
)

TOPICS: Dict[str, Dict[str, object]] = {
    "app_review": {
        "pattern": r"app review|review process|submit (?:your )?app|marketplace review|app approval|review criteria",
        "objects": ("review",),
        "name": "Pass the provider's app review",
        "why": "Distribution beyond your own users waits on a human review of the app.",
    },
    "business_verification": {
        "pattern": r"business verification|company verification|verify your (?:business|company|organization)|legal entity|organization verification",
        "objects": ("verif",),
        "name": "Verify the business behind the app",
        "why": "The provider checks a legal entity before granting production access.",
    },
    "security_review": {
        "pattern": r"security review|security assessment|penetration test|\bcasa\b|third[- ]party audit|\bsoc ?2\b|annual (?:security )?assessment",
        "objects": ("security", "audit", "assessment", "casa", "soc 2", "soc2"),
        "name": "Clear a security review or audit",
        "why": "Sensitive scopes or marketplace listing trigger an independent security assessment.",
    },
    "domain_verification": {
        "pattern": r"domain (?:ownership|verification)|verify (?:your )?domain|dns (?:txt )?record",
        "objects": ("domain", "dns"),
        "name": "Prove ownership of the domain",
        "why": "The redirect or app domain has to be proven yours before it is trusted.",
    },
    "privacy_policy": {
        "pattern": r"privacy policy",
        "objects": ("privacy policy",),
        "name": "Publish a privacy policy",
        "why": "The submission or consent screen needs a reachable privacy policy.",
    },
    "terms_of_service": {
        "pattern": r"terms of service|terms of use|developer agreement|api terms|developer terms",
        "objects": ("terms of service", "terms of use", "developer agreement", "api terms", "developer terms"),
        "name": "Accept the developer terms",
        "why": "The provider gates app creation or distribution on its developer agreement.",
    },
    "demo_video": {
        "pattern": r"demo video|screen recording|video walkthrough|video demonstration",
        "objects": ("video", "recording"),
        "name": "Record a demo video",
        "why": "Reviewers ask for a walkthrough of the consent flow and the data use.",
    },
    "admin_consent": {
        "pattern": r"admin consent|tenant admin|workspace admin|super admin|administrator approval|admin approval",
        "objects": ("admin",),
        "name": "Get administrator approval",
        "why": "An admin on the customer side can block the install before any user connects.",
    },
    "test_users": {
        "pattern": r"test users?|unverified app|testing mode|development mode|sandbox account|app in development",
        "objects": ("test user", "unverified", "testing", "development mode", "sandbox"),
        "name": "Use test users while unverified",
        "why": "Until review passes, only listed testers can authorise the app.",
    },
    "marketplace_listing": {
        "pattern": r"marketplace listing|publish (?:your )?app|app directory|list your app|public distribution|app store submission",
        "objects": ("marketplace", "listing", "publish", "directory", "distribution"),
        "name": "Submit the app for public listing",
        "why": "Public distribution is a separate submission from a working OAuth flow.",
    },
    "scope_approval": {
        "pattern": r"scope approval|sensitive scopes?|restricted scopes?|scope justification|scopes? (?:review|approval)|verify(?:ing)? (?:your )?scopes?",
        "objects": ("scope",),
        "name": "Justify the scopes you request",
        "why": "Broad or sensitive scopes are reviewed separately from the app itself.",
    },
    "paid_plan": {
        "pattern": r"paid plan|enterprise plan|premium tier|requires a paid|upgrade to (?:a )?(?:paid|pro|business)",
        "objects": ("paid plan", "paid tier", "enterprise plan", "premium tier", "requires a paid", "upgrade"),
        "name": "Hold a qualifying paid plan",
        "why": "The provider gates the OAuth surface on a paid subscription tier.",
    },
}

WAIT_RE = re.compile(
    r"(?:up to|within|takes?|typically|usually|approximately|about|around|maximum of|max\.? of|"
    r"can take|may take|review (?:takes|within))?\s*"
    r"(\d{1,3})\s*(?:(?:-|–|—|to)\s*(\d{1,3}))?\s*"
    r"(business|working)?\s*(day|week|month|year)s?",
    re.IGNORECASE,
)

WAIT_CONTEXT_BLOCK = re.compile(
    r"(token|validity|expires?|expiry|lifetime|ago|updated|cache|session|cookie|retry|rate limit|"
    r"quota|timeout|poll|webhook|signature|password|reset)",
    re.IGNORECASE,
)

_UNIT_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}
MAX_WAIT_DAYS = 180


@dataclass
class Dropped:
    """One rejected candidate and why. This is what makes the firewall auditable."""

    quote: str
    reason: str
    url: str
    topic: str = ""

    def as_dict(self) -> Dict[str, str]:
        return {"quote": self.quote, "reason": self.reason, "url": self.url, "topic": self.topic}


@dataclass
class Extraction:
    requirements: List[Requirement] = field(default_factory=list)
    gates: List[ReviewGate] = field(default_factory=list)
    non_oauth: Optional[EvidenceQuote] = None
    dropped: List[Dropped] = field(default_factory=list)
    generic_mechanics_seen: int = 0
    pages_read: List[str] = field(default_factory=list)
    docs_pages: List[str] = field(default_factory=list)
    topics_seen: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- fragments

def text_fragment_url(url: str, sentence: str, prefix_words: int = 12) -> str:
    """A W3C text-fragment link that lands on this exact sentence.

    The fragment needs a distinctive prefix, not the whole sentence: browsers
    match on rendered text, and a long encoded string is fragile across
    whitespace and punctuation changes.
    """
    words = sentence.split()
    prefix = " ".join(words[:prefix_words]) if len(words) > prefix_words else sentence
    prefix = prefix.rstrip(".,;:")
    if len(prefix) < 12:
        prefix = sentence[:80].rstrip(".,;:")
    encoded = quote(prefix, safe="")
    return f"{url}#:~:text={encoded}"


def _quote(sentence: str, page: FetchedPage, kind: str, topic: str = "") -> EvidenceQuote:
    return EvidenceQuote(
        text=sentence,
        url=page.url,
        fragment_url=text_fragment_url(page.url, sentence),
        page_title=page.title,
        tier=page.tier,
        kind=kind,  # type: ignore[arg-type]
        topic=topic or None,
    )


# ---------------------------------------------------------------- validation

def quote_rejection(sentence: str, topic: str = "", *, require_obligation: bool = True) -> Optional[str]:
    """Return a reason code if this sentence cannot be evidence, else None."""
    text = sentence.strip()
    if len(text) < MIN_QUOTE_CHARS:
        return "too_short"
    if len(text) > MAX_QUOTE_CHARS:
        return "too_long"
    if text[0].islower():
        return "mid_sentence_fragment"
    if not _TERMINAL.search(text):
        return "incomplete_sentence"
    if NAV_NOISE.search(text):
        return "nav_chrome"
    if re.search(r"following (?:steps|requirements|criteria|items)\b", text, re.IGNORECASE) and text.rstrip().endswith(":"):
        return "list_lead_in"
    if TIMESTAMP.search(text):
        return "timestamp"
    if LEAD_IN.search(text):
        return "cross_reference"
    if ANAPHORA.search(text):
        return "anaphoric"
    if API_CALL.search(text):
        return "api_call"
    if TABLE_JUNK.search(text) or text.count(" , ") >= 2:
        return "table_junk"
    if LIST_MERGE.search(text):
        return "list_merge"
    if MARKETING_MAIL.search(text):
        return "marketing_copy"
    if TOKEN_SHAPED.search(text):
        return "credential_shaped"
    if UI_CHROME.search(text):
        return "ui_chrome"
    if USER_ACCEPTANCE.search(text):
        return "user_consent_not_review"
    if NEGATION.search(text):
        return "negated"
    if CONDITIONAL_START.search(text) or CONDITIONAL_HEDGE.search(text):
        head = CONDITIONAL_LEAD.sub("", text)
        main_clause = head.split(",", 1)[1] if "," in head else ""
        if not (main_clause and OBLIGATION.search(main_clause)):
            return "conditional"
    if CONDITIONAL_HEDGE.search(text):
        return "conditional"
    if USER_CONSENT.search(text):
        return "user_consent_not_review"
    if NEGATIVE_INSTRUCTION.search(text):
        return "negative_instruction"
    if POST_APPROVAL.search(text):
        return "post_approval"
    if "  " in text:
        return "heading_merge"
    if require_obligation and not OBLIGATION.search(text):
        return "no_obligation"
    objects = TOPICS.get(topic, {}).get("objects", ()) if topic else ()
    if objects and not any(obj in text.lower() for obj in objects):  # type: ignore[union-attr]
        return "off_topic"
    if GENERIC_OAUTH.search(text) and not PROVIDER_GATE_NOUN.search(text):
        return "generic_oauth"
    return None


def is_generic_mechanics(sentence: str) -> bool:
    return bool(GENERIC_OAUTH.search(sentence)) and not PROVIDER_GATE_NOUN.search(sentence)


# ---------------------------------------------------------------- extraction

def _rank(sentence: str) -> float:
    score = 0.0
    if OBLIGATION.search(sentence):
        score += 2.0
    if 60 <= len(sentence) <= 280:
        score += 1.0
    if len(sentence) > 340:
        score -= 1.5
    if re.match(r"^(key concepts|note|tip|warning)", sentence.lower()):
        score -= 1.0
    if GATE_LANGUAGE.search(sentence):
        score += 0.5
    return score


def find_wait(sentence: str) -> Tuple[Optional[int], Optional[str]]:
    """The exact quoted figure for a gate, or nothing at all.

    Nothing at all is a real answer: it becomes the literal string
    "wait not stated in docs" rather than a borrowed estimate.
    """
    if WAIT_CONTEXT_BLOCK.search(sentence):
        return None, None
    # A cadence is not a wait: "every 12 months" is how often a review repeats.
    if re.search(r"\bevery\s+(?:\d{1,3}|other|two|three|six|twelve)\b", sentence, re.IGNORECASE):
        return None, None
    best: Tuple[Optional[int], Optional[str]] = (None, None)
    for match in WAIT_RE.finditer(sentence):
        low = int(match.group(1))
        high = int(match.group(2)) if match.group(2) else None
        unit = match.group(4).lower()
        days = (high or low) * _UNIT_DAYS[unit]
        if days <= 0 or days > MAX_WAIT_DAYS:
            continue
        phrase = match.group(0).strip()
        if best[0] is None or days > best[0]:
            best = (days, phrase)
    return best


def extract(pages: Sequence[FetchedPage], provider_domains: Sequence[str] = (), extra_domains: Sequence[str] = ()) -> Extraction:
    result = Extraction(pages_read=[p.url for p in pages])
    seen_quotes: set[str] = set()
    best_by_topic: Dict[str, Tuple[float, str, FetchedPage]] = {}

    for page in pages:
        on_docs = page.is_docs_host or is_docs_host(page.url, provider_domains, extra_domains)
        if on_docs:
            result.docs_pages.append(page.url)
        sentences = split_sentences(page.text)
        for sentence in sentences:
            if is_generic_mechanics(sentence):
                result.generic_mechanics_seen += 1
        if not on_docs:
            # Marketing copy can still be fetched, but it can never be evidence.
            for sentence in sentences:
                if GENERIC_OAUTH.search(sentence) or OBLIGATION.search(sentence):
                    result.dropped.append(Dropped(sentence[:300], "not_docs_host", page.url))
            continue

        for topic, spec in TOPICS.items():
            pattern = re.compile(str(spec["pattern"]), re.IGNORECASE)
            for sentence in sentences:
                if not pattern.search(sentence):
                    continue
                reason = quote_rejection(sentence, topic)
                if reason:
                    result.dropped.append(Dropped(sentence[:300], reason, page.url, topic))
                    continue
                key = sentence.lower()[:120]
                if key in seen_quotes:
                    continue
                seen_quotes.add(key)
                score = _rank(sentence)
                current = best_by_topic.get(topic)
                if current is None or score > current[0]:
                    best_by_topic[topic] = (score, sentence, page)

    for topic, (_score, sentence, page) in best_by_topic.items():
        spec = TOPICS[topic]
        result.requirements.append(
            Requirement(
                id=f"req-{topic}",
                name=str(spec["name"]),
                topic=topic,
                quote=_quote(sentence, page, "requirement", topic),
                why_it_matters=str(spec["why"]),
            )
        )
        result.topics_seen.append(topic)

    result.gates = _extract_gates(pages, provider_domains, extra_domains, result.dropped)
    gate_texts = {g.quote.text for g in result.gates}
    result.requirements = [r for r in result.requirements if r.quote.text not in gate_texts]
    result.requirements.sort(key=lambda r: r.id)
    result.non_oauth = _find_non_oauth(pages, provider_domains, extra_domains)
    return result


def _gate_candidates(pages: Sequence[FetchedPage], provider_domains, extra_domains, dropped: List[Dropped]) -> List[Tuple[str, FetchedPage, Optional[str], Optional[int]]]:
    out: List[Tuple[str, FetchedPage, Optional[str], Optional[int]]] = []
    for page in pages:
        if not (page.is_docs_host or is_docs_host(page.url, provider_domains, extra_domains)):
            continue
        sentences = split_sentences(page.text)
        for index, sentence in enumerate(sentences):
            if not PROVIDER_GATE_NOUN.search(sentence):
                continue
            if USER_CONSENT.search(sentence):
                dropped.append(Dropped(sentence[:300], "user_consent_not_review", page.url, "gate"))
                continue
            days, phrase = find_wait(sentence)
            if not (OBLIGATION.search(sentence) or days is not None):
                continue
            if days is None and index + 1 < len(sentences):
                nxt = sentences[index + 1]
                if GATE_LANGUAGE.search(nxt) and not NEGATION.search(nxt):
                    adjacent_days, adjacent_phrase = find_wait(nxt)
                    if adjacent_days is not None and OBLIGATION.search(nxt):
                        sentence = sentence + " " + nxt
                        days, phrase = adjacent_days, adjacent_phrase
            out.append((sentence, page, phrase, days))
    return out


def _extract_gates(pages, provider_domains, extra_domains, dropped: List[Dropped]) -> List[ReviewGate]:
    candidates = _gate_candidates(pages, provider_domains, extra_domains, dropped)
    scored: List[Tuple[float, str, FetchedPage, Optional[str], Optional[int]]] = []
    for sentence, page, phrase, days in candidates:
        # A gate sentence does not have to be a demand: "your app may undergo a
        # manual review process that usually takes 2-3 business days" states the
        # gate and its figure. It does need one of the two.
        reason = quote_rejection(sentence, topic="", require_obligation=False)
        if reason:
            dropped.append(Dropped(sentence[:300], reason, page.url, "gate"))
            continue
        if not OBLIGATION.search(sentence) and days is None:
            dropped.append(Dropped(sentence[:300], "no_obligation", page.url, "gate"))
            continue
        score = _rank(sentence) + (2.0 if days else 0.0)
        scored.append((score, sentence, page, phrase, days))
    scored.sort(key=lambda item: (-item[0], item[1]))
    gates: List[ReviewGate] = []
    used_kinds: set[str] = set()
    for score, sentence, page, phrase, days in scored:
        kind = _gate_kind(sentence)
        if kind in used_kinds:
            continue
        used_kinds.add(kind)
        quote = _quote(sentence, page, "gate", kind)
        if days is not None and phrase:
            wait = WaitClaim(status="stated", phrase=phrase, days=days, quote=quote, reason="stated in the gate sentence")
        else:
            wait = WaitClaim(status="not_stated", reason="no duration in the gate sentence or the one after it")
        gates.append(
            ReviewGate(
                id=f"gate-{kind}",
                name=_gate_name(kind),
                quote=quote,
                wait=wait,
                trigger=_gate_trigger(kind),
            )
        )
        if len(gates) >= 3:
            break
    return gates


def _gate_kind(sentence: str) -> str:
    low = sentence.lower()
    if "security" in low or "audit" in low or "assessment" in low or "casa" in low:
        return "security"
    if "business verification" in low or "legal entity" in low or "company verification" in low:
        return "business"
    if "domain" in low and ("verif" in low or "ownership" in low or "dns" in low):
        return "domain"
    if "verif" in low:
        return "verification"
    if "marketplace" in low or "listing" in low or "publish" in low:
        return "marketplace"
    return "review"


def _gate_name(kind: str) -> str:
    return {
        "security": "Security review or audit",
        "business": "Business verification",
        "domain": "Domain ownership check",
        "verification": "Provider verification",
        "marketplace": "Marketplace listing review",
        "review": "Provider app review",
    }[kind]


def _gate_trigger(kind: str) -> str:
    return {
        "security": "Handling sensitive scopes, or listing publicly",
        "business": "Applying for production access as an organisation",
        "domain": "Registering a redirect domain outside the provider's own",
        "verification": "Moving beyond test users",
        "marketplace": "Publishing the app to other people's accounts",
        "review": "Distributing the app beyond your own test users",
    }[kind]


def _find_non_oauth(pages, provider_domains, extra_domains) -> Optional[EvidenceQuote]:
    """S8's evidence: the provider's own words that auth is a key, not OAuth."""
    pattern = re.compile(
        r"\b(api key|api token|personal access token|access token|bearer token|service account|"
        r"username and password|basic auth)\b",
        re.IGNORECASE,
    )
    for page in pages:
        if not (page.is_docs_host or is_docs_host(page.url, provider_domains, extra_domains)):
            continue
        for sentence in split_sentences(page.text):
            if "oauth" in sentence.lower():
                continue
            if not pattern.search(sentence):
                continue
            if len(sentence) < MIN_QUOTE_CHARS or len(sentence) > MAX_QUOTE_CHARS:
                continue
            if NAV_NOISE.search(sentence) or TIMESTAMP.search(sentence) or sentence[0].islower():
                continue
            return _quote(sentence, page, "non_oauth", "non_oauth")
    return None


def score_difficulty(requirements: List[Requirement], gates: List[ReviewGate]) -> Tuple[int, str, List[str]]:
    score = 1
    reasons: List[str] = []
    topics = {r.topic for r in requirements}
    if gates:
        score += 1
        reasons.append("A provider review or verification gate sits between development and production.")
        score += 1  # a gate can never be Easy
    if {"business_verification", "security_review", "domain_verification"} & topics:
        score += 1
        reasons.append("The docs ask for business, domain or security verification on top of the app itself.")
    waits = [g.wait.days for g in gates if g.wait.days]
    if waits and max(waits) >= 14:
        score += 1
        reasons.append(f"The longest documented wait is {max(waits)} days.")
    elif waits:
        reasons.append(f"A wait of up to {max(waits)} days is stated in the docs.")
    if len(topics) >= 4:
        reasons.append(f"{len(topics)} distinct provider-specific requirements were found.")
    score = max(1, min(5, score))
    label = "Easy" if score <= 2 else ("Medium" if score == 3 else "Hard")
    if not reasons:
        reasons.append("No provider-specific review gate or extra requirement was found on the pages read.")
    return score, label, reasons


def wait_display(gates: Iterable[ReviewGate]) -> str:
    for gate in gates:
        if gate.wait.status == "stated" and gate.wait.phrase:
            return gate.wait.phrase
    return WAIT_NOT_STATED
