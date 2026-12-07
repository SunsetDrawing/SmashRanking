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
    """Check whether both ranking input archives are available for a player."""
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
    required = [paths.event_entrants.relative_to(PROJECT_DIR).as_posix(), paths.supermajor.relative_to(PROJECT_DIR).as_posix()]
    missing_names = set(missing)
    available = [path for path in required if path not in missing_names]
    return {"tag": tag, "year": year, "ready": not missing, "status": "ready" if not missing else ("partial" if available else "unavailable"), "required_files": required, "available_files": available, "missing_files": missing}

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

    try:
        return build_power_ranking(
            normalized_players,
            payload.year,
            payload.rank_profile,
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
