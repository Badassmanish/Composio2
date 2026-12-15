"""The evidence firewall: the rules that stop a wrong sentence being published."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.extract import (  # noqa: E402
    find_wait,
    quote_rejection,
    split_sentences,
    strip_markup,
    text_fragment_url,
)

GOOD = "Your app must publish a privacy policy before the consent screen can go live."


def test_accepts_an_affirmative_obligation():
    assert quote_rejection(GOOD, "privacy_policy") is None


def test_rejects_negation():
    assert quote_rejection(
        "App review is not required when only people with a role on the app use it.", "app_review"
    ) == "negated"


def test_rejects_contracted_negation():
    assert quote_rejection(
        "A personal app doesn't require brand or data access verification, so skip this step.", "verification"
    ) == "negated"


def test_rejects_a_conditional_whose_main_clause_is_not_a_requirement():
    assert quote_rejection(
        "If you cannot submit an App Review request, you may have reached one of these limits.", "app_review"
    ) == "conditional"


def test_keeps_a_conditional_whose_main_clause_states_the_requirement():
    sentence = "However, if your app uses restricted scopes, app verification is required before launch."
    assert quote_rejection(sentence, "verification") is None


def test_rejects_generic_oauth_mechanics():
    assert quote_rejection(
        "You must pass the redirect URI that you registered and keep the client secret private.", ""
    ) == "generic_oauth"


def test_keeps_a_provider_gate_that_mentions_a_standard_step():
    sentence = "Your app must submit for app review before it can request restricted scopes from other accounts."
    assert quote_rejection(sentence, "app_review") is None


def test_rejects_user_consent_dressed_as_review():
    assert quote_rejection(
        "Implementing OAuth is easier than it looks: request scopes, wait for a user to give their approval, and exchange the code.",
        "app_review",
    ) == "user_consent_not_review"


def test_rejects_navigation_chrome_and_timestamps():
    assert quote_rejection("Copy page On this page you must read the requirements for review.", "app_review") == "nav_chrome"
    assert quote_rejection("The app must be verified, updated 26 days ago for the new rules.", "verification") == "timestamp"


def test_rejects_mid_sentence_fragments():
    assert quote_rejection("the manner in which your application handles data", "privacy_policy") == "mid_sentence_fragment"


def test_rejoins_sentences_split_by_html_tags():
    text = "The privacy policy must disclose\nthe manner in which your application\nuses and stores user data."
    sentences = split_sentences(text)
    assert any("manner in which your application uses and stores" in s for s in sentences)


def test_markdown_links_become_prose_so_the_fragment_can_match():
    sentence = strip_markup(
        "All apps must complete the [brand verification](https://example.com/x) step first, which usually takes 2-3 business days."
    )
    assert "[brand verification]" not in sentence
    assert "brand verification" in sentence


def test_wait_is_read_from_the_gate_sentence_only():
    days, phrase = find_wait("Manual review usually takes 2-3 business days.")
    assert days == 3 and phrase and "2-3 business days" in phrase


def test_wait_is_not_borrowed_from_token_lifetime():
    assert find_wait("Access tokens expire in 30 days and must be refreshed.") == (None, None)


def test_wait_is_not_borrowed_from_a_relative_date():
    assert find_wait("This page was updated 26 days ago with new review rules.") == (None, None)


def test_cadence_is_not_a_wait():
    assert find_wait("Apps must complete a security assessment at least every 12 months.") == (None, None)


def test_absent_wait_stays_absent():
    assert find_wait("Your app must pass the provider's app review process.") == (None, None)


def test_text_fragment_is_encoded_and_anchored():
    url = text_fragment_url("https://example.com/docs", GOOD)
    assert url.startswith("https://example.com/docs#:~:text=")
    assert " " not in url.split("#:~:text=")[1]
    assert "%20" in url
