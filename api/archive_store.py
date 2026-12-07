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
    """Fetch the two ranking inputs for a player; return unavailable paths."""
    branch = os.getenv("SMASHRANKING_ARCHIVE_BRANCH", DEFAULT_BRANCH).strip()
    if not branch:
        raise RuntimeError("SMASHRANKING_ARCHIVE_BRANCH est vide.")

    paths = get_player_paths(player_tag, year)
    folder = quote(player_tag.strip(), safe="-_")
    missing: list[str] = []

    for destination in (paths.event_entrants, paths.supermajor):
        relative_path = destination.relative_to(PROJECT_DIR).as_posix()
        url = (
            "https://raw.githubusercontent.com/"
            f"{REPOSITORY}/{quote(branch, safe='')}/"
            # The archive branch stores URL-encoded folder names literally
            # (for example, "Starving%20Venom"). Encode the percent sign
            # again so the HTTP client does not turn it into a space.
            f"data/players/{quote(folder, safe='')}/{destination.parent.name}/{destination.name}"
        )
        response = requests.get(url, timeout=TIMEOUT_SECONDS)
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

    return missing
