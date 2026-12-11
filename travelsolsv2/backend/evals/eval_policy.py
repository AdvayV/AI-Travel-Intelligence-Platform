"""Offline policy-decision eval: the deterministic policy engine vs a naive baseline.

Every case in ``evals/policy_cases.json`` is a hand-labelled booking scenario. The labels were
written from the README, ``corporate_policies_reference.txt`` and the seed policy values, not from
engine output. Each case runs through the real engine (``resolve_booking_policy`` then
``evaluate_policy_checks``) with the seed policies and a fixed evaluation date, and through a naive
baseline that stands in for a quick keyword/regex or single-prompt check.

Runs fully offline: no Neo4j, Chroma or network calls.

    .\\venv\\Scripts\\python.exe -m evals.eval_policy
"""
from __future__ import annotations

import copy
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agent.policy_audit import evaluate_policy_checks  # noqa: E402
from agent.policy_resolver import resolve_booking_policy  # noqa: E402
from graph.seed_data import SEED_DATA  # noqa: E402

CASES_PATH = Path(__file__).with_name("policy_cases.json")

DECISIONS = ("COMPLIANT", "APPROVAL_REQUIRED", "NON_COMPLIANT")
DECISION_LABELS = {"COMPLIANT": "Compliant", "APPROVAL_REQUIRED": "Approval required",
                   "NON_COMPLIANT": "Non-compliant"}
CHECK_LABELS = {
    "grade": "Grade to policy mapping",
    "policy": "Policy lookup",
    "cabin": "Cabin",
    "fare_class": "Fare code",
    "price": "Fare cap",
    "date": "Travel date",
    "advance": "Lead time (advance purchase)",
    "carrier": "Preferred airline",
    "approval_threshold": "Approval threshold",
}
CHECK_STATUSES = {"pass", "fail", "adjusted", "warning", "waiver", "approval"}
CABINS = {"ECONOMY", "PREMIUM_ECONOMY", "BUSINESS", "FIRST"}
FLIGHT_KEYS = ("airline", "cabin_class", "fare_class", "price_inr", "fare_class_estimated", "is_live_price")
CABIN_WORDS = {"ECONOMY": "economy class", "PREMIUM_ECONOMY": "premium economy",
               "BUSINESS": "business class", "FIRST": "first class"}

POLICIES = {policy["id"]: policy for policy in SEED_DATA["corporate_policies"]}
WAIVERS = {waiver["id"]: waiver for waiver in SEED_DATA["waivers"]}
ROUTE_AIRLINES = {(route["origin"], route["destination"]): set(route["airlines"]) for route in SEED_DATA["routes"]}

# --- Naive baseline -------------------------------------------------------------------------------
# What a quick keyword/regex rule set (or a single "is this within policy?" prompt) would encode:
# a cabin tier by grade and one fare cap for everyone. It has no route, date, lead-time, fare-code,
# waiver, discount, preferred-carrier, approval-threshold or policy-lookup logic, so every check it
# does not implement is effectively a pass.
NAIVE_GLOBAL_CAP_INR = 150_000  # the Standard Travel Policy cap, applied to every grade
NAIVE_GRADE_PATTERN = re.compile(r"\b(?:grade|band|level)\s*(\d)", re.IGNORECASE)
NAIVE_PASSENGER_BANDS = {"Priya Sharma": 4, "Rajesh Kumar": 8, "Anita Singh": 3, "Vikram Nair": 9}
NAIVE_DESCRIPTION = (
    "Naive baseline (written for this comparison, not an earlier version of the app): the cabin is "
    "allowed by grade tier alone (Economy below Grade 6, Business from Grade 6, First at Grade 9) and "
    f"every fare is checked against one global INR {NAIVE_GLOBAL_CAP_INR:,} cap. It ignores the "
    "long-haul route rule, travel dates and lead time, fare codes, waivers and discounts, preferred "
    "airlines, approval thresholds and whether the policy record exists, so it only ever answers "
    "Compliant or Non-compliant. It stands in for a quick keyword/regex or single-prompt LLM check."
)


def load_cases(path: Path = CASES_PATH) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    problems = validate_cases(data)
    if problems:
        raise ValueError("Invalid policy cases:\n- " + "\n- ".join(problems))
    return data


def _travel_date(inputs: dict, today: date) -> str:
    if "travel_date_raw" in inputs:
        return inputs["travel_date_raw"]
    return (today + timedelta(days=inputs["days_ahead"])).isoformat()


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def waiver_applies(waiver: dict, origin: str, destination: str, travel_date: date, airlines: set) -> bool:
    """Seed-waiver eligibility as R13 in policy_cases.json describes it (used to validate the cases)."""
    if waiver.get("requires_code") or waiver.get("approval_required"):
        return False
    start, end = _parse_date(waiver.get("valid_from")), _parse_date(waiver.get("valid_until"))
    if (start and travel_date < start) or (end and travel_date > end):
        return False
    if waiver.get("origin_codes") and origin not in waiver["origin_codes"]:
        return False
    scope = waiver.get("applies_to", [])
    return (not scope or "all routes" in scope or f"{origin}-{destination}" in scope
            or any(f"all {airline} routes" in scope for airline in airlines))


