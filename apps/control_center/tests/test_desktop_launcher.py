from pathlib import Path
import unittest


LAUNCHER = Path(__file__).parents[1] / "desktop" / "app.py"
RELEASE_WORKFLOW = Path(__file__).parents[3] / ".github" / "workflows" / "meta-mgx-5-windows-release.yml"


class DesktopLauncherContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = LAUNCHER.read_text(encoding="utf-8")
        cls.release_workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")

    def test_local_service_binds_only_to_loopback(self):
        self.assertIn('host="127.0.0.1"', self.source)
        self.assertNotIn('host="0.0.0.0"', self.source)

    def test_first_run_requires_owner_supplied_admin_credentials(self):
        self.assertIn("provision_first_admin", self.source)
        self.assertIn("ADMIN_USERNAME", self.source)
        self.assertIn("ADMIN_PASSWORD", self.source)
        self.assertIn("len(password) < 14", self.source)
        self.assertNotIn('password = "admin"', self.source.lower())

    def test_local_data_is_outside_the_bundled_application(self):
        self.assertIn('LOCALAPPDATA', self.source)
        self.assertIn('AUTH_DB_PATH', self.source)
        self.assertIn('MGX_JOURNAL_PATH', self.source)

    def test_backend_readiness_is_checked_before_window_opens(self):
        self.assertIn("/api/health", self.source)
        self.assertIn("wait_for_backend", self.source)
        self.assertIn("webview.start()", self.source)

    def test_desktop_updates_require_stable_channel_and_owner_approval(self):
        self.assertIn('releases/latest/download/desktop-stable.json', self.source)
        self.assertIn('channel != "stable"', self.source)
        self.assertIn('messagebox.askyesno', self.source)
        self.assertIn('fetch_update_manifest', self.source)
        self.assertIn('download_verified_artifact', self.source)

    def test_desktop_update_stages_backup_and_rolls_back_failed_startup(self):
        self.assertIn('mgx-backup', self.source)
        self.assertIn('Wait-Process -Id $oldPid', self.source)
        self.assertIn('rolling back', self.source)
        self.assertIn('Start-Process -FilePath $target', self.source)
        self.assertIn('previous_backup.unlink()', self.source)

    def test_windows_release_builds_and_publishes_signed_update_manifest(self):
        self.assertIn('tags: ["v*"]', self.release_workflow)
        self.assertIn('vars.MGX_DESKTOP_UPDATE_PUBLIC_KEY_B64', self.release_workflow)
        self.assertIn('secrets.MGX_DESKTOP_UPDATE_PRIVATE_KEY_B64', self.release_workflow)
        self.assertIn('create_desktop_update_manifest.py', self.release_workflow)
        self.assertIn('desktop-stable.json', self.release_workflow)
        self.assertIn('git merge-base --is-ancestor', self.release_workflow)

    def test_backend_is_stopped_when_desktop_window_closes(self):
        self.assertIn("server.should_exit = True", self.source)
        self.assertIn("server_thread.join(timeout=10)", self.source)


if __name__ == "__main__":
    unittest.main()
