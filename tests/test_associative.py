import os
import unittest
from unittest.mock import patch

from evergost.associative import associative_recall, lexical_vector
from evergost.learning import research_memory
from evergost.memory import Store
from evergost.transfer import approve_transfer, transferable_methods


class AssociativeTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def test_hash_vector_deterministic(self):
        self.assertEqual(lexical_vector("calibration"), lexical_vector("calibration"))
        self.assertAlmostEqual(sum(x*x for x in lexical_vector("calibration")), 1.0)

    def test_semantic_encoder_contract_scope_and_forget(self):
        wanted = self.store.add_memory("temperature", "fixture:a", scope="project:a")
        self.store.add_memory("private other project", "fixture:b", scope="project:b")
        self.store.add_memory("archived text", "fixture:c", kind="archived", scope="project:a")

        def encoder(texts):
            self.assertNotIn("private other project", texts)
            self.assertNotIn("archived text", texts)
            return [[1.0, 0.0] for _ in texts]

        rows = associative_recall(self.store, "heat", "project:a", encoder=encoder)
        self.assertEqual([x["id"] for x in rows], [wanted])
        self.assertEqual(rows[0]["retrieval"]["mode"], "local_embedding")
        self.assertEqual(rows[0]["retrieval"]["reason"], "vector")
        self.store.forget_memory(wanted)
        self.assertEqual(associative_recall(self.store, "heat", "project:a", encoder=encoder), [])

    def test_one_hop_association(self):
        a = self.store.add_memory("first mechanism", "fixture:a")
        b = self.store.add_memory("related observation", "fixture:b")
        def encoder(texts):
            table = {"query": [1, 0, 0], "first mechanism": [0.8, 0.6, 0],
                     "related observation": [0.25, 0.968, 0]}
            return [table[t] for t in texts]
        rows = associative_recall(self.store, "query", encoder=encoder, limit=2)
        self.assertEqual([x["id"] for x in rows], [a, b])
        self.assertEqual(rows[1]["retrieval"]["via_memory_id"], a)

    def test_invalid_embedding_rejected(self):
        self.store.add_memory("fixture", "fixture:a")
        with self.assertRaises(ValueError):
            associative_recall(self.store, "fixture", encoder=lambda xs: [[float("nan")]] * len(xs))
        with patch.dict(os.environ, {"EVERGOST_EMBEDDING_MODEL": "/nonexistent/evergost-test-model"}):
            with self.assertRaises(ValueError):
                associative_recall(self.store, "fixture")

    def test_explicit_transfer_does_not_expose_raw_other_project(self):
        private = self.store.add_memory("calibration private observation", "fixture:private", scope="project:a")
        entry = approve_transfer(self.store, scope="project:a", method="Measure baseline",
                                 applicability="Comparable experiments", limitations="Same protocol",
                                 tags=["calibration"], source="fixture:approved")
        self.assertEqual(transferable_methods(self.store, "unrelated", "project:b"), [])
        self.assertEqual(transferable_methods(self.store, "calibration", "global"), [])
        rows = research_memory(self.store, "calibration", "project:b")
        self.assertEqual([r["id"] for r in rows], [entry["id"]])
        self.assertNotIn(private, [r["id"] for r in rows])
        self.assertEqual(rows[0]["transfer"]["status"], "analogy_to_validate")
        self.store.forget_memory(entry["id"])
        self.assertEqual(transferable_methods(self.store, "calibration", "project:b"), [])