def _airline_scoped(waiver: dict) -> bool:
    return any(re.fullmatch(r"all \S+ routes", item) for item in waiver.get("applies_to", []))


def validate_cases(data: dict) -> list[str]:
    """Structural and internal-consistency checks for the hand-labelled cases."""
    problems = []
    today = _parse_date(data.get("today"))
    if today is None:
        return ["'today' must be an ISO date"]
    cases = data.get("cases", [])
    if not cases:
        return ["no cases"]
    ids = [case.get("id") for case in cases]
    if len(set(ids)) != len(ids):
        problems.append("case ids are not unique")
    for case in cases:
        cid = case.get("id", "?")
        inputs, expected = case.get("inputs", {}), case.get("expected", {})
        if ("grade" in inputs) == ("prompt" in inputs):
            problems.append(f"{cid}: give exactly one of grade or prompt")
        if "grade" in inputs and inputs["grade"] not in range(1, 10):
            problems.append(f"{cid}: grade must be 1-9")
        if ("days_ahead" in inputs) == ("travel_date_raw" in inputs):
            problems.append(f"{cid}: give exactly one of days_ahead or travel_date_raw")
        if inputs.get("requested_cabin") not in CABINS | {None}:
            problems.append(f"{cid}: unknown requested_cabin")
        flight = inputs.get("flight", {})
        missing = [key for key in FLIGHT_KEYS if key not in flight]
        if missing:
            problems.append(f"{cid}: flight is missing {', '.join(missing)}")
            continue
        if flight["cabin_class"] not in CABINS:
            problems.append(f"{cid}: unknown flight cabin")
        if not isinstance(flight["price_inr"], int) or flight["price_inr"] <= 0:
            problems.append(f"{cid}: price_inr must be a positive integer")
        if expected.get("decision") not in DECISIONS:
            problems.append(f"{cid}: decision must be one of {', '.join(DECISIONS)}")
        checks = expected.get("checks", {})
        if not checks:
            problems.append(f"{cid}: no expected checks")
        for check_id, status in checks.items():
            if check_id not in CHECK_LABELS:
                problems.append(f"{cid}: unknown check '{check_id}'")
            if status not in CHECK_STATUSES:
                problems.append(f"{cid}: unknown status '{status}' for {check_id}")
        # R11: the labelled checks must imply the labelled decision.
        statuses = set(checks.values())
        implied = ("NON_COMPLIANT" if "fail" in statuses else
                   "APPROVAL_REQUIRED" if "approval" in statuses else "COMPLIANT")
        if expected.get("decision") in DECISIONS and implied != expected["decision"]:
            problems.append(f"{cid}: checks imply {implied} but decision is {expected['decision']}")
        # R13: the eligible waivers must match what the seed waivers allow on that date and route.
        listed = inputs.get("eligible_waivers", [])
        unknown = [waiver_id for waiver_id in listed if waiver_id not in WAIVERS]
        if unknown:
            problems.append(f"{cid}: unknown waivers {', '.join(unknown)}")
            continue
        travel = _parse_date(_travel_date(inputs, today))
        if travel is None:
            if listed:
                problems.append(f"{cid}: no waiver can be eligible for an invalid travel date")
            continue
        origin, destination = inputs["origin"], inputs["destination"]
        airlines = ROUTE_AIRLINES.get((origin, destination), set()) | {flight["airline"]}
        for waiver_id, waiver in WAIVERS.items():
            applies = waiver_applies(waiver, origin, destination, travel, airlines)
            if waiver_id in listed and not applies:
                problems.append(f"{cid}: {waiver_id} is not eligible for {origin}-{destination} on {travel}")
            if waiver_id not in listed and applies and not _airline_scoped(waiver):
                problems.append(f"{cid}: {waiver_id} applies to {origin}-{destination} on {travel} but is not listed")
    return problems


def case_prompt(inputs: dict) -> str:
    if "prompt" in inputs:
        return inputs["prompt"]
    text = f"Book a flight for a grade {inputs['grade']} employee from {inputs['origin']} to {inputs['destination']}"
    if inputs.get("requested_cabin"):
        text += f" in {CABIN_WORDS[inputs['requested_cabin']]}"
    return text


