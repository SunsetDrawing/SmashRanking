"""Download published per-player archives from the dedicated Git branch."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import quote

import requests

from config.paths import get_player_paths
from config.settings import PROJECT_DIR

REPOSITORY = "SunsetDrawing/SmashRanking"
DEFAULT_BRANCH = "data-archives"
TIMEOUT_SECONDS = 20


def sync_player_archives(player_tag: str, year: int) -> list[str]:
    """Fetch ranking inputs and optional completeness metadata for one player."""
    branch = os.getenv("SMASHRANKING_ARCHIVE_BRANCH", DEFAULT_BRANCH).strip()
    if not branch:
        raise RuntimeError("SMASHRANKING_ARCHIVE_BRANCH est vide.")

    paths = get_player_paths(player_tag, year)
    folder = quote(player_tag.strip(), safe="-_")
    missing: list[str] = []

    def fetch_remote(filename: str):
        return (
            "https://raw.githubusercontent.com/"
            f"{REPOSITORY}/{quote(branch, safe='')}/"
            f"data/players/{quote(folder, safe='')}/raw/{filename}"
        )

    for destination in (paths.event_entrants, paths.supermajor):
        relative_path = destination.relative_to(PROJECT_DIR).as_posix()
        response = requests.get(fetch_remote(destination.name), timeout=TIMEOUT_SECONDS)
        if response.status_code == 404:
            missing.append(relative_path)
            continue
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as error:
            raise RuntimeError(f"Archive JSON invalide : {relative_path}") from error
        if not isinstance(payload, list):
            raise RuntimeError(f"Archive inattendue (liste requise) : {relative_path}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)

    # A missing manifest means a legacy archive, which remains trusted as
    # complete for backwards compatibility. Remove stale local metadata.
    manifest_response = requests.get(
        fetch_remote(paths.archive_manifest.name),
        timeout=TIMEOUT_SECONDS,
    )
    if manifest_response.status_code == 404:
        paths.archive_manifest.unlink(missing_ok=True)
    else:
        manifest_response.raise_for_status()
        try:
            manifest = manifest_response.json()
        except ValueError as error:
            raise RuntimeError("Manifeste d'archive JSON invalide.") from error
        if not isinstance(manifest, dict) or manifest.get("status") not in {"complete", "partial"}:
            raise RuntimeError("Manifeste d'archive invalide ou statut inconnu.")
        paths.archive_manifest.parent.mkdir(parents=True, exist_ok=True)
        temporary = paths.archive_manifest.with_suffix(paths.archive_manifest.suffix + ".tmp")
        temporary.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(paths.archive_manifest)

    return missing
