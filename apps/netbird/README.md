# NetBird v2 cutover on sumireko

The chart replaces the combined server with separate management, signal, and
relay workloads without changing the public hostname, NetBird version, or PVC.
The Argo CD Application and its repo path stay the same. The vendored upstream
chart is the `2.0.0-rc.2` community release candidate, not a GA release.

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

## Sync

Use a maintenance window. Stop the old `netbird-server` through Argo CD (for
example, sync an intermediate Git revision with its replicas set to zero) and
wait for the pod to terminate before syncing this chart. The old server and the
split release must not use the same databases, PVC, or UDP host port at once.
Sync the final revision with pruning to remove the old workloads. Keep the
original config Secret for rollback. Verify dashboard login, a peer connection
over gRPC and WebSocket, and STUN on the public UDP port before ending the window.

## Vendored chart

`charts/netbird/` contains the unpacked upstream
[`netbird-v2.0.0-rc.2` release](https://github.com/netbirdio/helms/releases/tag/netbird-v2.0.0-rc.2)
(upstream archive SHA-256:
`8dd2449919429cb3f82362ed1069c85d0ffed737381c7f853dee63779c89ab16`).
The upstream chart documents tested backend versions through 0.82.0. The
values pin backend images to 0.84.1 and the dashboard to v2.100.0, matching the
current deployment; smoke-test these newer images before rollout. The upstream
chart has no hostPort option. `chart-local.patch` aligns chart metadata with the
pinned images and adds the existing node UDP `hostPort` behavior with a
`Recreate` strategy. This preserves STUN exposure without introducing a load
balancer or changing the published port. Rebuild by extracting the upstream
archive, applying the patch to the extracted `netbird` directory, and committing
the unpacked chart under `apps/netbird/charts/netbird`. Do not package it into a
`.tgz`; Helm consumes the unpacked dependency directly.
