import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pydantic import BaseModel

from tests.support.fake_responses import FakeResponsesServer
from tests.support.mcp_http import HTTP_MCP_SECRET, HttpMcpServer

BACKEND = Path(__file__).resolve().parents[2]
PROJECT = BACKEND.parent
APP_PORT = 8610
CONTROL_PORT = 8611

control = FastAPI()
state: dict[str, Any] = {}


class UserBody(BaseModel):
    username: str
    password: str


class ScriptBody(BaseModel):
    turns: list[list[dict[str, Any]]]


@control.post("/control/users")
def create_user(body: UserBody) -> dict[str, str]:
    env = os.environ.copy()
    env["AIW_DATA_DIR"] = state["data_dir"]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.cli",
            "create-user",
            body.username,
            "--password-stdin",
        ],
        input=body.password + "\n",
        capture_output=True,
        text=True,
        cwd=BACKEND,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        return {"status": "error", "detail": result.stderr}
    return {"status": "ok"}


@control.put("/control/model-script")
def model_script(body: ScriptBody) -> dict[str, str]:
    state["fake_model"].script(body.turns)
    return {"status": "ok"}


@control.get("/control/model-requests")
def model_requests() -> dict[str, Any]:
    return {"requests": state["fake_model"].requests}


@control.post("/control/reset-model")
def reset_model() -> dict[str, str]:
    state["fake_model"].requests.clear()
    state["fake_model"].turns.clear()
    return {"status": "ok"}


@control.post("/control/expire-lock")
def expire_lock() -> dict[str, str]:
    db_path = Path(state["data_dir"]) / "console.db"
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("UPDATE users SET locked_until = 0, failed_count = 0")
        connection.commit()
    finally:
        connection.close()
    return {"status": "ok"}


@control.post("/control/workspaces-mode/{mode}")
def workspaces_mode(mode: int) -> dict[str, str]:
    Path(state["data_dir"]).joinpath("workspaces").mkdir(exist_ok=True)
    Path(state["data_dir"]).joinpath("workspaces").chmod(mode)
    return {"status": "ok"}


@control.get("/control/services")
def services() -> dict[str, str]:
    return {
        "model_url": state["fake_model"].base_url,
        "mcp_url": state["mcp"].url,
        "mcp_secret": HTTP_MCP_SECRET,
        "data_dir": state["data_dir"],
    }


def wait_for_app() -> None:
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{APP_PORT}/api/health", timeout=1
            ) as res:
                if res.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("e2e application did not start")


def main() -> None:
    temp_root = tempfile.mkdtemp(prefix="aiw-e2e-")
    data_dir = str(Path(temp_root) / "data")
    log_path = Path(temp_root) / "app.log"
    env = os.environ.copy()
    env["AIW_DATA_DIR"] = data_dir
    env["AIW_FRONTEND_DIST"] = str(PROJECT / "frontend" / "dist")
    log_file = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:build_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(APP_PORT),
        ],
        cwd=BACKEND,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    fake_model = FakeResponsesServer()
    mcp = HttpMcpServer()
    stopped = False

    def stop() -> None:
        nonlocal stopped
        if stopped:
            return
        stopped = True
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        fake_model.__exit__()
        mcp.__exit__()
        log_file.close()
        shutil.copyfile(log_path, PROJECT / ".run" / "e2e-app.log") if (
            PROJECT / ".run"
        ).exists() else None
        shutil.rmtree(temp_root, ignore_errors=True)

    def signal_handler(signum: int, frame: Any) -> None:
        del signum, frame
        stop()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
    try:
        fake_model.__enter__()
        mcp.__enter__()
        state.update(
            {
                "data_dir": data_dir,
                "fake_model": fake_model,
                "mcp": mcp,
            },
        )
        wait_for_app()
        uvicorn.run(control, host="127.0.0.1", port=CONTROL_PORT, log_level="error")
    finally:
        stop()


if __name__ == "__main__":
    main()
