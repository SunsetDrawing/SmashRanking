# Recherche globale de joueurs — cadrage technique

## Objectif

Permettre à un utilisateur de SmashRanking de retrouver un joueur compétitif, quel que soit son pays ou sa région, afin de constituer un groupe (par exemple les membres d'un serveur Discord) et de calculer ensuite un classement à partir des données disponibles.

La recherche ne doit pas dépendre du roster local `config/players.json` ni des seuls événements régionaux déjà collectés.

## Constats vérifiés

### Start.gg

- L'API officielle utilise le endpoint GraphQL `https://api.start.gg/gql/alpha` et une authentification Bearer côté serveur.
- Le schéma documenté expose `Query.player(id: ID!)` pour récupérer un joueur par identifiant.
- Les sets d'un joueur peuvent être récupérés via `Player.sets` une fois son `playerId` connu.
- Les exemples publics de recherche consultés portent sur des participants dans le contexte d'un tournoi ou d'un événement ; nous n'avons pas identifié de recherche globale racine par gamer tag dans la documentation publique.
- Il faut distinguer `User`, `Player`, `Participant` et `Entrant` : les tags sur les participants/entrants sont des instantanés historiques, tandis que le `Player` porte le gamer tag actuel.

Sources officielles :
- [Start.gg — Event Entrants](https://developer.start.gg/docs/examples/queries/event-entrants/)
- [Start.gg — Entrants within a Tournament](https://developer.start.gg/docs/examples/queries/entrants-by-tournament/)

Conséquence : Start.gg est une source essentielle pour les données et l'historique, mais ne résout pas à lui seul la découverte globale d'un joueur à partir d'un tag arbitraire. Cette conclusion est limitée aux possibilités documentées que nous avons pu vérifier ; elle ne prétend pas démontrer qu'aucune fonctionnalité non documentée n'existe.

### Supermajor

- La page d'accueil publique présente une recherche de joueurs ainsi que des statistiques détaillées de joueurs et de head-to-head.
- L'article officiel du 3 avril 2025 indique que l'outil de seeding accepte des groupes personnalisés sans importer les entrants d'un événement Start.gg. Le flux décrit permet d'ouvrir une recherche de joueurs, d'ajouter des profils au groupe, puis de télécharger leurs données.
- Le collecteur SmashRanking actuel utilise une fonction Supabase `player-at-event-v2` qui exige un `playerId` et un `eventId`. Ce endpoint ne constitue donc pas, à lui seul, une API de recherche globale.
- La documentation publique consultée ne décrit pas d'API développeur ni de endpoint public pour cette recherche.
- Les conditions officielles identifient Supermajor Inc. et indiquent `contact@supermajor.gg` comme adresse de contact ; la page Support propose également le contact par Discord.

Sources officielles :
- [Supermajor — page d'accueil](https://www.supermajor.gg/)
- [Supermajor — Seeding Tool Update: Custom Groups (3 avril 2025)](https://www.supermajor.gg/articles/seeding-tool-update-custom-groups-2025-04-03)
- [Supermajor — Terms and Conditions](https://www.supermajor.gg/terms)
- [Supermajor — Support](https://www.supermajor.gg/support)

Conséquence : Supermajor démontre qu'un index global de joueurs est possible et qu'il dispose d'une expérience de recherche indépendante des entrants d'un tournoi. Cela ne prouve pas qu'une API tierce est disponible, ni que ses endpoints internes peuvent être réutilisés. Il faut demander un accès ou une autorisation explicite avant toute intégration.

## Enseignements de projets open source comparables

Ces dépôts ne fournissent pas une API universelle prête à brancher. Ils montrent néanmoins plusieurs approches concrètes et réutilisables.

### smashDA — ingestion large, base normalisée, API de lecture

Dépôt : [Ozdotdotdot/smashDA](https://github.com/Ozdotdotdot/smashDA) ; site associé : [smash.watch](https://smash.watch).

Le README décrit un pipeline complet :
- ingestion de données de tournois via l'API GraphQL Start.gg, paramétrée par jeu, région et période ;
- nettoyage et normalisation des données de joueurs et de sets ;
- agrégation et calcul de métriques hors du chemin de lecture ;
- stockage centralisé dans SQLite ;
- API REST qui sert des résultats pré-calculés au frontend.

L'auteur indique que certains traitements nationaux ont dépassé 7,5 heures. Le projet est donc une preuve utile qu'une collecte large est faisable, mais aussi qu'elle doit être asynchrone, incrémentale et planifiée plutôt que déclenchée à chaque recherche utilisateur.

Limite : le projet vise des analyses régionales/nationales et ne documente pas un moteur public de recherche mondiale de tags arbitraires. Sa classification géographique repose notamment sur la participation aux tournois, ce qui ne doit pas être repris comme identité certaine dans SmashRanking.

### ThePlayerDatabase — catalogue SQLite réutilisable

Dépôt : [smashdata/ThePlayerDatabase](https://github.com/smashdata/ThePlayerDatabase).

Le dépôt publie des bases SQLite téléchargeables par jeu, dont Ultimate. Le README indique que la dernière version Ultimate listée date du 24 juin 2024.

Apport : cela confirme l'intérêt d'un catalogue de joueurs indépendant des fichiers de configuration d'une application, distribuable et interrogeable localement.

Limite : la base est trop ancienne pour être utilisée telle quelle comme source actuelle en 2026. Elle peut servir de référence historique ou de jeu de test, pas de registre vivant.

### Start.gg Tournament Tracker — listes de suivi explicites

Dépôt : [erik-larson01/startgg_tracker](https://github.com/erik-larson01/startgg_tracker).

Cet outil CLI permet d'ajouter des joueurs et des tournois à suivre, de récupérer les sets et classements, puis d'exporter des tableaux vers Google Sheets.

Apport : l'approche « roster suivi + événements suivis + collecte automatisée » est simple et utile pour un premier pipeline contrôlable.

Limite : les joueurs et tournois sont explicitement ajoutés à la configuration. Ce n'est pas une découverte mondiale automatique par tag.

### ranking-service — identité séparée du tag

Dépôt : [shuzaku/ranking-service](https://github.com/shuzaku/ranking-service).

Ce service consomme des collections d'entrants, de sets et de standings déjà alimentées par un autre service. Il ne fait pas lui-même la découverte Start.gg. Son README insiste sur le fait que les sets ne sont pris en compte que lorsque les deux entrants disposent d'un `PlayerId` résolu, et comptabilise séparément les sets non liés.

Apport : cette séparation entre ingestion, résolution d'identité et calcul du classement est particulièrement pertinente. Les tags ne doivent jamais servir seuls de clé primaire, et les résultats impliquant une identité non résolue doivent rester visibles comme tels.

Limite : ce dépôt illustre surtout la résolution et l'exploitation d'identités dans une base existante, pas la recherche globale initiale.

### Synthèse comparative

| Approche | Ce qu'elle nous apprend | Limite pour SmashRanking |
|---|---|---|
| smashDA | Collecte Start.gg à grande échelle, normalisation, SQLite, API | Coût de collecte élevé ; pas de recherche mondiale prête à l'emploi |
| ThePlayerDatabase | Catalogue indépendant de joueurs | Données Ultimate anciennes |
| Start.gg Tournament Tracker | Suivi automatisé d'un roster et de tournois | Roster défini manuellement |
| ranking-service | Identité résolue avant scoring ; suivi des non-liés | Dépend d'une base déjà alimentée |

Conclusion : le meilleur modèle pour SmashRanking est un index propre alimenté par un pipeline Start.gg, avec une base persistante et une résolution d'identité indépendante du scoring. Une base historique tierce peut aider à amorcer les tests, mais ne doit pas être considérée comme vérité actuelle.

## Architecture cible proposée

1. **Découverte** : rechercher un joueur à partir d'un tag, d'un profil Start.gg, ou d'un identifiant connu.
2. **Désambiguïsation** : retourner plusieurs candidats si le tag n'est pas unique. Afficher au minimum le tag, le préfixe, l'identifiant et le lien de profil, ainsi que des indices d'activité lorsque disponibles.
3. **Identité canonique** : conserver le `startgg_player_id` comme identifiant de joueur Start.gg, le `startgg_user_id` comme identifiant de compte lorsqu'il existe, et les identifiants externes séparément. Ne jamais fusionner deux profils sur la seule base du tag.
4. **Enrichissement** : après sélection, récupérer les sets Start.gg sur l'historique demandé et les données Supermajor si une intégration stable et autorisée est disponible.
5. **Persistance** : enregistrer les identités validées et la provenance des données dans une base de données serveur. `players.json` reste une configuration de développement, pas le catalogue global.
6. **Groupes** : permettre de composer un groupe de joueurs indépendamment de leur région et de leurs tournois d'origine.
7. **Scoring** : préserver strictement les règles existantes et leurs tests de référence. L'absence de données d'une source ne doit pas être interprétée comme un score nul.

## Options de découverte à évaluer

### A. Intégration Supermajor autorisée

Contacter Supermajor pour demander s'il existe une API partenaire/documentation d'accès à la recherche de joueurs et à l'export de leurs données. C'est la piste la plus proche de l'expérience recherchée et potentiellement la moins coûteuse à maintenir.

Questions à poser :
- Existe-t-il une API officielle ou un programme partenaire pour rechercher des joueurs par gamer tag et récupérer leurs identifiants ?
- Existe-t-il un moyen autorisé de récupérer les historiques de sets et les statistiques associées à un joueur, y compris les upset factors ?
- Quelles sont les conditions d'utilisation, les limites de requêtes, les obligations d'attribution et les éventuels coûts ?
- Est-il permis d'utiliser ces données dans un outil indépendant de Power Ranking communautaire ?

### B. Index SmashRanking alimenté par Start.gg

Construire progressivement un index à partir des événements Start.gg découvrables via l'API officielle, puis des entrants/participants et des joueurs rencontrés. Cette option est contrôlable et fondée sur une API officielle, mais elle ne garantit pas une couverture exhaustive immédiate et demande un pipeline d'indexation, de pagination, de rafraîchissement et de dédoublonnage.

### C. Recherche par URL / identifiant en complément

Permettre dès le départ l'ajout d'un joueur à partir d'une URL de profil Start.gg ou d'un ID connu. C'est un chemin de secours fiable pour les joueurs absents de l'index, mais il ne remplace pas la recherche par tag.

## Décision de conception

Ne pas présenter une recherche issue de l'index local comme une recherche globale. Ne pas scraper ou appeler des endpoints privés Supermajor en production sans avoir établi leur disponibilité, leur stabilité et l'autorisation de les utiliser.

La prochaine étape est de demander à Supermajor quelles possibilités d'intégration officielle existent, puis de comparer leur réponse avec le coût/les limites d'un index propre alimenté par Start.gg. En parallèle, préparer un prototype d'indexation incrémentale inspiré de smashDA, sans changer le moteur de scoring. Le backend et le frontend de recherche globale ne doivent être implémentés qu'après ce choix, afin d'éviter de bâtir une interface autour d'une source de découverte insuffisante.
