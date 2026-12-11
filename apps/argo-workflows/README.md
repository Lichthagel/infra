# Argo Workflows

Argo Workflows runs on `sumireko` in the `argo-workflows` namespace. The UI at
`https://workflows.licht.moe` uses Authentik OIDC and Argo Workflows SSO RBAC.

The controller is restricted to this namespace, and new workflows use the
`argo-workflow` service account by default. Workflows can be submitted as
Kubernetes resources in `argo-workflows`.

## Authentik setup

1. Create an Authentik application with slug `argo-workflows` and a confidential
   OAuth2/OpenID provider. Use the per-provider issuer and the exact redirect URI
   `https://workflows.licht.moe/oauth2/callback`. Include Authentik's default
   `profile` scope mapping and enable including its claims in the ID token.
2. Assign trusted users to `Argo Workflows Admins`, the only group with API
   access. Members can manage all current and future `argoproj.io` resources
   in the `argo-workflows` namespace and view pod logs. They can also browse
   cluster workflow templates with read-only access.
   Workflows can run arbitrary containers and may access resources in the
   workflow namespace.
3. Provision the `argo-workflows-oidc` Secret in the `argo-workflows` namespace
   with keys `client-id` and `client-secret`. Use an existing secret-management
   workflow such as Sealed Secrets; keep plaintext credentials out of Git.
   Argo Server needs this Secret and the Authentik provider to start.

When upgrading from the two-group configuration, sync with pruning to remove
the old Viewer service account, token, and RBAC resources.

## Login succeeds but the UI says `not allowed`

In the Authentik provider's advanced protocol settings, verify that the default
OpenID `profile` scope mapping is selected and **Include claims in ID token** is
enabled. The ID token must include a `groups` array with the exact,
case-sensitive name `Argo Workflows Admins`. Check that the signing-in user
is a member of that group. Sign out of Argo Workflows and sign back in after
changes so Argo reads fresh claims.
