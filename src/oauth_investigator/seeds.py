"""The 29-app seed list and its docs seeds.

The app list is the input carried over from the earlier build: it is data, not
architecture, so the new pipeline runs over the same 29 apps and nothing about
the old code comes with it. The docs seeds are starting points only - a seed that
has moved is caught at fetch time and the resolver falls back to the app's own
homepage, which is the same path an unseen app takes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class SeedApp:
    slug: str
    name: str
    domain: str
    docs: Tuple[str, ...] = ()
    extra_domains: Tuple[str, ...] = ()
    composio_slug: str = ""


SEED_APPS: Tuple[SeedApp, ...] = (
    SeedApp("github", "GitHub", "github.com", ("https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app",)),
    SeedApp("linear", "Linear", "linear.app", ("https://linear.app/developers/oauth-2-0-authentication",)),
    SeedApp("notion", "Notion", "notion.so", ("https://developers.notion.com/docs/authorization",)),
    SeedApp("slack", "Slack", "slack.com", ("https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide", "https://docs.slack.dev/authentication/installing-with-oauth")),
    SeedApp("hubspot", "HubSpot", "hubspot.com", ("https://developers.hubspot.com/docs/api/oauth-quickstart-guide",)),
    SeedApp("google", "Google (Gmail)", "google.com", ("https://developers.google.com/identity/protocols/oauth2/web-server", "https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification", "https://developers.google.com/identity/protocols/oauth2/production-readiness/brand-verification"), ("google.com",), "gmail"),
    SeedApp("figma", "Figma", "figma.com", ("https://www.figma.com/developers/api",)),
    SeedApp("trello", "Trello", "trello.com", ("https://developer.atlassian.com/cloud/trello/guides/rest-api/authorization/",), ("atlassian.com",)),
    SeedApp("discord", "Discord", "discord.com", ("https://discord.com/developers/docs/topics/oauth2",)),
    SeedApp("airtable", "Airtable", "airtable.com", ("https://airtable.com/developers/web/guides/oauth-integrations",)),
    SeedApp("asana", "Asana", "asana.com", ("https://developers.asana.com/docs/oauth",)),
    SeedApp("dropbox", "Dropbox", "dropbox.com", ("https://developers.dropbox.com/oauth-guide",), ("dropboxapi.com",)),
    SeedApp("box", "Box", "box.com", ("https://developer.box.com/guides/authentication/oauth2/",)),
    SeedApp("zendesk", "Zendesk", "zendesk.com", ("https://developer.zendesk.com/documentation/ticketing/working-with-oauth/creating-and-using-oauth-tokens-with-the-api",)),
    SeedApp("jira", "Jira", "atlassian.com", ("https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/",), ("atlassian.com",)),
    SeedApp("intercom", "Intercom", "intercom.com", ("https://developers.intercom.com/docs/build-an-integration/learn-more/authentication/setting-up-oauth",)),
    SeedApp("pipedrive", "Pipedrive", "pipedrive.com", ("https://developers.pipedrive.com/docs/api/v1/Oauth",)),
    SeedApp("monday", "Monday.com", "monday.com", ("https://developer.monday.com/apps/docs/oauth",)),
    SeedApp("shopify", "Shopify", "shopify.com", ("https://shopify.dev/docs/apps/auth/oauth",)),
    SeedApp("stripe", "Stripe", "stripe.com", ("https://docs.stripe.com/connect/oauth-reference",)),
    SeedApp("salesforce", "Salesforce", "salesforce.com", ("https://developer.salesforce.com/docs/atlas.en-us.api_rest.meta/api_rest/intro_oauth_and_connected_apps.htm",)),
    SeedApp("linkedin", "LinkedIn", "linkedin.com", ("https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow",), ("microsoft.com",)),
    SeedApp("x", "X (Twitter)", "x.com", ("https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code",), ("x.com",), "twitter"),
    SeedApp("docusign", "DocuSign", "docusign.com", ("https://developers.docusign.com/platform/auth/authcode/",)),
    SeedApp("facebook", "Facebook", "facebook.com", ("https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow/",)),
    SeedApp("microsoft", "Microsoft (Outlook)", "microsoft.com", ("https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow",), (), "outlook"),
    SeedApp("twilio", "Twilio", "twilio.com", ("https://www.twilio.com/docs/usage/api",)),
    SeedApp("gusto", "Gusto", "gusto.com", ("https://docs.gusto.com/embedded-payroll/docs/oauth2",)),
    SeedApp("canvas", "Canvas (Instructure)", "instructure.com", ("https://canvas.instructure.com/doc/api/file.oauth.html",), ("instructure.com",)),
)

# Kept separate: the extra docs seeds found by hand during earlier work, used by
# the resolver when an app name arrives that is not in the 29.
EXTRA_DOC_SEEDS: Dict[str, List[str]] = {
    "gitlab": ["https://docs.gitlab.com/ee/api/oauth2.html"],
    "bitbucket": ["https://developer.atlassian.com/cloud/bitbucket/oauth-2/"],
    "clickup": ["https://developer.clickup.com/docs/authentication"],
    "zoho": ["https://www.zoho.com/accounts/protocol/oauth.html"],
    "snowflake": ["https://docs.snowflake.com/en/user-guide/oauth-intro"],
    "webflow": ["https://developers.webflow.com/data/docs/oauth"],
    "calendly": ["https://developer.calendly.com/docs/authentication/creating-an-oauth-app"],
    "zoom": ["https://developers.zoom.us/docs/integrations/oauth/"],
    "plaid": ["https://plaid.com/docs/api/"],
    "supabase": ["https://supabase.com/docs/guides/auth"],
    "huggingface": ["https://huggingface.co/docs/hub/oauth"],
    "deel": ["https://developer.deel.com/docs/authentication"],
    "rippling": ["https://developer.rippling.com/docs/oauth"],
    "airtable2": [],
}

COMPOSIO_ALIASES: Dict[str, str] = {
    "google": "gmail",
    "gmail": "gmail",
    "google-gmail": "gmail",
    "google-drive": "googledrive",
    "microsoft": "outlook",
    "microsoft-outlook": "outlook",
    "outlook": "outlook",
    "x": "twitter",
    "twitter": "twitter",
    "meta": "facebook",
    "facebook": "facebook",
    "jira": "jira",
    "atlassian": "jira",
    "monday": "monday",
    "mondaycom": "monday",
    "canvas": "canvas",
    "instructure": "canvas",
    "docusign": "docusign",
    "hubspot": "hubspot",
    "linkedin": "linkedin",
    "gusto": "gusto",
    "twilio": "twilio",
}

MULTI_DOMAIN_ALLOWLIST: Dict[str, Tuple[str, ...]] = {
    "trello": ("atlassian.com",),
    "jira": ("atlassian.com",),
    "linkedin": ("microsoft.com",),
    "canvas": ("instructure.com",),
}


def by_slug(slug: str) -> SeedApp | None:
    for app in SEED_APPS:
        if app.slug == slug:
            return app
    return None


def seed_docs(slug: str) -> List[str]:
    app = by_slug(slug)
    if app and app.docs:
        return list(app.docs)
    return list(EXTRA_DOC_SEEDS.get(slug, []))


def composio_slug(slug: str) -> str:
    return COMPOSIO_ALIASES.get(slug, slug)


def extra_domains(slug: str) -> Tuple[str, ...]:
    app = by_slug(slug)
    if app and app.extra_domains:
        return app.extra_domains
    return MULTI_DOMAIN_ALLOWLIST.get(slug, ())


def names() -> List[str]:
    return [app.slug for app in SEED_APPS]
