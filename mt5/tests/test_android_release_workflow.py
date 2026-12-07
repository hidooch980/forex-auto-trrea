from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (ROOT / ".github" / "workflows" / "android-apk.yml").read_text(encoding="utf-8")


class AndroidReleaseWorkflowSecurityTests(unittest.TestCase):
    def test_gradle_dependency_verification_metadata_is_generated_for_review(self):
        self.assertIn("--write-verification-metadata sha256", WORKFLOW)
        self.assertIn("android/gradle/verification-metadata.xml", WORKFLOW)
        self.assertIn("MGX-Gradle-Verification-Metadata-Candidate", WORKFLOW)

    def test_debug_job_is_read_only_and_release_job_is_environment_gated(self):
        self.assertIn("debug-apk:\n    permissions:\n      contents: read", WORKFLOW)
        self.assertIn("signed-release:\n    permissions:\n      contents: write", WORKFLOW)
        self.assertIn("name: mgx-production-release", WORKFLOW)
        self.assertIn("github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')", WORKFLOW)

    def test_release_requires_annotated_semver_tag_reachable_from_main(self):
        self.assertIn("v(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)", WORKFLOW)
        self.assertNotIn("([.-][0-9A-Za-z.-]+)?", WORKFLOW)
        self.assertIn('git cat-file -t "$GITHUB_REF"', WORKFLOW)
        self.assertIn('git show-ref --verify --quiet refs/remotes/origin/main', WORKFLOW)
        self.assertIn('git merge-base --is-ancestor "$TAG_COMMIT" origin/main', WORKFLOW)

    def test_release_uses_only_environment_scoped_secret_names(self):
        expected = (
            "MGX_RELEASE_KEYSTORE_BASE64",
            "MGX_RELEASE_KEYSTORE_PASSWORD",
            "MGX_RELEASE_KEY_ALIAS",
            "MGX_RELEASE_KEY_PASSWORD",
        )
        for name in expected:
            self.assertIn("secrets." + name, WORKFLOW)
        for legacy in (
            "secrets.ANDROID_KEYSTORE_BASE64",
            "secrets.ANDROID_KEYSTORE_PASSWORD",
            "secrets.ANDROID_KEY_ALIAS",
            "secrets.ANDROID_KEY_PASSWORD",
        ):
            self.assertNotIn(legacy, WORKFLOW)

    def test_signing_secrets_are_not_persisted_in_github_env(self):
        self.assertNotIn("ANDROID_KEYSTORE_PASSWORD=$", WORKFLOW)
        self.assertNotIn("ANDROID_KEY_ALIAS=$", WORKFLOW)
        self.assertNotIn("ANDROID_KEY_PASSWORD=$", WORKFLOW)
        self.assertIn('if: always()\n        run: rm -f "$RUNNER_TEMP/forex-ai-release.jks"', WORKFLOW)
        self.assertIn("umask 077", WORKFLOW)


    def test_release_checks_apk_signature_and_pinned_certificate_fingerprint(self):
        self.assertIn("vars.MGX_RELEASE_CERT_SHA256", WORKFLOW)
        self.assertIn('verify --verbose --print-certs "$APK"', WORKFLOW)
        self.assertIn('test "$ACTUAL_CERT_SHA256" = "$EXPECTED_CERT_SHA256"', WORKFLOW)
        self.assertLess(WORKFLOW.index("ACTUAL_CERT_SHA256"),
                        WORKFLOW.index("uses: softprops/action-gh-release@"))

    def test_all_actions_are_pinned_to_full_commit_shas(self):
        uses = re.findall(r"^\s*-\s*uses:\s*([^\s]+)", WORKFLOW, re.MULTILINE)
        self.assertTrue(uses)
        for action in uses:
            self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")


    def test_gradle_distribution_is_sha256_verified_before_android_build(self):
        expected = "d725d707bfabd4dfdc958c624003b3c80accc03f7037b5122c4b1d0ef15cecab"
        self.assertIn(expected, WORKFLOW)
        self.assertIn("sha256sum --check --strict -", WORKFLOW)
        self.assertIn("https://services.gradle.org/distributions/gradle-8.9-bin.zip", WORKFLOW)
        self.assertNotIn("gradle/actions/setup-gradle@", WORKFLOW)
        self.assertEqual(WORKFLOW.count('"$MGX_GRADLE_BIN" --no-daemon -p android'), 3)
        self.assertEqual(WORKFLOW.count("Install checksum-verified Gradle 8.9"), 2)

if __name__ == "__main__":
    unittest.main()
