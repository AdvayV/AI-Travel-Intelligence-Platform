import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from evals import eval_policy  # noqa: E402


class PolicyCasesFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(eval_policy.CASES_PATH.read_text(encoding="utf-8"))
        cls.cases = cls.data["cases"]

    def test_cases_file_is_valid(self):
        self.assertEqual(eval_policy.validate_cases(self.data), [])
        self.assertGreaterEqual(len(self.cases), 40)

    def test_cases_cover_every_grade_decision_and_edge_case(self):
        grades = {case["inputs"]["grade"] for case in self.cases if "grade" in case["inputs"]}
        self.assertEqual(grades, set(range(1, 10)))
        self.assertEqual({case["expected"]["decision"] for case in self.cases}, set(eval_policy.DECISIONS))
        tags = {tag for case in self.cases for tag in case["tags"]}
        for tag in ("cp001", "cp002", "cp003", "long_haul", "short_haul", "first", "date", "lead_time",
                    "over_cap", "approval_threshold", "fare_estimated", "waiver_wx", "waiver_corp_ai",
                    "carrier", "policy_unavailable", "traveller_default", "boundary"):
            self.assertIn(tag, tags)
        self.assertTrue(any(case["inputs"].get("days_ahead", 0) < 0 for case in self.cases))
        self.assertTrue(any("travel_date_raw" in case["inputs"] for case in self.cases))

    def test_every_case_explains_its_label(self):
        for case in self.cases:
            with self.subTest(case=case["id"]):
                self.assertTrue(case["why"].strip())
                self.assertTrue(case["name"].strip())

    def test_validator_rejects_labels_that_contradict_their_checks(self):
        broken = copy.deepcopy(self.data)
        broken["cases"][0]["expected"]["decision"] = "NON_COMPLIANT"
        self.assertTrue(any("checks imply" in problem for problem in eval_policy.validate_cases(broken)))

    def test_validator_rejects_waiver_lists_that_do_not_match_seed_waivers(self):
        broken = copy.deepcopy(self.data)
        case = next(case for case in broken["cases"] if case["inputs"]["eligible_waivers"] == ["WX-2026-INDIA"])
        case["inputs"]["eligible_waivers"] = []
        self.assertTrue(any("is not listed" in problem for problem in eval_policy.validate_cases(broken)))
        case["inputs"]["eligible_waivers"] = ["WX-2026-INDIA"]
        case["inputs"]["origin"] = "BLR"
        self.assertTrue(any("is not eligible" in problem for problem in eval_policy.validate_cases(broken)))

    def test_mirrored_discount_matches_booking_agent_result(self):
        flight = {"airline": "AI", "price_inr": 110000, "is_live_price": False}
        self.assertEqual(eval_policy.evaluated_fare(flight, ["CORP-AI-ANNUAL"]), 96800)
        self.assertEqual(eval_policy.evaluated_fare({**flight, "is_live_price": True}, ["CORP-AI-ANNUAL"]), 110000)
        self.assertEqual(eval_policy.evaluated_fare({**flight, "airline": "EK"}, ["CORP-AI-ANNUAL"]), 110000)


class PolicyEvalRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = eval_policy.run_policy_eval()

    def test_result_has_metrics_for_engine_and_baseline(self):
        result = self.result
        self.assertEqual(result["n_cases"], len(result["cases"]))
        self.assertEqual(sum(result["label_counts"].values()), result["n_cases"])
        case_ids = {case["id"] for case in result["cases"]}
        for key in ("engine", "baseline"):
            with self.subTest(system=key):
                system = result[key]
                self.assertEqual(system["decision_correct"] + system["decision_errors"], result["n_cases"])
                self.assertAlmostEqual(system["decision_accuracy"], system["decision_correct"] / result["n_cases"])
                self.assertEqual(system["checks_correct"] + system["check_errors"], system["checks_total"])
                self.assertGreater(system["checks_total"], result["n_cases"])
                self.assertEqual(sum(sum(row.values()) for row in system["confusion"].values()), result["n_cases"])
                decision_mismatches = [item for item in system["mismatches"] if item["field"] == "decision"]
                self.assertEqual(len(decision_mismatches), system["decision_errors"])
                for item in system["mismatches"]:
                    self.assertIn(item["case"], case_ids)
                    self.assertNotEqual(item["expected"], item["got"])

    def test_baseline_only_answers_compliant_or_non_compliant(self):
        self.assertEqual({case["baseline"] for case in self.result["cases"]} - {"COMPLIANT", "NON_COMPLIANT"}, set())

    def test_markdown_reports_both_systems(self):
        markdown = eval_policy.to_markdown(self.result)
        self.assertIn("| System | Final decision correct |", markdown)
        self.assertIn("Deterministic engine", markdown)
        self.assertIn("Naive baseline", markdown)
        self.assertIn("### Per-check accuracy", markdown)
        self.assertIn("### Where the engine disagrees with the labels", markdown)

    def test_module_runs_offline_from_the_command_line(self):
        probe = ("import sys\n"
                 "from evals import eval_policy\n"
                 "eval_policy.run_policy_eval()\n"
                 "loaded = [name for name in ('neo4j', 'chromadb', 'graph.neo4j_client', 'vector.chroma_client',\n"
                 "                            'agent.booking_agent', 'requests', 'httpx') if name in sys.modules]\n"
                 "print('loaded:' + ','.join(loaded))\n")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        probe_run = subprocess.run([sys.executable, "-c", probe], cwd=BACKEND_DIR, env=env,
                                   capture_output=True, text=True, timeout=120)
        self.assertEqual(probe_run.returncode, 0, probe_run.stderr)
        self.assertEqual(probe_run.stdout.strip(), "loaded:")
        cli = subprocess.run([sys.executable, "-m", "evals.eval_policy"], cwd=BACKEND_DIR, env=env,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertIn("| System | Final decision correct |", cli.stdout)


if __name__ == "__main__":
    unittest.main()
