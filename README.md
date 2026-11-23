SMASHRANKING

==============



Projet d'analyse compétitive de Super Smash Bros. Ultimate.



DESCRIPTION

\-----------



SmashRanking est un outil destiné à collecter, analyser et comparer les résultats des joueurs de Super Smash Bros. Ultimate.



Son objectif est de proposer deux fonctionnalités principales :



\- Analyse individuelle des performances d'un joueur.

\- Génération automatisée de Power Rankings à partir des résultats de plusieurs joueurs.



Le projet est actuellement en développement.



SOURCES DE DONNÉES

\------------------



\- start.gg : récupération des résultats, participants et sets de tournois.

\- Supermajor : récupération de données complémentaires sur les tournois.



Le travail actuel porte principalement sur la saison compétitive 2026.



STRUCTURE DU PROJET

\-------------------



collectors/ : récupération des données des tournois.

config/     : configuration du projet.

ranking/    : calcul et validation des classements.

data/       : stockage des données collectées.

exports/    : fichiers de résultats générés.

logs/       : journaux d'exécution.



main.py     : point d'entrée du programme.



INSTALLATION

\------------



Prérequis :

\- Python

\- Git



1\. Récupérer le projet :



git clone https://github.com/SunsetDrawing/SmashRanking.git



2\. Accéder au dossier :



cd SmashRanking



3\. Installer les dépendances :



pip install -r requirements.txt



4\. Créer un fichier .env à partir de .env.example.



5\. Renseigner les identifiants API nécessaires.



CONFIGURATION

\-------------



Variables d'environnement :



STARTGG\_TOKEN

SUPERMAJOR\_API\_KEY

SUPERMAJOR\_AUTHORIZATION

SUPERMAJOR\_ORIGIN

SUPERMAJOR\_REFERER



Ne jamais partager ou publier le fichier .env.



TECHNOLOGIES

\------------



\- Python

\- Requests

\- Python-dotenv

\- Git

\- GitHub



FEUILLE DE ROUTE

\----------------



\[Terminé] Première intégration de start.gg.

\[Terminé] Collecte des données Supermajor.

\[Terminé] Première génération de classements.

\[En cours] Consolidation du moteur de scoring.

\[À venir] Analyse individuelle automatisée.

\[À venir] Comparaison multi-joueurs.

\[À venir] Génération des Power Rankings.

\[À venir] Tests automatisés.



LICENCE

\-------



Projet en développement.

Licence à définir.

