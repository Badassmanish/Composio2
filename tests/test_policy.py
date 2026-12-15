"""The pre-execution gateway: SSRF and host allowlist."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.policy import (  # noqa: E402
    PolicyViolation,
    check_url,
    is_docs_host,
    is_marketing_page,
    registrable_domain,
)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/docs",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/oauth",
        "http://192.168.1.1/",
        "http://[::1]/",
        "file:///etc/passwd",
        "gopher://example.com/",
    ],
)
def test_private_and_non_http_targets_are_refused(url):
    with pytest.raises(PolicyViolation):
        check_url(url)


def test_public_https_is_allowed():
    assert check_url("https://docs.github.com/en") == "https://docs.github.com/en"


def test_registrable_domain_handles_multi_label_suffixes():
    assert registrable_domain("developer.atlassian.com") == "atlassian.com"
    assert registrable_domain("docs.example.co.uk") == "example.co.uk"


def test_docs_host_requires_the_providers_own_domain():
    assert is_docs_host("https://docs.github.com/en/apps", ["github.com"])
    assert not is_docs_host("https://medium.com/@someone/oauth-review", ["github.com"])
    assert not is_docs_host("https://stackoverflow.com/questions/1", ["github.com"])


def test_corporate_docs_domain_is_allowed_only_when_named():
    assert is_docs_host("https://developer.atlassian.com/cloud/trello/", ["trello.com"], ("atlassian.com",))
    assert not is_docs_host("https://developer.atlassian.com/cloud/trello/", ["trello.com"])


def test_marketing_page_is_not_a_docs_page():
    assert is_marketing_page("https://example.com/")
    assert not is_marketing_page("https://docs.example.com/oauth")
