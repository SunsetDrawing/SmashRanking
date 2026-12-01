import unittest

from collectors.reconcile_player_appearances import _resolve_num_entrants


class ReconcileEntrantCountTests(unittest.TestCase):
    def test_prefers_event_num_entrants(self):
        self.assertEqual(_resolve_num_entrants(170, 168, 170), 170)

    def test_uses_connection_total_when_event_count_is_missing(self):
        self.assertEqual(_resolve_num_entrants(None, 168, 170), 168)

    def test_counts_all_paginated_nodes_as_last_resort(self):
        self.assertEqual(_resolve_num_entrants(None, None, 170), 170)

    def test_returns_none_when_no_count_can_be_established(self):
        self.assertIsNone(_resolve_num_entrants(None, None, 0))


if __name__ == "__main__":
    unittest.main()
