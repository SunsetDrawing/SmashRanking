
import json
import re
from dataclasses import dataclass
from pathlib import Path


CONFIG_DIR = Path(__file__).resolve().parent
PLAYERS_FILE = CONFIG_DIR / "players.json"


@dataclass
class Player:
    tag: str
    startgg_profile_url: str | None = None
    startgg_user_id: int | None = None
    startgg_player_id: int | None = None
    supermajor_player_id: str | None = None
    enabled: bool = True

    def validate_for_startgg_collection(self):
        missing = []

        if not self.startgg_user_id:
            missing.append("startgg_user_id")

        if not self.startgg_player_id:
            missing.append("startgg_player_id")

        if missing:
            raise ValueError(
                f"Profil incomplet pour {self.tag}. "
                f"Identifiants start.gg manquants : "
                f"{', '.join(missing)}"
            )

        return True

    def validate_for_supermajor_collection(self):
        self.validate_for_startgg_collection()
        resolve_supermajor_player_id(
            self.startgg_player_id,
            self.supermajor_player_id,
        )
        return True

    def validate_for_collection(self):
        self.validate_for_supermajor_collection()


def normalize_tag(tag):
    return tag.strip().casefold()


def resolve_supermajor_player_id(startgg_player_id, override=None):
    """Resolve a Supermajor ID from a Start.gg player ID.

    The project-wide convention is S followed by the numeric Start.gg
    Player.id. A non-empty explicit override is retained for exceptional,
    manually verified identity links.
    """
    value = str(startgg_player_id).strip()
    if not value.isdigit():
        raise ValueError(
            f"Identifiant Player.id start.gg invalide : {startgg_player_id!r}."
        )

    if override is not None:
        explicit = str(override).strip()
        if not explicit:
            raise ValueError("Un identifiant Supermajor explicite ne peut pas être vide.")
        return explicit

    return f"S{value}"


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise ValueError("Un profil joueur doit être un objet JSON.")

    tag = profile.get("tag")

    if not isinstance(tag, str) or not tag.strip():
        raise ValueError("Chaque joueur doit posséder un tag valide.")

    user_id = profile.get("startgg_user_id")
    player_id = profile.get("startgg_player_id")
    supermajor_id = profile.get("supermajor_player_id")

    if user_id is not None and (
        not isinstance(user_id, int)
        or isinstance(user_id, bool)
        or user_id <= 0
    ):
        raise ValueError(
            f"startgg_user_id invalide pour {tag}."
        )

    if player_id is not None and (
        not isinstance(player_id, int)
        or isinstance(player_id, bool)
        or player_id <= 0
    ):
        raise ValueError(
            f"startgg_player_id invalide pour {tag}."
        )

    if supermajor_id is not None and (
        not isinstance(supermajor_id, str)
        or not supermajor_id.strip()
    ):
        raise ValueError(
            f"supermajor_player_id invalide pour {tag}."
        )

    profile_url = profile.get("startgg_profile_url")

    if profile_url is not None and (
        not isinstance(profile_url, str)
        or not profile_url.strip()
    ):
        raise ValueError(
            f"startgg_profile_url invalide pour {tag}."
        )

    enabled = profile.get("enabled", True)

    if not isinstance(enabled, bool):
        raise ValueError(
            f"Le champ enabled doit être booléen pour {tag}."
        )

    return Player(
        tag=tag.strip(),
        startgg_profile_url=profile_url,
        startgg_user_id=user_id,
        startgg_player_id=player_id,
        supermajor_player_id=supermajor_id,
        enabled=enabled,
    )


def load_players():
    if not PLAYERS_FILE.exists():
        raise FileNotFoundError(
            f"Fichier des joueurs introuvable : {PLAYERS_FILE}"
        )

    with PLAYERS_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    profiles = data.get("players")

    if not isinstance(profiles, list):
        raise ValueError(
            "players.json doit contenir une liste 'players'."
        )

    players = []
    known_tags = set()

    for profile in profiles:
        player = validate_profile(profile)
        normalized = normalize_tag(player.tag)

        if normalized in known_tags:
            raise ValueError(
                f"Tag de joueur en double : {player.tag}"
            )

        known_tags.add(normalized)
        players.append(player)

    return players


def get_player(tag):
    target = normalize_tag(tag)

    for player in load_players():
        if normalize_tag(player.tag) == target:
            if not player.enabled:
                raise ValueError(
                    f"Le profil {player.tag} est désactivé."
                )

            return player

    raise ValueError(
        f"Joueur introuvable dans players.json : {tag}"
    )


def get_enabled_players():
    return [
        player
        for player in load_players()
        if player.enabled
    ]


def get_player_from_profile_url(url):
    if not isinstance(url, str) or not url.strip():
        raise ValueError("URL de profil start.gg invalide.")

    match = re.fullmatch(
        r"https?://(?:www\.)?start\.gg/user/([^/?#]+)/?",
        url.strip(),
        flags=re.IGNORECASE,
    )

    if not match:
        raise ValueError(
            "URL attendue : https://www.start.gg/user/identifiant"
        )

    return match.group(1)
