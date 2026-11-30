# Recherche globale de joueurs — cadrage technique

## Objectif

Permettre à un utilisateur de SmashRanking de retrouver un joueur compétitif, quel que soit son pays ou sa région, afin de constituer un groupe (par exemple les membres d'un serveur Discord) et de calculer ensuite un classement à partir des données disponibles.

La recherche ne doit pas dépendre du roster local `config/players.json` ni des seuls événements régionaux déjà collectés.

## Constats vérifiés

### Start.gg

- L'API officielle utilise le endpoint GraphQL `https://api.start.gg/gql/alpha` et une authentification Bearer côté serveur.
- Le schéma documenté expose `Query.player(id: ID!)` pour récupérer un joueur par identifiant.
- Les sets d'un joueur peuvent être récupérés via `Player.sets` une fois son `playerId` connu.
- La documentation publique consultée ne fournit pas de recherche globale racine par gamer tag. Les recherches de participants documentées sont contextualisées par un tournoi ou un événement.
- Il faut distinguer `User`, `Player`, `Participant` et `Entrant` : les tags sur les participants/entrants sont des instantanés historiques, tandis que le `Player` porte le gamer tag actuel.

Conséquence : Start.gg est une source essentielle pour les données et l'historique, mais ne résout pas seul la découverte globale d'un joueur à partir d'un tag arbitraire.

### Supermajor

- Les fonctionnalités publiques documentées de Supermajor incluent une recherche de joueurs, des groupes personnalisés et la possibilité d'ajouter des joueurs à un groupe sans importer les entrants d'un événement Start.gg.
- La documentation produit décrit un flux où l'on ajoute des joueurs à un groupe puis où l'on télécharge les données des joueurs afin d'utiliser les outils de comparaison/seeding.
- Le collecteur SmashRanking actuel utilise une fonction Supabase `player-at-event-v2` qui exige un `playerId` et un `eventId`. Ce endpoint ne constitue donc pas, à lui seul, une API de recherche globale.
- Aucun endpoint public/documenté de recherche globale Supermajor n'a été identifié dans cette recherche.

Conséquence : Supermajor démontre qu'un index global de joueurs est possible, mais nous ne devons pas supposer que ses endpoints internes sont une API publique ou stable. Toute réutilisation devra être documentée, autorisée et compatible avec ses conditions d'utilisation.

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

### B. Index SmashRanking alimenté par Start.gg

Construire progressivement un index à partir des événements Start.gg découvrables via l'API officielle, puis des entrants/participants et des joueurs rencontrés. Cette option est contrôlable et fondée sur une API officielle, mais elle ne garantit pas une couverture exhaustive immédiate et demande un pipeline d'indexation, de pagination, de rafraîchissement et de dédoublonnage.

### C. Recherche par URL / identifiant en complément

Permettre dès le départ l'ajout d'un joueur à partir d'une URL de profil Start.gg ou d'un ID connu. C'est un chemin de secours fiable pour les joueurs absents de l'index, mais il ne remplace pas la recherche par tag.

## Décision de conception

Ne pas présenter une recherche issue de l'index local comme une recherche globale. Ne pas scraper ou appeler des endpoints privés Supermajor en production sans avoir établi leur disponibilité, leur stabilité et l'autorisation de les utiliser.

La prochaine étape technique est de vérifier les possibilités d'accès officiel à la recherche Supermajor, puis de comparer leur coût/limites avec un index propre alimenté par Start.gg. Le backend et le frontend de recherche globale ne doivent être implémentés qu'après ce choix, afin d'éviter de bâtir une interface autour d'une source de découverte insuffisante.
