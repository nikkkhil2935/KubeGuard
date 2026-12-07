# Audit fixes: upgrade and validation

Apply these changes to a disposable local cluster first. Existing installations need to remove the legacy cluster-scoped controller binding, because applying a namespaced RoleBinding does not remove it:

```sh
kubectl apply -f k8s/namespace-rbac.yaml
kubectl delete clusterrolebinding kubeguard-controller --ignore-not-found
kubectl delete clusterrole kubeguard-controller --ignore-not-found
kubectl apply -f k8s/deployments-advanced.yaml
kubectl apply -f k8s/networkpolicy-advanced.yaml
```

Rebuild the locally loaded service images before restarting deployments (the manifests intentionally use imagePullPolicy: Never for local clusters). The controller runs separately, with namespace-specific pod permissions. Basic and advanced workloads have distinct pod labels.

The standalone Prometheus deployment now needs a default StorageClass or an explicitly provisioned 2 Gi persistent volume for its claim. Do not deploy standalone Prometheus alongside the Helm stack with conflicting service names/NodePorts. The standalone scrape config alone does not supply kube-state-metrics or cAdvisor; use the Helm monitoring stack for the predictor's Kubernetes metrics.

Set KG_CONTROL_TOKEN to a secret of at least 32 characters, both locally and in the kubeguard-control Secret. Chaos scripts only select ready ReplicaSet-managed demo workloads. Direct pod-IP HTTP tests require reachability from the machine running the script; failed connectivity is not reported as recovery. Crash acknowledgement is not proof of recovery; inspect pod UID, restart count and readiness.

Run:
```sh
python -m unittest discover -s tests -p 'test_*.py'
kubectl get pods -n kubeguard
kubectl get pvc -n monitoring
kubectl auth can-i delete pods -n default --as=system:serviceaccount:kubeguard:kubeguard-controller
kubectl auth can-i delete pods -n kubeguard --as=system:serviceaccount:kubeguard:kubeguard-controller
```

Expected RBAC answers: no, yes. Run chaos and notification tests only on your own test namespace; validate monitoring targets, actual restarts, and webhook delivery separately.
