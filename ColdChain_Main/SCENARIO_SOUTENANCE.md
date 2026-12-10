# Scénario de soutenance (reproductible, ≈ 10 minutes)

Tout se joue en local avec l'horloge de démonstration. Ouvrir 5 terminaux PowerShell dans le dossier du projet
(`.venv` activé ou chemin complet de Python). Dans chacun : `$env:COLD_DEMO = "1"`.

| Terminal | Commande | Attendu |
|---|---|---|
| A | `python manage.py migrate` puis `python manage.py setup_monitor` (noter les 4 mots de passe) puis `python manage.py runserver` | serveur sur http://127.0.0.1:8000 |
| B | `python manage.py mqtt_subscriber` | `MQTT connecté • abonné à sensors/+/dht11` |
| C | `python manage.py watch` | `Surveillance active` |
| D | commandes du scénario ci-dessous | |
| Navigateur | http://127.0.0.1:8000, connexion `operateur1` | tableau de bord |

Pour montrer aussi le pont vers l'application hébergée : remplacer B par `python scripts\mqtt_bridge.py --url https://VOTRE_NOM.pythonanywhere.com/post/ --key VOTRE_COLD_SENSOR_KEY`
(et regarder la mesure arriver sur le site hébergé). Pour l'alarme téléphone, régler `ALARM_REPEAT_MINUTES = 0.5` dans l'environnement du terminal A et C pour des relances toutes les 30 s.

| # | Action (terminal D) | Ce que l'on montre |
|---|---|---|
| 1 | `python scripts\simulate.py 5 52 --mqtt` | Mosquitto → abonné (`mesure #1 enregistrée`) → base → carte « Dernière mesure » et courbes. Mesure normale, aucun incident. |
| 2 | `python scripts\simulate.py 10 52 --mqtt` | Hors seuil (démo : 2–8 °C) : **incident #1** ouvert, alerte niveau 1 vers l'opérateur 1. Si l'application téléphone est installée : le téléphone sonne. |
| 3 | `python manage.py advance 20` puis `python scripts\simulate.py 12 56 --mqtt` | Même incident enrichi : 2 mesures, maximum 12 °C, toujours **1** alerte. |
| 4 | `python manage.py advance 40` (attendre ≈ 6 s) | **H+1** : alerte niveau 2 vers l'opérateur 2, sans toucher au navigateur. Le journal affiche « envoi(s) », « réception » et « pas encore vue ». |
| 5 | `python manage.py advance 60` (attendre ≈ 6 s) | **H+2** : alerte niveau 3 vers l'opérateur 3. Chaque niveau n'existe qu'une fois. |
| 6 | Opérateur 1 : ouvrir l'alerte, écrire une note, **Acquitter** (web ou téléphone) | « vue », « acquittée », note horodatée ; les relances s'arrêtent ; l'acquittement entre dans les interventions. |
| 7 | Panneau **Équipe** : opérateur 1 écrit, opérateur 2 (autre navigateur privé) répond | Conversation ouverte, aussi sur téléphone. |
| 8 | `python manage.py advance 481` | 10 h 01 : incident **en rouge**, « produits considérés comme détruits selon la règle de l'exercice ». |
| 9 | Opérateur : intervention « Joint remplacé » puis **Clôturer** | Durée figée, 3 alertes et historique conservés. |
| 10 | `python scripts\simulate.py 11 52 --mqtt` | Nouveau dépassement : **incident #2** distinct. |
| 11 | Boutons **Exporter CSV** et **Exporter Excel** | Les fichiers contiennent les mêmes mesures que le tableau. |

Questions probables : *pourquoi MQTT ?* (publish/subscribe léger, découplage capteur/serveur) ; *pourquoi HTTP aussi ?* (hébergement sans broker, voir le pont) ;
*que se passe-t-il si personne ne répond ?* (relances, puis escalade 1 h / 2 h, puis rouge à 10 h) ; *le téléphone sonne-t-il toujours ?* (non, voir la limite dans `LISEZ-MOI_V2.md`).

Partie IA : l'analyse de tendance (« Réchauffement inhabituel ») exige 9 mesures espacées de 15 à 25 min ; elle est indépendante des seuils et de l'escalade.
Démonstration vérifiée sur une base neuve : envoyer 5.0, 5.1, 5.0, 5.2, 5.1, 5.0, 5.2, 5.1, 5.2 en faisant `python manage.py advance 20` avant chaque mesure
(« Évolution habituelle »), puis `advance 20` et une mesure à **7.6** : « Réchauffement inhabituel • variation +2.4 °C/20 min ». 7.6 °C reste sous le seuil de 8 °C : aucun incident n'est ouvert, la détection est bien indépendante des règles de seuil.
À faire sur une base vierge (avant le scénario ci-dessus ou après `migrate` sur une nouvelle base), sinon les incidents du scénario perturbent la lecture.