def evaluated_fare(flight: dict, waiver_ids: list[str]) -> int:
    """Pre-audit pricing from booking_agent.evaluate_offer (mirrored, not imported).

    evaluate_policy_checks receives the fare after any corporate discount. booking_agent applies the
    CORP-AI-ANNUAL discount to non-live Air India fares only; the percentage is read from seed data.
    """
    price = flight["price_inr"]
    if flight["is_live_price"]:
        return price
    for waiver_id in waiver_ids:
        waiver = WAIVERS[waiver_id]
        pct = waiver.get("discount_pct") or 0
        if pct and f"all {flight['airline']} routes" in waiver.get("applies_to", []):
            price = price * (100 - pct) // 100
    return price


def run_engine(case: dict, today: date) -> dict:
    inputs = case["inputs"]
    decision = resolve_booking_policy(case_prompt(inputs), {"airports": [inputs["origin"], inputs["destination"]]},
                                      inputs.get("passenger"))
    policy = copy.deepcopy(POLICIES[decision["policy_id"]]) if inputs.get("policy_available", True) else {}
    flight = {**inputs["flight"], "flight_number": f"{inputs['flight']['airline']}-EVAL",
              "origin": inputs["origin"], "destination": inputs["destination"],
              "price_inr": evaluated_fare(inputs["flight"], inputs["eligible_waivers"])}
    waivers = [copy.deepcopy(WAIVERS[waiver_id]) for waiver_id in inputs["eligible_waivers"]]
    result = evaluate_policy_checks(policy, decision, flight, _travel_date(inputs, today), waivers,
                                    today=today, policy_source="Seed policy (graph/seed_data.py)")
    return {"decision": result["policy_status"],
            "checks": {item["id"]: item["status"] for item in result["decision_trail"]}}


def run_naive_baseline(case: dict) -> dict:
    inputs = case["inputs"]
    match = NAIVE_GRADE_PATTERN.search(case_prompt(inputs))
    grade = int(match.group(1)) if match else NAIVE_PASSENGER_BANDS.get(inputs.get("passenger") or "", 5)
    allowed = {"ECONOMY"} | ({"BUSINESS"} if grade >= 6 else set()) | ({"FIRST"} if grade >= 9 else set())
    cabin_ok = inputs["flight"]["cabin_class"] in allowed
    price_ok = inputs["flight"]["price_inr"] <= NAIVE_GLOBAL_CAP_INR
    checks = {check_id: "pass" for check_id in CHECK_LABELS}
    checks["cabin"] = "pass" if cabin_ok else "fail"
    checks["price"] = "pass" if price_ok else "fail"
    return {"decision": "COMPLIANT" if cabin_ok and price_ok else "NON_COMPLIANT", "checks": checks}


def _score(cases: list[dict], predictions: list[dict]) -> dict:
    confusion = {expected: {got: 0 for got in DECISIONS} for expected in DECISIONS}
    per_check = {check_id: {"correct": 0, "total": 0} for check_id in CHECK_LABELS}
    mismatches = []
    decision_correct = unsafe_passes = missed_violations = false_blocks = 0
    for case, prediction in zip(cases, predictions):
        expected, got = case["expected"]["decision"], prediction["decision"]
        confusion[expected][got] += 1
        if expected == got:
            decision_correct += 1
        else:
            mismatches.append({"case": case["id"], "name": case["name"], "field": "decision",
                               "expected": expected, "got": got, "why": case["why"]})
        unsafe_passes += expected != "COMPLIANT" and got == "COMPLIANT"
        missed_violations += expected == "NON_COMPLIANT" and got != "NON_COMPLIANT"
        false_blocks += expected != "NON_COMPLIANT" and got == "NON_COMPLIANT"
        for check_id, status in case["expected"]["checks"].items():
            observed = prediction["checks"].get(check_id, "missing")
            per_check[check_id]["total"] += 1
            if observed == status:
                per_check[check_id]["correct"] += 1
            else:
                mismatches.append({"case": case["id"], "name": case["name"], "field": f"check:{check_id}",
                                   "expected": status, "got": observed, "why": case["why"]})
    total = len(cases)
    checks_correct = sum(item["correct"] for item in per_check.values())
    checks_total = sum(item["total"] for item in per_check.values())
    return {
        "decision_correct": decision_correct,
        "decision_accuracy": decision_correct / total,
        "decision_errors": total - decision_correct,
        "checks_correct": checks_correct,
        "checks_total": checks_total,
        "check_accuracy": checks_correct / checks_total,
        "check_errors": checks_total - checks_correct,
        "per_check": per_check,
        "unsafe_passes": unsafe_passes,
        "missed_violations": missed_violations,
        "false_blocks": false_blocks,
        "confusion": confusion,
        "mismatches": mismatches,
    }


