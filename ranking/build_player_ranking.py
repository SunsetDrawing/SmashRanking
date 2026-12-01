"""Build an isolated ranking for one configured player profile."""

from __future__ import annotations

import argparse

from config.players import get_player
from config.paths import get_player_paths
from config.settings import RANKING_YEAR
from ranking.build_ranking import build_ranking


def build_player_ranking(
    player_tag: str,
    year: int | None = None,
    rank_profile_name: str | None = None,
):
    """Calculate and export one player's ranking from their own archives."""
    if year is None:
        year = RANKING_YEAR

    player = get_player(player_tag)
    paths = get_player_paths(player.tag, year)

    return build_ranking(
        startgg_file=paths.event_entrants,
        supermajor_file=paths.supermajor,
        ranking_json_file=paths.ranking_json,
        ranking_csv_file=paths.ranking_csv,
        rank_profile_name=rank_profile_name,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", required=True, help="Configured player tag.")
    parser.add_argument("--year", type=int, default=RANKING_YEAR)
    parser.add_argument(
        "--rank-profile",
        help="Scoring profile from config/rank_profiles.json.",
    )
    args = parser.parse_args()

    build_player_ranking(args.player, args.year, args.rank_profile)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
