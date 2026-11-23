import os
from pathlib import Path
from dotenv import load_dotenv

# ============================================================
# CHEMINS DU PROJET
# ============================================================

PROJECT_DIR = Path(__file__).resolve().parent.parent

CONFIG_DIR = PROJECT_DIR / "config"
COLLECTORS_DIR = PROJECT_DIR / "collectors"
RANKING_DIR = PROJECT_DIR / "ranking"

DATA_DIR = PROJECT_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"

EXPORTS_DIR = PROJECT_DIR / "exports"
LOGS_DIR = PROJECT_DIR / "logs"

# ============================================================
# ENVIRONNEMENT
# ============================================================

ENV_FILE = PROJECT_DIR / ".env"
load_dotenv(ENV_FILE)

STARTGG_TOKEN = os.getenv("STARTGG_TOKEN")

SUPERMAJOR_API_KEY = os.getenv("SUPERMAJOR_API_KEY")
SUPERMAJOR_AUTHORIZATION = os.getenv("SUPERMAJOR_AUTHORIZATION")
SUPERMAJOR_ORIGIN = os.getenv("SUPERMAJOR_ORIGIN")
SUPERMAJOR_REFERER = os.getenv("SUPERMAJOR_REFERER")

# ============================================================
# PROFIL JOUEUR
# ============================================================

PLAYER_TAG = "SUNSET"

STARTGG_PLAYER_ID = 2168458
STARTGG_USER_ID = 1409462
SUPERMAJOR_PLAYER_ID = "S2168458"

# ============================================================
# PARAMÈTRES DU CLASSEMENT
# ============================================================

RANKING_YEAR = 2026

STARTGG_API_URL = "https://api.start.gg/gql/alpha"

SUPERMAJOR_API_URL = (
    "https://slpurukxtnleofuopadw.supabase.co"
    "/functions/v1/player-at-event-v2"
)

# ============================================================
# FICHIERS DE DONNÉES
# ============================================================

EVENT_ENTRANTS_FILE = RAW_DATA_DIR / "event_entrants.json"
RESULTS_FILE = RAW_DATA_DIR / "results_2026.json"
RESULTS_ERRORS_FILE = RAW_DATA_DIR / "results_errors_2026.json"
STANDINGS_FILE = RAW_DATA_DIR / "standings_2026.json"
EVENT_SETS_FILE = RAW_DATA_DIR / "event_sets_2026.json"

SUPERMAJOR_FILE = RAW_DATA_DIR / "supermajor_2026.json"
SUPERMAJOR_ERRORS_FILE = RAW_DATA_DIR / "supermajor_errors_2026.json"

RANKING_JSON_FILE = EXPORTS_DIR / "ranking_2026.json"
RANKING_CSV_FILE = EXPORTS_DIR / "ranking_2026.csv"


def check_environment():
    """Vérifie que toutes les variables d'environnement sont présentes."""

    required = {
        "STARTGG_TOKEN": STARTGG_TOKEN,
        "SUPERMAJOR_API_KEY": SUPERMAJOR_API_KEY,
        "SUPERMAJOR_AUTHORIZATION": SUPERMAJOR_AUTHORIZATION,
        "SUPERMAJOR_ORIGIN": SUPERMAJOR_ORIGIN,
        "SUPERMAJOR_REFERER": SUPERMAJOR_REFERER,
    }

    missing = [
        name for name, value in required.items()
        if not value
    ]

    if missing:
        raise RuntimeError(
            "Variables manquantes dans le fichier .env : "
            + ", ".join(missing)
        )

    return True
