# Renovate workflows

## Rollout

Sync `sumireko-argo-workflows` first to install the workflow CRDs. The Renovate
app then prunes the legacy CronJobs before applying the new schedules. Pruning
can interrupt a running legacy job. The launcher's admission policy requires
Kubernetes 1.30 or later.

## Runs and Logs

The Argo Workflows UI shows run status. The Jobs run in `renovate`, where they
use the existing credentials, ConfigMaps, and cache PVCs. View their logs with:

```sh
kubectl -n renovate get jobs -l app=renovate
kubectl -n renovate logs job/<job-name>
```

Stopping a Workflow leaves the Job running until it finishes or reaches its
deadline. Finished Jobs are eligible for cleanup after one day.
