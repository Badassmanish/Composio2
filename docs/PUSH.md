# Pushing this repo, and getting a preview URL without touching main

The Vercel project `composio2` is wired to `Badassmanish/Composio2` and deploys
from `main`. A push to `main` deploys immediately; a branch push gets a preview
URL. Use the branch path.

```bash
# 1. from a clone of this repo (or from the bundle: git clone oauth-investigator.bundle oauth-investigator)
cd oauth-investigator
git checkout -b oauth-investigator-rebuild

# 2. add the existing repository as a remote and push only the new branch
git remote add origin https://github.com/Badassmanish/Composio2.git
git push -u origin oauth-investigator-rebuild
```

The push creates `oauth-investigator-rebuild` on the repository and leaves `main`
untouched. Vercel builds it as a preview deployment and reports the URL on the
commit and in the Vercel dashboard. Nothing is merged, and nothing on `main`
changes until you merge deliberately.

To deploy the staged API rather than the static artifact, the Vercel project must
see `api/index.py` and `vercel.json` at the repository root, which this branch has.
The preview build therefore serves `/api/stage/read`.

If you would rather keep this out of `Composio2`, create an empty repository and
push the same branch to it, then point a new Vercel project at that repository.
