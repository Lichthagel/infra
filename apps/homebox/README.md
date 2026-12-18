# Homebox on Hizuru

Homebox is available at `https://homebox.licht` after syncing the `homebox`
Argo CD application and completing the setup below. Point `homebox.licht` at
Hizuru's Traefik in internal DNS and trust the cluster CA on client devices.

## PostgreSQL

Connect to Hizuru's existing PostgreSQL as an administrator and run these
commands in `psql` once. Generate a password with `openssl rand -hex 32` and
enter it when prompted. Use a hex password because Homebox interpolates it
into a PostgreSQL connection string.

```sql
CREATE ROLE homebox LOGIN;
\password homebox
CREATE DATABASE homebox OWNER homebox;
```

Homebox runs its own migrations. The existing PostgreSQL service does not
configure TLS, so Homebox connects over the cluster network with TLS disabled.
Back up both the `homebox` database and the `homebox-data` PVC; the PVC stores
attachments even when inventory data is in PostgreSQL.

## Authentik

Create an application with slug `homebox` and a confidential OAuth2/OpenID
Connect provider. Configure:

- Issuer: `https://authentik.licht.moe/application/o/homebox/` (per-provider issuer).
- Strict redirect URI: `https://homebox.licht/api/v1/users/login/oidc/callback`.
- Scopes: `openid profile email`. Homebox requires `email_verified: true`;
  use an email scope mapping that returns this only for verified addresses.
- Application access: bind the intended users or group in Authentik. Homebox
  provisions accounts on first OIDC login; local login and signup are disabled.

## Kubernetes Secret

After Argo CD creates the `homebox` namespace, provision `homebox-credentials`
in that namespace outside Git:

| Key | Value |
| --- | --- |
| `postgres-password` | Password for the `homebox` database role |
| `oidc-client-id` | Authentik provider client ID |
| `oidc-client-secret` | Authentik provider client secret |
| `api-key-pepper` | Output of `openssl rand -base64 48`; keep stable across restarts |

Once the Deployment is ready, open `https://homebox.licht` and sign in with
Authentik. Check that the callback returns to Homebox and that an uploaded
attachment is still available after restarting the pod.
