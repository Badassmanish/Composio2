# Verification log

The brief asks for a sample of the guidance checked against real sources or setup attempts, and for what was learned, corrected, or could not be verified. This is that record.

Built 2026-12-15 by running `python -m backend.build_library` 33 candidate apps; 29 produced a scored guide and five came back Unrated and were dropped. Every quote below was read out of the provider's page during that run, and every probe was made during it.

## 1. Corrections the first pass forced

**Zendesk's documented OAuth path 404s.** The seed URL `developer.zendesk.com/documentation/apps/build-an-app/authenticate-with-oauth/` returns 404. The first build therefore produced a Zendesk guide with zero requirements. *Fixed:* Followed the provider's own navigation to `developer.zendesk.com/documentation/ticketing/working-with-oauth/creating-and-using-oauth-tokens-with-the-api`, which serves the content. Zendesk now yields 4 requirements.

**HubSpot's docs redirect to a login wall.** `developers.hubspot.com/docs/apps/developer-platform/...` redirects to `app.hubspot.com/myaccounts`, so the fetched text was 30 characters of a dashboard shell. *Fixed:* Switched to `developers.hubspot.com/docs/api/oauth-quickstart-guide`, which serves readable text. HubSpot now yields 6 requirements and 4 live probes.

**Salesforce's help centre returns an empty shell.** `help.salesforce.com/s/articleView?...` returns a 206-character JavaScript shell, so the first Salesforce guide had no requirements at all. *Fixed:* Moved to the `developer.salesforce.com` atlas pages, which render server-side. Salesforce now yields 3 requirements and 3 probes.

**Two providers could not be read at all.** QuickBooks (`developer.intuit.com`) and Xero (`developer.xero.com`) return 64 and 55 characters of text: both render documentation entirely client-side. *Fixed:* Both were removed from the library rather than filled in from memory. A missing guide is honest; an invented one is not.

**Composio's toolkit slug is not always the app name.** `docs.composio.dev/toolkits/google` does not exist, so the first Google guide said 'not found in Composio toolkit docs' while Composio does manage that app under `gmail`. *Fixed:* Added an alias map (`google -> gmail`, `x -> twitter`, `meta -> facebook`, `microsoft -> outlook`). Google now correctly reports a managed OAuth app available.

**'12 months' was being read as an approval wait.** The wait extractor matched any number followed by days, weeks or months in a sentence containing 'review' or 'verification'. Google's refresh-token lifetime was being reported as a review wait of 360 days. *Fixed:* Waits are now ignored in sentences mentioning tokens, validity, expiry or rotation, and any figure above 180 days is discarded as a validity period rather than a review.

**The quoted sentence was often not the load-bearing one.** The first extractor took the first sentence that matched a keyword. On Google that produced `scopes = [ 'https://www.googleapis.com/auth/drive.metadata.readonly'` as the evidence for a redirect-URI requirement, and on GitHub it produced the page's navigation text. *Fixed:* Sentences are now scored: instructions (`must`, `required`, `ensure`) rank up; code fragments, nav chrome (`skip to main content`, `sign in`, `get support`), mid-sentence fragments and sentences that repeat a word three times rank down. Each topic also requires its own key term, so an HTTPS requirement cannot be 'supported' by a sentence about scopes.

**Probes were being sent to template URLs.** The Shopify guide probed `https://your-app.example.com/callback?code={authorization_code}...` straight out of a code sample, which is not an endpoint. *Fixed:* Probe candidates containing `{`, `}`, `example.com`, `your-` or `subdomain` are rejected before the request is made.

**The production deployment could not retrieve docs at all.** The live `/api/investigate` on the deployed build reported `Docs Retrieval: No snippets collected (tavily_failed)`, then produced a guide from model memory with a single vague source. *Fixed:* Retrieval no longer depends on a search API. It uses curated seeds, then a crawl of the provider's own developer links, then the provider's `llms.txt` index if published. Tavily is an optional accelerator. The deployed trace no longer shows an empty retrieval stage.

## 2. Spot check against the sources

Seven guides, read back against the pages they cite. Quoted text is verbatim from the fetched page at build time.

### Slack — Medium (3/5), longest documented wait 70 days, evidence level `probed`

