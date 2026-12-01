import json
import tempfile
import unittest
from pathlib import Path

from collectors.reconcile_player_appearances import (
    _resolve_num_entrants,
    apply_supermajor_fallback,
    load_supermajor_fallbacks,
)


class ReconcileEntrantCountTests(unittest.TestCase):
    def test_prefers_event_num_entrants(self):
        self.assertEqual(_resolve_num_entrants(170, 168, 170), 170)

    def test_uses_connection_total_when_event_count_is_missing(self):
        self.assertEqual(_resolve_num_entrants(None, 168, 170), 168)

    def test_counts_all_paginated_nodes_as_last_resort(self):
        self.assertEqual(_resolve_num_entrants(None, None, 170), 170)

    def test_returns_none_when_no_count_can_be_established(self):
        self.assertIsNone(_resolve_num_entrants(None, None, 0))


class SupermajorFallbackTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "schema_version": 1,
            "source": "supermajor",
            "startgg_player_id": "6122",
            "supermajor_player_id": "S6122",
            "events": [{
                "startgg_event_id": "1695084",
                "supermajor_event_id": "S1695084",
                "event": {"event_id": "S1695084", "num_entrants": 170},
                "player": {
                    "player_id": "S6122",
                    "event_id": "S1695084",
                    "placement": 97,
                },
            }],
        }

    def _write_payload(self, payload):
        temporary = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False)
        with temporary:
            json.dump(payload, temporary)
        self.addCleanup(Path(temporary.name).unlink, missing_ok=True)
        return temporary.name

    def test_loads_verified_player_and_event_fallback(self):
        result = load_supermajor_fallbacks(self._write_payload(self.payload), "S6122")
        self.assertEqual(result["1695084"]["placement"], 97)
        self.assertEqual(result["1695084"]["numEntrants"], 170)

    def test_rejects_wrong_player_identity(self):
        payload = json.loads(json.dumps(self.payload))
        payload["events"][0]["player"]["player_id"] = "S999"
        with self.assertRaisesRegex(RuntimeError, "autre joueur"):
            load_supermajor_fallbacks(self._write_payload(payload), "S6122")

    def test_rejects_inconsistent_event_identity(self):
        payload = json.loads(json.dumps(self.payload))
        payload["events"][0]["event"]["event_id"] = "S999"
        with self.assertRaisesRegex(RuntimeError, "incohérent"):
            load_supermajor_fallbacks(self._write_payload(payload), "S6122")

    def test_fills_only_missing_values_and_records_provenance(self):
        original = {"placement": None, "numEntrants": 170}
        fallback = {
            "placement": 97,
            "numEntrants": 160,
            "supermajor_event_id": "S1695084",
        }
        result = apply_supermajor_fallback(original, fallback)
        self.assertEqual(result["placement"], 97)
        self.assertEqual(result["numEntrants"], 170)
        self.assertEqual(result["placement_source"], "supermajor")
        self.assertEqual(result["numEntrants_source"], "startgg")
        self.assertEqual(result["supermajor_event_id"], "S1695084")
        self.assertIsNone(original["placement"])


if __name__ == "__main__":
    unittest.main()
