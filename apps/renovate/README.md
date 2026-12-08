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

Sync the main Argo Workflows application first so the shared CRDs are installed.
The Renovate application prunes the old CronJobs in wave 0 and applies the
CronWorkflows in wave 1. Pruning can interrupt an in-flight legacy Renovate run.
