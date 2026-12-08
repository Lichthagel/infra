# Renovate workflows

Each Renovate instance is scheduled by an Argo `CronWorkflow` in the
`renovate` namespace. The GitHub and GitLab schedules, credentials, config maps,
and cache PVCs remain separate. The controller is a dedicated single-namespace
Argo Workflows controller; the UI in `argo-workflows` does not manage this
namespace.

Inspect schedules and runs with:

```sh
kubectl -n renovate get cronworkflows,workflows
```

## Cutover

First merge and sync the stacked PR that suspends the legacy CronJobs. Wait at
least 3 hours 35 minutes after that sync so any already-running job can reach
its 6300-second active deadline and termination grace period. Then merge this
migration PR. Its automated prune removes the suspended CronJobs as the
CronWorkflows become active.
