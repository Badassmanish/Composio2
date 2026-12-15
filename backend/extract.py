"""Evidence extraction.

Everything here is deterministic: regexes and keyword windows over text we
actually fetched. That is a deliberate choice. A guide whose numbers came out of a
language model's memory cannot be audited, and the brief asks for exactly the
opposite - what was tested, what the sources support, and what remains uncertain.

So the extractor produces claims only where a sentence in a fetched page supports
them, keeps the sentence as the quote, and reports the gaps as uncertainties. The
scoring rubric at the bottom turns those signals into a difficulty number with
reasons attached, rather than a vibe.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from backend.retrieval import is_docs_page

REDIRECT_URI = "https://backend.composio.dev/api/v1/auth-apps/add"

# topic -> (pattern, terms a supporting sentence should also contain)
TOPIC_PATTERNS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    # Redirect URIs, scopes, HTTPS and token expiry are true of every OAuth
    # provider. Listing them as "requirements" says nothing about this one, so
    # they are handled as universal steps in the guide body instead of evidence.

    "app_review": (r"app review|review process|submit (?:your )?app|marketplace review|app approval|review criteria", ("review", "approv")),
    "verification": (r"\bverification\b|verify (?:your )?(?:app|domain|business|organization)", ("verif",)),
    "business_verification": (r"business verification|company verification|verify your business|legal entity", ("verif", "legal entity")),
    "security_review": (r"security review|security assessment|penetration test|casa|third[- ]party audit", ("review", "audit", "casa", "assessment")),
    "privacy_policy": (r"privacy policy", ("privacy",)),
    "terms_of_service": (r"terms of service|terms of use|developer agreement", ("terms", "agreement")),
    "admin_consent": (r"admin consent|tenant admin|workspace admin|super admin", ("admin",)),
    "test_users": (r"test users?|unverified app|testing mode|development mode|sandbox", ("test", "unverified", "sandbox", "development")),
    "demo_video": (r"demo video|screen recording|video walkthrough", ("video", "recording")),
    "rate_limits": (r"rate limit|quota|throttl", ("limit", "quota", "throttl")),
    "pricing_gate": (r"paid plan|enterprise plan|premium tier|requires a paid", ("paid", "plan", "tier")),
}

ACTION_WORDS = re.compile(r"\b(must|required?|requires|need|ensure|configure|set|provide|add|register|submit|approv|verif|specify)\b", re.IGNORECASE)


WAIT_RE = re.compile(
    r"(\d{1,3})\s*(?:[-–]|to)?\s*(\d{1,3})?\s*(business\s+|working\s+)?(day|week|month)s?",
    re.IGNORECASE,
)
REVIEW_WORDS = re.compile(
    r"review|verification|approval|approve|audit|assessment", re.IGNORECASE
)


def split_sentences(text: str) -> List[str]:
    """Split into sentences, joining fragments that a tag or line break cut in half.

    Documentation HTML splits sentences constantly, so a naive split produced quotes
    that stopped mid-thought ("The privacy policy must disclose the manner in which
    your application"). A fragment is joined to its neighbour until it ends properly.
    """
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    joined: List[str] = []
    buffer = ""
    for part in parts:
        cleaned = re.sub(r"\s+", " ", part).strip()
        if not cleaned:
            continue
        buffer = f"{buffer} {cleaned}".strip() if buffer else cleaned
        if re.search(r"[.!?:]$", buffer) or len(buffer) > 320:
            joined.append(buffer)
            buffer = ""
    if buffer:
        joined.append(buffer)
    return [item for item in joined if len(item) > 30]


def find_quotes(
    text: str,
    pattern: str,
    require: Tuple[str, ...] = (),
    max_quotes: int = 2,
    window: int = 400,
) -> List[str]:
    """Pick the most load-bearing sentences for a topic, not the first ones.

    A sentence qualifies only if it names the topic term, and it is ranked by
    whether it reads like an instruction (must, required, ensure...) and by how
    short it is - nav chrome and code fragments score badly.
    """
    regex = re.compile(pattern, re.IGNORECASE)
    scored: List[Tuple[float, str]] = []
    for sentence in split_sentences(text):
        if not regex.search(sentence):
            continue
        low = sentence.lower()
        if require and not any(term in low for term in require):
            continue
        score = 0.0
        if ACTION_WORDS.search(sentence):
            score += 2.0
        if 60 <= len(sentence) <= 280:
            score += 1.0
        if len(sentence) > 320:
            score -= 1.5
        if re.match(r"^(key concepts|copy page|on this page|previous|next)", low):
            score -= 3.0
        if "=" in sentence or "{" in sentence:
            score -= 1.0
        if sentence.strip().startswith("//") or "//" in sentence[:40]:
            score -= 3.0
        if re.search(r"\(\)|function |const |\bvar \b|=>", sentence):
            score -= 2.0
        if len(sentence.split()) < 8:
            score -= 1.5
        if re.search(r"skip to main content|sign in|get support|news and updates|on this page|copy page|developer documentation resources", low):
            score -= 4.0
        if sentence[:1].islower():
            score -= 1.5
        words = re.findall(r"[a-z]{4,}", low)
        if words and max(words.count(w) for w in set(words)) >= 3:
            score -= 1.5
        scored.append((score, sentence[:window]))
    scored = [item for item in scored if ACTION_WORDS.search(item[1])]
    scored.sort(key=lambda item: -item[0])
    quotes: List[str] = []
    for _score, sentence in scored:
        if sentence not in quotes:
            quotes.append(sentence)
        if len(quotes) >= max_quotes:
            break
    return quotes


def find_wait(text: str) -> Tuple[Optional[int], Optional[str], Optional[str]]:
    """Find the longest review-wait expressed near review language.

    Returns (max_days, phrase, quote). Weeks and months are converted to days so
    the number in the UI is comparable across providers.
    """
    best: Tuple[Optional[int], Optional[str], Optional[str]] = (None, None, None)
    not_a_review = re.compile(r"token|refresh|valid|expire|rotat|credential|licen[cs]e|subscription|updated|ago", re.IGNORECASE)
    for sentence in split_sentences(text):
        if not REVIEW_WORDS.search(sentence) or not_a_review.search(sentence):
            continue
        for match in WAIT_RE.finditer(sentence):
            low = int(match.group(1))
            high = int(match.group(2)) if match.group(2) else None
            unit = match.group(4).lower()
            factor = {"day": 1, "week": 7, "month": 30}[unit]
            days = (high or low) * factor
            if days > 180:
                continue
            if best[0] is None or days > best[0]:
                best = (days, match.group(0).strip(), sentence[:400])
    return best


NAV_NOISE = re.compile(
    r"(skip to (main )?content|sign in|get support|news and updates|on this page|copy page|"
    r"previous page|next page|did this page help|developer documentation resources|search or ask|"
    r"outlined_flag|page summary)",
    re.IGNORECASE,
)
NEGATION = re.compile(r"(not required|no longer required|isn'?t required|does not require|don'?t need)", re.IGNORECASE)
TIMESTAMP = re.compile(r"(updated\s+\d+\s+days?\s+ago|last updated|\d+\s+days?\s+ago)", re.IGNORECASE)

TOPIC_OBJECT = {
    "privacy_policy": ("privacy policy",),
    "terms_of_service": ("terms of service", "terms of use", "developer agreement", "api terms"),
    "admin_consent": ("admin",),
    "test_users": ("test user",),
    "demo_video": ("video", "recording"),
    "business_verification": ("verif",),
    "app_review": ("review", "verif", "approv"),
    "verification": ("verif",),
    "security_review": ("security", "audit", "assessment", "casa"),
    "rate_limits": ("rate limit", "quota"),
    "pricing_gate": ("paid", "plan", "tier"),
}


def quote_is_usable(quote: str, topic: str) -> bool:
    """A quote only counts if it reads like the requirement it is attached to.

    Rejects navigation chrome, mid-sentence fragments, negations ("App Review is not
    required"), timestamps, and anything that does not contain the topic's own object.
    This is the check that stops a guide citing a sentence that says the opposite.
    """
    text = (quote or "").strip()
    if len(text) < 40:
        return False
    if NAV_NOISE.search(text) or NEGATION.search(text) or TIMESTAMP.search(text):
        return False
    if text[0].islower():
        return False
    if re.match(r"^(if|when|where|unless)\b", text, re.IGNORECASE) or "you may have reached" in text.lower():
        return False
    if "#" in text or "see also" in text.lower() or "best practice" in text.lower():
        return False
    low = text.lower()
    if not any(obj in low for obj in TOPIC_OBJECT.get(topic, ())):
        return False
    # The sentence also has to be about building an integration, not about the
    # product's general terms. Without this, "Developers must abide by the terms of
    # service, which includes refraining from self-bots" passes as a ToS requirement.
    context = ("oauth", "integration", "app", "client id",
               "client secret", "install", "consent", "scope", "api key", "redirect")
    return any(word in low for word in context)


def trim_quote(text: str, topic: str) -> str:
    """Drop list labels and asides that ran into the sentence carrying the rule."""
    objects = TOPIC_OBJECT.get(topic, ())
    segments = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    if len(segments) > 1:
        for segment in reversed(segments):
            low = segment.lower()
            if any(obj in low for obj in objects) and ACTION_WORDS.search(segment):
                return segment.strip()
    # Run-on bullets with no full stop before the rule: cut at the obligation itself.
    marker = re.search(r"(You (?:must|need to|should|will need to|have to)|It must|This must)\b", text)
    if marker and marker.start() > 0:
        candidate = text[marker.start():].strip()
        low = candidate.lower()
        if any(obj in low for obj in objects):
            return candidate
    return text.strip()


def collect_requirements(pages: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, List[Dict[str, str]]]]:
    """Pull provider-specific requirements out of documentation pages, with quotes.

    Three rules, all learned the hard way: the page has to be a documentation page,
    the sentence has to state an obligation, and the requirement has to be specific
    to this provider rather than true of OAuth everywhere.
    """
    by_topic: Dict[str, List[Dict[str, str]]] = {}
    for page in pages:
        if not page.get("is_docs", is_docs_page(page.get("url", ""))):
            continue
        text = page.get("text", "")
        for topic, (pattern, require) in TOPIC_PATTERNS.items():
            for quote in find_quotes(text, pattern, require=require, max_quotes=3):
                quote = trim_quote(quote, topic)
                if not quote_is_usable(quote, topic):
                    continue
                bucket = by_topic.setdefault(topic, [])
                if all(item["quote"] != quote for item in bucket):
                    bucket.append({"quote": quote, "url": page.get("url", ""), "title": page.get("title", "")})

    requirement_specs = [
        ("privacy_policy", "Publish a privacy policy", "The consent screen or app submission usually requires a reachable privacy policy URL."),
        ("terms_of_service", "Publish terms of service", "App review frequently requires terms or a developer agreement on the same domain."),
        ("admin_consent", "Plan for admin consent", "Workspace or tenant admins may have to approve the install before any user can connect."),
        ("test_users", "Add test users or use a sandbox", "Most providers keep the app in a limited mode until review passes; only listed testers can authorise it."),
        ("demo_video", "Record a demo video", "Verification flows often require a video showing the OAuth consent screen and what the app does with the data."),
        ("business_verification", "Verify the business", "Some providers require legal-entity verification before production access."),
    ]
    requirements: List[Dict[str, Any]] = []
    for topic, name, detail in requirement_specs:
        hits = by_topic.get(topic)
        if not hits:
            continue
        requirements.append(
            {
                "name": name,
                "detail": detail,
                "source_url": hits[0]["url"],
                "quote": hits[0]["quote"],
            }
        )
    merged: List[Dict[str, Any]] = []
    for requirement in requirements:
        same = next((item for item in merged if item.get("quote") and item["quote"] == requirement.get("quote")), None)
        if same:
            same["name"] = f"{same['name']} and {requirement['name'].split(' ', 1)[-1].lower()}"
            continue
        merged.append(requirement)
    return merged, by_topic


UNIVERSAL_PATTERNS = {
    "redirect_uri": r"redirect\s*(?:uri|url)|callback\s*(?:uri|url)",
    "scopes": r"\bscopes?\b",
    "https": r"https",
    "token_refresh": r"refresh token|access token",
}


def collect_universal(pages: List[Dict[str, Any]]) -> int:
    """Count the standard OAuth mechanics the provider's docs actually document.

    These are not requirements - they are true of every OAuth provider, so listing
    them as evidence about this one would be padding. They do tell us whether we
    read a real setup page at all.
    """
    hits = 0
    for page in pages:
        if not page.get("is_docs", is_docs_page(page.get("url", ""))):
            continue
        text = page.get("text", "")
        for pattern in UNIVERSAL_PATTERNS.values():
            if find_quotes(text, pattern, require=(), max_quotes=1):
                hits += 1
    return hits


def collect_gates(pages: List[Dict[str, Any]], by_topic: Dict[str, List[Dict[str, str]]]) -> Tuple[List[Dict[str, Any]], int]:
    gates: List[Dict[str, Any]] = []
    max_days = 0
    for page in pages:
        text = page.get("text", "")
        days, phrase, quote = find_wait(text)
        if days is None or not quote:
            continue
        quote = trim_quote(quote, "app_review")
        if not quote_is_usable(quote, "app_review"):
            continue
        max_days = max(max_days, days)
        gates.append(
            {
                "name": "Provider review or verification",
                "trigger": "Publishing the app beyond your own test users",
                "wait": phrase,
                "source_url": page.get("url", ""),
                "quote": quote,
            }
        )
        break  # one gate per provider keeps the guide honest rather than repetitive

    if not gates and by_topic.get("app_review"):
        hit = by_topic["app_review"][0]
        gates.append(
            {
                "name": "Provider app review",
                "trigger": "Distributing the app to users outside your workspace",
                "wait": None,
                "source_url": hit["url"],
                "quote": hit["quote"],
            }
        )
    if by_topic.get("security_review") and not any("security" in (g["name"] or "").lower() for g in gates):
        hit = by_topic["security_review"][0]
        gates.append(
            {
                "name": "Security review or audit",
                "trigger": "Handling sensitive scopes or listing in a marketplace",
                "wait": None,
                "source_url": hit["url"],
                "quote": hit["quote"],
            }
        )
    return gates, max_days


def score_difficulty(
    requirements: List[Dict[str, Any]],
    gates: List[Dict[str, Any]],
    by_topic: Dict[str, List[Dict[str, str]]],
    max_wait_days: int,
    probes: List[Dict[str, Any]],
) -> Tuple[int, str, List[str]]:
    """Deterministic 1-5 score with the reasons spelled out."""
    score = 1
    reasons: List[str] = []

    if len(requirements) >= 6:
        score += 1
        reasons.append(f"The provider's docs spell out {len(requirements)} separate setup requirements.")
    if gates:
        score += 1
        reasons.append("A provider review or verification gate sits between dev mode and production.")
    if by_topic.get("business_verification"):
        score += 1
        reasons.append("The provider asks for business or legal-entity verification.")
    if by_topic.get("security_review"):
        score += 1
        reasons.append("A security review or third-party audit is mentioned in the provider's docs.")
    if max_wait_days >= 14:
        score += 1
        reasons.append(f"The longest documented wait near review language is {max_wait_days} days.")
    elif max_wait_days >= 7:
        reasons.append(f"A wait of up to {max_wait_days} days appears in the docs.")

    live_probe = [p for p in probes if p.get("status") and p.get("status") != 404]
    if live_probe and not gates:
        reasons.append("The authorize endpoint answered a live probe, and no review gate was found in the docs.")
    if not live_probe:
        reasons.append("No authorize endpoint could be confirmed by a live probe, so the OAuth surface is unconfirmed.")

    # A guide that names a review gate cannot also be Easy: the two statements
    # contradict each other and a reader notices.
    if gates and score < 3:
        score = 3
        reasons.append("Floored at Medium because a review gate was found.")
    score = max(1, min(5, score))
    label = "Easy" if score <= 2 else ("Medium" if score == 3 else "Hard")
    return score, label, reasons


def estimate_setup(requirements: List[Dict[str, Any]], gates: List[Dict[str, Any]]) -> Tuple[str, float]:
    hours = 0.25 + 0.08 * len(requirements) + 0.15 * max(0, len(gates) - 1)
    hours = round(min(hours, 4.0), 2)
    minutes = int(round(hours * 60))
    return f"~{minutes} mins (estimate)", hours


def build_blockers(by_topic: Dict[str, List[Dict[str, str]]]) -> List[Dict[str, str]]:
    blockers = [
        {
            "symptom": "redirect_uri_mismatch, or a blank error page after consent",
            "cause": "The redirect URI in the request does not byte-match a registered URI (scheme, host, path, trailing slash).",
            "fix": f"Register {REDIRECT_URI} exactly, and use the same value in the authorise request.",
        }
    ]
    if by_topic.get("test_users"):
        blockers.append(
            {
                "symptom": "Consent screen refuses the account, or says the app is not verified",
                "cause": "The app is still in testing mode and the account is not on the test-user list.",
                "fix": "Add the account as a test user, or finish verification before trying other accounts.",
            }
        )
    if by_topic.get("admin_consent"):
        blockers.append(
            {
                "symptom": "The connection works for you and fails for customers",
                "cause": "The provider requires a workspace or tenant admin to consent on behalf of the organisation.",
                "fix": "Ask for admin consent during onboarding, and handle the 'needs admin approval' response as a first-class state.",
            }
        )
    if by_topic.get("scopes"):
        blockers.append(
            {
                "symptom": "Review rejected, or a much longer verification than expected",
                "cause": "Scopes requested are broader than the workflow needs, which pushes the app into a stricter review tier.",
                "fix": "Cut to the minimum scopes, then request additional ones incrementally with a written justification.",
            }
        )
    if by_topic.get("token_expiry"):
        blockers.append(
            {
                "symptom": "Connections die silently after an hour or a day",
                "cause": "Access tokens expire and the refresh token was not stored or rotated correctly.",
                "fix": "Persist the refresh token, refresh proactively before expiry, and handle rotation where the provider issues a new refresh token.",
            }
        )
    return blockers


def agent_vs_human(requirements: List[Dict[str, Any]], gates: List[Dict[str, Any]], app: str) -> Tuple[List[str], List[str]]:
    agent = [
        f"Read {app}'s OAuth docs and extract the authorize and token endpoints, redirect rules and scope list",
        f"Set the redirect URI to {REDIRECT_URI} in the provider console and in the Composio auth config",
        "Generate the consent URL and a smoke test that exchanges the code and calls one read endpoint",
        "Draft the scope justification and the review submission text from the integration's actual data use",
    ]
    human = [
        f"Create or sign in to the {app} developer account, including any 2FA the console enforces",
        "Accept the provider's developer terms on behalf of the company",
        "Paste the client ID and secret into Composio, and keep the secret out of the repo",
    ]
    if gates:
        human.append("Submit the app for review and answer the provider's follow-up questions")
    if any("business" in r["name"].lower() for r in requirements):
        human.append("Complete business verification with the provider (legal entity documents)")
    if any("admin" in r["detail"].lower() for r in requirements):
        human.append("Get a workspace or tenant admin to approve the install for customer workspaces")
    return agent, human
