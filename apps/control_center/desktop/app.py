"""Windows desktop launcher for the local MGX Control Center.

The first run provisions an administrator only after an explicit local prompt.
The API binds to loopback on an ephemeral port; no public listener is created.
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


APP_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])).resolve()
LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
MGX_HOME = LOCAL_APP_DATA / "Meta_MGX_5"
AUTH_DB = MGX_HOME / "auth.sqlite3"


def configure_local_storage() -> None:
    MGX_HOME.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("AUTH_DB_PATH", str(AUTH_DB))
    os.environ.setdefault("MGX_JOURNAL_PATH", str(MGX_HOME / "phase3.sqlite3"))
    os.environ.setdefault("MGX_BOOTSTRAP_EMPTY_STORE", "true")


def provision_first_admin() -> None:
    """Explicit first-run setup; never creates a default or hard-coded password."""
    if AUTH_DB.exists():
        return

    import tkinter as tk
    from tkinter import messagebox, simpledialog

    root = tk.Tk()
    root.withdraw()
    try:
        messagebox.showinfo(
            "Meta MGX 5 — Initial setup",
            "No local administrator exists yet. Create the first administrator. "
            "These credentials remain on this computer.",
            parent=root,
        )
        username = simpledialog.askstring(
            "Create administrator", "Administrator username (3–64 characters):", parent=root
        )
        if username is None:
            raise RuntimeError("Initial administrator setup was cancelled.")
        password = simpledialog.askstring(
            "Create administrator", "Password (minimum 14 characters):",
            show="*", parent=root,
        )
        if password is None:
            raise RuntimeError("Initial administrator setup was cancelled.")
        confirm = simpledialog.askstring(
            "Confirm password", "Re-enter administrator password:",
            show="*", parent=root,
        )
        if confirm is None or password != confirm:
            raise RuntimeError("Administrator passwords did not match.")
        if len(username.strip()) < 3 or len(username.strip()) > 64:
            raise RuntimeError("Administrator username must contain 3–64 characters.")
        if len(password) < 14:
            raise RuntimeError("Administrator password must contain at least 14 characters.")

        os.environ["ADMIN_USERNAME"] = username.strip()
        os.environ["ADMIN_PASSWORD"] = password
        os.environ["AUTH_BOOTSTRAP_EMPTY_DB"] = "true"
    finally:
        root.destroy()


def choose_loopback_port() -> tuple[socket.socket, int]:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    return listener, int(listener.getsockname()[1])


def wait_for_backend(url: str, server_thread: threading.Thread, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        if not server_thread.is_alive():
            raise RuntimeError("MGX local service stopped before becoming ready.") from last_error
        try:
            with urllib.request.urlopen(url, timeout=1.0) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
        time.sleep(0.2)
    raise RuntimeError("MGX local service did not become ready within 30 seconds.") from last_error


def main() -> None:
    os.chdir(APP_ROOT)
    configure_local_storage()
    provision_first_admin()

    # Import after local paths and first-run credentials have been configured.
    import uvicorn
    import webview

    listener, port = choose_loopback_port()
    config = uvicorn.Config(
        "backend.app:app",
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        reload=False,
    )
    server = uvicorn.Server(config)

    def serve() -> None:
        server.run(sockets=[listener])

    server_thread = threading.Thread(target=serve, name="mgx-local-api", daemon=True)
    server_thread.start()
    base_url = f"http://127.0.0.1:{port}"
    try:
        wait_for_backend(base_url + "/api/health", server_thread)
        window = webview.create_window(
            "Meta MGX 5",
            base_url + "/app",
            width=1440,
            height=940,
            min_size=(1024, 700),
        )
        webview.start()
    finally:
        server.should_exit = True
        server_thread.join(timeout=10)
        if server_thread.is_alive():
            server.force_exit = True
            server_thread.join(timeout=3)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # A visible error is essential for a --windowed Windows executable.
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Meta MGX 5 could not start", str(exc))
            root.destroy()
        except Exception:
            pass
        raise
