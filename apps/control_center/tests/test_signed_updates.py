import base64, hashlib, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
try:
 from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
 from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
 CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
 Ed25519PrivateKey = None
 Encoding = PublicFormat = None
 CRYPTOGRAPHY_AVAILABLE = False
from apps.control_center.desktop.update_manager import (
 _canonical_payload, _validate_https_url, verify_release_manifest,
 UpdateDecision, download_verified_artifact,
)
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
 def test_downloads_only_when_manifest_decision_is_verified_and_hash_matches(self):
  payload=b"verified MGX installer bytes"
  response=mock.MagicMock()
  response.status=200
  response.geturl.return_value=self.manifest["artifact_url"]
  response.headers={"Content-Length":str(len(payload))}
  response.read=io.BytesIO(payload).read
  response.__enter__.return_value=response
  opener=mock.MagicMock()
  opener.open.return_value=response
  decision=UpdateDecision("0.1.0","0.2.0",True,"UPDATE_AVAILABLE",self.manifest["artifact_url"],hashlib.sha256(payload).hexdigest())
  with tempfile.TemporaryDirectory() as tmp, mock.patch("apps.control_center.desktop.update_manager.urllib.request.build_opener",return_value=opener):
   result=download_verified_artifact(decision,tmp)
   self.assertEqual(result.read_bytes(),payload)
   self.assertEqual(result.name,"Meta_MGX_5_Setup.exe")

 def test_download_hash_mismatch_removes_partial_file(self):
  payload=b"tampered installer bytes"
  response=mock.MagicMock()
  response.status=200
  response.geturl.return_value=self.manifest["artifact_url"]
  response.headers={"Content-Length":str(len(payload))}
  response.read=io.BytesIO(payload).read
  response.__enter__.return_value=response
  opener=mock.MagicMock()
  opener.open.return_value=response
  decision=UpdateDecision("0.1.0","0.2.0",True,"UPDATE_AVAILABLE",self.manifest["artifact_url"],"0"*64)
  with tempfile.TemporaryDirectory() as tmp, mock.patch("apps.control_center.desktop.update_manager.urllib.request.build_opener",return_value=opener):
   with self.assertRaisesRegex(ValueError,"SHA-256"):
    download_verified_artifact(decision,tmp)
   self.assertEqual(list(Path(tmp).iterdir()),[])

 def test_download_rejects_unavailable_or_unverified_decision(self):
  decision=UpdateDecision("0.1.0",None,False,"UP_TO_DATE")
  with tempfile.TemporaryDirectory() as tmp:
   with self.assertRaisesRegex(ValueError,"no_verified_update"):
    download_verified_artifact(decision,tmp)

 def test_desktop_manifest_generator_produces_verifiable_ed25519_manifest(self):
  if not CRYPTOGRAPHY_AVAILABLE:
   self.skipTest("cryptography unavailable")
  root=Path(__file__).resolve().parents[3]
  script=root / "scripts" / "create_desktop_update_manifest.py"
  private=Ed25519PrivateKey.generate()
  from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption
  raw=private.private_bytes(Encoding.Raw,PrivateFormat.Raw,NoEncryption())
  with tempfile.TemporaryDirectory() as tmp:
   exe=Path(tmp)/"Meta_MGX_5.exe"
   output=Path(tmp)/"desktop-stable.json"
   exe.write_bytes(b"MGX Windows release payload")
   result=subprocess.run([
    sys.executable,str(script),"--exe",str(exe),"--version","0.2.0",
    "--minimum-version","0.1.0",
    "--artifact-url","https://github.com/hidooch980/forex-auto-trrea/releases/download/v0.2.0/Meta_MGX_5.exe",
    "--private-key-b64",base64.b64encode(raw).decode("ascii"),
    "--public-key-b64",base64.b64encode(private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode("ascii"),
    "--output",str(output),
   ],capture_output=True,text=True)
   self.assertEqual(result.returncode,0,result.stderr)
   manifest=json.loads(output.read_text(encoding="utf-8"))
   public=base64.b64encode(private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode("ascii")
   decision=verify_release_manifest(manifest,current_version="0.1.0",public_key_b64=public,expected_channel="stable")
   self.assertTrue(decision.update_available)
   self.assertEqual(manifest["artifact_sha256"],hashlib.sha256(exe.read_bytes()).hexdigest())

 def test_manifest_url_allowlist_rejects_untrusted_host(self):
  with self.assertRaisesRegex(ValueError,"allowed HTTPS"):
   _validate_https_url("https://example.com/manifest.json",allowed_hosts={"github.com","raw.githubusercontent.com"},label="update manifest")

if __name__=="__main__": unittest.main()
