"""Browser-based Overleaf login that never handles the user's password."""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
import websocket

CSRF_EXPRESSION = """
(() => {
  const meta = document.querySelector('meta[name="ol-csrfToken"]');
  if (meta && meta.content) return meta.content;
  const input = document.querySelector('input[name="_csrf"]');
  return input ? input.value : null;
})()
"""


def find_browser():
    configured = os.environ.get("OVERLEAF_SYNC_BROWSER")
    candidates = [
        configured,
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        executable = shutil.which(candidate)
        if executable:
            return executable

    platform_paths = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        str(
            Path(os.environ.get("PROGRAMFILES", ""))
            / "Google/Chrome/Application/chrome.exe"
        ),
    ]
    return next((path for path in platform_paths if Path(path).is_file()), None)


def reserve_local_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def is_project_url(url, base_url):
    current = urlparse(url)
    project = urlparse(base_url.rstrip("/") + "/project")
    current_path = current.path.rstrip("/")
    project_path = project.path.rstrip("/")
    return (current.scheme, current.netloc) == (project.scheme, project.netloc) and (
        current_path == project_path or current_path.startswith(project_path + "/")
    )


def domain_matches(host, cookie_domain):
    domain = (cookie_domain or "").lstrip(".").lower()
    host = (host or "").lower()
    return bool(domain) and (host == domain or host.endswith("." + domain))


def cdp_call(websocket_url, method, params=None, origin=None):
    connection = websocket.create_connection(
        websocket_url,
        timeout=5,
        origin=origin,
    )
    try:
        request_id = 1
        connection.send(
            json.dumps(
                {
                    "id": request_id,
                    "method": method,
                    "params": params or {},
                }
            )
        )
        while True:
            response = json.loads(connection.recv())
            if response.get("id") != request_id:
                continue
            if "error" in response:
                raise RuntimeError(f"Chrome DevTools error: {response['error']}")
            return response.get("result", {})
    finally:
        connection.close()


def read_debug_json(port, endpoint):
    response = requests.get(
        f"http://127.0.0.1:{port}{endpoint}",
        timeout=2,
    )
    response.raise_for_status()
    return response.json()


def collect_session(port, base_url):
    targets = read_debug_json(port, "/json/list")
    target = next(
        (
            item
            for item in targets
            if item.get("type") == "page"
            and is_project_url(item.get("url", ""), base_url)
            and item.get("webSocketDebuggerUrl")
        ),
        None,
    )
    if target is None:
        return None

    origin = f"http://127.0.0.1:{port}"
    evaluation = cdp_call(
        target["webSocketDebuggerUrl"],
        "Runtime.evaluate",
        {"expression": CSRF_EXPRESSION, "returnByValue": True},
        origin=origin,
    )
    csrf = evaluation.get("result", {}).get("value")
    if not csrf:
        return None

    try:
        browser_info = read_debug_json(port, "/json/version")
        cookie_result = cdp_call(
            browser_info["webSocketDebuggerUrl"],
            "Storage.getCookies",
            origin=origin,
        )
    except (KeyError, RuntimeError):
        cookie_result = cdp_call(
            target["webSocketDebuggerUrl"],
            "Network.getAllCookies",
            origin=origin,
        )

    host = urlparse(base_url).hostname
    cookies = {
        cookie["name"]: cookie["value"]
        for cookie in cookie_result.get("cookies", [])
        if domain_matches(host, cookie.get("domain"))
    }
    if not cookies:
        return None
    return {"cookie": cookies, "csrf": csrf}


def browser_exit_error(process, stderr_file):
    stderr_file.flush()
    stderr_file.seek(0)
    stderr = stderr_file.read().decode("utf-8", errors="replace").strip()
    if len(stderr) > 4000:
        stderr = stderr[-4000:]
    detail = f"\n{stderr}" if stderr else ""
    return RuntimeError(
        f"Browser exited with status {process.returncode} before login completed."
        f"{detail}"
    )


def login(base_url="https://www.overleaf.com", timeout=600):
    browser = find_browser()
    if browser is None:
        raise RuntimeError(
            "Google Chrome or Chromium is required for login. "
            "Set OVERLEAF_SYNC_BROWSER to its executable path."
        )

    port = reserve_local_port()
    profile_dir = tempfile.mkdtemp(prefix="overleaf-sync-browser-")
    process = None

    try:
        with tempfile.TemporaryFile() as stderr_file:
            process = subprocess.Popen(
                [
                    browser,
                    f"--remote-debugging-port={port}",
                    "--remote-debugging-address=127.0.0.1",
                    "--remote-allow-origins=*",
                    f"--user-data-dir={profile_dir}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--new-window",
                    base_url.rstrip("/") + "/login",
                ],
                stdout=subprocess.DEVNULL,
                stderr=stderr_file,
            )
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    if process.returncode == 0:
                        return None
                    raise browser_exit_error(process, stderr_file)
                try:
                    store = collect_session(port, base_url)
                    if store is not None:
                        return store
                except (
                    OSError,
                    requests.RequestException,
                    ValueError,
                    websocket.WebSocketException,
                ):
                    pass
                time.sleep(0.5)
            raise TimeoutError("Timed out waiting for Overleaf browser login")
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        shutil.rmtree(profile_dir, ignore_errors=True)
