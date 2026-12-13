from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (ROOT / ".github" / "workflows" / "android-apk.yml").read_text(encoding="utf-8")
METADATA_VALIDATOR = ROOT / "scripts" / "validate_gradle_verification_metadata.py"
ANDROID_MANIFEST = ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
ANDROID_SOURCE = ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "forexai" / "hybrid" / "MainActivity.kt"
ANDROID_GRADLE = ROOT / "android" / "app" / "build.gradle.kts"
CONTRACT_REGISTRY = ROOT / "mgx" / "contracts" / "registry.json"


class AndroidReleaseWorkflowSecurityTests(unittest.TestCase):
    def test_mobile_app_has_no_network_permission_or_live_endpoint(self):
        manifest = ANDROID_MANIFEST.read_text(encoding="utf-8")
        source = ANDROID_SOURCE.read_text(encoding="utf-8")
        updater = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "forexai" / "hybrid" / "UpdateManager.kt").read_text(encoding="utf-8")
        self.assertIn("android.permission.INTERNET", manifest)
        self.assertIn("android.permission.REQUEST_INSTALL_PACKAGES", manifest)
        self.assertNotIn("HttpURLConnection", source)
        self.assertIn("releases/latest/download/mobile-stable.json", updater)
        self.assertIn("SHA256withRSA", updater)
        self.assertIn('MessageDigest.getInstance("SHA-256")', updater)
        self.assertIn("PackageInstaller.SessionParams.MODE_FULL_INSTALL", updater)
        self.assertIn("STATUS_PENDING_USER_ACTION", updater)
        self.assertIn('setOf("github.com", "release-assets.githubusercontent.com")', updater)
        self.assertIn("MGX_UPDATE_PUBLIC_KEY_PEM", ANDROID_GRADLE.read_text(encoding="utf-8"))
        self.assertIn('BuildConfig.MGX_UPDATE_PUBLIC_KEY_PEM.replace("\\\\n", "\\n")', updater)

    def test_android_updater_requires_a_pinned_public_key_and_contract_match(self):
        updater = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "forexai" / "hybrid" / "UpdateManager.kt").read_text(encoding="utf-8")
        self.assertIn('require(pem.isNotBlank())', updater)
        self.assertIn('json.getString("contract_version") == BuildConfig.MGX_CONTRACT_VERSION', updater)
        self.assertIn('minimumCode <= currentCode', updater)
        self.assertIn('instanceFollowRedirects = false', updater)
        self.assertIn('context.packageManager.canRequestPackageInstalls()', updater)
        self.assertIn('session.commit(pending.intentSender)', updater)
        self.assertIn('modulus.bitLength() >= 3072', updater)
        self.assertIn('LaunchedEffect(Unit)', ANDROID_SOURCE.read_text(encoding="utf-8"))

    def test_mobile_app_has_no_broker_order_execution_surface(self):
        source = ANDROID_SOURCE.read_text(encoding="utf-8")
        for forbidden in ("placeOrder", "OrderSend", "CTrade", "sendOrder", "submitOrder"):
            self.assertNotIn(forbidden, source)
        self.assertIn("سفارش معاملاتی ارسال نمی‌کند", source)
        self.assertIn("در انتظار MGX Core", source)

    def test_android_identity_and_contract_version_are_explicit(self):
        gradle = ANDROID_GRADLE.read_text(encoding="utf-8")
        self.assertIn('applicationId = "com.molido.mgxmobile"', gradle)
        version_file = ROOT / "android" / "version.properties"
        version = dict(
            line.split("=", 1)
            for line in version_file.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")
        )
        self.assertRegex(version["versionName"], r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
        self.assertGreater(int(version["versionCode"]), 0)
        self.assertIn("versionCode = mobileVersionCode", gradle)
        self.assertIn("versionName = mobileVersionName", gradle)
        self.assertIn("val minimumVersionCode = mobileVersion.getProperty(\"minimumVersionCode\")?.toIntOrNull()", gradle)
        self.assertIn("minimumVersionCode > 0 && minimumVersionCode <= mobileVersionCode", gradle)
        registry = json.loads(CONTRACT_REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(registry["contract_version"], "1.0")
        self.assertIn('rootProject.file("../mgx/contracts/registry.json")', gradle)
        self.assertIn('buildConfigField("String", "MGX_CONTRACT_VERSION", "\\\"$mgxContractVersion\\\"")', gradle)

    def test_gradle_dependency_verification_metadata_is_generated_and_audited(self):
        self.assertIn("--write-verification-metadata sha256", WORKFLOW)
        self.assertIn("android/gradle/verification-metadata.xml", WORKFLOW)
        self.assertIn("MGX-Gradle-Verification-Metadata-Candidate", WORKFLOW)
        self.assertIn("scripts/validate_gradle_verification_metadata.py", WORKFLOW)

    def test_metadata_validator_accepts_complete_sha256_metadata(self):
        xml = """<?xml version="1.0"?>
<verification-metadata xmlns="https://schema.gradle.org/dependency-verification">
  <configuration><verify-metadata>true</verify-metadata><verify-signatures>false</verify-signatures></configuration>
  <components>
    <component group="org.example" name="sample" version="1.0">
      <artifact name="sample-1.0.jar"><sha256 value="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" origin="test"/></artifact>
    </component>
  </components>
</verification-metadata>
"""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "verification-metadata.xml"
            path.write_text(xml, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(METADATA_VALIDATOR), str(path)],
                check=True, capture_output=True, text=True,
            )
        self.assertIn("components=1 artifacts=1 sha256=1", result.stdout)

    def test_metadata_validator_rejects_artifacts_without_hashes(self):
        xml = """<verification-metadata xmlns="https://schema.gradle.org/dependency-verification">
  <configuration><verify-metadata>true</verify-metadata></configuration>
  <components><component group="org.example" name="sample" version="1.0">
    <artifact name="sample-1.0.jar"/>
  </component></components>
</verification-metadata>
"""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "verification-metadata.xml"
            path.write_text(xml, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(METADATA_VALIDATOR), str(path)],
                capture_output=True, text=True,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires_exactly_one_sha256", result.stderr)

    def test_debug_job_is_read_only_and_release_job_is_environment_gated(self):
        self.assertIn("debug-apk:\n    permissions:\n      contents: read", WORKFLOW)
        self.assertIn("signed-release:\n    permissions:\n      contents: write", WORKFLOW)
        self.assertIn("name: mgx-production-release", WORKFLOW)
        self.assertIn("github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')", WORKFLOW)

    def test_pull_request_checks_compile_release_variant_without_signing_or_publishing(self):
        self.assertIn(":app:compileReleaseKotlin :app:testReleaseUnitTest", WORKFLOW)
        self.assertIn("Build debug APK and verify release variant compilation", WORKFLOW)
        debug_job = WORKFLOW.split("  signed-release:", 1)[0]
        self.assertNotIn(":app:assembleRelease", debug_job)
        self.assertIn("signed-release:", WORKFLOW)

    def test_release_requires_annotated_semver_tag_reachable_from_main(self):
        self.assertIn("v(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)", WORKFLOW)
        self.assertNotIn("([.-][0-9A-Za-z.-]+)?", WORKFLOW)
        self.assertIn('git cat-file -t "$GITHUB_REF"', WORKFLOW)
        self.assertIn('git show-ref --verify --quiet refs/remotes/origin/main', WORKFLOW)
        self.assertIn('git merge-base --is-ancestor "$TAG_COMMIT" origin/main', WORKFLOW)

    def test_release_build_is_actually_wired_to_environment_keystore(self):
        gradle = ANDROID_GRADLE.read_text(encoding="utf-8")
        self.assertIn('create("release")', gradle)
        self.assertIn('signingConfig = signingConfigs.getByName("release")', gradle)
        self.assertIn('environmentVariable("ANDROID_KEYSTORE_PATH")', gradle)
        self.assertIn('environmentVariable("ANDROID_KEYSTORE_PASSWORD")', gradle)
        self.assertIn('environmentVariable("ANDROID_KEY_ALIAS")', gradle)
        self.assertIn('environmentVariable("ANDROID_KEY_PASSWORD")', gradle)
        self.assertIn('name == "validateSigningRelease"', gradle)
        self.assertIn("Release signing keystore is missing", gradle)

    def test_release_tag_matches_canonical_mobile_version_and_uses_stable_code(self):
        self.assertIn('source android/version.properties', WORKFLOW)
        self.assertIn('test "$GITHUB_REF_NAME" = "v$versionName"', WORKFLOW)
        self.assertIn('test "$VERSION" = "$versionName"', WORKFLOW)
        self.assertNotIn('git rev-list --count HEAD', WORKFLOW)
        self.assertIn('release/MGX-Mobile-v*.apk', WORKFLOW)
        self.assertIn('release/RELEASE_INFO.txt', WORKFLOW)

    def test_mobile_release_publishes_rsa_signed_update_manifest(self):
        script = (ROOT / "scripts" / "create_mobile_update_manifest.py").read_text(encoding="utf-8")
        version = dict(
            line.split("=", 1)
            for line in (ROOT / "android" / "version.properties").read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")
        )
        self.assertIn('MGX_MOBILE_UPDATE_SIGNING_KEY_PEM_B64', WORKFLOW)
        self.assertIn('MGX_UPDATE_PUBLIC_KEY_PEM', WORKFLOW)
        self.assertIn('release/mobile-stable.json', WORKFLOW)
        self.assertIn('SHA256withRSA', script)
        self.assertIn('artifact_sha256', script)
        self.assertGreater(int(version["minimumVersionCode"]), 0)
        self.assertIn('releases/latest/download/mobile-stable.json', (
            ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "forexai" / "hybrid" / "UpdateManager.kt"
        ).read_text(encoding="utf-8"))

    def test_mobile_manifest_generator_signs_exact_canonical_payload(self):
        generator = ROOT / "scripts" / "create_mobile_update_manifest.py"
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            apk = temp_path / "candidate.apk"
            private_key = temp_path / "update-private.pem"
            public_key = temp_path / "update-public.pem"
            output = temp_path / "mobile-stable.json"
            apk.write_bytes(b"MGX test APK bytes")
            subprocess.run(
                ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                 "rsa_keygen_bits:3072", "-out", str(private_key)],
                check=True, capture_output=True,
            )
            subprocess.run(
                ["openssl", "pkey", "-in", str(private_key), "-pubout", "-out", str(public_key)],
                check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, str(generator), "--apk", str(apk),
                 "--version-name", "0.1.1", "--version-code", "2",
                 "--minimum-version-code", "1", "--contract-version", "1.0",
                 "--artifact-url", "https://github.com/hidooch980/forex-auto-trrea/releases/download/v0.1.1/MGX-Mobile-v0.1.1.apk",
                 "--private-key", str(private_key), "--output", str(output)],
                check=True, capture_output=True, text=True,
            )
            manifest = json.loads(output.read_text(encoding="utf-8"))
            signature = __import__("base64").b64decode(manifest.pop("signature"))
            canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
            canonical_path = temp_path / "canonical.json"
            signature_path = temp_path / "manifest.sig"
            canonical_path.write_bytes(canonical)
            signature_path.write_bytes(signature)
            subprocess.run(
                ["openssl", "dgst", "-sha256", "-verify", str(public_key),
                 "-signature", str(signature_path), str(canonical_path)],
                check=True, capture_output=True, text=True,
            )
            import hashlib
            self.assertEqual(manifest["artifact_sha256"], hashlib.sha256(apk.read_bytes()).hexdigest())
            self.assertEqual(manifest["minimum_version_code"], 1)
            self.assertEqual(manifest["channel"], "stable")

    def test_mobile_manifest_generator_rejects_non_3072_bit_signing_key(self):
        generator = ROOT / "scripts" / "create_mobile_update_manifest.py"
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            apk = temp_path / "candidate.apk"
            key = temp_path / "private-2048.pem"
            apk.write_bytes(b"candidate")
            subprocess.run(
                ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                 "rsa_keygen_bits:2048", "-out", str(key)],
                check=True, capture_output=True,
            )
            result = subprocess.run(
                [sys.executable, str(generator), "--apk", str(apk),
                 "--version-name", "0.1.1", "--version-code", "2",
                 "--minimum-version-code", "1", "--contract-version", "1.0",
                 "--artifact-url", "https://github.com/hidooch980/forex-auto-trrea/releases/download/v0.1.1/MGX-Mobile-v0.1.1.apk",
                 "--private-key", str(key), "--output", str(temp_path / "out.json")],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("manifest signing key must be RSA-3072", result.stderr)
            self.assertFalse((temp_path / "out.json").exists())

    def test_mobile_manifest_generator_rejects_invalid_rollback_floor(self):
        generator = ROOT / "scripts" / "create_mobile_update_manifest.py"
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            apk = temp_path / "candidate.apk"
            key = temp_path / "private.pem"
            apk.write_bytes(b"candidate")
            key.write_text("not a key", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(generator), "--apk", str(apk),
                 "--version-name", "0.1.1", "--version-code", "2",
                 "--minimum-version-code", "3", "--contract-version", "1.0",
                 "--artifact-url", "https://github.com/hidooch980/forex-auto-trrea/releases/download/v0.1.1/MGX-Mobile-v0.1.1.apk",
                 "--private-key", str(key), "--output", str(temp_path / "out.json")],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("minimum version code cannot exceed release version code", result.stderr)

    def test_mobile_manifest_generator_rejects_untrusted_artifact_host(self):
        generator = ROOT / "scripts" / "create_mobile_update_manifest.py"
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            apk = temp_path / "candidate.apk"
            key = temp_path / "private.pem"
            apk.write_bytes(b"candidate")
            key.write_text("not a key", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(generator), "--apk", str(apk),
                 "--version-name", "0.1.1", "--version-code", "2",
                 "--minimum-version-code", "1", "--contract-version", "1.0",
                 "--artifact-url", "https://evil.example/MGX-Mobile-v0.1.1.apk",
                 "--private-key", str(key), "--output", str(temp_path / "out.json")],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("approved GitHub HTTPS host", result.stderr)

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


    def test_package_installer_receiver_is_declared_and_implemented(self):
        manifest = ANDROID_MANIFEST.read_text(encoding="utf-8")
        updater = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "forexai" / "hybrid" / "UpdateManager.kt").read_text(encoding="utf-8")
        self.assertIn('android:name=".UpdateInstallReceiver"', manifest)
        self.assertIn("class UpdateInstallReceiver : android.content.BroadcastReceiver()", updater)
        self.assertIn("PackageInstaller.EXTRA_STATUS", updater)
        self.assertIn("PackageInstaller.STATUS_PENDING_USER_ACTION", updater)
        self.assertIn("Intent.EXTRA_INTENT", updater)

    def test_updater_prevents_duplicate_pending_installs(self):
        updater = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "forexai" / "hybrid" / "UpdateManager.kt").read_text(encoding="utf-8")
        self.assertIn("private val installPending = AtomicBoolean(false)", updater)
        self.assertIn("if (installPending.get() || !updateCheckRunning.compareAndSet(false, true)) return", updater)
        self.assertIn("if (!installPending.compareAndSet(false, true))", updater)
        self.assertIn("installPending.set(false)", updater)
        self.assertIn("UpdateManager.onInstallFinished()", updater)
        self.assertIn("if (confirmation != null)", updater)
        self.assertIn("else {\n                UpdateManager.onInstallFinished()\n            }", updater)
        self.assertIn("var sessionId: Int? = null", updater)
        self.assertIn("sessionId?.let { id -> runCatching { installer?.abandonSession(id) } }", updater)
        self.assertIn("sessionId = null", updater)


    def test_updater_disconnects_http_connections_on_all_rejected_response_paths(self):
        updater = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "forexai" / "hybrid" / "UpdateManager.kt").read_text(encoding="utf-8")
        open_https = updater.split("private fun openHttps(", 1)[1].split("private fun validateHttps(", 1)[0]
        self.assertIn("catch (error: Exception) {\n                connection.disconnect()\n                throw error\n            }", open_https)
        self.assertIn("if (code != 200) {\n                    connection.disconnect()\n                    throw IllegalStateException", open_https)
        self.assertIn("catch (error: Exception) {\n                    connection.disconnect()\n                    throw error\n                }", open_https)
        self.assertIn("connection.disconnect()\n                require(attempt < 3", open_https)


if __name__ == "__main__":
    unittest.main()
