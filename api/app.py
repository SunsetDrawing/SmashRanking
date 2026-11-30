from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl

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
