#!/usr/bin/env python3
"""KubeGuard Advanced Chaos - OOM, CPU stress, cascade kill, and random modes."""
import argparse
import json
import random
import subprocess
import threading
import time
from datetime import datetime

import os
import requests
from colorama import Fore, Style, init


init(autoreset=True)


if __package__:
    from .recovery import snapshot, targets, delete, wait_recovery, ready, owner
else:
    from recovery import snapshot, targets, delete, wait_recovery, ready, owner


def service_request(target, action):
    component = (target["metadata"].get("labels") or {}).get("component")
    if action == "oom" and component is None:
        raise ValueError("Basic microservice does not support OOM tests")
    port = {"core-service": 8001, "worker-service": 8002}.get(component, 8000)
    ip = target["status"].get("podIP")
    token = os.getenv("KG_CONTROL_TOKEN", "")
    if not ip or len(token) < 32:
        raise ValueError("Pod IP and configured control token are required")
    host = f"[{ip}]" if ":" in ip else ip
    try:
        response = requests.post(f"http://{host}:{port}/{action}",
                                 headers={"Authorization": "Bearer " + token},
                                 timeout=20, allow_redirects=False)
        if not 200 <= response.status_code < 300:
            raise ValueError(f"Chaos request rejected: HTTP {response.status_code}")
    except (requests.ConnectionError, requests.Timeout):
        if action != "oom":
            raise
        # OOM can disconnect the request. Only observed recovery can establish success.


def run(namespace, mode, duration):
    print(f"{Fore.RED}ADVANCED CHAOS | ns={namespace} | mode={mode} | duration={duration}s{Style.RESET_ALL}")
    start = time.time()
    events = []

    while time.time() - start < duration:
        before = snapshot(namespace)
        pods = targets(before)
        if not pods:
            print(f"{Fore.YELLOW}No running pods, retrying...{Style.RESET_ALL}")
            time.sleep(5)
            continue

        expected = len(pods)
        scenario = random.choice(["delete", "oom", "cpu", "cascade"]) if mode == "random" else mode
        target = random.choice(pods)
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"\n{Fore.RED}[{ts}] scenario={scenario.upper()} target={target['metadata']['name']}{Style.RESET_ALL}")

        started = time.monotonic()
        try:
            if scenario in {"delete", "cascade"}:
                affected = [target] if scenario == "delete" else random.sample(pods, min(2, len(pods)))
                for pod in affected:
                    delete(namespace, pod)
                ok, elapsed = wait_recovery(namespace, before, affected, deleted=True)
            elif scenario == "oom":
                service_request(target, "oom")
                ok, elapsed = wait_recovery(namespace, before, [target])
            else:
                service_request(target, "stress")
                current = snapshot(namespace)
                ok = any(p["metadata"]["uid"] == target["metadata"]["uid"] and ready(p) for p in current)
                elapsed = round(time.monotonic() - started, 1)
        except (subprocess.SubprocessError, requests.RequestException, ValueError) as exc:
            print(f"Chaos operation failed: {exc}")
            ok, elapsed = False, round(time.monotonic() - started, 1)
        state = ("STRESS COMPLETED" if scenario == "cpu" else "RECOVERED") if ok else "FAILED"
        color = Fore.GREEN if ok else Fore.YELLOW
        print(f"{color}[{state}] {elapsed}s{Style.RESET_ALL}")
        events.append({"scenario": scenario, "ok": ok, "t": elapsed})

        if len(events) % 3 == 0:
            avg = sum(e["t"] for e in events) / len(events)
            sr = sum(1 for e in events if e["ok"]) * 100 / len(events)
            print(f"{Fore.CYAN}[REPORT] events={len(events)} avg_recovery={avg:.1f}s success={sr:.0f}%{Style.RESET_ALL}")

        time.sleep(10)

    print(f"{Fore.GREEN}Chaos complete. events={len(events)}{Style.RESET_ALL}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--namespace", default="kubeguard")
    parser.add_argument("--mode", choices=["delete", "oom", "cpu", "cascade", "random"], default="random")
    parser.add_argument("--duration", type=int, default=120)
    args = parser.parse_args()
    if args.duration <= 0:
        parser.error('duration must be positive')
    run(args.namespace, args.mode, args.duration)
