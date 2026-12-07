
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from config.settings import DATA_DIR


@dataclass(frozen=True)
class PlayerPaths:
    """Ensemble des chemins propres à un joueur et une année."""

    player_tag: str
    year: int

    root: Path
    raw: Path
    processed: Path
    exports: Path

    event_entrants: Path
    event_entrants_candidate: Path
    archive_manifest: Path
    archive_manifest_candidate: Path
    event_sets: Path
    standings: Path

    results: Path
    results_errors: Path

    supermajor: Path
    supermajor_errors: Path

    ranking_json: Path
    ranking_csv: Path

    def create_directories(self):
        """Crée les dossiers nécessaires sans toucher aux fichiers."""

        for directory in (
            self.raw,
            self.processed,
            self.exports,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def get_player_paths(player_tag: str, year: int) -> PlayerPaths:
    """
    Construit les chemins de stockage d'un joueur.

    Chaque joueur possède son propre dossier, lui-même
    organisé par type de données.
    """

    if not isinstance(player_tag, str) or not player_tag.strip():
        raise ValueError("Le tag du joueur est invalide.")

    if not isinstance(year, int) or isinstance(year, bool) or year < 2000:
        raise ValueError("L'année de classement est invalide.")

    tag = player_tag.strip()

    # Encode les caractères spéciaux pour éviter les chemins dangereux.
    folder_name = quote(tag, safe="-_")

    root = DATA_DIR / "players" / folder_name

    raw = root / "raw"
    processed = root / "processed"
    exports = root / "exports"

    return PlayerPaths(
        player_tag=tag,
        year=year,

        root=root,
        raw=raw,
        processed=processed,
        exports=exports,

        event_entrants=raw / f"event_entrants_{year}.json",
        event_entrants_candidate=(
            raw / f"event_entrants_{year}.candidate.json"
        ),
        archive_manifest=raw / f"archive_manifest_{year}.json",
        archive_manifest_candidate=raw / f"archive_manifest_{year}.candidate.json",
        event_sets=raw / f"event_sets_{year}.json",
        standings=raw / f"standings_{year}.json",

        results=processed / f"results_{year}.json",
        results_errors=processed / f"results_errors_{year}.json",

        supermajor=raw / f"supermajor_{year}.json",
        supermajor_errors=raw / f"supermajor_errors_{year}.json",

        ranking_json=exports / f"ranking_{year}.json",
        ranking_csv=exports / f"ranking_{year}.csv",
    )
