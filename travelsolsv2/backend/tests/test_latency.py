"""Guards for the RAG latency fixes: work that was repeated per request must stay
cached, caches must be cleared on writes, and the parallel fan-out must keep a
deterministic, failure-tolerant result."""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AGENT_MODE", "deterministic")

from agent import graph_rag  # noqa: E402
from agent import tools  # noqa: E402
from agent.hybrid_retrieval import bm25_scores, tokenize  # noqa: E402
from agent.timing import request_timer, stage, submit  # noqa: E402
from vector.chroma_client import ChromaClient  # noqa: E402

NETWORK_GUARD = patch("httpx.Client.request", side_effect=AssertionError("Unexpected external HTTP request"))


def setUpModule():
    NETWORK_GUARD.start()


def tearDownModule():
    NETWORK_GUARD.stop()


def memory_client():
    client = object.__new__(ChromaClient)
    client._initialized = False
    with patch("vector.chroma_client.CHROMA_AVAILABLE", False):
        client.__init__()
    return client


def semantic_collection(document="policy text"):
    collection = MagicMock()
    collection.count.return_value = 1
    collection.metadata = {"hnsw:space": "cosine"}
    collection.query.return_value = {"ids": [["one"]], "documents": [[document]],
                                     "metadatas": [[{}]], "distances": [[0.2]]}
    collection.get.return_value = {"ids": ["one"], "documents": [document], "metadatas": [{}]}
    return collection


class VectorCacheTests(unittest.TestCase):
    def setUp(self):
        self.client = memory_client()
        self.client.use_mock = False
        self.embedding_fn = MagicMock(side_effect=lambda texts: [[0.1, 0.2, 0.3] for _ in texts])
        self.client.embedding_fn = self.embedding_fn

    def test_query_is_embedded_once_across_collections(self):
        collection = semantic_collection()
        with patch.object(self.client, "get_or_create_collection", return_value=collection):
            for name in ("fare_rules", "corporate_policies", "irops_history", "policy_documents"):
                self.client.query(name, "refund rules", 8)
        self.assertEqual(self.embedding_fn.call_count, 1)
        self.assertEqual(collection.query.call_count, 4)
        self.assertIn("query_embeddings", collection.query.call_args.kwargs)
        self.assertNotIn("query_texts", collection.query.call_args.kwargs)

    def test_documents_are_cached_until_a_write(self):
        collection = semantic_collection()
        with patch.object(self.client, "get_or_create_collection", return_value=collection):
            self.client.get_documents("policy_documents")
            self.client.get_documents("policy_documents")
            self.assertEqual(collection.get.call_count, 1)
            self.client.add_documents("policy_documents", ["new text"], ["two"], [{}])
            self.client.get_documents("policy_documents")
        self.assertEqual(collection.get.call_count, 2)

    def test_cached_documents_cannot_be_mutated_by_callers(self):
        collection = semantic_collection("original")
        with patch.object(self.client, "get_or_create_collection", return_value=collection):
            self.client.get_documents("policy_documents")[0]["document"] = "changed"
            self.assertEqual(self.client.get_documents("policy_documents")[0]["document"], "original")


class Bm25CacheTests(unittest.TestCase):
    def test_cached_tokenisation_keeps_original_scores(self):
        documents = ["Fare class Y refund 75 percent", "Fare class Q is non-refundable", "Grade 9 may use First"]
        query = "refund for fare class Y"
        expected = []
        tokens = [tokenize(document) for document in documents]
        import math
        from collections import Counter
        frequencies = [Counter(terms) for terms in tokens]
        average = sum(map(len, tokens)) / len(tokens)
        for index, frequency in enumerate(frequencies):
            score = 0.0
            for term in set(tokenize(query)):
                containing = sum(term in item for item in frequencies)
                idf = math.log(1 + (len(tokens) - containing + 0.5) / (containing + 0.5))
                count = frequency[term]
                score += idf * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * len(tokens[index]) / average))
            expected.append(score)
        for _ in range(2):  # second call is served from the tokenisation cache
            for got, want in zip(bm25_scores(query, documents), expected):
                self.assertAlmostEqual(got, want)


class WeatherToolTests(unittest.TestCase):
    def test_weather_tool_uses_shared_cached_feed(self):
        days = [{"weather_code": 1, "temp_max_c": 26.0}] * 14
        with patch.object(tools, "get_weather_detail", return_value={"days": days}) as feed:
            report = tools.get_weather_risk_tool("DXB")
        feed.assert_called_once_with("DXB")
        self.assertIn("LOW weather risk", report)
        self.assertIn("26.0°C", report)

    def test_weather_tool_reports_unavailable_feed(self):
        with patch.object(tools, "get_weather_detail", return_value={"days": []}):
            self.assertIn("Assuming MODERATE risk", tools.get_weather_risk_tool("DXB"))


class ParallelRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.client = memory_client()
        self.client.add_documents("policy_documents", ["CP-003 allows First Class for Grade 9."], ["policy-chunk-0000"],
                                  [{"source": "policy", "chunk_index": 0, "page": 3}])

    def test_graph_lookups_run_concurrently(self):
        active, peak, lock = [0], [0], threading.Lock()

        def slow_lookup(*args, **kwargs):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            with lock:
                active[0] -= 1
            return []

        policy = {"name": "Executive", "allowed_cabins": ["FIRST"]}
        with patch.object(graph_rag, "get_driver", return_value=object()), \
             patch.object(graph_rag, "ChromaClient", return_value=self.client), \
             patch.object(graph_rag, "run_query", side_effect=slow_lookup), \
             patch.object(graph_rag, "get_corporate_policy", side_effect=lambda *a, **k: (time.sleep(0.05), policy)[1]), \
             patch.object(graph_rag, "get_route_info", side_effect=lambda *a, **k: (time.sleep(0.05), {})[1]):
            graph_rag.retrieve_context("Grade 9 Aryan Mehta BOM to LHR on AI fare class J CP-003")
        self.assertGreater(peak[0], 1)

    def test_failed_lookup_keeps_other_evidence_in_fixed_order(self):
        policy = {"name": "Executive Grade Policy", "allowed_cabins": ["ECONOMY", "BUSINESS", "FIRST"]}
        with patch.object(graph_rag, "get_driver", return_value=object()), \
             patch.object(graph_rag, "ChromaClient", return_value=self.client), \
             patch.object(graph_rag, "run_query", side_effect=RuntimeError("offline")), \
             patch.object(graph_rag, "get_corporate_policy", return_value=policy):
            first = graph_rag.retrieve_context("What does CP-003 allow for grade 9?")
            second = graph_rag.retrieve_context("What does CP-003 allow for grade 9?")
        kinds = [source["kind"] for source in first["graph_sources"]]
        self.assertIn("corporate_policy", kinds)
        self.assertEqual(first["graph_facts"], second["graph_facts"])
        self.assertEqual([source["citation"] for source in first["graph_sources"]],
                         [f"G{index}" for index in range(1, len(kinds) + 1)])
        self.assertTrue(first["semantic_chunks"])


class BookingToolTests(unittest.TestCase):
    def test_trace_tools_overlap_and_keep_step_order(self):
        from agent import booking_agent

        def slow(output):
            return lambda argument: (time.sleep(0.1), output)[1]

        context = {"entities": {"airports": ["BOM", "DXB"], "passengers": ["Aryan Mehta"], "employee_grade": 5},
                   "graph_sources": [], "semantic_chunks": [], "retrieval": {"warnings": []}}
        started = time.perf_counter()
        with patch.object(tools, "check_active_waivers_tool", side_effect=slow("waivers")), \
             patch.object(tools, "get_weather_risk_tool", side_effect=slow("weather")), \
             patch.object(tools, "search_flights_tool", side_effect=slow("flights")), \
             patch.object(booking_agent, "evaluate_flight_options", return_value=[]), \
             patch("graph.neo4j_client.get_active_waivers", return_value=[]), \
             patch("surge.service.surge_multiplier", return_value=None):
            result = booking_agent.run_mock_agent("Book BOM to DXB for grade 5", context)
        elapsed = time.perf_counter() - started
        self.assertEqual([step["tool_output"] for step in result["steps"][:3]], ["waivers", "weather", "flights"])
        self.assertLess(elapsed, 0.25)  # three 0.1 s tools run together, not one after another


class TimingTests(unittest.TestCase):
    def test_stage_times_follow_work_into_worker_threads(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool, request_timer() as timer:
            def work():
                with stage("worker"):
                    time.sleep(0.01)
            for future in [submit(pool, work), submit(pool, work)]:
                future.result()
        summary = timer.summary()
        self.assertEqual(summary["stages"]["worker"]["calls"], 2)
        self.assertGreaterEqual(summary["stages"]["worker"]["ms"], 15)

    def test_stage_outside_request_is_a_no_op(self):
        with stage("unused"):
            pass


if __name__ == "__main__":
    unittest.main()
