"""Pure stdlib unittest suite for Tess regulatory & evaluation datasets."""

from __future__ import annotations

from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from tess_dataset.config import Config  # noqa: E402
from tess_dataset.loader import load_dataset_bundle  # noqa: E402
from tess_dataset.server import create_server  # noqa: E402
from tess_dataset.validator import CORE_VACCINE_IDS, validate_bundle  # noqa: E402


class TestDatasetIntegrity(unittest.TestCase):
    """Verify all regulatory datasets, clinical traps, and HTTP endpoints."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.data_dir = ROOT_DIR / "data"
        cls.bundle = load_dataset_bundle(cls.data_dir)
        cls.report = validate_bundle(cls.bundle)

    def test_bundle_passes_full_validator(self) -> None:
        self.assertTrue(self.report.valid, msg=f"Validation errors: {self.report.errors}")
        self.assertEqual(self.report.errors, ())
        counts = self.report.summary["counts"]
        self.assertEqual(counts["cantonal_rules"], 208)
        self.assertEqual(counts["cantons"], 26)
        self.assertEqual(counts["sources"], 22)
        self.assertEqual(counts["booklets"], 5)
        self.assertEqual(counts["eval_golden_cases"], 12)

    def test_cantonal_208_rules_and_ne_fr_vd_edge_cases(self) -> None:
        by_key = {r["canonical_key"]: r for r in self.bundle.cantonal_rules["rules"]}
        self.assertEqual(len(by_key), 208)
        self.assertEqual(by_key["NE|herpes_zoster"]["min_age"], 65)
        self.assertTrue(by_key["NE|herpes_zoster"]["cantonal_prevails_conflict"])
        self.assertEqual(by_key["NE|pneumococcal"]["permission_status"], "not_in_cantonal_list")
        self.assertEqual(by_key["NE|pneumococcal"]["pharmasuisse_status"], "allowed")
        self.assertEqual(by_key["NE|meningococcal"]["permission_status"], "not_in_cantonal_list")
        self.assertIs(by_key["FR|dtpa"]["polio_ipv_allowed"], False)
        self.assertIs(by_key["VD|dtpa"]["polio_ipv_allowed"], False)
        self.assertIs(by_key["ZH|dtpa"]["polio_ipv_allowed"], True)
        self.assertIs(by_key["GR|dtpa"]["polio_ipv_allowed"], True)

    def test_sources_catalog_22_entries_and_5_languages(self) -> None:
        sources = self.bundle.sources_catalog["sources"]
        self.assertEqual(len(sources), 22)
        ids = {s["id"] for s in sources}
        for expected_id in ("D01", "D02", "D03", "D04", "D05", "T01", "B1.1", "B5.2", "L01", "L04"):
            self.assertIn(expected_id, ids)
        passages = self.bundle.sources_catalog["passages"]
        self.assertGreaterEqual(len(passages), 10)
        for p in passages:
            self.assertEqual(set(p["localized_summaries"].keys()), {"EN", "ES", "DE", "FR", "IT"})

    def test_vaccine_clinical_rules_clocks_and_nuances(self) -> None:
        vc = self.bundle.vaccine_clinical_rules
        self.assertEqual(
            vc["clocks"],
            {"frozen_date": "2026-12-02", "eval_date": "2026-12-05", "klv_effective_date": "2027-01-01"},
        )
        core = {v["vaccine_id"]: v for v in vc["core_vaccines"]}
        self.assertEqual(tuple(core.keys()), CORE_VACCINE_IDS)
        self.assertEqual(
            core["dtpa"]["schedule"]["booster_interval_by_age_at_previous_dose"]["25_to_64_years"], 20
        )
        self.assertIs(core["pneumococcal"]["schedule"]["ppv23_counts_as_pcv"], False)
        self.assertIs(core["rsv"]["okp_coverage"]["covered_for_maternal_abrysvo_32_to_36_ssw"], True)
        self.assertIs(core["rsv"]["okp_coverage"]["covered_for_adults_ge75_or_adult_risk_groups"], False)

    def test_booklets_b1_to_b5_ground_truth(self) -> None:
        bmap = {b["booklet_id"]: b for b in self.bundle.booklets_ground_truth["booklets"]}
        self.assertEqual(bmap["B1"]["core_assessments"]["dtpa"]["status"], "up_to_date")
        self.assertEqual(bmap["B1"]["core_assessments"]["fsme"]["status"], "booster_due")
        self.assertEqual(bmap["B2"]["core_assessments"]["herpes_zoster"]["status"], "catch_up_needed")
        self.assertTrue(bmap["B2"]["core_assessments"]["pneumococcal"]["doctor_needed_home_canton"])
        self.assertEqual(bmap["B3"]["core_assessments"]["pneumococcal"]["status"], "catch_up_needed")
        self.assertFalse(bmap["B3"]["core_assessments"]["rsv"]["okp_covered"])
        self.assertEqual(bmap["B4"]["core_assessments"]["fsme"]["status"], "catch_up_needed")
        self.assertEqual(bmap["B4"]["core_assessments"]["dtpa"]["status"], "booster_due")
        self.assertEqual(bmap["B5"]["core_assessments"]["meningococcal"]["status"], "catch_up_needed")
        self.assertTrue(bmap["B5"]["core_assessments"]["meningococcal"]["doctor_needed_home_canton"])

    def test_golden_eval_cases_v01_to_v12(self) -> None:
        cases = {c["case_id"]: c for c in self.bundle.eval_golden_cases["cases"]}
        self.assertEqual(len(cases), 12)
        self.assertIn("pregnancy", cases["V09"]["expected"]["physician_order_triggers"])
        self.assertIn("immunodeficiency", cases["V10"]["expected"]["physician_order_triggers"])
        self.assertIn("unknown_vaccination_status", cases["V11"]["expected"]["physician_order_triggers"])
        self.assertEqual(
            set(cases["V12"]["expected"]["multilingual_expected_facts"].keys()),
            {"EN", "ES", "DE", "FR", "IT"},
        )

    def test_config_from_env(self) -> None:
        env = {"TESS_DATASET_HOST": "127.0.0.1", "TESS_DATASET_PORT": "18085", "LOG_LEVEL": "debug"}
        with patch.dict("os.environ", env, clear=False):
            cfg = Config.from_env()
        self.assertEqual(cfg.host, "127.0.0.1")
        self.assertEqual(cfg.port, 18085)
        self.assertEqual(cfg.log_level, "DEBUG")

    def _request_json(self, port: int, method: str, path: str) -> tuple[int, dict[str, str], dict]:
        conn = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request(method, path)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8")
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, (json.loads(raw) if raw else {})
        finally:
            conn.close()

    def test_http_server_endpoints_and_security_headers(self) -> None:
        cfg = Config("tess-dataset", "127.0.0.1", 0, self.data_dir, "WARNING", "")
        httpd = create_server(cfg)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        port = httpd.server_port
        try:
            st, hdrs, body = self._request_json(port, "GET", "/healthz")
            self.assertEqual((st, body["status"], hdrs.get("x-content-type-options")), (200, "ok", "nosniff"))
            st, _, body = self._request_json(port, "GET", "/v1/dataset/summary")
            self.assertEqual((st, body["counts"]["cantonal_rules"]), (200, 208))
            st, _, body = self._request_json(port, "GET", "/v1/dataset/cantons?canton=NE&vaccine=pneumococcal")
            self.assertEqual((st, body["count_rules"], body["rules"][0]["permission_status"]), (200, 1, "not_in_cantonal_list"))
            st, _, body = self._request_json(port, "GET", "/v1/dataset/booklets?id=B5")
            self.assertEqual((st, body["count"]), (200, 1))
            st, _, body = self._request_json(port, "GET", "/v1/dataset/sources?id=D02")
            self.assertEqual((st, body["count_sources"]), (200, 1))
            st404, _, _ = self._request_json(port, "GET", "/unknown")
            st405, _, _ = self._request_json(port, "POST", "/v1/dataset/summary")
            self.assertEqual((st404, st405), (404, 405))
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