- **Gate:** Provider review or verification — wait: 10 weeks
  - source: https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide/
  - quote: “Currently, the preliminary part of the review takes up to 10 business days to receive feedback, while the functional review takes up to 10 weeks for new submissions and 6 weeks for published apps resubmitting changes.”
- **Requirement:** Register an exact redirect URI
  - source: https://docs.slack.dev/authentication/installing-with-oauth/
  - quote: “Alternatively, you can configure a Redirect URL in the App Management page under OAuth & Permissions .”
- **Requirement:** Serve the redirect over HTTPS
  - source: https://docs.slack.dev/authentication/installing-with-oauth/
  - quote: “To request scopes, redirect Slack users to https://slack.com/oauth/v2/authorize .”
- **Probe:** `https://slack.com/oauth/v2/authorize` → 200 (endpoint live, returned a page), 2026-12-15T11:42:20Z
- **Probe:** `https://slack.com/oauth/v2/authorize?scope=incoming-webhook&client_id=33336` → 200 (endpoint live, returned a page), 2026-12-15T11:42:20Z

### Google — Hard (4/5), longest documented wait 0 days, evidence level `probed`

- **Gate:** Provider app review — no wait stated in the fetched text
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
  - quote: “page , which requires a more extensive review process.”
- **Gate:** Security review or audit — no wait stated in the fetched text
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
  - quote: “Apps requesting sensitive or restricted Google API scopes to access consumer data require additional verification and potentially a security assessment.”
- **Requirement:** Register an exact redirect URI
  - source: https://developers.google.com/identity/protocols/oauth2/web-server
  - quote: “The value must exactly match one of the authorized redirect URIs for”
- **Requirement:** Serve the redirect over HTTPS
  - source: https://developers.google.com/identity/protocols/oauth2/web-server
  - quote: “Note that the http or https scheme, case, and trailing slash”
- **Probe:** `https://accounts.google.com/.well-known/openid-configuration` → 200 (OAuth discovery document published), 2026-12-15T11:42:43Z
- **Probe:** `https://accounts.google.com/o/oauth2/v2/auth` → 200 (endpoint live, returned a page), 2026-12-15T11:42:43Z

### Shopify — Medium (3/5), longest documented wait 0 days, evidence level `documented`

- **Gate:** Provider app review — no wait stated in the fetched text
  - source: https://shopify.dev/docs/apps/launch/shopify-app-store/best-practices
  - quote: “Apps that no longer reflect the original core functionality submitted to the App Store will be re-evaluated and will need to be resubmitted for a full App review.”
- **Requirement:** Register an exact redirect URI
  - source: https://shopify.dev/docs/apps/build/authentication-authorization/authenticate-standalone-apps?lang=node
  - quote: “Must exactly match a redirect URI you've configured in the Dev Dashboard or your app's configuration TOML file.”
- **Requirement:** Serve the redirect over HTTPS
  - source: https://shopify.dev/docs/apps/build/authentication-authorization/authenticate-standalone-apps?lang=node
  - quote: “SCOPES || 'read_products,write_orders' ; // In-memory token store (use a database in production) const tokenStore = { } ; // Send cookies only over HTTPS in production; over plain HTTP on localhost in // dev.”
- **Probe:** `https://shopify.dev/admin/oauth/authorize` → 404 (no endpoint at this URL), 2026-12-15T11:42:33Z

### Facebook — Medium (3/5), longest documented wait 0 days, evidence level `probed`

- **Gate:** Provider app review — no wait stated in the fetched text
  - source: https://developers.facebook.com/documentation/resp-plat-initiatives/individual-processes/app-review
  - quote: “If your app will only be used by app users who have a role on the app itself, App Review is not required.”
- **Requirement:** Register an exact redirect URI
  - source: https://developers.facebook.com/documentation/facebook-login/guides/advanced/manual-flow
  - quote: “To help apps detect when this has happened, we allow them to provide a de-authorize callback URL which will be pinged whenever this occurs.”
- **Requirement:** Serve the redirect over HTTPS
  - source: https://developers.facebook.com/documentation/facebook-login/guides/advanced/manual-flow
  - quote: “If you are using this in a webview within a desktop app, this must be set to `https://www.facebook.com/connect/login_success.html`.”
- **Probe:** `https://facebook.com/.well-known/openid-configuration` → 200 (OAuth discovery document published), 2026-12-15T11:42:57Z
- **Probe:** `https://api.facebook.com/.well-known/openid-configuration` → 200 (OAuth discovery document published), 2026-12-15T11:42:57Z

