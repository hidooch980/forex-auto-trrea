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


if __name__ == "__main__":
    unittest.main()
