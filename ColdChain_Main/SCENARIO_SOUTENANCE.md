# Scénario de soutenance (reproductible, ≈ 10 minutes)

Tout se joue en local avec l'horloge de démonstration. Ouvrir 5 terminaux PowerShell dans le dossier du projet
(`.venv` activé ou chemin complet de Python). Dans chacun : `$env:COLD_DEMO = "1"`.

| Terminal | Commande | Attendu |
|---|---|---|
| A | `python manage.py migrate` puis `python manage.py setup_monitor` (noter les 3 mots de passe) puis `python manage.py runserver` | serveur sur http://127.0.0.1:8000 |
| B | `python manage.py mqtt_subscriber` | `MQTT connecté • abonné à sensors/+/dht11` |
| C | `python manage.py watch` | `Surveillance active` |
| D | commandes du scénario ci-dessous | |
| Navigateur | http://127.0.0.1:8000, connexion `operateur1` | tableau de bord |

Pour montrer aussi le pont vers l'application hébergée : remplacer B par `python scripts\mqtt_bridge.py --url https://VOTRE_NOM.pythonanywhere.com/post/ --key VOTRE_COLD_SENSOR_KEY`
(et regarder la mesure arriver sur le site hébergé). Pour des rappels rapprochés, régler `NOTIFY_EVERY_MINUTES` dans l'environnement des terminaux A et C.

| # | Action (terminal D) | Ce que l'on montre |
|---|---|---|
| 1 | `python scripts\simulate.py 5 52 --mqtt` | Mosquitto → abonné (`mesure #1 enregistrée`) → base → carte « Dernière mesure » et courbes. Mesure normale, aucun incident. |
| 2 | `python scripts\simulate.py 10 52 --mqtt` | Hors plage : **incident #1** ouvert, premier rappel vers le responsable (niveau 1). Compte à rebours vers les 10 h. |
| 3 | `python manage.py advance 20` puis `python scripts\simulate.py 12 56 --mqtt` | Même incident enrichi : maximum 12 °C, deuxième rappel. |
| 4 | `python manage.py advance 60` (attendre ≈ 6 s) | 80 min : après 4 rappels, le **niveau 2** (supérieur) est ajouté, le niveau 1 reste notifié. Le nœud passe aussi « Hors ligne » : plus de mesure depuis 60 min. |
| 5 | `python manage.py advance 80` (attendre ≈ 6 s) | 160 min : après 8 rappels, le **niveau 3** (administrateur) est ajouté. |
| 6 | `operateur1` : **Je prends en charge**, avec une note (web ou téléphone) | Les rappels s'arrêtent pour tout le monde. L'incident reste ouvert. |
| 7 | `python manage.py advance 125` (attendre ≈ 6 s) | Toujours hors plage 2 h après la prise en charge : l'escalade **reprend**. |
| 8 | `python manage.py advance 320` (attendre ≈ 6 s) | Plus de 10 h : incident **en rouge**, réactifs compromis, tous les niveaux alertés. |
| 9 | `python scripts\simulate.py 5 52 --mqtt` | Retour à la normale : l'incident **se termine tout seul**. Aucun bouton de clôture, pour personne. |
| 10 | `python manage.py advance 61` (attendre ≈ 6 s) | Aucune mesure depuis 60 min : **incident « nœud hors ligne »**. Il se termine à la mesure suivante. |
| 11 | `python scripts\simulate.py --panne --mqtt` | Lecture invalide : incident « capteur défaillant ». |
| 12 | Connexion `admin`, section **Administration** | Créer un compte (rôle obligatoire), changer un seuil, retrouver ces actions dans le journal. |
| 13 | Choisir un **début** et une **fin**, puis **Exporter CSV** et **Exporter Excel** | Graphiques, tableau et fichiers portent sur la même période. |

Questions probables : *pourquoi MQTT ?* (publish/subscribe léger, découplage capteur/serveur) ; *pourquoi HTTP aussi ?* (hébergement sans broker, voir le pont) ;
*que se passe-t-il si personne ne répond ?* (rappel toutes les 20 min, niveau 2 après 4 rappels, niveau 3 après 8, puis rouge à 10 h) ; *le téléphone sonne-t-il toujours ?* (non, voir la limite dans `LISEZ-MOI_V2.md`).

Partie IA : l'analyse de tendance (« Réchauffement inhabituel ») exige 9 mesures espacées de 15 à 25 min ; elle est indépendante des seuils et de l'escalade.
Démonstration vérifiée sur une base neuve : envoyer 5.0, 5.1, 5.0, 5.2, 5.1, 5.0, 5.2, 5.1, 5.2 en faisant `python manage.py advance 20` avant chaque mesure
(« Évolution habituelle »), puis `advance 20` et une mesure à **7.6** : « Réchauffement inhabituel • variation +2.4 °C/20 min ». 7.6 °C reste sous le seuil de 8 °C : aucun incident n'est ouvert, la détection est bien indépendante des règles de seuil.
À faire sur une base vierge (avant le scénario ci-dessus ou après `migrate` sur une nouvelle base), sinon les incidents du scénario perturbent la lecture.
