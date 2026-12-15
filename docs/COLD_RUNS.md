# Cold live runs (apps outside the 29-app seed list)

## Supabase -> S1 (4369 ms)
- input: `Supabase`, resolved to supabase.com
- Composio probe: https://docs.composio.dev/toolkits/supabase.md -> 200, managed=True, auth=['OAUTH2', 'APIKEY']
- pages read: 5; URLs tried: 6
  - ok 200 https://supabase.com/index.md
  - ok 200 https://supabase.com/docs/guides/auth.md
  - ok 200 https://supabase.com/docs/guides/auth/oauth-server/mcp-authentication.md
  - ok 200 https://supabase.com/docs/guides/auth/custom-oauth-providers.md
  - ok 200 https://supabase.com/docs/guides/auth/auth-hooks/mfa-verification-hook.md
  - ok 200 https://supabase.com/docs/guides/auth/auth-hooks/password-verification-hook.md

## Plaid -> S3 (1344 ms)
- input: `Plaid`, resolved to plaid.com
- Composio probe: https://docs.composio.dev/toolkits/plaid.md -> 200, managed=False, auth=['APIKEY']
- pages read: 4; URLs tried: 5
  - ok 200 https://plaid.com
  - ok 200 https://plaid.com/docs/api/
  - ok 200 https://plaid.com/docs/api/oauth/
  - ok 200 https://plaid.com/docs/api/products/identity-verification/
  - ok 200 https://plaid.com/docs/identity-verification/

## Webflow -> S5 (2862 ms)
- input: `Webflow`, resolved to webflow.com
- Composio probe: https://docs.composio.dev/toolkits/webflow.md -> 200, managed=False, auth=['OAUTH2', 'APIKEY']
- pages read: 0; URLs tried: 5
  - ok 200 https://webflow.com
  - not_found 404 https://developers.webflow.com/data/docs/oauth
  - ok 200 https://webflow.com
  - ok 200 https://www.webflow.com
  - ok 200 https://webflow.com/llms.txt

## Deel -> S3 (7926 ms)
- input: `Deel`, resolved to deel.com
- Composio probe: https://docs.composio.dev/toolkits/deel.md -> 200, managed=False, auth=['OAUTH2']
- pages read: 5; URLs tried: 10
  - js_shell 200 https://deel.com
  - empty 200 https://deel.io
  - timeout None https://deel.ai
  - empty 200 https://deel.app
  - js_shell 200 https://deel.co
  - ok 200 https://developer.deel.com/home.md
  - ok 200 https://developer.deel.com/api/beta/quickstart.md
  - ok 200 https://developer.deel.com/api/deprecated/quickstart.md
  - ok 200 https://developer.deel.com/api/contractors/timesheets.md
  - ok 200 https://developer.deel.com/api/webhooks/introduction.md

## Mailchimp -> S1 (1775 ms)
- input: `Mailchimp`, resolved to mailchimp.com
- Composio probe: https://docs.composio.dev/toolkits/mailchimp.md -> 200, managed=True, auth=['OAUTH2']
- pages read: 1; URLs tried: 5
  - ok 200 https://mailchimp.com
  - ok 200 https://mailchimp.com
  - ok 200 https://www.mailchimp.com
  - ok 200 https://mailchimp.com/llms.txt
  - ok 200 https://mailchimp.com/developer/marketing/build/start-developing/set-up-an-oauth-app.md

## Hugging Face -> S3 (2310 ms)
- input: `Hugging Face`, resolved to huggingface.com
- Composio probe: https://docs.composio.dev/toolkits/huggingface.md -> 404, managed=None, auth=[]
- pages read: 4; URLs tried: 5
  - ok 200 https://huggingface.com
  - ok 200 https://huggingface.co/docs/hub/oauth.md
  - ok 200 https://huggingface.co/docs/hub/spaces-oauth.md
  - ok 200 https://huggingface.co/docs/hub/publisher-analytics.md
  - ok 200 https://huggingface.co/docs/hub/trusted-publishers.md
  - requirement: Hold a qualifying paid plan: "The organization must be on a Team or Enterprise plan." -> https://huggingface.co/docs/hub/oauth#:~:text=The%20organization%20must%20be%20on%20a%20Team%20or%20Enterprise

