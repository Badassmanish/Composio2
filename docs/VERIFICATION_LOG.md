# Verification log

The brief asks for a sample of the guidance checked against real sources, and for what was learned, corrected, or could not be verified. This is that record.

Regenerated 2026-12-15 from the shipped library, after the extraction rules changed. Every quote below is one the current extractor accepts and that a reader can check at the URL beside it. Earlier drafts of this section quoted sentences the current rules reject, which is why the sample is smaller and some counts differ from the first draft.

**What survives the standard.** Of the 29 guides in the library, 5 carry a provider-specific requirement with a usable quote and 5 carry a review gate. The rest carry probe evidence and documented OAuth mechanics but no provider-specific requirement, and their guides say so rather than padding the list.

## 1. What was verified, quoted

### Slack - Medium (3/5), evidence level `probed`

- **Gate: Provider review or verification** - quoted wait: 10 weeks
  - Submission timeline ​ Currently, the preliminary part of the review takes up to 10 business days to receive feedback, while the functional review takes up to 10 weeks for new submissions and 6 weeks for published apps resubmitting changes.
  - source: https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide/
- **Live probe:** `https://slack.com/oauth/v2/authorize` returned HTTP 200 at 2026-12-15T12:12:03Z (endpoint live, returned a page)

### Google - Medium (3/5), evidence level `probed`

- **Requirement: Publish a privacy policy**
  - The privacy policy must be visible to users, hosted within the same domain as your application's home page, and linked to on the OAuth consent screen of the Google API Console.
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **Requirement: Publish terms of service**
  - Note that the home page must include a description of the app's functionality, as well as links to the privacy policy and optional terms of service.
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **Requirement: Add test users or use a sandbox**
  - This setting means that your app is still in development and is only available to users you add to the list of test users.
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **Gate: Provider review or verification** - quoted wait: 2-3 business days
  - Note that all apps must complete the brand verification step first, which typically takes 2-3 business days, if branding information has changed since the last approved OAuth consent screen verification.
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **Gate: Security review or audit** - no wait stated in the fetched text
  - Apps accessing restricted data from or through a third-party server must undergo an annual security assessment by a Google-approved third party.
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **Live probe:** `https://accounts.google.com/.well-known/openid-configuration` returned HTTP 200 at 2026-12-15T12:12:28Z (OAuth discovery document published)

### Shopify - Medium (3/5), evidence level `documented`

- **Requirement: Publish terms of service**
  - For apps using Shopify managed installation, add a Terms of Service URL if you want your terms displayed in the install modal.
  - source: https://shopify.dev/docs/apps/launch/shopify-app-store/best-practices
- **Gate: Provider app review** - no wait stated in the fetched text
  - Apps that no longer reflect the original core functionality submitted to the App Store will be re-evaluated and will need to be resubmitted for a full App review.
  - source: https://shopify.dev/docs/apps/launch/shopify-app-store/best-practices

### Airtable - Easy (1/5), evidence level `probed`

- **Requirement: Publish a privacy policy**
  - Most properties are optional, but note that the Privacy policy URL and Terms of service URL must be provided before sharing your OAuth integration with other users - if you have not provided them, other users will not be able to authorize your integration.
  - source: https://airtable.com/developers/web/guides/oauth-integrations.md
- **Requirement: Publish terms of service**
  - Most properties are optional, but note that the Privacy policy URL and Terms of service URL must be provided before sharing your OAuth integration with other users - if you have not provided them, other users will not be able to authorize your integration.
  - source: https://airtable.com/developers/web/guides/oauth-integrations.md
- **Live probe:** `https://airtable.com/.well-known/oauth-authorization-server` returned HTTP 200 at 2026-12-15T12:11:53Z (OAuth discovery document published)

### Hubspot - Easy (1/5), evidence level `probed`

- **Requirement: Plan for admin consent**
  - A developer account An app associated with your developer account A HubSpot account to install your app in (you can use an existing account or create a test account ) You must be a Super Admin to install an app in a HubSpot account.
  - source: https://developers.hubspot.com/docs/apps/legacy-apps/authentication/oauth-quickstart-guide
- **Live probe:** `https://api.hubspot.com/.well-known/oauth-authorization-server` returned HTTP 200 at 2026-12-15T12:12:05Z (OAuth discovery document published)

### Figma - Medium (3/5), evidence level `probed`

