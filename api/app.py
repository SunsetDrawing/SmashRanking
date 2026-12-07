import os
import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, HttpUrl

from config.identity import resolve_startgg_identity
from config.players import get_enabled_players, get_player, get_player_from_profile_url


app = FastAPI(
    title="SmashRanking API",
    version="0.1.0",
    description="API privée de SmashRanking : profils et résolution d'identités.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://sunsetdrawing.github.io"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ResolveIdentityRequest(BaseModel):
    profile_url: HttpUrl


class PlayerCollectionRequest(BaseModel):
    startgg_user_id: int = Field(gt=0)
    startgg_player_id: int = Field(gt=0)
    year: int = Field(ge=2000, le=2100)


def serialize_player(player):
    return {
        "tag": player.tag,
        "startgg_profile_url": player.startgg_profile_url,
        "startgg_user_id": player.startgg_user_id,
        "startgg_player_id": player.startgg_player_id,
        "supermajor_player_id": player.supermajor_player_id,
        "enabled": player.enabled,
    }


@app.get("/health")
def health():
    return {"status": "ok", "service": "smashranking-api"}


@app.get("/api/players")
def list_players(q: str | None = Query(default=None, min_length=1, max_length=50)):
    """Search the configured roster; this does not query start.gg."""
    players = get_enabled_players()

    if q:
        needle = q.casefold().strip()
        players = [player for player in players if needle in player.tag.casefold()]

    return {"count": len(players), "players": [serialize_player(p) for p in players]}


@app.get("/api/players/{tag}")
def player_detail(tag: str):
    try:
        player = get_player(tag)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Joueur introuvable.") from error

    return serialize_player(player)


@app.get("/api/players/{tag}/archive-status")
def player_archive_status(tag: str, year: int = Query(default=2026, ge=2000, le=2100)):
    """Report file availability and whether the Start.gg archive is complete."""
    from api.archive_store import sync_player_archives
    from config.paths import get_player_paths
    from config.settings import PROJECT_DIR

    try:
        missing = sync_player_archives(tag, year)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=503, detail="La vérification des archives est temporairement indisponible.") from error

    paths = get_player_paths(tag, year)
    required = [
        paths.event_entrants.relative_to(PROJECT_DIR).as_posix(),
        paths.supermajor.relative_to(PROJECT_DIR).as_posix(),
    ]
    missing_names = set(missing)
    available = [path for path in required if path not in missing_names]
    manifest = {}
    if paths.archive_manifest.is_file():
        try:
            manifest = __import__("json").loads(paths.archive_manifest.read_text(encoding="utf-8"))
        except Exception as error:
            raise HTTPException(status_code=503, detail="Le manifeste d'archive est invalide.") from error

    partial = manifest.get("status") == "partial"
    if missing:
        status = "partial" if available or partial else "unavailable"
    else:
        status = "partial" if partial else "ready"
    return {
        "tag": tag,
        "year": year,
        "ready": status == "ready",
        "status": status,
        "required_files": required,
        "available_files": available,
        "missing_files": missing,
        "archive": manifest or {"status": "complete", "legacy_manifest": True},
        "partial": partial,
    }

@app.post("/api/players/{tag}/collect")
def request_player_collection(tag: str, payload: PlayerCollectionRequest):
    """Dispatch an archive collection only for an identity in the public player index."""
    token = os.getenv("SMASHRANKING_GITHUB_TOKEN", "").strip()
    if not token:
        raise HTTPException(
            status_code=503,
            detail="Le déclenchement des collectes n'est pas configuré sur le serveur.",
        )

    index_url = "https://raw.githubusercontent.com/SunsetDrawing/SmashRanking/data-archives/site/player-index.json"
    try:
        index_response = requests.get(index_url, timeout=15)
        index_response.raise_for_status()
        index = index_response.json()
    except Exception as error:
        raise HTTPException(status_code=503, detail="L'index public des joueurs est temporairement indisponible.") from error

    matches = [
        player for player in index.get("players", [])
        if str(player.get("tag", "")).casefold() == tag.casefold()
        and str(player.get("startgg_user_id") or "") == str(payload.startgg_user_id)
        and str(player.get("startgg_player_id") or "") == str(payload.startgg_player_id)
    ]
    if len(matches) != 1:
        raise HTTPException(status_code=422, detail="Le joueur et ses identifiants ne correspondent pas à l'index public.")

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    run_name = f"Player archives: {matches[0]['tag']} / {payload.year}"
    runs_url = "https://api.github.com/repos/SunsetDrawing/SmashRanking/actions/workflows/player-collection.yml/runs"
    try:
        runs_response = requests.get(runs_url, headers=headers, params={"per_page": 100}, timeout=15)
        runs_response.raise_for_status()
        active_runs = [
            run for run in runs_response.json().get("workflow_runs", [])
            if run.get("display_title") == run_name and run.get("status") in {"queued", "in_progress"}
        ]
        if active_runs:
            return {"accepted": True, "tag": matches[0]["tag"], "year": payload.year, "status": "already_running"}
    except Exception as error:
        raise HTTPException(status_code=503, detail="Impossible de vérifier les collectes déjà en cours.") from error

    dispatch_url = "https://api.github.com/repos/SunsetDrawing/SmashRanking/actions/workflows/player-collection.yml/dispatches"
    try:
        response = requests.post(
            dispatch_url,
            headers=headers,
            json={
                "ref": "main",
                "inputs": {
                    "player_tag": matches[0]["tag"],
                    "year": str(payload.year),
                    "startgg_user_id": str(payload.startgg_user_id),
                    "startgg_player_id": str(payload.startgg_player_id),
                },
            },
            timeout=15,
        )
        if response.status_code != 204:
            raise RuntimeError(f"GitHub workflow dispatch returned HTTP {response.status_code}.")
    except Exception as error:
        raise HTTPException(status_code=503, detail="GitHub Actions n'a pas accepté la demande de collecte.") from error

    return {"accepted": True, "tag": matches[0]["tag"], "year": payload.year, "status": "queued"}


