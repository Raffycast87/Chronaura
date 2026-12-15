import json, os, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from official_release import generate_keypair, sign_component, verify_package

class OfficialReleaseTests(unittest.TestCase):
    def test_ed25519_signature_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); keys=generate_keypair(root/'private.pem',root/'public.pem')
            artifact=root/'test.caf'; artifact.write_bytes(b'CAF test payload')
            import hashlib
            manifest={"id":"test-filter-01","kind":"filter","file":"test.caf",
                "sha256":hashlib.sha256(artifact.read_bytes()).hexdigest(),"runtime_eligible":True,
                "qualification":{"state":"runtime-qualified","target_fingerprint":"target-123"},
                "target_fingerprint":"target-123","path":"/host/private/path/test.caf"}
            mp=root/'manifest.json';mp.write_text(json.dumps(manifest))
            pkg=root/'test.chronaurapkg'
            sign_component(mp,artifact,keys['private_key'],pkg)
            verified=verify_package(pkg,keys['public_key'])
            self.assertTrue(verified['valid'])
            # Repack with a modified artifact but keep the original signature.
            tampered=root/'tampered.chronaurapkg'
            with zipfile.ZipFile(pkg) as src, zipfile.ZipFile(tampered,'w',zipfile.ZIP_DEFLATED) as dst:
                for name in src.namelist():
                    data=src.read(name)
                    if name=='test.caf': data=b'altered payload'
                    dst.writestr(name,data)
            with self.assertRaises(ValueError): verify_package(tampered,keys['public_key'])

if __name__=='__main__': unittest.main()
