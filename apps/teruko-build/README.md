# Teruko container builds

The `sumireko-teruko-build` Argo CD Application syncs these manifests into
`argo-workflows` on `sumireko`. Sync the Argo Workflows Application first so
the CRDs, executor service account, and webhook auth settings are in place.

## Credentials

Add the following Sealed Secrets to this directory using the `sumireko`
Sealed Secrets certificate. Both Secrets must be in `argo-workflows`:

| Secret name | Key | Value |
| --- | --- | --- |
| `argo-workflows-webhook-clients` | `teruko-github-webhook` | YAML shown below, using the same secret as the GitHub webhook |
| `teruko-forgejo-push` | `.dockerconfigjson` | Docker config with a Forgejo token that can push and pull packages under `licht` on `forge.licht.moe` (Secret type `kubernetes.io/dockerconfigjson`) |

The `teruko-github-webhook` Secret key contains this YAML:

```yaml
type: github
secret: <GitHub webhook signing secret>
```

## GitHub webhook

In `Lichthagel/teruko`, add a repository webhook with these settings:

- Payload URL: `https://workflows.licht.moe/api/v1/events/argo-workflows/teruko`
- Content type: `application/json`
- Secret: the signing secret configured above
- Events: just the push event
- SSL verification: enabled

A push to `main` builds the Nuxt, Solid, Svelte, and TanStack React
Containerfiles at the pushed commit and publishes them as
`forge.licht.moe/licht/teruko-<variant>:<commit-sha>`. Once all four builds
succeed, the workflow also updates `latest` if that commit is still at the
tip of `main`. Publishing does not restart the Teruko deployment.

## Build cache

BuildKit stores intermediate layers in `forge.licht.moe/licht/teruko-build-cache`.
Each build imports the four variant tags and exports to its own tag. This
lets later runs and other variants reuse matching layers. On a cold cache,
parallel builds can still repeat shared steps. A missing cache or failed
cache export does not block publishing the application images.
