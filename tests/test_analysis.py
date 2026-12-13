import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import analysis_tools as a
import landgris


def result(n=100, target=None, warnings=None):
    return {
        "damage": {
            "total_damage_min": n,
            "total_damage": n * 2,
            "skill": {"skill_id": 1, "level": 10, "attack_element": 4, "attack_type": "magic"},
            "monster": target if target is not None else {"class": 1},
            "breakdown": {"rows": [{"key": "m", "value": n, "unit": "%"}]},
        },
        "warnings": warnings or [],
        "equipment": {"warnings": []},
        "effect_trace": [{"name": "MATK", "unit": "", "entries": [(n, "fixture")]}],
    }


class AnalysisTests(unittest.TestCase):
    def test_trace(self):
        r = a.trace_delta(result(100), result(125))
        self.assertEqual(r["native_breakdown"][0]["difference"], 25)
        self.assertAlmostEqual(r["damage_change_percent"]["max"], 25)
        self.assertEqual(len(r["changed_effect_sources"]), 1)

    def test_target_mismatch(self):
        r = a.trace_delta(result(), result(target={"class": 0}))
        self.assertFalse(r["same_resolved_scenario"])
        self.assertNotIn("damage_change_percent", r)

    def test_invalid_damage(self):
        for d in (
            None,
            {},
            {"total_damage_min": 5, "total_damage": 2},
            {"total_damage_min": 0, "total_damage": float("nan")},
        ):
            with self.subTest(d=d), self.assertRaises(ValueError):
                a.damage_range({"damage": d})

    def test_cartesian_ranking(self):
        def prepare(b, c, *args):
            return {**b, **c}

        def calc(b, *args):
            return result(b.get("head", 0) + b.get("shoe", 0) + 100)

        with patch("engine.prepare_build", side_effect=prepare), patch("engine.calculate", side_effect=calc):
            r = a.optimize({}, {"head": [1, 2], "shoe": [3, 4]}, top=2)
        self.assertEqual(r["evaluated"], 4)
        self.assertEqual(r["ranked"][0]["equipment"], {"head": 2, "shoe": 4})
        self.assertEqual(r["ranked"][0]["maximum"], 212)

    def test_budget_rejects_before_compute(self):
        with patch("engine.calculate") as calc:
            with self.assertRaises(ValueError):
                a.optimize({}, {"head": [1, 2], "shoe": [3, 4]}, max_evaluations=3)
            calc.assert_not_called()

    def test_warnings_and_errors(self):
        with (
            patch("engine.prepare_build", side_effect=lambda b, c, *args: c),
            patch(
                "engine.calculate",
                side_effect=[
                    result(),
                    result(warnings=["fixture warning"]),
                    result(target={"class": 0}),
                    result(150),
                ],
            ),
        ):
            r = a.optimize({}, {"head": [1, 2, 3]})
        self.assertEqual((r["clean_count"], r["flagged_count"], r["error_count"]), (1, 1, 1))

    def test_candidate_page(self):
        with patch("engine.search", return_value={"items": [{"item_id": 1}], "offset": 10, "total": 42}):
            r = a.candidate_page("頭上", offset=10, refine=12, grade="A", cards=[3])
        self.assertEqual(r["candidates"], [{"item": 1, "refine": 12, "grade": "A", "cards": [3]}])
        self.assertEqual(r["total"], 42)

    def test_invalid_objective(self):
        with self.assertRaises(ValueError):
            a.optimize({}, {"head": [1]}, objective="DPS")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/compute-matk":
            response = json.dumps({"fixture_echo": json.loads(raw), "Min": 10, "Max": 20}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(response)
        elif self.path == "/compute-atk":
            self.send_response(302)
            self.send_header("Location", "/compute-matk")
            self.end_headers()
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"error":"fixture failure"}')

    def log_message(self, *args):
        pass


class WorkerTests(unittest.TestCase):
    def test_unconfigured(self):
        with patch.dict(os.environ, {"LANDGRIS_WORKER_URL": ""}):
            self.assertFalse(landgris.status()["configured"])
            with self.assertRaises(RuntimeError):
                landgris.compute("matk", {"fixture": 1})

    def test_native_http_contract(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with patch.dict(
                    os.environ, {"LANDGRIS_WORKER_URL": f"http://127.0.0.1:{server.server_port}"}
                ):
                    r = landgris.compute("matk", {"fixture": 1})
                    self.assertEqual(r["native_result"]["fixture_echo"], {"fixture": 1})
                    self.assertFalse(r["worker_revision_verified"])
                    with self.assertRaises(ValueError):
                        landgris.compute("atk", {"fixture": 1})
                    with self.assertRaises(RuntimeError):
                        landgris.compute("aspd", {"fixture": 1})
            finally:
                server.shutdown()
                t.join()

    def test_reject_invalid_url_and_operation(self):
        with patch.dict(os.environ, {"LANDGRIS_WORKER_URL": "http://example.com"}):
            with self.assertRaises(ValueError):
                landgris.compute("matk", {"fixture": 1})
        with self.assertRaises(ValueError):
            landgris.compute("/bad", {"fixture": 1})


if __name__ == "__main__":
    unittest.main()
