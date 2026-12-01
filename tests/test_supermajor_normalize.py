import unittest

from collectors.supermajor_normalize import normalize_payload


class SupermajorNormalizeTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "schema_version": 1,
            "source": "supermajor",
            "startgg_player_id": "2168458",
            "supermajor_player_id": "S2168458",
            "events": [{
                "startgg_event_id": "1725265",
                "supermajor_event_id": "S1725265",
                "tournament_startgg": "La Joute #147",
                "event_startgg": "ultimate single",
                "event": {"event_id": "S1725265", "num_entrants": 14},
                "player": {
                    "player_id": "S2168458",
                    "placement": 7,
                    "characters": ["A1339"],
                },
                "matches": [{
                    "match_id": "S3482758_A",
                    "upset_factor": 2,
                    "p1_info": {"characters": ["A1339"]},
                }],
                "match_count": 1,
            }],
        }

    def test_normalizes_to_legacy_event_list_and_preserves_scoring_data(self):
        result = normalize_payload(self.payload)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["event"]["num_entrants"], 14)
        self.assertEqual(result[0]["player"]["characters"], ["A1339"])
        self.assertEqual(result[0]["matches"][0]["upset_factor"], 2)
        self.assertEqual(result[0]["matches"][0]["p1_info"]["characters"], ["A1339"])
        self.assertEqual(result[0]["match_count"], 1)

    def test_rejects_mismatched_player_identity(self):
        self.payload["events"][0]["player"]["player_id"] = "S999"
        with self.assertRaisesRegex(ValueError, "unexpected Supermajor player"):
            normalize_payload(self.payload)

    def test_rejects_mismatched_event_identity(self):
        self.payload["events"][0]["event"]["event_id"] = "S999"
        with self.assertRaisesRegex(ValueError, "unexpected Supermajor event"):
            normalize_payload(self.payload)

    def test_rejects_match_count_mismatch(self):
        self.payload["events"][0]["match_count"] = 2
        with self.assertRaisesRegex(ValueError, "match_count mismatch"):
            normalize_payload(self.payload)

    def test_rejects_duplicate_event_ids(self):
        self.payload["events"].append(dict(self.payload["events"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate Start.gg event ID"):
            normalize_payload(self.payload)


if __name__ == "__main__":
    unittest.main()
