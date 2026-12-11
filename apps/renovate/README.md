# Renovate workflows

The GitHub and GitLab `CronWorkflow`s run in `argo-workflows` and launch Jobs in
`renovate`, where their credentials, configuration and cache PVCs already live.
The existing Workflows UI shows each run and its outcome. The Job and its pod
logs are available through Kubernetes:

Inspect schedules and runs with:

```sh
kubectl -n renovate get jobs -l app=renovate
kubectl -n renovate logs job/<job-name>
```

Each suspended `*-job-template` CronJob supplies the approved Job spec without
scheduling any runs itself. Admission checks Jobs created by the launcher against
these templates. The launcher can start extra approved runs, but cannot change
their pod specs. Jobs are eligible for cleanup one day after finishing. Stopping
an Argo run does not stop the Job; it still has its own execution deadline.
The admission policy uses `admissionregistration.k8s.io/v1` and requires
Kubernetes 1.30 or later.

## Cutover

Sync the main Argo Workflows application first so the shared CRDs are installed.
The Renovate application prunes the old CronJobs in wave 0 and applies the
CronWorkflows in wave 1. Pruning can interrupt an in-flight legacy Renovate run.