@app.post("/api/identity/resolve")
def resolve_identity(payload: ResolveIdentityRequest):
    """Resolve a public start.gg profile URL using the server-side API token."""
    try:
        get_player_from_profile_url(str(payload.profile_url))
        identity = resolve_startgg_identity(str(payload.profile_url))
    except RuntimeError as error:
        # Keep server configuration and upstream details out of public responses.
        raise HTTPException(
            status_code=503,
            detail="La résolution Start.gg n'est pas configurée ou est indisponible.",
        ) from error
    except (ValueError, TypeError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail="Start.gg n'a pas pu résoudre ce profil.",
        ) from error

    return {
        "source": "start.gg",
        "profile_url": str(payload.profile_url),
        **identity,
    }


class PowerRankingRequest(BaseModel):
    players: list[str] = Field(min_length=2, max_length=100)
    year: int = Field(ge=2000, le=2100)
    rank_profile: str = "legacy"
    allow_partial_archives: bool = False


@app.post("/api/power-rankings/calculate")
def calculate_power_ranking(payload: PowerRankingRequest):
    """Calculate a collective ranking from server-side individual archives."""
    from config.paths import get_player_paths
    from ranking.build_power_ranking import build_power_ranking

    if payload.rank_profile not in {"legacy", "progressive_v1"}:
        raise HTTPException(status_code=422, detail="Profil de scoring inconnu.")

    normalized = [tag.strip().casefold() for tag in payload.players]
    if any(not tag for tag in normalized) or len(set(normalized)) != len(normalized):
        raise HTTPException(status_code=422, detail="Le roster contient un tag vide ou en double.")

    normalized_players = [tag.strip() for tag in payload.players]
    if any(not tag for tag in normalized_players):
        raise HTTPException(status_code=422, detail="Le roster contient un tag vide.")

    from api.archive_store import sync_player_archives

    missing_players = []
    try:
        for tag in normalized_players:
            missing = sync_player_archives(tag, payload.year)
            if missing:
                missing_players.append({"tag": tag, "missing_files": missing})
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail="Le stockage des archives de classement est temporairement indisponible.",
        ) from error

    if missing_players:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PLAYER_ARCHIVES_UNAVAILABLE",
                "message": "Les archives de résultats ne sont pas disponibles sur le serveur pour tous les joueurs.",
                "players": missing_players,
            },
        )

    import json
    from config.paths import get_player_paths
    partial_players = []
    for tag in normalized_players:
        manifest_path = get_player_paths(tag, payload.year).archive_manifest
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("status") == "partial":
                partial_players.append({
                    "tag": tag,
                    "expected_event_count": manifest.get("expected_event_count"),
                    "retrieved_event_count": manifest.get("retrieved_event_count"),
                    "missing_event_count": manifest.get("missing_event_count"),
                    "missing_entrant_count": manifest.get("missing_entrant_count", 0),
                })

    if partial_players and not payload.allow_partial_archives:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PARTIAL_ARCHIVES_REQUIRES_CONSENT",
                "message": "Certaines archives sont incomplètes. Une confirmation explicite est nécessaire pour calculer un classement partiel.",
                "players": partial_players,
            },
        )

    try:
        return build_power_ranking(
            normalized_players,
            payload.year,
            payload.rank_profile,
            allow_partial_archives=payload.allow_partial_archives,
        )
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PLAYER_ARCHIVES_UNAVAILABLE",
                "message": "Une archive nécessaire au calcul est absente.",
                "players": error.args[0] if error.args else [],
            },
        ) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
