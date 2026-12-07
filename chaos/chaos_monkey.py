#!/usr/bin/env python3
"""KubeGuard ChaosMonkey - Randomly kills pods to test self-healing."""
import subprocess, json, time, random, argparse
from datetime import datetime
from colorama import Fore, Style, init


init(autoreset=True)
MODES = {"low":30, "medium":15, "high":5}


if __package__:
    from .recovery import snapshot, targets, delete, wait_recovery
else:
    from recovery import snapshot, targets, delete, wait_recovery


def run(ns, interval, duration):
    print(f"{Fore.RED}CHAOS MONKEY STARTED | ns={ns} | interval={interval}s | duration={duration}s{Style.RESET_ALL}")
    log, start, kills = [], time.time(), 0
    while time.time()-start < duration:
        before = snapshot(ns)
        pods = targets(before)
        if not pods:
            print(f"{Fore.YELLOW}No running pods, waiting...{Style.RESET_ALL}"); time.sleep(5); continue
        target = random.choice(pods)
        name = target['metadata']['name']
        expected = len(pods)
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"{Fore.RED}[{ts}] KILLING: {name} ({expected} alive){Style.RESET_ALL}")
        try:
            delete(ns, target)
            kills += 1
            ok, t = wait_recovery(ns, before, [target], deleted=True)
        except (subprocess.SubprocessError, ValueError) as exc:
            print(f"Chaos operation failed: {exc}")
            ok, t = False, 0
        if ok: print(f"{Fore.GREEN}[{ts}] RECOVERED in {t}s{Style.RESET_ALL}")
        else:  print(f"{Fore.YELLOW}[{ts}] Recovery timeout!{Style.RESET_ALL}")
        log.append({"pod":name, "ok":ok, "t":t})
        if len(log) % 3 == 0:
            avg = sum(k["t"] for k in log)/len(log)
            ok_rate = sum(1 for k in log if k["ok"])/len(log)*100
            print(f"{Fore.CYAN}CHAOS REPORT | Kills:{kills} | AvgRecovery:{avg:.1f}s | SuccessRate:{ok_rate:.0f}%{Style.RESET_ALL}")
        time.sleep(interval)
    print(f"{Fore.GREEN}Chaos complete. Total kills: {kills}{Style.RESET_ALL}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--namespace", default="kubeguard")
    p.add_argument("--mode", choices=["low","medium","high"], default="medium")
    p.add_argument("--interval", type=int, default=None)
    p.add_argument("--duration", type=int, default=120)
    a = p.parse_args()
    if a.duration <= 0 or (a.interval is not None and a.interval <= 0):
        p.error('duration and interval must be positive')
    run(a.namespace, a.interval or MODES[a.mode], a.duration)
