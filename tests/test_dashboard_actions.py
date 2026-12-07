import asyncio
import importlib
import unittest
from unittest.mock import AsyncMock, patch

import requests
from fastapi import HTTPException

# No live cluster or credentials are needed to import the dashboard.
with patch("kubernetes.config.load_incluster_config"), patch("kubernetes.client.CoreV1Api"):
    dashboard = importlib.import_module("dashboard.live_server")


class DashboardActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_crash_transport_failure_returns_502(self):
        with patch.object(dashboard.sio, "emit", new_callable=AsyncMock), patch.object(
            dashboard.requests, "get", side_effect=requests.ConnectionError("offline")
        ):
            with self.assertRaises(HTTPException) as error:
                await dashboard.api_trigger_crash()
            self.assertEqual(error.exception.status_code, 502)

    async def test_notification_transport_failures_return_502(self):
        for helper, handler in [
            ("_send_discord_test", dashboard.api_test_discord),
            ("_send_slack_test", dashboard.api_test_slack),
        ]:
            with self.subTest(helper=helper), patch.object(
                dashboard.sio, "emit", new_callable=AsyncMock
            ), patch.object(dashboard, helper, side_effect=requests.Timeout("offline")):
                with self.assertRaises(HTTPException) as error:
                    await handler()
                self.assertEqual(error.exception.status_code, 502)

    async def test_notification_success(self):
        with patch.object(dashboard.sio, "emit", new_callable=AsyncMock), patch.object(
            dashboard, "_send_discord_test"
        ) as send:
            self.assertTrue((await dashboard.api_test_discord())["ok"])
            send.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