- **Gate: Provider app review** - no wait stated in the fetched text
  - Enter all the steps that are required for in order for the OAuth app reviewer to successfully test your application and understand its features.
  - source: https://developers.figma.com/docs/rest-api/oauth-apps/
- **Live probe:** `https://figma.com/.well-known/openid-configuration` returned HTTP 200 at 2026-12-15T12:11:47Z (OAuth discovery document published)

### Dropbox - Medium (3/5), evidence level `probed`

- **Gate: Provider app review** - no wait stated in the fetched text
  - Requesting more scope and content access than required may result in end users not accepting your OAuth request and could impact your app review process.
  - source: https://docs.dropboxapi.com/dropbox-api/docs/oauth
- **Live probe:** `https://docs.dropboxapi.com/.well-known/oauth-authorization-server` returned HTTP 200 at 2026-12-15T12:11:57Z (OAuth discovery document published)

## 2. Corrections the first pass forced

**A marketing page was cited as a requirement.** The first build quoted a homepage sentence and a path that did not exist as Webflow's OAuth requirement. *Fixed:* Requirements now come only from documentation hosts or paths, the sentence must state an obligation, and it must be about building an integration. Webflow returns Unrated with the pages it tried instead of a scored guide built on marketing copy.

**Universal OAuth mechanics were listed as provider requirements.** Redirect URIs, HTTPS, scopes and token refresh appeared as requirements on almost every guide, and they are true of every provider. *Fixed:* They are gone from requirements and counted separately only to show the docs were read.

**Quotes that said the opposite were used as support.** Facebook's App Review gate was supported by "If your app will only be used by app users who have a role on the app itself, App Review is not required." *Fixed:* Negations, conditionals, navigation chrome, mid-sentence fragments, timestamps and off-topic sentences are rejected before a requirement or gate is created. Facebook now carries probe evidence only.

**A documentation timestamp was read as an approval wait.** Gusto reported a 26-day approval wait taken from "Updated 26 days ago". *Fixed:* Waits are ignored in sentences mentioning tokens, validity, updates or relative dates, and capped at 180 days.

**Sentences were being cut mid-thought.** Google's privacy-policy quote stopped at "...the manner in which your application". *Fixed:* Fragments split by HTML tags are rejoined until the sentence ends, so a quote now reads as a complete statement.

**A review gate and an Easy score coexisted.** Google was scored 4/5 in one build and 3/5 in another while the page said Hard. *Fixed:* A guide that names a review gate cannot score Easy, and the library is regenerated rather than edited, so a score always comes from the same rules as its reasons.

**Composio's toolkit slug is not always the app name.** `docs.composio.dev/toolkits/google` does not exist, so Google's guide said Composio had no managed app while Composio manages it as `gmail`. *Fixed:* An alias map resolves google to gmail, x to twitter, meta to facebook, microsoft to outlook.

**The production deployment could not retrieve documentation.** The deployed build reported `Docs Retrieval: No snippets collected (tavily_failed)` and then wrote a guide from model memory. *Fixed:* Retrieval no longer needs a search API: curated seeds, then the provider's own developer links, then its `llms.txt` index if published.

**Seven providers could not be read.** QuickBooks and Xero serve documentation client-side only, returning 64 and 55 characters of text. Five more (Calendly, Datadog, Freshdesk, Servicenow, X) came back with nothing that survived the stricter rules. *Fixed:* All seven were dropped rather than written from memory.

**A model rewrite contradicted the evidence.** The Webflow guide said "Composio-managed OAuth is not available" while its own status field said available. *Fixed:* The model no longer touches the managed-versus-BYO decision, and a rewrite that contradicts the observed status is discarded.

## 3. What remains unverified

- **No OAuth app was registered and no consent screen completed.** Every guide has `tested_live: false` and the UI says "console test pending". The probes prove an endpoint exists and validates clients; they do not prove the console flow end to end.
- **Approval durations are quoted, not experienced.** Where the provider states no number, the guide says "wait not stated in docs" rather than borrowing one.
- **Setup time is an estimate** from the number of requirements found, labelled as an estimate in every guide and in the UI.
- **A review gate that was not on a fetched page is invisible to this pipeline.** That is why every guide lists the URLs it read.
- **Most guides carry no provider-specific requirement.** Only 5 of 29 do. The rest document OAuth mechanics and pass a live probe, but nothing in the provider's own words named an extra requirement, and the guide says so instead of inventing one.
