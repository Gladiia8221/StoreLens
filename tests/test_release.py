import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from storelens.app import app
from scripts.release_check import scan

class ReleaseChecks(unittest.TestCase):
    def test_version_consistent(self):
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{"STORELENS_DATA_DIR":td}):
            with TestClient(app) as c:
                self.assertEqual(c.get("/api/health").json()["version"],app.version)
                self.assertEqual(c.get("/openapi.json").json()["info"]["version"],"3.0.0")
                self.assertIn("StoreLens V3.0",c.get("/").text)
    def test_pattern_scanner_synthetic_credentials(self):
        with tempfile.TemporaryDirectory() as td:
            t=Path(td);(t/"unsafe.md").write_text("sk-"+"A"*40)
            (t/".env").write_text("TOKEN=example")
            (t/"safe.txt").write_text("API instructions only.")
            found=scan(t)["findings"]
            self.assertEqual({x["kind"] for x in found},{"model_api_key","private_runtime_file"})
            self.assertEqual({x["path"] for x in found},{"unsafe.md",".env"})
    def test_no_secret_in_example(self):
        root=Path(__file__).resolve().parents[1]
        self.assertTrue(all(line.endswith("=") for line in (root/".env.example").read_text().splitlines() if "_KEY=" in line))
    def test_offline_guides_are_allowlisted(self):
        js=(Path(__file__).resolve().parents[1]/"static/app.js").read_text()
        self.assertIn("new URLSearchParams(window.location.search).get('view')",js)
        self.assertIn("nav.some(n=>n[0]===requested)",js)
        self.assertIn("storelens-v30-demo",js)
if __name__=="__main__":unittest.main()