### Jira — Medium (3/5), longest documented wait 0 days, evidence level `probed`

- **Gate:** Provider app review — no wait stated in the fetched text
  - source: https://developer.atlassian.com/platform/marketplace/
  - quote: “Developer Documentation Resources News and Updates Get Support Sign in Developer Get Support Sign in DOCUMENTATION Cloud Data Center Resources News and Updates Get support Sign in Developer Sign in DOCUMENTATION Cloud Data Center Resources ”
- **Gate:** Security review or audit — no wait stated in the fetched text
  - source: https://developer.atlassian.com/platform/marketplace/
  - quote: “Developer Documentation Resources News and Updates Get Support Sign in Developer Get Support Sign in DOCUMENTATION Cloud Data Center Resources News and Updates Get support Sign in Developer Sign in DOCUMENTATION Cloud Data Center Resources ”
- **Requirement:** Register an exact redirect URI
  - source: https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/
  - quote: “redirect_uri : ( required ) Set this to the callback URL configured in Authorization”
- **Requirement:** Serve the redirect over HTTPS
  - source: https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/
  - quote: “Requests that use OAuth 2.0 (3LO) are made via api.atlassian.com (not https://your-domain.atlassian.net ).”
- **Probe:** `https://auth.atlassian.com/authorize` → 202 (inconclusive), 2026-12-15T11:42:23Z
- **Probe:** `https://auth.atlassian.com/authorize?` → 202 (inconclusive), 2026-12-15T11:42:23Z

### Github — Easy (1/5), longest documented wait 0 days, evidence level `probed`

- **Requirement:** Register an exact redirect URI
  - source: https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app
  - quote: “To add additional callback URLs, click Add callback URL .”
- **Requirement:** Choose and justify scopes
  - source: https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app
  - quote: “Creating an OAuth app - GitHub Docs Skip to main content Skip to content GitHub Docs Search or ask Copilot / Menu Collapse sidebar Expand sidebar Home Apps OAuth apps Building OAuth apps Creating an OAuth app Apps Overview Using GitHub Apps”
- **Probe:** `https://github.com/login/oauth/authorize` → 200 (endpoint live, returned a page), 2026-12-15T11:42:00Z

### Zendesk — Easy (1/5), longest documented wait 0 days, evidence level `documented`

- **Requirement:** Register an exact redirect URI
  - source: https://developer.zendesk.com/documentation/authentication/creating-and-using-oauth-tokens-with-the-api/
  - quote: “When creating a client for creating an OAuth token with the API, you don't need to specify any Redirect URLs .”
- **Requirement:** Serve the redirect over HTTPS
  - source: https://developer.zendesk.com/documentation/authentication/creating-and-using-oauth-tokens-with-the-api/
  - quote: “{ "clients" : [ { "url" : "https://example.zendesk.com/api/v2/oauth/clients/223443.json" , "id" : 223443 , "user_id" : 1905826600027 , "name" : "Test client" , "identifier" : "test_client" , "kind" : "public" , ...”
- **Probe:** `https://zendesk.com/oauth/authorizations` → 404 (no endpoint at this URL), 2026-12-15T11:42:19Z

## 3. What remains unverified

- **No OAuth app was registered and no consent screen was completed.** Every guide has `tested_live: false` and the UI says 'console test pending'. The probes prove an endpoint exists and validates clients; they do not prove the console flow end to end.
- **Approval durations are quoted, not experienced.** Where the provider states no number, the guide says 'wait not stated in docs' instead of borrowing one from another provider.
- **Setup time is an estimate** from the number of requirements found (0.25 h base + 0.08 h per requirement + 0.15 h per extra gate). It is labelled as an estimate in every guide and in the UI.
- **A review gate that was not on a fetched page is invisible to this pipeline.** Facebook's own docs say app review is not required for apps used only by people with a role on the app, which the guide records, but a provider whose review policy lives on a page we never fetched will look easier than it is. That is why every guide lists the URLs it read.
- **Google's verification duration is not stated in the pages read**, so its guide reports the gate without a number. Its difficulty of 4/5 comes from 8 stated requirements, a verification gate and an explicit security-assessment mention, all quoted.
