# NetBird v2 cutover on sumireko

Argo CD fetches the NetBird `2.0.0-rc.2` community Helm chart directly from
`https://netbirdio.github.io/helms`. Chart values live in `values.yaml`; the
local Git source supplies only the namespace, certificate, PVC, and Traefik
route manifests. No upstream chart archive or source is vendored in this repo.

The chart is a release candidate, not GA. Its documentation lists tested
backend versions through `0.82.0`; values pin management, signal, and relay to
`0.84.1` and the dashboard to `v2.100.0` to match the currently deployed
versions. Smoke-test these newer images before rollout.

## Before syncing

Back up `netbird-data` and all three PostgreSQL databases. Provision the
`netbird-v2-credentials` Secret in the `netbird` namespace through the existing
secret-management process. Do not commit its values.

| Secret key | Source |
| --- | --- |
| `store-dsn` | `server.store.dsn` (database `netbird`) |
| `idp-storage-dsn` | `server.authStore.dsn` (database `netbird_idp`) |
| `activity-store-dsn` | `server.activityStore.dsn` (database `netbird_activity`) |
| `relay-auth-secret` | `server.authSecret` |
| `datastore-encryption-key` | Existing `server.store.encryptionKey`, if configured |
| `idp-session-cookie-encryption-key` | Existing `server.auth.sessionCookieEncryptionKey` or `NB_IDP_SESSION_COOKIE_ENCRYPTION_KEY`, if configured |

The v2 chart requires both encryption keys. If no datastore key was configured,
the combined server generated an in-memory key at startup. Do not assume a new
key can decrypt existing data: verify against the backup before cutover. Use a
new persistent base64-encoded 32-byte key only if there is no encrypted data
that needs the old key. If the IdP had no cookie encryption key, configure a
new persistent one and plan for users to sign in again if needed.

## Network and cutover

The chart exposes STUN through a ClusterIP Service with `externalIPs` set to
`217.182.193.134`, preserving UDP port `3478` without patching the upstream
chart. This assumes that address is reachable on sumireko and that Cilium
forwards traffic for Service external IPs. If the public hostname also has an
IPv6 address, add the corresponding reachable IPv6 address to `stunService.externalIPs`.

Use a maintenance window. Stop the old `netbird-server` through Argo CD (for
example, sync an intermediate Git revision with its replicas set to zero) and
wait for the pod to terminate before syncing this chart. The old server and the
split release must not use the same databases or PVC at once. Sync the final
revision with pruning to remove old workloads. Keep the original config Secret
for rollback. Verify dashboard login, peer connections over gRPC and WebSocket,
and STUN from outside the cluster before ending the window.