def run_policy_eval(path: Path = CASES_PATH) -> dict:
    data = load_cases(path)
    today = date.fromisoformat(data["today"])
    cases = data["cases"]
    engine = [run_engine(case, today) for case in cases]
    baseline = [run_naive_baseline(case) for case in cases]
    label_counts = {decision: sum(case["expected"]["decision"] == decision for case in cases) for decision in DECISIONS}
    return {
        "today": data["today"],
        "n_cases": len(cases),
        "label_counts": label_counts,
        "engine": {"name": "Deterministic policy engine", **_score(cases, engine)},
        "baseline": {"name": "Naive baseline", "description": NAIVE_DESCRIPTION, **_score(cases, baseline)},
        "cases": [{"id": case["id"], "name": case["name"], "expected": case["expected"]["decision"],
                   "engine": got_engine["decision"], "baseline": got_baseline["decision"]}
                  for case, got_engine, got_baseline in zip(cases, engine, baseline)],
    }


def _ratio(correct: int, total: int) -> str:
    return f"{correct}/{total} ({100 * correct / total:.1f}%)" if total else "n/a"


def _status_label(field: str, value: str) -> str:
    return DECISION_LABELS.get(value, value) if field == "decision" else value


def to_markdown(result: dict) -> str:
    counts = result["label_counts"]
    engine, baseline = result["engine"], result["baseline"]
    lines = [
        f"{result['n_cases']} hand-labelled booking scenarios ({counts['COMPLIANT']} compliant, "
        f"{counts['APPROVAL_REQUIRED']} approval required, {counts['NON_COMPLIANT']} non-compliant), "
        f"evaluated offline against the seed policies CP-001 to CP-003 with a fixed date ({result['today']}). "
        "Labels come from the written rules (README, `corporate_policies_reference.txt`, seed policy values), "
        "not from engine output; the rules and cases are in `evals/policy_cases.json`.",
        "",
        "| System | Final decision correct | Decision errors | Check statuses correct | Unsafe passes | "
        "Missed violations | False blocks |",
        "|---|---|---|---|---|---|---|",
    ]
    for system, label in ((engine, "Deterministic engine (`resolve_booking_policy` + `evaluate_policy_checks`)"),
                          (baseline, "Naive baseline (grade tier + one fare cap)")):
        lines.append(f"| {label} | {_ratio(system['decision_correct'], result['n_cases'])} | "
                     f"{system['decision_errors']} | {_ratio(system['checks_correct'], system['checks_total'])} | "
                     f"{system['unsafe_passes']} | {system['missed_violations']} | {system['false_blocks']} |")
    lines += [
        "",
        "Unsafe pass = the system says Compliant (book with no approval) when the label needs approval or is "
        "a violation. Missed violation = the label is Non-compliant but the system did not block it. "
        "False block = the system says Non-compliant when the label does not.",
        "",
        baseline["description"],
        "",
        "### Per-check accuracy",
        "",
        "| Check | Labelled cases | Engine | Naive baseline |",
        "|---|---|---|---|",
    ]
    for check_id, label in CHECK_LABELS.items():
        e, b = engine["per_check"][check_id], baseline["per_check"][check_id]
        if e["total"]:
            lines.append(f"| {label} | {e['total']} | {_ratio(e['correct'], e['total'])} | "
                         f"{_ratio(b['correct'], b['total'])} |")
    lines += ["", "### Where the engine disagrees with the labels", ""]
    if engine["mismatches"]:
        lines += ["| Case | Field | Label | Engine | Written rule behind the label |", "|---|---|---|---|---|"]
        for item in engine["mismatches"]:
            field = "Final decision" if item["field"] == "decision" else CHECK_LABELS[item["field"].split(":", 1)[1]]
            lines.append(f"| {item['case']} `{item['name']}` | {field} | {_status_label(item['field'], item['expected'])} | "
                         f"{_status_label(item['field'], item['got'])} | {item['why']} |")
    else:
        lines.append("None: the engine matches every labelled decision and check.")
    lines += [
        "",
        "### Method",
        "",
        "- Each case runs through `resolve_booking_policy` (prompt text, or `grade N` text built from the case) and "
        "`evaluate_policy_checks` with the seed policy dict, the case's eligible waivers and a fixed `today`. "
        "No Neo4j, Chroma or network calls.",
        "- Eligible waivers per case are validated against the seed waiver dates, origins and routes before the run.",
        "- `evaluate_policy_checks` expects the fare after any corporate discount, so the harness applies "
        "`booking_agent`'s pre-audit step first: the seed CORP-AI-ANNUAL percentage off non-live Air India fares. "
        "That step is mirrored, not imported; `tests/test_policy_audit.py` covers the real one.",
        "- Only checks whose outcome the written rules determine are labelled (for example, lead time is not "
        "labelled for an invalid date).",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(to_markdown(run_policy_eval()))
