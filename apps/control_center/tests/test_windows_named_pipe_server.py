from __future__ import annotations

from contextlib import contextmanager
import unittest
from unittest.mock import patch

from apps.control_center.desktop.windows_named_pipe_server import (
    AuthenticatedPipePeer,
    NamedPipeServerError,
    PIPE_REJECT_REMOTE_CLIENTS,
    WindowsNamedPipeServer,
)


class WindowsNamedPipeServerContractTests(unittest.TestCase):
    def test_pipe_mode_rejects_remote_clients(self):
        self.assertEqual(PIPE_REJECT_REMOTE_CLIENTS, 0x8)

    def test_non_windows_host_fails_closed(self):
        import os
        if os.name == "nt":
            self.skipTest("non-Windows behavior only")
        with self.assertRaisesRegex(NamedPipeServerError, "requires_windows"):
            WindowsNamedPipeServer(r"\\.\pipe\MGX-test", "S-1-5-21-1-2-3-1001")

    def test_challenge_store_receives_os_peer_identity_not_frame_claims(self):
        server = object.__new__(WindowsNamedPipeServer)
        peer = AuthenticatedPipePeer(
            pid=9876,
            owner_sid="S-1-5-21-1-2-3-1001",
            image_path=r"C:\MGX\Meta_MGX_5.exe",
            process_creation_time=133700000,
            image_sha256="a" * 64,
        )

        @contextmanager
        def authenticated_peer(*args, **kwargs):
            yield peer

        class Store:
            def __init__(self):
                self.kwargs = None

            def consume_challenge(self, **kwargs):
                self.kwargs = kwargs
                return {
                    "handshake_status": "ACCEPTED",
                    "authorization_status": "NOT_AUTHORIZED",
                    "execution_allowed": False,
                }

        store = Store()
        frame = {
            "challenge_id": "c" * 32,
            "server_nonce": "a" * 64,
            "client_nonce": "b" * 64,
            "proof": "d" * 64,
            "session_id": "session-1",
            "device_id": "device-1",
            "key_id": "key-1",
            "identity_epoch": "epoch-1",
            "terminal_instance_id": "terminal-1",
            "owner_sid": "S-1-5-18",
            "process_image_identity": r"C:\Untrusted\fake.exe",
        }
        with patch.object(server, "authenticated_peer", authenticated_peer):
            result = server.consume_authenticated_challenge(
                store, frame,
                expected_owner_sid=peer.owner_sid,
                allowed_image_paths=(peer.image_path,),
                key_resolver=lambda *_: b"test-key",
            )

        self.assertEqual(result["execution_allowed"], False)
        self.assertEqual(store.kwargs["owner_sid"], peer.owner_sid)
        self.assertEqual(store.kwargs["process_image_identity"], "sha256:" + peer.image_sha256)
        self.assertNotEqual(store.kwargs["owner_sid"], frame["owner_sid"])
        self.assertNotEqual(
            store.kwargs["process_image_identity"], frame["process_image_identity"]
        )

    def test_missing_handshake_fields_fail_before_store_access(self):
        server = object.__new__(WindowsNamedPipeServer)

        class Store:
            def consume_challenge(self, **kwargs):
                raise AssertionError("store must not be called")

        with self.assertRaisesRegex(NamedPipeServerError, "fields_invalid"):
            server.consume_authenticated_challenge(
                Store(), {}, expected_owner_sid="S-1-5-21-1-2-3-1001",
                allowed_image_paths=(r"C:\MGX\Meta_MGX_5.exe",),
                key_resolver=lambda *_: b"unused",
            )



    @unittest.skipUnless(__import__("os").name == "nt", "requires Windows kernel Named Pipe APIs")
    def test_real_windows_pipe_connect_frame_io_timeout_and_process_handle(self):
        import hashlib
        import os
        import sys
        import threading
        import time
        import ctypes
        from ctypes import wintypes
        from apps.control_center.desktop.windows_peer_identity import inspect_windows_process

        identity = inspect_windows_process(os.getpid())
        with open(sys.executable, "rb") as executable:
            digest = hashlib.sha256(executable.read()).hexdigest()
        pipe_name = rf"\\.\pipe\MGX-test-{os.getpid()}-{threading.get_ident()}"
        server = WindowsNamedPipeServer(pipe_name, identity.user_sid, buffer_bytes=4096)
        server.create()
        client_result = {}

        def client():
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            k32.CreateFileW.restype = wintypes.HANDLE
            k32.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
            k32.WriteFile.restype = wintypes.BOOL
            k32.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
            k32.ReadFile.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = k32.CreateFileW(pipe_name, 0xC0000000, 0, None, 3, 0, None)
            if handle == wintypes.HANDLE(-1).value:
                client_result["error"] = ctypes.get_last_error()
                return
            try:
                from mgx.contracts.local_gateway_frame import encode_gateway_frame
                payload = encode_gateway_frame({"kind": "PING", "owner_sid": "S-1-5-18"})
                written = wintypes.DWORD()
                buf = ctypes.create_string_buffer(payload)
                if not k32.WriteFile(handle, buf, len(payload), ctypes.byref(written), None):
                    client_result["error"] = ctypes.get_last_error()
                    return
                response = (ctypes.c_ubyte * 128)()
                received = wintypes.DWORD()
                if not k32.ReadFile(handle, response, 128, ctypes.byref(received), None):
                    client_result["error"] = ctypes.get_last_error()
                    return
                client_result["response"] = bytes(response[:received.value])
            finally:
                k32.CloseHandle(handle)

        thread = threading.Thread(target=client, daemon=True)
        try:
            thread.start()
            self.assertTrue(server.connect(5000))
            request = server.read_frame(timeout_ms=3000, max_frame_bytes=1024)
            self.assertEqual(request["kind"], "PING")
            self.assertEqual(request["owner_sid"], "S-1-5-18")
            with self.assertRaisesRegex(NamedPipeServerError, "sid_mismatch"):
                with server.authenticated_peer("S-1-5-18", (sys.executable,), (digest,)):
                    self.fail("unauthorized SID unexpectedly authenticated")
            with server.authenticated_peer(identity.user_sid, (sys.executable,), (digest,)) as peer:
                self.assertEqual(peer.pid, os.getpid())
                self.assertGreater(peer.process_creation_time, 0)
                self.assertEqual(peer.image_sha256, digest)
                # The host-side operation must not inherit the client's thread token.
                thread_token = wintypes.HANDLE()
                self.assertFalse(server._adv.OpenThreadToken(
                    server._k32.GetCurrentThread(), 0x0008, True,
                    ctypes.byref(thread_token),
                ))
                self.assertEqual(ctypes.get_last_error(), 1008)  # ERROR_NO_TOKEN

            import tempfile
            from pathlib import Path
            from mgx.contracts.gateway_challenge_store import (
                CAPABILITY, PROTOCOL_VERSION, GatewayChallengeError,
                PersistentGatewayChallengeStore, compute_gateway_handshake_mac,
            )
            key = bytes(range(32))
            with tempfile.TemporaryDirectory() as temp_dir:
                store = PersistentGatewayChallengeStore(Path(temp_dir) / "challenge.sqlite3")
                binding = {
                    "session_id": "win-session-1",
                    "device_id": "win-device-1",
                    "identity_epoch": "win-epoch-1",
                    "key_id": "win-key-1",
                    "terminal_instance_id": "win-terminal-1",
                    "owner_sid": identity.user_sid,
                    "process_image_identity": "sha256:" + digest,
                }
                challenge = store.issue_challenge(**binding)
                transcript = {
                    "protocol_version": PROTOCOL_VERSION,
                    "session_id": binding["session_id"],
                    "challenge_id": challenge["challenge_id"],
                    "device_id": binding["device_id"],
                    "key_id": binding["key_id"],
                    "identity_epoch": binding["identity_epoch"],
                    "server_nonce": challenge["server_nonce"],
                    "client_nonce": "b" * 64,
                    "owner_sid": binding["owner_sid"],
                    "process_image_identity": binding["process_image_identity"],
                    "terminal_instance_id": binding["terminal_instance_id"],
                    "capability": CAPABILITY,
                }
                handshake = {
                    "challenge_id": challenge["challenge_id"],
                    "server_nonce": challenge["server_nonce"],
                    "client_nonce": transcript["client_nonce"],
                    "proof": compute_gateway_handshake_mac(key, transcript),
                    "session_id": binding["session_id"],
                    "device_id": binding["device_id"],
                    "key_id": binding["key_id"],
                    "identity_epoch": binding["identity_epoch"],
                    "terminal_instance_id": binding["terminal_instance_id"],
                    "owner_sid": "S-1-5-18",
                    "process_image_identity": "C:\\Untrusted\\spoof.exe",
                    "client_pid": 4,
                }
                result = server.consume_authenticated_challenge(
                    store, handshake,
                    expected_owner_sid=identity.user_sid,
                    allowed_image_paths=(sys.executable,),
                    allowed_image_sha256=(digest,),
                    key_resolver=lambda *_: key,
                )
                self.assertEqual(result["handshake_status"], "ACCEPTED")
                self.assertFalse(result["execution_allowed"])
                self.assertEqual(store.status(challenge["challenge_id"]), "CONSUMED")
                with self.assertRaisesRegex(GatewayChallengeError, "challenge_not_issuable"):
                    server.consume_authenticated_challenge(
                        store, handshake,
                        expected_owner_sid=identity.user_sid,
                        allowed_image_paths=(sys.executable,),
                        allowed_image_sha256=(digest,),
                        key_resolver=lambda *_: key,
                    )
            server.write_frame({"kind": "PONG"}, timeout_ms=3000, max_frame_bytes=1024)
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertNotIn("error", client_result)
            self.assertTrue(client_result["response"])
        finally:
            server.close()

    @unittest.skipUnless(__import__("os").name == "nt", "requires Windows kernel Named Pipe APIs")
    def test_real_windows_client_process_exit_during_authentication_fails_closed(self):
        import os
        import subprocess
        import sys
        import time
        from apps.control_center.desktop.windows_peer_identity import inspect_windows_process

        identity = inspect_windows_process(os.getpid())
        name = rf"\\.\pipe\MGX-exit-race-{os.getpid()}-{time.time_ns()}"
        server = WindowsNamedPipeServer(name, identity.user_sid)
        server.create()
        child_code = (
            "import ctypes,sys; from ctypes import wintypes; "
            "k=ctypes.WinDLL('kernel32',use_last_error=True); "
            "k.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,"
            "wintypes.LPVOID,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]; "
            "k.CreateFileW.restype=wintypes.HANDLE; "
            "h=k.CreateFileW(sys.argv[1],0xC0000000,0,None,3,0,None); "
            "sys.exit(0 if h != wintypes.HANDLE(-1).value else 7)"
        )
        child = subprocess.Popen([sys.executable, "-c", child_code, name])
        try:
            self.assertTrue(server.connect(5000))
            self.assertEqual(child.wait(timeout=5), 0)
            # Once the peer exits, identity acquisition must fail closed rather
            # than trusting a stale PID or any client-supplied identity field.
            with self.assertRaises((OSError, NamedPipeServerError)):
                with server.authenticated_peer(
                    identity.user_sid, (sys.executable,), ("0" * 64,)
                ):
                    self.fail("terminated pipe peer unexpectedly authenticated")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            server.close()

    @unittest.skipUnless(__import__("os").name == "nt", "requires Windows kernel Named Pipe APIs")
    def test_real_windows_close_cancels_pending_read(self):
        import os
        import threading
        import ctypes
        from ctypes import wintypes
        from apps.control_center.desktop.windows_peer_identity import inspect_windows_process

        identity = inspect_windows_process(os.getpid())
        name = rf"\\.\pipe\MGX-cancel-read-{os.getpid()}-{threading.get_ident()}"
        server = WindowsNamedPipeServer(name, identity.user_sid)
        server.create()
        client_ready = threading.Event()
        client_done = threading.Event()

        def silent_client():
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            k32.CreateFileW.restype = wintypes.HANDLE
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = k32.CreateFileW(name, 0xC0000000, 0, None, 3, 0, None)
            if handle != wintypes.HANDLE(-1).value:
                client_ready.set()
                client_done.wait(5)
                k32.CloseHandle(handle)

        client_thread = threading.Thread(target=silent_client, daemon=True)
        read_result = {}

        def pending_read():
            try:
                server.read_frame(timeout_ms=10000, max_frame_bytes=1024)
            except Exception as exc:
                read_result["error"] = exc

        try:
            client_thread.start()
            self.assertTrue(server.connect(5000))
            reader = threading.Thread(target=pending_read, daemon=True)
            reader.start()
            self.assertTrue(client_ready.wait(2))
            import time
            time.sleep(0.1)
            server.close()
            reader.join(3)
            self.assertFalse(reader.is_alive(), "pending read was not cancelled during close")
            self.assertIn("error", read_result)
        finally:
            client_done.set()
            client_thread.join(2)
            server.close()

    @unittest.skipUnless(__import__("os").name == "nt", "requires Windows kernel Named Pipe APIs")
    def test_real_windows_connect_timeout_and_pipe_recreation(self):
        import os
        from apps.control_center.desktop.windows_peer_identity import inspect_windows_process
        identity = inspect_windows_process(os.getpid())
        name = rf"\\.\pipe\MGX-timeout-{os.getpid()}"
        server = WindowsNamedPipeServer(name, identity.user_sid)
        server.create()
        self.assertFalse(server.connect(50))
        server.close()
        server.create()
        server.close()


    @unittest.skipUnless(__import__("os").name == "nt", "requires Windows kernel Named Pipe APIs")
    def test_real_windows_read_timeout_and_abrupt_disconnect(self):
        import os
        import threading
        import ctypes
        from ctypes import wintypes
        from apps.control_center.desktop.windows_peer_identity import inspect_windows_process

        import time
        identity = inspect_windows_process(os.getpid())

        def connect_client(pipe_name, send_partial):
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            k32.CreateFileW.restype = wintypes.HANDLE
            k32.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
            k32.WriteFile.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = k32.CreateFileW(pipe_name, 0xC0000000, 0, None, 3, 0, None)
            if handle == wintypes.HANDLE(-1).value:
                return
            try:
                if send_partial:
                    payload = ctypes.create_string_buffer(b"\x00\x00")
                    written = wintypes.DWORD()
                    k32.WriteFile(handle, payload, 2, ctypes.byref(written), None)
                else:
                    time.sleep(1.0)  # keep the client connected but silent past the read deadline
            finally:
                k32.CloseHandle(handle)

        # A connected but silent client must hit the independent read deadline.
        name = rf"\\.\pipe\MGX-read-timeout-{os.getpid()}"
        server = WindowsNamedPipeServer(name, identity.user_sid)
        server.create()
        thread = threading.Thread(target=connect_client, args=(name, False), daemon=True)
        try:
            thread.start()
            self.assertTrue(server.connect(5000))
            with self.assertRaisesRegex(NamedPipeServerError, "pipe_read_timeout"):
                server.read_frame(timeout_ms=50, max_frame_bytes=1024)
            thread.join(5)
        finally:
            server.close()

        # A client that closes halfway through the 4-byte header is rejected.
        name = rf"\\.\pipe\MGX-partial-{os.getpid()}"
        server = WindowsNamedPipeServer(name, identity.user_sid)
        server.create()
        thread = threading.Thread(target=connect_client, args=(name, True), daemon=True)
        try:
            thread.start()
            self.assertTrue(server.connect(5000))
            with self.assertRaises(NamedPipeServerError):
                server.read_frame(timeout_ms=1000, max_frame_bytes=1024)
            thread.join(5)
        finally:
            server.close()

if __name__ == "__main__":
    unittest.main()
