# SmashRanking

SmashRanking est un projet communautaire d'analyse compétitive de **Super Smash Bros. Ultimate**. Il vise à collecter, analyser et comparer les résultats de joueurs, puis à produire des Power Rankings reproductibles.

Le projet est en développement actif. Les fonctionnalités et interfaces peuvent évoluer.

## Site web

Le prototype SmashRanking est publié avec GitHub Pages : [ouvrir le site SmashRanking](https://sunsetdrawing.github.io/SmashRanking/).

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

Un collecteur expérimental construit une base SQLite à partir des tournois Ultimate terminés répertoriés sur Start.gg. Il utilise le filtre `past: true`, trie les tournois par date de fin décroissante, parcourt leurs événements Ultimate et les participants paginés, puis conserve séparément les identités Start.gg fiables et les participants sans `Player.id`. Il collecte également `numEntrants` et `entrantSizeMin`, métadonnées officielles Start.gg : cette dernière permet de distinguer les événements où chaque entrant représente un joueur (`1`) de ceux où un entrant représente plusieurs joueurs (valeur supérieure à `1`). Une vérification locale rejette aussi les tournois dont les dates de début ou de fin sont absentes ou futures.

Le collecteur est indépendant du moteur de scoring et ne modifie aucun classement. La base locale est ignorée par Git.

Après avoir configuré `STARTGG_TOKEN` dans le fichier `.env`, lancer depuis la racine :

```bash
python -m collectors.player_index --max-tournaments 500
```

La limite permet de contrôler la durée d'un essai ; omettre `--max-tournaments` pour parcourir tous les tournois retournés par Start.gg. La base est créée dans `data/index/smashranking_players.sqlite3` (modifiable avec `--db`). Les relances réutilisant la même base mettent à jour les enregistrements existants sans créer de doublons.

Chaque exécution affiche aussi le nombre total de joueurs distincts dans la base, les nouveaux joueurs ajoutés pendant cette exécution, les participations provenant de joueurs déjà indexés, les tournois invalides/futurs supprimés du cache et la couverture temporelle (dates de tournois terminés disponibles, en UTC). Lorsqu'une ancienne base contient des tournois à venir ou sans dates fiables, le collecteur supprime ces tournois, leurs événements et participations, ainsi que les profils qui ne sont plus associés à aucun événement. Les participations associées à un `Player.id` ne doivent pas être confondues avec le nombre de joueurs uniques : un même joueur peut apparaître dans plusieurs événements.

Le workflow manuel **Start.gg player index pilot** sur GitHub Actions conserve aussi la base SQLite entre les exécutions grâce au cache GitHub Actions. Augmenter progressivement `max_tournaments` (50, puis 100, 250, 500, etc.) permet d'élargir l'échantillon sans repartir de zéro. Le cache est un mécanisme de commodité, pas une sauvegarde permanente : l'artefact de chaque exécution reste téléchargeable pendant sept jours.

**Limites connues :** l'index ne couvre que les tournois publiés sur Start.gg et accessibles via l'API ; il n'est pas exhaustif du jeu compétitif mondial. Le collecteur ne lance pas encore de collecte automatique en production et n'expose pas encore la recherche globale dans l'interface.

## Collecte ciblée des archives depuis le Power Ranking

La page Power Ranking peut demander une collecte individuelle pour un joueur dont les archives sont absentes. L'API vérifie d'abord que le tag, le Start.gg User ID et le Start.gg Player ID correspondent exactement à une entrée de l'index public conservé sur `data-archives`, puis déclenche le workflow GitHub Actions `Individual player collection`. Le workflow accepte ainsi les joueurs de l'index public, même s'ils ne figurent pas dans `config/players.json`. Les identifiants transmis par le navigateur ne sont jamais considérés comme fiables sans cette vérification.

Pour activer le déclenchement en production, configurer sur le service Render de l'API la variable secrète `SMASHRANKING_GITHUB_TOKEN`. Elle doit contenir un token GitHub limité au dépôt `SunsetDrawing/SmashRanking`, avec l'autorisation **Actions: write** nécessaire au déclenchement d'un workflow. Le token reste exclusivement côté serveur : ne jamais l'ajouter au prototype, au dépôt ou à un fichier public. Sans cette variable, l'API refuse la demande avec une réponse explicite et ne prétend pas lancer la collecte.

La collecte reste exécutée par GitHub Actions, où les secrets Start.gg et Supermajor déjà configurés sont utilisés. Les archives ne sont publiées sur `data-archives` qu'après les validations existantes du workflow. La demande HTTP confirme uniquement que GitHub a accepté le déclenchement ; elle ne garantit pas que la collecte aboutira.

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

## Audit conservateur des événements

L'index Start.gg conserve volontairement tous les formats de tournoi Ultimate. Pour préparer les classements sans mélanger les formats, un audit en lecture seule permet de produire des étiquettes heuristiques et des listes de vérification :

```bash
python -m analysis.event_audit --db data/index/smashranking_players.sqlite3 --output-dir exports/event-audit
```

Le script génère `event-audit.json`, `event-audit.csv` et `tournament-review.csv`. Il distingue les formats identifiables (Singles, Doubles, Squad Strike, Ladder, Redemption, Amateur et listes d'attente) et laisse les noms ambigus en `unknown`. Il signale aussi les noms de tournois évoquant une annulation, les dates manquantes/incohérentes et les durées supérieures à 14 jours.

**Important :** ces catégories reposent sur les noms et constituent des aides à la revue, pas une preuve officielle du format ni une règle d'éligibilité. Aucun événement ou joueur n'est supprimé, aucune donnée brute n'est modifiée et aucun score n'est calculé ou changé. Les décisions d'éligibilité Singles devront être définies séparément avant leur application au classement.


## File de revue d'éligibilité Singles

Avant tout calcul de Power Ranking, une seconde commande prépare une file de revue distincte de l'audit :

```bash
python -m analysis.event_qualification --db data/index/smashranking_players.sqlite3 --output-dir exports/event-qualification-review
```

Elle génère `event-qualification-review.json` et `event-qualification-review.csv`. Les événements dont le nom indique clairement un format autre que Singles sont marqués comme candidats à l'exclusion d'un classement Singles ; les noms évoquant Singles restent des candidats à vérifier ; les noms ambigus et les tournois signalés sont envoyés en revue manuelle.

**Aucune ligne n'est automatiquement approuvée pour le classement.** Les noms d'événements ne prouvent pas à eux seuls le format réel, et les indicateurs de durée/annulation sont des alertes, pas des verdicts. Lorsque Start.gg fournit `entrantSizeMin`, la revue utilise cette donnée officielle : `1` indique un entrant composé d'un participant, une valeur supérieure à `1` indique un entrant en équipe. Si la valeur est absente, la classification retombe sur les noms et reste heuristique. Si la métadonnée contredit un nom explicitement associé à Doubles, l'événement est envoyé en revue manuelle. Les événements Squad Strike, Redemption, Amateur, Ladder et listes d'attente restent dans une catégorie de revue spécifique : `entrantSizeMin = 1` ne suffit pas à les rendre éligibles à un classement Singles. La détection de Doubles exige désormais un marqueur explicite (`Doubles`, `Duos`, `2v2`, etc.) ; « Double Elimination » décrit un format de bracket et n'est pas interprété comme du Doubles. Les alertes de durée supérieure à 14 jours restent des avertissements et ne masquent pas le format. Même avec cette métadonnée, aucun événement n'est automatiquement approuvé pour le classement. Voir la [documentation Start.gg sur le comptage des entrants](https://developer.start.gg/docs/examples/queries/count-entrants-by-event/). Cette étape ne modifie ni les données brutes ni le moteur de scoring.


## Interface de validation des événements

Le prototype héberge une interface de modération locale à [prototype/review.html](prototype/review.html), publiée avec GitHub Pages. Pour l'utiliser :

1. Générer le rapport de revue avec `python -m analysis.event_qualification --db data/index/smashranking_players.sqlite3 --output-dir exports/event-qualification-review`.
2. Ouvrir la page **Validation des événements** depuis le prototype.
3. Importer `event-qualification-review.csv` ou `event-qualification-review.json`.
4. Filtrer les événements, consulter les métadonnées et consigner une décision : à examiner, valider Singles, exclure ou revue complémentaire.
5. Exporter régulièrement le JSON ou le CSV de décisions pour conserver et réimporter le travail.

Les décisions sont stockées dans le navigateur courant via `localStorage`. Elles ne sont pas synchronisées avec le serveur ni entre appareils. L'interface ne modifie ni la base SQLite, ni les données brutes, ni le moteur de scoring. Une décision « Valider Singles » constitue une validation de modération enregistrée, pas encore une intégration automatique au classement.



## Collecte géographique par pays

Le collecteur peut limiter la découverte des tournois au pays indiqué par Start.gg, sans changer l'identité des joueurs ni le moteur de scoring. Le filtre utilise le champ officiel `countryCode` du filtre de tournois Start.gg (code ISO à deux lettres). Exemples pour la France et la Belgique :

```bash
python -m collectors.player_index --country-code FR --max-tournaments 500
python -m collectors.player_index --country-code BE --max-tournaments 500
```

Le pays stocké décrit **le tournoi**, pas la nationalité des participants. Les joueurs restent dédupliqués par leur `Player.id` Start.gg : un même joueur rencontré dans un tournoi français et un tournoi étranger reste une seule identité. Le mode global reste disponible sans `--country-code`.

Dans GitHub Actions, le workflow manuel **Start.gg player index pilot** propose les périmètres `global`, `france` et `belgium`. Les trois modes alimentent la même base SQLite persistante ; lancer une collecte nationale enrichit donc l'index existant au lieu de remplacer les données déjà indexées. Pour la Belgique, le workflow transmet le code ISO `BE` à Start.gg ; pour la France, il transmet `FR`. La limite `max_tournaments` reste un plafond de découverte, pas une promesse d'exhaustivité. Les tournois non publiés sur Start.gg ou dont le pays est absent/inexact ne seront pas couverts par le filtre.


## Intégration Supermajor avec l'index Start.gg

L'identifiant Supermajor est dérivé par défaut de l'identifiant numérique Start.gg : `S` suivi du `Player.id` (par exemple `2168458` devient `S2168458`). Cette convention a été vérifiée sur un échantillon de 30 joueurs ayant au moins un événement Supermajor connu. Le registre facultatif `config/supermajor_players.json` reste disponible pour documenter des exceptions : seules les associations `verified` remplacent la valeur dérivée. Les entrées `candidate` et `rejected` ne sont pas utilisées comme identités alternatives.

Le collecteur `collectors.supermajor_index` relie ces identités aux participations Start.gg présentes dans la base SQLite, puis ne traite que les événements disposant d'une correspondance validée dans `config/supermajor_events.json`.

Prévisualiser les joueurs et événements qui seraient interrogés, sans requête réseau :

```bash
python -m collectors.supermajor_index --dry-run
```

Lancer un pilote pour un joueur présent dans l'index Start.gg (l'identifiant Supermajor est dérivé automatiquement) :

```bash
python -m collectors.supermajor_index --player-id 2168458 --year 2026
```

Les variables Supermajor existantes dans `.env` sont requises. Les résultats bruts sont enregistrés sous `data/supermajor/<startgg_player_id>.json`, avec les erreurs par événement dans le fichier voisin `.errors.json`. Les objets de match sont conservés sans projection afin de ne pas perdre d'éventuels champs de personnages, jeux, stages ou Upset Factors. La présence et la complétude de ces champs dépendent des données effectivement retournées par Supermajor.

Les archives joueur normalisées sont exploitées par `collectors.supermajor_profile` pour produire un résumé compact : événements, matchs, victoires, défaites et personnages présents dans les sets. Les compteurs de personnages représentent des sets dans lesquels Supermajor associe le personnage au joueur, pas un nombre de parties individuelles. Les identifiants de personnages Super Smash Bros. Ultimate sont traduits avec `config/supermajor_characters.json` (IDs Start.gg SSBU, préfixés par `A` dans les données Supermajor ; table de référence : https://gist.github.com/4Caden4W/4f788d0145b7dc425b69557f7ef828e3).

Le workflow d'index restaure les archives de la branche `data-archives` avant l'export public. Seuls les résumés agrégés sont publiés dans `prototype/data/player-index.json` ; les payloads de matchs bruts restent dans la branche d'archives.

Le collecteur applique désormais la convention `S + Start.gg Player.id` à tous les joueurs présents dans l'index, sans saisie manuelle obligatoire. Il ne traite toujours que les événements disposant d'une correspondance validée dans `config/supermajor_events.json`. Si Supermajor ne reconnaît pas un identifiant dérivé, l'erreur est consignée par événement ; aucun autre identifiant n'est deviné. Un lien `verified` dans le registre permet de définir explicitement une exception. Cette intégration ne modifie ni les données Start.gg brutes ni le moteur de scoring.



## Archives partielles et consentement

Une collecte Start.gg peut rester incomplète malgré les reprises et les stratégies de pagination alternatives. Le workflow individuel utilise alors `--allow-partial` pour conserver le meilleur ensemble d'événements uniques récupéré, sans le présenter comme complet.

Chaque archive possède un manifeste `archive_manifest_<année>.json` qui indique son état (`complete` ou `partial`), le nombre d'événements historiques annoncés et récupérés, les éventuels événements sans inscription exploitable, la date de collecte et les diagnostics de pagination. Les comptes d'événements annoncés/récupérés portent sur l'historique Start.gg du joueur ; ils ne représentent pas uniquement la saison du classement.

Les règles de publication sont conservatrices :

- Une archive partielle ne remplace jamais une archive complète existante.
- Une nouvelle collecte complète peut remplacer une archive partielle.
- Une nouvelle archive partielle ne remplace une archive partielle publiée que si elle contient davantage d'événements uniques.
- Les archives historiques sans manifeste restent considérées comme complètes pour préserver la compatibilité.

L'API expose cet état. Le calcul d'un Power Ranking est bloqué par défaut si une archive est partielle ; le site demande une confirmation explicite avant de relancer le calcul avec ces données. Le résultat et les exports conservent alors un indicateur de classement partiel. Les fichiers d'archive manquants restent bloquants : le consentement ne contourne pas l'absence complète d'une source.
