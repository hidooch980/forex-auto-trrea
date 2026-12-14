"""Static guards for the MGX Mobile QR pairing client (read-only, LAN, pinned TLS)."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "android" / "app" / "src" / "main"
KOTLIN = sorted((SRC / "java").rglob("*.kt"))


class AndroidMobilePairingTests(unittest.TestCase):
    def all_source(self):
        return "\n".join(p.read_text(encoding="utf-8") for p in KOTLIN)

    def test_no_order_or_control_surface_in_any_kotlin_file(self):
        source = self.all_source()
        for forbidden in ("placeOrder", "OrderSend", "CTrade", "sendOrder", "submitOrder",
                          "emergency", "unpause", "RESUME", "CLOSE_ALL", "pause_trading"):
            self.assertNotIn(forbidden, source)

    def test_only_mobile_read_endpoints_are_called(self):
        api = (SRC / "java" / "com" / "forexai" / "hybrid" / "MgxApi.kt").read_text(encoding="utf-8")
        paths = {line.split('"')[1] for line in api.splitlines() if 'open("/api/' in line}
        self.assertEqual(paths, {"/api/mobile/v1/pair/redeem", "/api/mobile/v1/status", "/api/mobile/v1/me"})
        self.assertIn('"DELETE"', api)  # self-unpair only removes access
        self.assertIn("PinnedTrustManager(fingerprint)", api)
        self.assertIn("HostPolicy.isLanHost(host)", api)

    def test_pin_and_lan_policy_defaults(self):
        pin = (SRC / "java" / "com" / "forexai" / "hybrid" / "CertPin.kt").read_text(encoding="utf-8")
        self.assertIn("certificate_pin_mismatch", pin)
        policy = (SRC / "java" / "com" / "forexai" / "hybrid" / "HostPolicy.kt").read_text(encoding="utf-8")
        self.assertIn("const val ALLOW_OVERLAY = false", policy)
        nsc = (SRC / "res" / "xml" / "network_security_config.xml").read_text(encoding="utf-8")
        self.assertIn('cleartextTrafficPermitted="false"', nsc)

    def test_token_is_keystore_encrypted(self):
        store = (SRC / "java" / "com" / "forexai" / "hybrid" / "SecureStore.kt").read_text(encoding="utf-8")
        self.assertIn('"AndroidKeyStore"', store)
        self.assertIn("AES/GCM/NoPadding", store)
        self.assertNotIn('putString("token"', store)

    def test_camera_permission_and_bundled_vazirmatn_with_ofl(self):
        manifest = (SRC / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn("android.permission.CAMERA", manifest)
        self.assertIn('android:required="false"', manifest)
        for name in ("vazirmatn_regular.ttf", "vazirmatn_bold.ttf"):
            self.assertGreater((SRC / "res" / "font" / name).stat().st_size, 10000)
        ofl = (SRC / "assets" / "licenses" / "Vazirmatn-OFL.txt").read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE", ofl.upper())

    def test_no_play_services_dependency(self):
        gradle = (ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        self.assertNotIn("play-services", gradle)
        self.assertNotIn("com.google.mlkit", gradle)
        self.assertIn("com.google.zxing:core", gradle)


if __name__ == "__main__":
    unittest.main()
