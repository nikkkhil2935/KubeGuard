"""Read-only snapshots and target-specific recovery checks."""
import json
import subprocess
import time


def kubectl(args):
    return subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=20, check=True)


def snapshot(namespace):
    result = kubectl(["get", "pods", "-n", namespace, "-o", "json"])
    return json.loads(result.stdout)["items"]


def owner(pod):
    return next((ref.get("uid") for ref in pod["metadata"].get("ownerReferences", []) if ref.get("controller") and ref.get("kind") == "ReplicaSet"), None)


def ready(pod):
    status = pod.get("status", {})
    containers = status.get("containerStatuses") or []
    return (not pod["metadata"].get("deletionTimestamp") and status.get("phase") == "Running"
            and bool(containers) and all(c.get("ready") for c in containers)
            and any(c.get("type") == "Ready" and c.get("status") == "True" for c in status.get("conditions", [])))


def targets(pods):
    return [p for p in pods if ready(p) and owner(p) and
            (p["metadata"].get("labels") or {}).get("app") in {"microservice", "kubeguard-advanced"}
            and (p["metadata"].get("labels") or {}).get("component") in {None, "api-gateway", "core-service", "worker-service"}]


def restarts(pod):
    return sum(c.get("restartCount", 0) for c in pod.get("status", {}).get("containerStatuses") or [])


def recovered(before, current, target, deleted=False):
    uid = target["metadata"]["uid"]
    group = owner(target)
    if not group:
        return False
    old = {p["metadata"]["uid"] for p in before if owner(p) == group}
    current_group = [p for p in current if owner(p) == group]
    same = next((p for p in current_group if p["metadata"]["uid"] == uid), None)
    replacements = [p for p in current_group if p["metadata"]["uid"] not in old and ready(p)]
    expected = sum(ready(p) for p in before if owner(p) == group)
    if sum(ready(p) for p in current_group) < expected:
        return False
    if same is None:
        return bool(replacements)
    return not deleted and ready(same) and restarts(same) > restarts(target)


def wait_recovery(namespace, before, affected, deleted=False, timeout=90):
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        current = snapshot(namespace)
        if all(recovered(before, current, target, deleted) for target in affected):
            return True, round(time.monotonic() - start, 1)
        time.sleep(2)
    return False, timeout


def delete(namespace, target):
    kubectl(["delete", "pod", target["metadata"]["name"], "-n", namespace, "--wait=false"])
