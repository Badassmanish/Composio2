# Verification log

The brief asks for a sample of the guidance checked against real sources, and for what was learned, corrected, or could not be verified. This is that record.

Regenerated 2026-12-15 from the shipped library, after the extraction rules changed. Every quote below is one the current extractor accepts and that a reader can check at the URL beside it. Earlier drafts of this section quoted sentences the current rules now reject, which is why the sample is smaller and some counts differ from the first draft.

**What survives the standard.** Of the 28 guides in the library, 5 carry a provider-specific requirement with a usable quote and 7 carry a review gate. The rest carry probe evidence and documented OAuth mechanics but no provider-specific requirement, and their guides say so rather than padding the list.

## 1. What was verified, quoted

### Slack - Medium (3/5), evidence level `probed`

- **Gate: Provider review or verification** - quoted wait: 10 weeks
  - Currently, the preliminary part of the review takes up to 10 business days to receive feedback, while the functional review takes up to 10 weeks for new submissions and 6 weeks for published apps resubmitting changes.
  - source: https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide/
- **Live probe:** `https://slack.com/oauth/v2/authorize` returned HTTP 200 at 2026-12-15T12:06:21Z (endpoint live, returned a page)

### Google - Medium (3/5), evidence level `probed`

- **Requirement: Publish a privacy policy**
  - The privacy policy must disclose the manner in which your application
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **Gate: Security review or audit** - no wait stated in the fetched text
  - Apps requesting sensitive or restricted Google API scopes to access consumer data require additional verification and potentially a security assessment.
  - source: https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **Live probe:** `https://accounts.google.com/.well-known/openid-configuration` returned HTTP 200 at 2026-12-15T12:06:44Z (OAuth discovery document published)

### Shopify - Medium (3/5), evidence level `documented`

- **Requirement: Publish terms of service**
  - For apps using Shopify managed installation, add a Terms of Service URL if you want your terms displayed in the install modal.
  - source: https://shopify.dev/docs/apps/launch/shopify-app-store/best-practices
- **Gate: Provider app review** - no wait stated in the fetched text
  - Apps that no longer reflect the original core functionality submitted to the App Store will be re-evaluated and will need to be resubmitted for a full App review.
  - source: https://shopify.dev/docs/apps/launch/shopify-app-store/best-practices

### Hubspot - Easy (1/5), evidence level `probed`

- **Requirement: Plan for admin consent**
  - You must be a Super Admin to install an app in a HubSpot account.
  - source: https://developers.hubspot.com/docs/apps/legacy-apps/authentication/oauth-quickstart-guide
- **Live probe:** `https://api.hubspot.com/.well-known/oauth-authorization-server` returned HTTP 200 at 2026-12-15T12:06:22Z (OAuth discovery document published)

### Airtable - Easy (1/5), evidence level `probed`

- **Requirement: Publish a privacy policy**
  - | Privacy policy URL (required to share integration) | Your service's privacy policy.
  - source: https://airtable.com/developers/web/guides/oauth-integrations.md
- **Requirement: Publish terms of service**
  - | Terms of service URL (required to share integration) | Your service's TOS.
  - source: https://airtable.com/developers/web/guides/oauth-integrations.md
- **Live probe:** `https://airtable.com/.well-known/oauth-authorization-server` returned HTTP 200 at 2026-12-15T12:06:11Z (OAuth discovery document published)

### Figma - Medium (3/5), evidence level `probed`

- **Gate: Provider app review** - no wait stated in the fetched text
  - Enter all the steps that are required for in order for the OAuth app reviewer to successfully test your application and understand its features.
  - source: https://developers.figma.com/docs/rest-api/oauth-apps/
- **Live probe:** `https://figma.com/.well-known/openid-configuration` returned HTTP 200 at 2026-12-15T12:06:05Z (OAuth discovery document published)

### Facebook - Medium (3/5), evidence level `probed`

- **Gate: Provider app review** - no wait stated in the fetched text
  - If you cannot submit an App Review request, you may have reached one of these limits.
  - source: https://developers.facebook.com/documentation/resp-plat-initiatives/individual-processes/app-review
- **Live probe:** `https://facebook.com/.well-known/openid-configuration` returned HTTP 200 at 2026-12-15T12:07:07Z (OAuth discovery document published)

## 2. Corrections the first pass forced

**A marketing page was cited as a requirement.** The first build quoted a homepage sentence and a path that did not exist as Webflow's OAuth requirement. *Fixed:* Requirements now come only from documentation hosts or paths, the sentence must state an obligation, and it must be about building an integration. Webflow returns Unrated with the pages it tried instead of a scored guide built on marketing copy.

**Universal OAuth mechanics were listed as provider requirements.** Redirect URIs, HTTPS, scopes and token refresh appeared as requirements on almost every guide, and they are true of every provider. *Fixed:* They are gone from requirements and counted separately only to show the docs were read.

**Quotes that said the opposite were used as support.** Facebook's App Review gate was supported by "If your app will only be used by app users who have a role on the app itself, App Review is not required." *Fixed:* Negations, navigation chrome, mid-sentence fragments, timestamps and off-topic sentences are rejected before a requirement or gate is created.

**A documentation timestamp was read as an approval wait.** Gusto reported a 26-day approval wait taken from "Updated 26 days ago". *Fixed:* Waits are ignored in sentences mentioning tokens, validity, updates or relative dates, and capped at 180 days.

**A review gate and an Easy score coexisted.** Google was scored 4/5 in one build and 3/5 in another while the page said Hard. *Fixed:* A guide that names a review gate cannot score Easy, and the library is regenerated rather than edited, so a score always comes from the same rules as its reasons.

**Composio's toolkit slug is not always the app name.** `docs.composio.dev/toolkits/google` does not exist, so Google's guide said Composio had no managed app while Composio manages it as `gmail`. *Fixed:* An alias map resolves google to gmail, x to twitter, meta to facebook, microsoft to outlook.

**The production deployment could not retrieve documentation.** The deployed build reported `Docs Retrieval: No snippets collected (tavily_failed)` and then wrote a guide from model memory. *Fixed:* Retrieval no longer needs a search API: curated seeds, then the provider's own developer links, then its `llms.txt` index if published.

**Two providers could not be read at all.** QuickBooks and Xero serve documentation client-side only, returning 64 and 55 characters of text. *Fixed:* They were dropped rather than written from memory. Five more guides were dropped in the same way when the stricter rules left them with nothing to stand on.

**A model rewrite contradicted the evidence.** The Webflow guide said "Composio-managed OAuth is not available" while its own status field said available. *Fixed:* The model no longer touches the managed-versus-BYO decision, and a rewrite that contradicts the observed status is discarded.

## 3. What remains unverified

- **No OAuth app was registered and no consent screen completed.** Every guide has `tested_live: false` and the UI says "console test pending". The probes prove an endpoint exists and validates clients; they do not prove the console flow end to end.
- **Approval durations are quoted, not experienced.** Where the provider states no number, the guide says "wait not stated in docs" rather than borrowing one.
- **Setup time is an estimate** from the number of requirements found, labelled as an estimate in every guide and in the UI.
- **A review gate that was not on a fetched page is invisible to this pipeline.** That is why every guide lists the URLs it read.
- **Most guides carry no provider-specific requirement.** Only 5 of 28 do. The rest document OAuth mechanics and pass a live probe, but nothing in the provider's own words named an extra requirement, and the guide says so instead of inventing one.
