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

La prochaine étape est de demander à Supermajor quelles possibilités d'intégration officielle existent, puis de comparer leur réponse avec le coût/les limites d'un index propre alimenté par Start.gg. Le backend et le frontend de recherche globale ne doivent être implémentés qu'après ce choix, afin d'éviter de bâtir une interface autour d'une source de découverte insuffisante.
