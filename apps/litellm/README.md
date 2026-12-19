# LiteLLM provider authentication

ArgoCD manages this chart on sumireko. Models are stored in the LiteLLM database
and can still be managed through the UI.

## Upstream chart

The dependency comes from `oci://ghcr.io/berriai/litellm/chart/litellm`.
For upgrades, update the chart version in `Chart.yaml` and the image tag in
`values.yaml` together. Run `helm dependency build apps/litellm`, then render
with `helm template sumireko-litellm apps/litellm --namespace litellm` and check
that the Deployment selector and Service name are unchanged. The wrapper's
selector helper preserves the existing Deployment's immutable selector.

## Authentik sign-in

Configure the confidential LiteLLM provider in Authentik with a strict redirect
URI of `https://llm.licht.moe/sso/callback` and bind the application to the
intended access group. The UI is at `https://llm.licht.moe/ui`.

Before an existing user first signs in, link their Authentik `sub` claim from
this provider to `sso_user_id` on their existing `LiteLLM_UserTable` row. Keep
`user_id` unchanged to retain their keys, teams, and role. In `psql`, connect to
the `litellm` database and replace the example values with the verified IDs:

```sql
\set litellm_user_id 'existing-liteLLM-user-id'
\set authentik_sub 'authentik-sub-claim'

UPDATE "LiteLLM_UserTable"
SET sso_user_id = :'authentik_sub'
WHERE user_id = :'litellm_user_id'
  AND (sso_user_id IS NULL OR sso_user_id = :'authentik_sub')
RETURNING user_id, sso_user_id, user_role;
```

Expect one row. If no row is returned or the update reports a uniqueness
conflict, check the existing link before signing in. After signing in, verify
the same user ID and role and test an existing API key.

## Persistent authentication files

The chart creates the provider-neutral `litellm-provider-auth` PVC and mounts it
at `/var/lib/litellm/provider-auth`. Each provider should use a separate
subdirectory. Configure its documented token-directory environment variable
through `litellm.gateway.extraEnv`; only providers that support file-based credentials
and a configurable path can use this arrangement.

The claim uses 10 MiB with `ReadWriteOnce` access and the cluster default storage class. Keep its fixed name aligned with `litellm.gateway.volumes`. The mount path and provider paths use the upstream chart values.

The current deployment uses one replica and the cluster's default local-path
storage. Recreate prevents old and new proxy pods from overlapping during an
update, at the cost of a short outage. Do not increase replicas for this setup.
Multiple replicas require suitable shared storage AND provider support for
concurrent token refresh; ReadWriteMany alone does not provide locking.

The unified proxy runs as UID 65532. An init container transfers ownership of
the provider-auth files left by the old root image to that UID without following
symlinks. It only mounts the provider-auth claim and runs after the old proxy
stops. Verify token refresh after the first sync.

The claim is excluded from automatic ArgoCD pruning because it contains mutable
credentials. Explicitly delete it only when the stored logins are no longer
needed. local-path storage is tied to its node; it does not survive loss of the
underlying disk. Include the volume in your encrypted backup process.

## ChatGPT login

Sync the storage and deployment changes before adding a ChatGPT model.
Choose the sumireko kubectl context, then locate the proxy pod and its container:

```bash
kubectl -n litellm get pods
kubectl -n litellm get pod <pod-name> -o jsonpath='{.spec.containers[*].name}'
kubectl -n litellm exec -it <pod-name> -c <proxy-container> -- \
  python -c "from litellm.llms.chatgpt.authenticator import Authenticator; Authenticator().get_access_token()"
```

Open the printed verification URL and enter the device code.
CHATGPT_TOKEN_DIR places auth.json in the chatgpt subdirectory on the PVC.
The proxy refreshes tokens in that writable file. Do not put tokens in Git or
copy the same login to independently refreshed files.

Once login succeeds, register an available `chatgpt/` model through the UI
(e.g. `chatgpt/gpt-5.4`, Responses mode). If a previously registered deployment
failed to initialize before login, restart the proxy after authentication.
To reauthenticate, run the same command; if the existing session is invalid,
the authenticator requests another device login. Changing or deleting a token
file should be done while the proxy is stopped to avoid concurrent refreshes.

No credential-seeding init container is needed: login writes directly to the
persistent volume. Other providers require their own documented login procedure.

References:
- https://docs.litellm.ai/docs/providers/chatgpt
- https://github.com/BerriAI/litellm/tree/v1.104.0/helm/litellm-helm

## DigitalOcean reasoning variants

The `digitalocean/*` models live in the LiteLLM database. This script fetches
DigitalOcean's live model catalog (`GET /v2/gen-ai/models`) and syncs each
active model's advertised `reasoning_efforts` into LiteLLM model metadata.
It is safe to re-run and only PATCHes models that drifted. It needs only
Python 3.11+ (the `uv run` command below provisions it):

```bash
uv run apps/litellm/scripts/sync_digitalocean_reasoning.py --dry-run
uv run apps/litellm/scripts/sync_digitalocean_reasoning.py
uv run python -m unittest discover -s apps/litellm/scripts -p 'test_*.py'
```

It reads `LITELLM_SETUP_KEY` and `DIGITALOCEAN_ACCESS_TOKEN` from the
environment or the repository `.env`. Models not in the catalog are covered by
a small manual table (`digitalocean/inference-router` and `:budget`, which get
no variants; the router forwards the effort to whichever model wins). Any
other `digitalocean/*` model that is unknown to the catalog is skipped with a
warning instead of being patched.
