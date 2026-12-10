import base64, hashlib, unittest
try:
 from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
 from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
 CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
 Ed25519PrivateKey = None
 Encoding = PublicFormat = None
 CRYPTOGRAPHY_AVAILABLE = False
from apps.control_center.desktop.update_manager import _canonical_payload, _validate_https_url, verify_release_manifest
@unittest.skipUnless(CRYPTOGRAPHY_AVAILABLE, "cryptography is installed by the desktop security-test workflow")
class SignedUpdateManifestTests(unittest.TestCase):
 def setUp(self):
  self.private=Ed25519PrivateKey.generate()
  self.public_b64=base64.b64encode(self.private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode("ascii")
  self.manifest={"schema_version":1,"product":"Meta_MGX_5","channel":"stable","version":"0.2.0","minimum_version":"0.1.0","artifact_url":"https://github.com/hidooch980/forex-auto-trrea/releases/download/v0.2.0/Meta_MGX_5_Setup.exe","artifact_sha256":hashlib.sha256(b"test installer").hexdigest()}
  self.sign()
 def sign(self):
  self.manifest["signature"]=base64.b64encode(self.private.sign(_canonical_payload(self.manifest))).decode("ascii")
 def verify(self,version="0.1.0",key=None,channel=None):
  return verify_release_manifest(self.manifest,current_version=version,public_key_b64=self.public_b64 if key is None else key,expected_channel=channel)
 def test_valid_signed_manifest_reports_update(self):
  d=self.verify(); self.assertTrue(d.update_available); self.assertEqual(d.status,"UPDATE_AVAILABLE")
 def test_current_version_is_up_to_date(self):
  self.assertEqual(self.verify("0.2.0").status,"UP_TO_DATE")
 def test_tampering_fails_signature(self):
  self.manifest["artifact_sha256"]="0"*64
  with self.assertRaisesRegex(ValueError,"signature"): self.verify()
 def test_untrusted_host_is_rejected(self):
  self.manifest["artifact_url"]="https://example.com/a.exe"; self.sign()
  with self.assertRaisesRegex(ValueError,"allowed HTTPS"): self.verify()
 def test_missing_key_fails_closed(self):
  with self.assertRaisesRegex(ValueError,"key is not configured"): self.verify(key="")
 def test_minimum_version_requires_manual_recovery(self):
  self.manifest["minimum_version"]="0.1.5"; self.sign()
  self.assertEqual(self.verify().status,"MANUAL_RECOVERY_REQUIRED")
 def test_unknown_fields_are_rejected(self):
  self.manifest["force_install"]=True
  with self.assertRaisesRegex(ValueError,"schema"): self.verify()

 def test_invalid_signature_is_rejected_even_when_manifest_version_is_old(self):
  self.manifest["version"]="0.1.0"
  with self.assertRaisesRegex(ValueError,"signature"): self.verify("0.2.0")
 def test_semver_numeric_prerelease_order_is_not_lexical(self):
  self.manifest["version"]="0.2.0-alpha.10"; self.sign()
  self.assertTrue(self.verify("0.2.0-alpha.2").update_available)
 def test_stable_release_is_newer_than_prerelease(self):
  self.manifest["version"]="0.2.0"; self.sign()
  self.assertTrue(self.verify("0.2.0-rc.1").update_available)
 def test_prerelease_is_not_newer_than_same_stable_release(self):
  self.manifest["version"]="0.2.0-rc.1"; self.sign()
  self.assertEqual(self.verify("0.2.0").status,"UP_TO_DATE")
 def test_expected_channel_is_enforced(self):
  with self.assertRaisesRegex(ValueError,"channel"):
   self.verify(channel="preview")
 def test_artifact_url_rejects_credentials_nonstandard_port_and_fragment(self):
  for url in (
   "https://user@github.com/a.exe",
   "https://github.com:444/a.exe",
   "https://github.com/a.exe#fragment",
  ):
   with self.subTest(url=url):
    self.manifest["artifact_url"]=url; self.sign()
    with self.assertRaisesRegex(ValueError,"allowed HTTPS"): self.verify()
  self.manifest["artifact_url"]="https://github.com/hidooch980/forex-auto-trrea/releases/download/v0.2.0/Meta_MGX_5_Setup.exe"; self.sign()
 def test_numeric_prerelease_leading_zero_is_rejected(self):
  self.manifest["version"]="0.2.0-alpha.01"; self.sign()
  with self.assertRaisesRegex(ValueError,"leading zeroes"): self.verify()
 def test_manifest_url_allowlist_rejects_untrusted_host(self):
  with self.assertRaisesRegex(ValueError,"allowed HTTPS"):
   _validate_https_url("https://example.com/manifest.json",allowed_hosts={"github.com","raw.githubusercontent.com"},label="update manifest")

if __name__=="__main__": unittest.main()
