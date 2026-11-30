# SmashRanking

SmashRanking est un projet communautaire d'analyse compétitive de **Super Smash Bros. Ultimate**. Il vise à collecter, analyser et comparer les résultats de joueurs, puis à produire des Power Rankings reproductibles.

Le projet est en développement actif. Les fonctionnalités et interfaces peuvent évoluer.

## Objectifs

- Analyse individuelle des performances d'un joueur.
- Comparaison de plusieurs joueurs.
- Génération automatisée de Power Rankings.
- Collecte et consolidation de résultats issus de start.gg et Supermajor.

## Architecture

- `collectors/` — collecte des participants, résultats et sets, dont l'indexation progressive des joueurs Start.gg.
- `config/` — profils joueurs, identités et configuration.
- `ranking/` — calcul et validation des classements.
- `api/` — API FastAPI pour les profils et la résolution d'identités.
- `prototype/` — prototype web statique.
- `tests/` — tests automatisés.

Les données brutes, les données traitées, les exports générés et les journaux locaux ne doivent pas être ajoutés au dépôt.

## Prérequis

- Python 3.12 recommandé.
- Git.
- Des identifiants API personnels pour les fonctionnalités qui interrogent les services externes.

## Installation locale

```bash
git clone https://github.com/SunsetDrawing/SmashRanking.git
cd SmashRanking
python -m venv .venv
```

Active l'environnement virtuel, puis installe les dépendances :

```bash
pip install -r requirements-dev.txt
```

Crée un fichier `.env` à partir de `.env.example` et renseigne uniquement les clés auxquelles tu as légitimement accès.

**Ne partage jamais ton fichier `.env`, tes tokens ou tes clés API.** Le fichier `.env` est ignoré par Git. Ne place jamais de secret dans le prototype web, dans un commit, une issue ou une pull request.

## Lancer l'API

Depuis la racine du dépôt :

```bash
uvicorn api.app:app --reload
```

L'API locale sera disponible sur `http://127.0.0.1:8000` et sa documentation interactive sur `http://127.0.0.1:8000/docs`.

La route de recherche `GET /api/players` interroge actuellement le roster configuré dans `config/players.json` ; elle ne réalise pas une recherche générale sur start.gg. La résolution d'identité utilise le token start.gg côté serveur.

## Index global de joueurs (prototype technique)

Un collecteur expérimental permet de construire une base SQLite locale à partir des tournois Ultimate répertoriés sur Start.gg. Il parcourt les tournois, leurs événements Ultimate et les participants paginés, puis conserve séparément les identités Start.gg fiables et les participants sans `Player.id`.

Le collecteur est indépendant du moteur de scoring et n'effectue aucune modification des classements. La base générée est locale et ignorée par Git.

Après avoir configuré `STARTGG_TOKEN` dans le fichier `.env`, lancer depuis la racine :

```bash
python -m collectors.player_index --max-tournaments 5
```

Cette commande de démonstration limite la collecte aux cinq premiers tournois retournés. Pour poursuivre une collecte plus large, omettre `--max-tournaments`. La base est créée dans `data/index/smashranking_players.sqlite3` (modifiable avec `--db`). Les relances mettent à jour les enregistrements existants au lieu de créer des doublons.

**Limites connues :** l'index ne couvre que les tournois publiés sur Start.gg et accessibles via l'API ; il n'est pas exhaustif du jeu compétitif mondial. La première collecte complète peut être longue. Le collecteur ne lance pas de collecte automatique en production et n'expose pas encore de recherche dans l'interface.

## Tests

```bash
PYTHONPATH=. pytest -q
```

## Configuration

Les variables d'environnement utilisées par les collecteurs comprennent :

- `STARTGG_TOKEN`
- `SUPERMAJOR_API_KEY`
- `SUPERMAJOR_AUTHORIZATION`
- `SUPERMAJOR_ORIGIN`
- `SUPERMAJOR_REFERER`

Certaines fonctionnalités nécessitent des accès API valides. Les clés ne sont jamais fournies par le dépôt.

## Contribuer

Les contributions sont les bienvenues ! Consulte [CONTRIBUTING.md](CONTRIBUTING.md) avant de proposer une modification. Les échanges doivent respecter notre [Code of Conduct](CODE_OF_CONDUCT.md).

Les modifications du moteur de scoring doivent être accompagnées d'une proposition documentée et de tests démontrant leur impact. La reproductibilité des résultats est une priorité.

## Licence

SmashRanking est distribué sous licence [MIT](LICENSE).
