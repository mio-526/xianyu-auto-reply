"""Run the existing frontend gateway and three services in one Altare app."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def configure():
    data_dir = Path(os.environ.get("APP_DATA_DIR", str(ROOT / ".altare-data"))).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    defaults = {
        "ENVIRONMENT": "production", "HOST": "127.0.0.1",
        "DB_POOL_SIZE": "2", "DB_MAX_OVERFLOW": "0", "REDIS_POOL_SIZE": "12",
        "SQL_ECHO": "false", "BROWSER_HEADLESS": "true", "TZ": "Asia/Shanghai",
        "BACKEND_WEB_PORT": "8089", "WEBSOCKET_PORT": "8090", "SCHEDULER_PORT": "8091",
        "BACKEND_WEB_SERVICE_URL": "http://127.0.0.1:8089",
        "WEBSOCKET_SERVICE_URL": "http://127.0.0.1:8090",
        "SCHEDULER_SERVICE_URL": "http://127.0.0.1:8091",
        "FRONTEND_SERVICE_URL": f"http://127.0.0.1:{os.environ.get('PORT', '9000')}",
        "STATIC_DIR": str(data_dir / "static"),
        "BACKUP_DIR": str(data_dir / "backups"),
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)
    for key in ("STATIC_DIR", "BACKUP_DIR"):
        Path(os.environ[key]).mkdir(parents=True, exist_ok=True)
    # PEM values are supplied through Altare variables, never committed with credentials.
    for service in ("MYSQL", "REDIS"):
        pem = os.environ.get(f"{service}_CA_PEM")
        path = ROOT / f"deploy/altare/certs/{service.lower()}.crt"
        if pem:
            path = data_dir / f"{service.lower()}-ca.pem"
            path.write_text(pem.replace("\\n", "\n"), encoding="utf-8")
        if not path.is_file():
            raise RuntimeError(f"Missing {service} CA certificate")
        if service == "MYSQL":
            os.environ["MYSQL_SSL_CA"] = str(path)
        else:
            from urllib.parse import quote_plus
            url = os.environ.get("REDIS_URL", "")
            if not url.startswith("rediss://"):
                raise RuntimeError("Attach the TLS Valkey instance to this app before starting")
            separator = "&" if "?" in url else "?"
            os.environ["REDIS_URL"] = url + separator + f"ssl_ca_certs={quote_plus(str(path))}&ssl_check_hostname=true"
    if os.environ.get("ALTARE_URL"):
        os.environ.setdefault("FRONTEND_PUBLIC_URL", os.environ["ALTARE_URL"])
        os.environ.setdefault("BACKEND_WEB_PUBLIC_URL", os.environ["ALTARE_URL"])


def wait_ready(process, port):
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Service on {port} exited ({process.returncode})")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(2)
    raise RuntimeError(f"Service on {port} did not become ready")


def main():
    configure()
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise RuntimeError("Frontend is not built; run deploy/altare/install.py first")
    processes = []
    stopping = threading.Event()

    def stop(*_):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        processes.append(subprocess.Popen([sys.executable, str(ROOT / "deploy/altare/gateway.py")], cwd=ROOT))
        for service, port in (("backend-web", 8089), ("websocket", 8090), ("scheduler", 8091)):
            process = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT / service)
            processes.append(process)
            wait_ready(process, port)
        print("All services ready; frontend listening on Altare PORT", flush=True)
        while not stopping.wait(2):
            if any(process.poll() is not None for process in processes):
                raise RuntimeError("A child service stopped; restarting the app is required")
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
