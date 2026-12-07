import importlib
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from fastapi import HTTPException

with patch("kubernetes.config.load_incluster_config"), patch("kubernetes.client.CoreV1Api"):
    dashboard = importlib.import_module("dashboard.live_server")


class ClusterStateTests(unittest.TestCase):
    def test_unavailable_cluster_is_not_reported_as_empty(self):
        with patch.object(dashboard.v1, "list_namespaced_pod", side_effect=RuntimeError("offline")):
            with self.assertRaises(HTTPException) as error:
                dashboard.api_summary()
            self.assertEqual(error.exception.status_code, 503)

    def test_unlabeled_multicontainer_pod(self):
        healthy = NS(ready=True, restart_count=1, state=None)
        failing = NS(ready=False, restart_count=3,
                     state=NS(waiting=NS(reason="CrashLoopBackOff"), terminated=None))
        pod = NS(metadata=NS(name="example", labels=None),
                 status=NS(phase="Running", container_statuses=[healthy, failing]))
        with patch.object(dashboard.v1, "list_namespaced_pod", return_value=NS(items=[pod])):
            result = dashboard._get_cluster_state()[0]
        self.assertEqual(result["service"], "?")
        self.assertEqual(result["restarts"], 4)
        self.assertFalse(result["ready"])
        self.assertEqual(result["reason"], "CrashLoopBackOff")

    def test_empty_cluster_is_valid(self):
        with patch.object(dashboard.v1, "list_namespaced_pod", return_value=NS(items=[])):
            self.assertEqual(dashboard._get_cluster_state(), [])


class PrometheusTests(unittest.TestCase):
    def test_unavailable_prometheus_is_not_zero(self):
        with patch.object(dashboard.requests, "get", side_effect=dashboard.requests.Timeout("offline")):
            with self.assertRaises(HTTPException) as error:
                dashboard._query_prometheus("example")
            self.assertEqual(error.exception.status_code, 503)

    def test_valid_empty_result_is_zero(self):
        response = NS(raise_for_status=lambda: None, json=lambda: {"status": "success", "data": {"result": []}})
        with patch.object(dashboard.requests, "get", return_value=response):
            self.assertEqual(dashboard._query_prometheus("example"), 0)

    def test_invalid_metric_is_unavailable(self):
        for payload in [{"status": "error"}, {"status": "success", "data": {"result": [{"value": [0, "NaN"]}]}}]:
            response = NS(raise_for_status=lambda: None, json=lambda: payload)
            with patch.object(dashboard.requests, "get", return_value=response):
                with self.assertRaises(HTTPException) as error:
                    dashboard._query_prometheus("example")
                self.assertEqual(error.exception.status_code, 503)


class RecoveryRegressionTests(unittest.TestCase):
    @staticmethod
    def pod(uid, ready=True, restarts=0, owner="rs", app="microservice"):
        return {"metadata": {"uid": uid, "name": uid, "labels": {"app": app},
                             "ownerReferences": [{"controller": True, "kind": "ReplicaSet", "uid": owner}]},
                "status": {"phase": "Running", "containerStatuses": [{"ready": ready, "restartCount": restarts}],
                           "conditions": [{"type": "Ready", "status": "True" if ready else "False"}]}}

    def test_unchanged_pod_is_not_recovery(self):
        from chaos.recovery import recovered
        pod = self.pod("old")
        self.assertFalse(recovered([pod], [pod], pod, deleted=True))
        self.assertFalse(recovered([pod], [pod], pod))

    def test_replacement_must_belong_to_same_owner_and_be_ready(self):
        from chaos.recovery import recovered
        pod = self.pod("old")
        self.assertFalse(recovered([pod], [self.pod("new", owner="other")], pod, deleted=True))
        self.assertFalse(recovered([pod], [self.pod("new", ready=False)], pod, deleted=True))
        self.assertTrue(recovered([pod], [self.pod("new")], pod, deleted=True))

    def test_restart_requires_increased_count_and_readiness(self):
        from chaos.recovery import recovered
        pod = self.pod("old", restarts=2)
        self.assertFalse(recovered([pod], [self.pod("old", ready=False, restarts=3)], pod))
        self.assertTrue(recovered([pod], [self.pod("old", restarts=3)], pod))

    def test_unrelated_workload_excluded(self):
        from chaos.recovery import targets
        self.assertEqual(targets([self.pod("other", app="database"), self.pod("demo")]), [self.pod("demo")])

    def test_failed_delete_raises(self):
        from chaos import recovery
        import subprocess
        with patch.object(recovery.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "kubectl")):
            with self.assertRaises(subprocess.CalledProcessError):
                recovery.delete("kubeguard", self.pod("old"))


class WatcherRegressionTests(unittest.TestCase):
    @staticmethod
    def load_function(path, name, namespace):
        import ast
        from pathlib import Path
        tree = ast.parse(Path(path).read_text())
        func = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
        exec(compile(ast.Module(body=[func], type_ignores=[]), path, "exec"), namespace)
        return namespace[name]

    def test_second_container_crash_is_detected(self):
        parse = self.load_function("watcher/crash_watcher.py", "parse_pod", {"CRASH_REASONS": {"OOMKilled"}})
        pod = {"metadata": {"name": "test"}, "status": {"containerStatuses": [
            {"ready": True, "restartCount": 1, "state": {"running": {}}},
            {"ready": False, "restartCount": 3, "state": {"terminated": {"reason": "OOMKilled"}}}]}}
        self.assertEqual(parse(pod)[:3], ("test", "OOMKilled", 4))

    def test_initial_restart_count_is_not_acceleration(self):
        score = self.load_function("watcher/failure_predictor.py", "risk_score", {"prev_restarts": {}, "INTERVAL": 30})
        self.assertEqual(score("pod", 12)[0], 30)

    def test_python_sources_parse(self):
        import ast
        from pathlib import Path
        for directory in ("chaos", "watcher", "ml", "dashboard", "api-gateway", "core-service", "worker-service", "microservice"):
            for path in Path(directory).glob("*.py"):
                with self.subTest(path=path):
                    ast.parse(path.read_text(), filename=str(path))
