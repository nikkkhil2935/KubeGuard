from fastapi import BackgroundTasks, FastAPI
from prometheus_client import Counter, Gauge, generate_latest, CONTENT_TYPE_LATEST
from fastapi.responses import Response
import os, time, threading



# Each service is built from its own Docker context. Keep this guard local.
import hmac
from hashlib import sha256
from typing import Optional
from fastapi import Depends, Header, HTTPException


def _exit_after_ack():
    # Give the ASGI response a brief opportunity to flush before exiting.
    time.sleep(0.5)
    os._exit(1)


def require_chaos_token(authorization: Optional[str] = Header(default=None)):
    configured = os.getenv("KG_CONTROL_TOKEN", "")
    if len(configured) < 32:
        raise HTTPException(status_code=503, detail="Chaos control token is not configured")
    if not isinstance(authorization, str):
        raise HTTPException(status_code=401, detail="Chaos control token required")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 4096:
        raise HTTPException(status_code=401, detail="Chaos control token required")
    if not hmac.compare_digest(sha256(token.encode()).digest(), sha256(configured.encode()).digest()):
        raise HTTPException(status_code=401, detail="Chaos control token invalid")

app = FastAPI(title="KubeGuard Microservice")
START_TIME = time.time()


# Prometheus metrics
REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["endpoint", "pod", "namespace"],
)
CRASH_COUNT   = Counter("pod_crashes_total", "Total crashes triggered", ["pod", "namespace"])
UPTIME_GAUGE  = Gauge("service_uptime_seconds", "Service uptime in seconds")


POD_NAME  = os.environ.get("POD_NAME", "local-pod")
NAMESPACE = os.environ.get("NAMESPACE", "kubeguard")
VERSION   = os.environ.get("VERSION", "1.0.0")


def _uptime_loop():
    while True:
        UPTIME_GAUGE.set(time.time() - START_TIME)
        time.sleep(1)


threading.Thread(target=_uptime_loop, daemon=True).start()


@app.middleware("http")
async def count_requests(request, call_next):
    try:
        return await call_next(request)
    finally:
        REQUEST_COUNT.labels(
            endpoint=getattr(request.scope.get("route"), "path", "unmatched"),
            pod=POD_NAME,
            namespace=NAMESPACE,
        ).inc()


@app.get("/health")
def health():
    return {"status":"ok","pod":POD_NAME,"uptime":round(time.time()-START_TIME,2)}


@app.get("/info")
def info():
    return {"version":VERSION,"pod":POD_NAME,"namespace":NAMESPACE}


@app.post("/crash", status_code=202, dependencies=[Depends(require_chaos_token)])
def crash(background_tasks: BackgroundTasks):
    CRASH_COUNT.labels(pod=POD_NAME, namespace=NAMESPACE).inc()
    print(f"CRASH triggered on {POD_NAME}", flush=True)
    background_tasks.add_task(_exit_after_ack)
    return {"status": "crash accepted", "pod": POD_NAME}


@app.post("/stress", dependencies=[Depends(require_chaos_token)])
def stress():
    end = time.time() + 10
    while time.time() < end:
        _ = sum(i*i for i in range(10000))
    return {"status":"stress complete","pod":POD_NAME}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
