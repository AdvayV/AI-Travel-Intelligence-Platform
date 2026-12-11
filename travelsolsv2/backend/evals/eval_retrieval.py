"""Retrieval quality eval: dense-only vs BM25-only vs hybrid (RRF).

Runs the production ranking code (`agent.hybrid_retrieval.retrieve_documents`)
against the local Chroma index with hand-labelled questions from
`retrieval_cases.json`. Fully offline: local MiniLM embeddings, no Neo4j, no LLM.

    .\\venv\\Scripts\\python.exe -m evals.eval_retrieval
"""
import json
import logging
import os
from pathlib import Path

os.environ.setdefault("AGENT_MODE", "deterministic")  # never call a hosted LLM for entity parsing

from agent.graph_rag import detect_entities
from agent.hybrid_retrieval import RETRIEVAL_MODES, retrieve_documents
from vector.chroma_client import ChromaClient

CASES_PATH = Path(__file__).with_name("retrieval_cases.json")
PDF_PATH = Path(__file__).resolve().parents[3] / "corporate_travel_policy.pdf"
CUTOFFS = (1, 3, 6)


def load_cases() -> list[dict]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]


def ensure_index(client: ChromaClient) -> dict:
    """Seed the same collections the API seeds at startup, without touching Neo4j."""
    from unittest.mock import patch
    from vector import chroma_client, document_loader
    with patch.object(document_loader, "ChromaClient", return_value=client), \
         patch.object(chroma_client, "ChromaClient", return_value=client):
        document_loader.load_documents()
        if not client.get_documents("policy_documents") and PDF_PATH.exists():
            from graph.pdf_ingestor import _index_to_chroma, chunk_text, extract_text_from_pdf
            chunks = chunk_text(extract_text_from_pdf(str(PDF_PATH)), chunk_size=600, overlap=100)
            _index_to_chroma(PDF_PATH.stem, chunks)
    return client.status()


def fresh_index() -> tuple[ChromaClient, dict]:
    """Build a new vector index from the source documents in a temporary folder.

    The API re-seeds its own store on every startup, and repeated upserts into an
    approximate (HNSW) index shift near-tie rankings between runs. Building a fresh
    index each time keeps the eval reproducible and leaves the app's store untouched."""
    import tempfile
    client = object.__new__(ChromaClient)
    client._initialized = False
    client.__init__(path=tempfile.mkdtemp(prefix="retrieval-eval-"))
    return client, ensure_index(client)


def _key(chunk: dict) -> str:
    return f"{chunk['collection']}:{chunk['id']}"


def run_retrieval_eval(modes=RETRIEVAL_MODES) -> dict:
    client, status = fresh_index()
    cases = load_cases()
    results = {}
    for mode in modes:
        per_case = []
        for case in cases:
            chunks, _ = retrieve_documents(case["question"], client, detect_entities(case["question"]), mode=mode)
            ranked = [_key(chunk) for chunk in chunks]
            relevant = set(case["relevant"])
            first = next((rank for rank, key in enumerate(ranked, 1) if key in relevant), None)
            per_case.append({"id": case["id"], "style": case["style"], "first_relevant_rank": first,
                             "top": ranked[:3]})
        total = len(per_case)
        summary = {f"hit@{k}": sum(1 for row in per_case if row["first_relevant_rank"] and row["first_relevant_rank"] <= k) / total
                   for k in CUTOFFS}
        summary["mrr"] = sum(1 / row["first_relevant_rank"] for row in per_case if row["first_relevant_rank"]) / total
        summary["misses"] = [row["id"] for row in per_case if not row["first_relevant_rank"]]
        for style in ("paraphrase", "keyword"):
            rows = [row for row in per_case if row["style"] == style]
            summary[f"hit@3_{style}"] = (sum(1 for row in rows if row["first_relevant_rank"] and row["first_relevant_rank"] <= 3)
                                         / len(rows)) if rows else None
        results[mode] = {"summary": summary, "cases": per_case}
    return {"case_count": len(cases), "vector_store": status, "modes": results}


def to_markdown(result: dict) -> str:
    store = result["vector_store"]
    lines = [
        f"Questions: {result['case_count']} hand-labelled "
        f"({sum(1 for c in load_cases() if c['style'] == 'paraphrase')} paraphrased, "
        f"{sum(1 for c in load_cases() if c['style'] == 'keyword')} keyword). "
        f"Vector store: {store['storage_mode']} ({store['embedding_model'] or 'lexical fallback only'}).",
        "",
        "| Method | Hit@1 | Hit@3 | Hit@6 | MRR | Hit@3 paraphrased | Hit@3 keyword | Missed (not in top 6) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    labels = {"dense": "Dense only (MiniLM)", "bm25": "BM25 only", "hybrid": "Hybrid RRF (production)"}
    for mode, data in result["modes"].items():
        s = data["summary"]
        lines.append(
            f"| {labels.get(mode, mode)} | {s['hit@1']:.0%} | {s['hit@3']:.0%} | {s['hit@6']:.0%} | {s['mrr']:.2f} | "
            f"{s['hit@3_paraphrase']:.0%} | {s['hit@3_keyword']:.0%} | {', '.join(s['misses']) or 'none'} |")
    lines += ["", "Hit@k = share of questions with at least one correct source in the top k excerpts. "
              "MRR = mean of 1 / rank of the first correct source (0 when missed)."]
    return "\n".join(lines)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    print(to_markdown(run_retrieval_eval()))
