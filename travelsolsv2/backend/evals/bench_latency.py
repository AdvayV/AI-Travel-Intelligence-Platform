"""RAG + booking latency benchmark with per-stage timings.

Runs the real pipeline in-process: `retrieve_context` for policy questions and
`run_booking_agent` for booking prompts. Flight fares use the deterministic mock
provider so runs are comparable; Neo4j is used live when reachable (real network
round trips) and the mode is recorded with the results.

    .\\venv\\Scripts\\python.exe -m evals.bench_latency --label after --rounds 3
"""
import argparse
import json
import logging
import os
import platform
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("AGENT_MODE", "deterministic")
os.environ["FLIGHT_DATA_MODE"] = "mock"

from agent.timing import request_timer  # noqa: E402

RESULTS_DIR = Path(__file__).with_name("latency")


def _questions(limit: int) -> list[str]:
    from evals.eval_retrieval import load_cases
    return [case["question"] for case in load_cases()[:limit]]


def _booking_prompts() -> list[str]:
    day = lambda offset: (date.today() + timedelta(days=offset)).isoformat()
    return [
        f"Book a flight from Mumbai to Dubai on {day(30)} for Aryan Mehta",
        f"Grade 7 traveller needs BOM to LHR on {day(45)}",
        f"Find a flight from Delhi to Singapore on {day(25)}, grade 4",
        f"Grade 9 executive from Bangalore to New York on {day(60)}, first class",
        f"Book DEL to DXB for a grade 8 manager on {day(14)}",
        f"Hyderabad to Dubai on {day(21)} for grade 6",
    ]


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(q * (len(ordered) - 1))))
    return round(ordered[index], 1)


def _summarise(samples: list[dict]) -> dict:
    totals = [sample["total_ms"] for sample in samples]
    stage_values: dict[str, list[float]] = {}
    stage_calls: dict[str, list[int]] = {}
    for sample in samples:
        for name, entry in sample["stages"].items():
            stage_values.setdefault(name, []).append(entry["ms"])
            stage_calls.setdefault(name, []).append(entry["calls"])
    stages = {name: {"p50_ms": percentile(values, 0.5), "p95_ms": percentile(values, 0.95),
                     "calls_per_request": round(sum(stage_calls[name]) / len(samples), 2)}
              for name, values in sorted(stage_values.items())}
    return {"requests": len(samples), "p50_ms": percentile(totals, 0.5), "p95_ms": percentile(totals, 0.95),
            "mean_ms": round(sum(totals) / len(totals), 1) if totals else 0.0, "stages": stages}


WARMUP_QUESTION = "Give me an overview of the corporate travel policy."


def _cold_weather_cache():
    """Point the weather client at an empty cache so the next lookup goes to the network."""
    import tempfile
    import weather_client
    weather_client._DETAIL_CACHE.clear()
    weather_client.CACHE_DIR = Path(tempfile.mkdtemp(prefix="bench-weather-"))


def run_benchmark(rounds: int = 3, question_count: int = 12) -> dict:
    from agent.graph_rag import retrieve_context
    from agent.booking_agent import run_booking_agent
    from graph.neo4j_client import get_driver
    from vector.chroma_client import ChromaClient
    import weather_client

    questions, prompts = _questions(question_count), _booking_prompts()

    def timed_retrieval(question):
        with request_timer() as timer:
            retrieve_context(question)
        return timer.summary()

    # First request after startup (store open, driver connect); not one of the measured questions.
    cold = timed_retrieval(WARMUP_QUESTION)

    # New questions: each asked once, so nothing question-specific can be cached.
    retrieval_new = [timed_retrieval(question) for question in questions]
    # Repeated questions: the same questions asked again.
    retrieval_repeat = [timed_retrieval(question) for _ in range(max(1, rounds - 1)) for question in questions]

    # Booking with an empty weather cache: every request needs a fresh forecast (network).
    original_cache_dir = weather_client.CACHE_DIR
    booking_cold_weather = []
    for prompt in prompts:
        _cold_weather_cache()
        booking_cold_weather.append(run_booking_agent(prompt)["timings"])
    weather_client.CACHE_DIR = original_cache_dir
    # Booking with a warm weather cache (forecast fetched within the 30-minute TTL).
    booking_warm = [run_booking_agent(prompt)["timings"] for _ in range(rounds) for prompt in prompts]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": {"graph_mode": "live Neo4j" if get_driver() is not None else "mock graph (Neo4j unreachable)",
                        "vector_store": ChromaClient().status()["storage_mode"],
                        "flight_data": "mock provider", "agent_mode": os.environ["AGENT_MODE"],
                        "python": platform.python_version(), "machine": platform.processor() or platform.machine(),
                        "rounds": rounds},
        "cold_first_request": cold,
        "retrieval_new": _summarise(retrieval_new),
        "retrieval_repeat": _summarise(retrieval_repeat),
        "booking_cold_weather": _summarise(booking_cold_weather),
        "booking_warm": _summarise(booking_warm),
    }


def save(result: dict, label: str) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{label}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return path


def load(label: str) -> dict | None:
    path = RESULTS_DIR / f"{label}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


KINDS = {
    "retrieval_new": "Policy question, first time asked",
    "retrieval_repeat": "Policy question, asked again",
    "booking_cold_weather": "Booking, weather not cached (network)",
    "booking_warm": "Booking, weather cached (< 30 min)",
}


def to_markdown(result: dict, top: int = 6) -> str:
    env = result["environment"]
    lines = [f"Environment: {env['graph_mode']}, {env['vector_store']} Chroma, {env['flight_data']}, "
             f"{env['agent_mode']} agent, generated {result['generated_at']}.", "",
             f"First request after startup: **{result['cold_first_request']['total_ms']:.0f} ms**", "",
             "| Request type | Requests | p50 | p95 |", "|---|---|---|---|"]
    for kind, label in KINDS.items():
        data = result[kind]
        lines.append(f"| {label} | {data['requests']} | {data['p50_ms']:.0f} ms | {data['p95_ms']:.0f} ms |")
    for kind in ("retrieval_new", "booking_cold_weather"):
        stages = sorted(result[kind]["stages"].items(), key=lambda item: -item[1]["p50_ms"])[:top]
        lines += ["", f"Slowest stages, {KINDS[kind].lower()} (p50 per request; nested stages are included in their parents):", "",
                  "| Stage | p50 | p95 | Calls / request |", "|---|---|---|---|"]
        lines += [f"| `{name}` | {entry['p50_ms']:.1f} ms | {entry['p95_ms']:.1f} ms | {entry['calls_per_request']} |"
                  for name, entry in stages]
    return "\n".join(lines)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", default="latest", help="results file name, e.g. before / after")
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    from evals.eval_retrieval import ensure_index
    from vector.chroma_client import ChromaClient
    ensure_index(ChromaClient())
    outcome = run_benchmark(rounds=args.rounds)
    print(to_markdown(outcome))
    print(f"\nSaved {save(outcome, args.label)}")
