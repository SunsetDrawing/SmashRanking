
import requests

from config.settings import STARTGG_TOKEN, STARTGG_API_URL
from config.players import (
    Player,
    get_player_from_profile_url,
    resolve_supermajor_player_id,
)


QUERY = """
query ResolvePlayer($slug: String!) {
    user(slug: $slug) {
        id
        player {
            id
        }
    }
}
"""


def resolve_startgg_identity(profile_url):
    """
    Résout les identifiants start.gg à partir
    de l'URL du profil utilisateur.
    """

    if not STARTGG_TOKEN:
        raise RuntimeError("STARTGG_TOKEN absent.")

    slug = get_player_from_profile_url(profile_url)

    payload = {
        "query": QUERY,
        "variables": {
            "slug": slug
        }
    }

    headers = {
        "Authorization": f"Bearer {STARTGG_TOKEN}",
        "Content-Type": "application/json"
    }

    response = requests.post(
        STARTGG_API_URL,
        json=payload,
        headers=headers,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if result.get("errors"):
        raise RuntimeError(
            f"Erreur GraphQL start.gg : {result['errors']}"
        )

    user = (result.get("data") or {}).get("user")

    if not user:
        raise ValueError(
            f"Aucun utilisateur trouvé pour : {profile_url}"
        )

    player_data = user.get("player")

    if not player_data:
        raise ValueError(
            "Ce compte start.gg ne possède pas de profil joueur associé."
        )

    return {
        "startgg_user_id": int(user["id"]),
        "startgg_player_id": int(player_data["id"])
    }


def resolve_player_identity(player: Player):
    """
    Résout et vérifie les identifiants d'un joueur.

    Les identifiants manuels sont conservés.
    Toute contradiction avec la résolution automatique
    provoque une erreur.
    """

    if not isinstance(player, Player):
        raise TypeError("Un objet Player est attendu.")

    if not player.enabled:
        raise ValueError(
            f"Le profil {player.tag} est désactivé."
        )

    resolved = {
        "tag": player.tag,
        "startgg_profile_url": player.startgg_profile_url,
        "startgg_user_id": player.startgg_user_id,
        "startgg_player_id": player.startgg_player_id,
        "supermajor_player_id": player.supermajor_player_id,
    }

    # Si une URL est disponible, on tente la résolution automatique.
    if player.startgg_profile_url:
        automatic = resolve_startgg_identity(
            player.startgg_profile_url
        )

        for field in (
            "startgg_user_id",
            "startgg_player_id"
        ):
            manual_value = resolved[field]
            automatic_value = automatic[field]

            if (
                manual_value is not None
                and manual_value != automatic_value
            ):
                raise ValueError(
                    f"Contradiction pour {player.tag} : "
                    f"{field} manuel = {manual_value}, "
                    f"résolution automatique = {automatic_value}."
                )

            resolved[field] = automatic_value

    # Sans URL, les deux identifiants doivent être fournis manuellement.
    if not resolved["startgg_user_id"]:
        raise ValueError(
            f"User ID start.gg introuvable pour {player.tag}. "
            "Fournissez une URL de profil ou un identifiant manuel."
        )

    if not resolved["startgg_player_id"]:
        raise ValueError(
            f"Player ID start.gg introuvable pour {player.tag}. "
            "Fournissez une URL de profil ou un identifiant manuel."
        )

    resolved["supermajor_player_id"] = resolve_supermajor_player_id(
        resolved["startgg_player_id"],
        player.supermajor_player_id,
    )
    return resolved


def validate_supermajor_identity(identity):
    """Validate that the resolved Start.gg and Supermajor identities exist."""
    resolve_supermajor_player_id(
        identity.get("startgg_player_id"),
        identity.get("supermajor_player_id"),
    )
    return True
