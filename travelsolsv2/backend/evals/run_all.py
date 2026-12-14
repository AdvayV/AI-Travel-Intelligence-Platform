"""Regenerate evals/RESULTS.md from the eval scripts. Every number in RESULTS.md comes from here.

    .\\venv\\Scripts\\python.exe -m evals.run_all            # evals + saved latency runs
    .\\venv\\Scripts\\python.exe -m evals.run_all --bench    # also re-run the "after" benchmark
"""
import argparse
import importlib.util
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("AGENT_MODE", "deterministic")

from evals import bench_latency, eval_retrieval  # noqa: E402

RESULTS_PATH = Path(__file__).with_name("RESULTS.md")


def _speedup(before: float, after: float) -> str:
    if not after:
        return "n/a"
    return f"{before / after:.1f}x faster" if before >= after else f"{after / before:.1f}x slower"


def latency_comparison(before: dict, after: dict) -> str:
    lines = ["| Request type | Before p50 | After p50 | Before p95 | After p95 | p50 change |",
             "|---|---|---|---|---|---|"]
    for kind, label in bench_latency.KINDS.items():
        if kind not in before or kind not in after:
            continue
        b, a = before[kind], after[kind]
        lines.append(f"| {label} | {b['p50_ms']:.0f} ms | {a['p50_ms']:.0f} ms | {b['p95_ms']:.0f} ms | "
                     f"{a['p95_ms']:.0f} ms | {_speedup(b['p50_ms'], a['p50_ms'])} |")

    def stage(result, kind, name):
        return result[kind]["stages"].get(name, {"p50_ms": 0.0, "calls_per_request": 0})

    rows = [
        ("Query embedding + vector search (4 collections)", "retrieval_new", "retrieval.documents.vector_search"),
        ("Reading collections for BM25", "retrieval_new", "retrieval.documents.corpus_load"),
        ("BM25 scoring", "retrieval_new", "retrieval.documents.bm25"),
        ("Weather lookup in booking trace", "booking_cold_weather", "booking.trace.weather"),
        ("Weather lookup in flight evaluation", "booking_cold_weather", "booking.weather"),
    ]
    lines += ["", "Where the time went (p50 per request):", "",
              "| Stage | Before | After |", "|---|---|---|"]
    for label, kind, name in rows:
        b, a = stage(before, kind, name), stage(after, kind, name)
        lines.append(f"| {label} | {b['p50_ms']:.1f} ms | {a['p50_ms']:.1f} ms |")
    env = after["environment"]
    lines += ["", f"Both runs: same benchmark script, {env['graph_mode']}, {env['flight_data']}, "
              f"{env['agent_mode']} agent, Python {env['python']}. Before = commit e912d7f (timings only, no fixes). "
              f"After generated {after['generated_at']}."]
    return "\n".join(lines)


def build(rerun_bench: bool = False) -> str:
    sections =[f"# Evaluation results\n\nGenerated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by "
                "`python -m evals.run_all` (from `travelsolsv2/backend`). Do not edit by hand."]

    if importlib.util.find_spec("evals.eval_policy"):
        from evals import eval_policy
        sections.append("## Policy decisions: engine vs naive baseline\n\n" + eval_policy.to_markdown(eval_policy.run_policy_eval()))
    else:
        sections.append("## Policy decisions\n\nNot generated yet: `evals/eval_policy.py` is missing.")

    sections.append("## Retrieval quality: dense vs BM25 vs hybrid\n\n"
                    + eval_retrieval.to_markdown(eval_retrieval.run_retrieval_eval()))

    from evals import eval_surge
    sections.append("## Surge simulator: demand forecast backtest\n\n" + eval_surge.to_markdown(eval_surge.run_surge_eval()))

    from evals import eval_finetune
    finetune = eval_finetune.load()
    if finetune:
        sections.append("## Surge simulator: fine-tuned vs pretrained Chronos-2\n\n" + eval_finetune.to_markdown(finetune))

    if rerun_bench:
        bench_latency.save(bench_latency.run_benchmark(), "after")
    before, after = bench_latency.load("before"), bench_latency.load("after")
    if before and after:
        sections.append("## RAG and booking latency: before vs after\n\n" + latency_comparison(before, after)
                        + "\n\n### After: full stage breakdown\n\n" + bench_latency.to_markdown(after))
    else:
        sections.append("## Latency\n\nRun `python -m evals.bench_latency --label after` first.")
    return "\n\n".join(sections) + "\n"


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bench", action="store_true", help="re-run the after benchmark (about a minute, needs network)")
    args = parser.parse_args()
    RESULTS_PATH.write_text(build(args.bench), encoding="utf-8")
    print(f"Wrote {RESULTS_PATH}")
