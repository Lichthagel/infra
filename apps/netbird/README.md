# NetBird v2 cutover on sumireko

Argo CD fetches chart `2.0.0-rc.2` directly from
`https://netbirdio.github.io/helms`. The app uses the Authentik provider at
`https://authentik.licht.moe/application/o/netbird/` and keeps only local values
and Kubernetes manifests in this repository; no upstream chart is vendored.

The chart is a release candidate, not GA. Its documentation lists tested
backend versions through `0.82.0`; values pin management, signal, and relay to
`0.84.1` and the dashboard to `v2.100.0` to match the currently deployed
versions. Smoke-test these images before rollout.

## Authentik

The embedded IdP is disabled. The `netbird-v2-credentials` Secret needs the
Authentik client ID and a dedicated service account username/password. The
upstream chart's Authentik integration uses an empty client secret. Configure
the Authentik provider's allowed redirect URIs as:

- `https://netbird.licht.moe/#callback`
- `https://netbird.licht.moe/#silent-callback`
- `http://localhost:53000` for CLI PKCE login
- `https://netbird.licht.moe/api/reverse-proxy/callback` (strict match) for
  reverse proxy SSO

The embedded IdP database (`netbird_idp`) and session-cookie key remain in the
sealed Secret for rollback but are unused by this configuration. Keep the
legacy database until the migration is verified.

## Before syncing

Back up `netbird-data` and all three PostgreSQL databases. The active database
keys in `netbird-v2-credentials` are:

| Secret key | Use |
| --- | --- |
| `store-dsn` | NetBird management database (`netbird`) |
| `activity-store-dsn` | Activity database (`netbird_activity`) |
| `relay-auth-secret` | Management/relay shared authentication |
| `datastore-encryption-key` | Existing `server.store.encryptionKey` |
| `authentik-client-id` | Authentik OIDC client ID |
| `authentik-service-account-user` | Authentik API service account username |
| `authentik-service-account-password` | Authentik API service account password |

Do not commit plaintext credentials. If no datastore encryption key was
configured on the old server, it generated an in-memory key at startup. Verify
against a backup before using a new persistent key; a different key can make
stored data unreadable.

## Network and cutover

STUN is exposed through a ClusterIP Service with `externalIPs` set to the
sumireko IPv4 and IPv6 addresses. Confirm both addresses are reachable and
Cilium forwards traffic for Service external IPs. Test UDP port `3478` from
outside the cluster.

Use a maintenance window. Stop the old `netbird-server` through Argo CD and
wait for it to terminate before syncing the split workloads. Do not let the old
and new servers use the same databases or PVC concurrently. Sync with pruning
to remove old workloads, retain the original config Secret for rollback, and
verify Authentik login, peer connections over gRPC and WebSocket, and STUN.

## Account reverse proxy

Point `nb.licht.moe` at sumireko's public IPv4 address with an `A` record
(`217.182.193.134`), and add `*.nb.licht.moe` as a `CNAME` to `nb.licht.moe`.
Publish an `AAAA` record only if the cluster is reachable on ports 80 and 443
over IPv6. Traefik passes TLS through on port 443 and forwards only ACME
HTTP-01 challenges on port 80. The proxy stores certificates on its own PVC.

In NetBird, open **Networking > Reverse Proxy > Clusters > Setup Self-Hosted
Cluster**, enter `nb.licht.moe`, and copy the generated `nbx_` token. Seal it for
the Secret `netbird-proxy-credentials` in namespace `netbird` under the key
`token`. Let Argo CD sync the SealedSecret with the proxy manifests. If the
dashboard is not running yet, sync the base NetBird resources first so you can
create the token; the proxy waits for the Secret before starting.

Check that the `nb.licht.moe` cluster shows **Online**, then add a service and
test its public HTTPS hostname. The deployment also supports NetBird-only
services; it exposes no custom TCP or UDP ports.

To verify Authentik SSO after syncing, enable SSO on a reverse proxy service
and open its URL in a private browser window. Sign in through Authentik and
confirm NetBird redirects you back to the service.
