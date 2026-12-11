import unittest

import ever_gost
import feedback
from evergost.legacy import migrate
from evergost.memory import Store


class MigrationTests(unittest.TestCase):
    def test_explicit_migration_preserves_data_and_never_promotes_old_scores(self):
        with Store(":memory:") as store:
            store.db.execute("CREATE TABLE memory (id INTEGER PRIMARY KEY, context TEXT, decision TEXT, source TEXT)")
            store.db.execute("CREATE TABLE feedback (id INTEGER PRIMARY KEY, rule TEXT, context TEXT, correction TEXT, accepted INTEGER, source TEXT)")
            store.db.execute("INSERT INTO memory VALUES(1,'measurement','verify target','fixture')")
            store.db.execute("INSERT INTO feedback VALUES(1,'verify_evidence','measurement','verify',1,'fixture')")
            store.db.commit()
            first = migrate(store)
            self.assertEqual(first["memories_added"], 1)
            self.assertEqual(first["observations_added"], 1)
            self.assertEqual(store.active_preferences(), [])
            self.assertEqual(len(store.recall("target")), 1)
            self.assertEqual(migrate(store)["observations_added"], 0)
            self.assertEqual(store.db.execute("SELECT COUNT(*) FROM memory").fetchone()[0], 1)

    def test_invalid_legacy_rows_fail_before_import(self):
        with Store(":memory:") as store:
            store.db.execute("CREATE TABLE memory (id INTEGER PRIMARY KEY, context TEXT, decision TEXT, source TEXT)")
            store.db.execute("INSERT INTO memory VALUES(1,'valid','valid','fixture')")
            store.db.execute("INSERT INTO memory VALUES(2,'invalid',NULL,'fixture')")
            store.db.commit()
            with self.assertRaises(ValueError):
                migrate(store)
            self.assertEqual(store.recall("valid"), [])
