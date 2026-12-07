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
