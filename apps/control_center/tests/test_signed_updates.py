import base64, hashlib, unittest
try:
 from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
 from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
 CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
 Ed25519PrivateKey = None
 Encoding = PublicFormat = None
 CRYPTOGRAPHY_AVAILABLE = False
from apps.control_center.desktop.update_manager import _canonical_payload, verify_release_manifest
@unittest.skipUnless(CRYPTOGRAPHY_AVAILABLE, "cryptography is installed by the desktop security-test workflow")
class SignedUpdateManifestTests(unittest.TestCase):
 def setUp(self):
  self.private=Ed25519PrivateKey.generate()
  self.public_b64=base64.b64encode(self.private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode("ascii")
  self.manifest={"schema_version":1,"product":"Meta_MGX_5","channel":"stable","version":"0.2.0","minimum_version":"0.1.0","artifact_url":"https://github.com/hidooch980/forex-auto-trrea/releases/download/v0.2.0/Meta_MGX_5_Setup.exe","artifact_sha256":hashlib.sha256(b"test installer").hexdigest()}
  self.sign()
 def sign(self):
  self.manifest["signature"]=base64.b64encode(self.private.sign(_canonical_payload(self.manifest))).decode("ascii")
 def verify(self,version="0.1.0",key=None):
  return verify_release_manifest(self.manifest,current_version=version,public_key_b64=self.public_b64 if key is None else key)
 def test_valid_signed_manifest_reports_update(self):
  d=self.verify(); self.assertTrue(d.update_available); self.assertEqual(d.status,"UPDATE_AVAILABLE")
 def test_current_version_is_up_to_date(self):
  self.assertEqual(self.verify("0.2.0").status,"UP_TO_DATE")
 def test_tampering_fails_signature(self):
  self.manifest["artifact_sha256"]="0"*64
  with self.assertRaisesRegex(ValueError,"signature"): self.verify()
 def test_untrusted_host_is_rejected(self):
  self.manifest["artifact_url"]="https://example.com/a.exe"; self.sign()
  with self.assertRaisesRegex(ValueError,"allow-listed"): self.verify()
 def test_missing_key_fails_closed(self):
  with self.assertRaisesRegex(ValueError,"key is not configured"): self.verify(key="")
 def test_minimum_version_requires_manual_recovery(self):
  self.manifest["minimum_version"]="0.1.5"; self.sign()
  self.assertEqual(self.verify().status,"MANUAL_RECOVERY_REQUIRED")
 def test_unknown_fields_are_rejected(self):
  self.manifest["force_install"]=True
  with self.assertRaisesRegex(ValueError,"schema"): self.verify()
if __name__=="__main__": unittest.main()
