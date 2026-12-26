# Cold Chain EHEIM — version 2 (MQTT + hébergement)

Cette version reprend intégralement ColdChain_EHEIM_Settings (modèles, incidents, escalade, React, exports,
détection d'anomalie). Rien n'a été réécrit ; on a ajouté ou corrigé ce qui suit.

## Règles de surveillance (version 3)

Un seul réfrigérateur, un seul capteur.

| Sujet | Règle |
|---|---|
| Fin d'un incident | Automatique, quand la mesure revient dans la plage. Personne ne peut clôturer, pas même l'administrateur. |
| Prise en charge | Bouton « Je prends en charge », ouvert à tous les rôles. Il arrête les rappels de tous, sans terminer l'incident. |
| Rappels | Toutes les 20 min. Niveau 2 ajouté après 4 rappels, niveau 3 après 8. Reprise au niveau suivant si le problème dure encore 2 h après la prise en charge. |
| Excursion | Temps passé hors plage de **température**, par incident. Alerte à tous à 5 h, 8 h et 10 h (réactifs compromis). |
| Nœud hors ligne | Après 60 min sans message. |
| Capteur défaillant | Le nœud envoie `sensor_ok: false` au lieu d'ignorer la lecture. |
| Comptes | Créés uniquement par l'administrateur, dans l'application. Le rôle est obligatoire : 1 responsable, 2 supérieur, 3 administrateur. |
| Conversation | Liée à un incident : on écrit seulement tant qu'il est ouvert, puis elle reste lisible sur sa page. |
| Réception des alertes | « Qui a reçu l'alerte ? » sur la page de l'incident et l'application : ✓ envoyée, ✓✓ reçue, ✓✓ bleu vue. Numéro à appeler si elle n'est pas reçue. |
| Journal | Connexions, mesures hors plage, alertes, prises en charge, seuils et comptes. Lecture seule. |

Réglages dans `project/settings.py` : `NOTIFY_EVERY_MINUTES`, `ESCALATE_AFTER`, `RESUME_AFTER_MINUTES`, `OFFLINE_AFTER_MINUTES`.
Capteur : `POST /api/measurements/` avec l'en-tête `X-Device-Key` (`/post/` et `X-Sensor-Key` restent acceptés).

Pages du site : `/` (vue d'ensemble), `/mesures/`, `/incidents/` et `/incidents/<n°>/` pour tous ;
`/comptes/`, `/seuils/` et `/journal/` pour l'administrateur.

Données fictives (démonstration uniquement, `COLD_DEMO=1`) : `python manage.py demo_data --remplacer` crée 30 jours de mesures,
9 incidents, leurs conversations et le journal. La base de démonstration précédente est copiée dans `demo-sauvegarde-….sqlite3`.
Pour simuler un capteur qui tourne : `python scripts/simulate.py 5 52 --toutes 60`.

Mise à jour d'une base existante : la sauvegarder, puis `python manage.py migrate`. Un ancien compte de niveau 3
(`operateur3`) devient **administrateur** dans l'application ; changer son rôle si ce n'est pas voulu.
Un ancien compte sans niveau ne peut plus se connecter.

## Ce qui a changé (version 2)

| Changement | Pourquoi |
|---|---|
| `requirements.txt` : ajout de `truststore` et `paho-mqtt` | Sur une installation neuve, Django plantait : `notifications.py` importe `truststore`, absent de la liste. |
| `project/settings.py` : plus aucun identifiant en clair | Le mot de passe d'application Gmail, le token Telegram et les Wi-Fi étaient dans les fichiers partagés. Lecture dans les variables d'environnement ou dans `project/local_settings.py` (voir `local_settings.example.py`, fichier ignoré par Git). |
| `DHT/mqtt.py` + `manage.py mqtt_subscriber` | Chemin MQTT du TP du professeur : Mosquitto → abonné Django → même validation que le POST HTTP → `ingest()` → SQLite. Les seuils, incidents et escalades s'appliquent donc à l'identique. |
| `scripts/simulate.py --mqtt` | Simulateur qui publie sur Mosquitto, sans souci de guillemets PowerShell. |
| `manage.py watch` fait maintenant aussi l'envoi des notifications | Avant, il fallait deux processus (`watch` et `send_alerts`). Un seul suffit. |
| Route `GET/POST /api/tick/` (clé obligatoire) | Remplace `watch` quand l'hébergeur ne permet pas de processus permanent. Voir `DEPLOIEMENT_PYTHONANYWHERE.md`. |
| `firmware/ColdChain/ColdChain.ino` | Cadence 20 min (elle était à 30 s), nouvel essai après 30 s si l'envoi échoue, option HTTPS, Wi-Fi remplacé par des champs à remplir. |
| Alarme téléphone : `Device`, suivi `reçue / vue / acquittée + note`, relance jusqu'à l'acquittement | Voir « Alarme sur téléphone » ci-dessous. Migration `0004`, API `/api/state/`, `/api/alarms/…`, `/api/devices/…`. |
| Conversation d'équipe : `/api/chat/` | Discussion entre l'administrateur et les opérateurs, web et téléphone (depuis la version 3 : pendant un incident). |
| `scripts/mqtt_bridge.py` | Relie le TP MQTT local à l'application hébergée (HTTPS). Voir `DEPLOIEMENT_PYTHONANYWHERE.md`. |
| Tableau de bord React reconstruit | Suivi de chaque alerte, formulaire d'acquittement avec note, chat. |
| `.gitignore`, `CSRF_TRUSTED_ORIGINS` en production | Ne plus partager `.venv`, `db.sqlite3`, `.local-key`, `.idea`. Accepter les POST du navigateur derrière le proxy HTTPS. |

## À faire tout de suite (sécurité)

Les identifiants suivants figuraient dans l'archive que vous avez partagée. Considérez-les comme compromis :

1. **Gmail** : supprimer le mot de passe d'application sur https://myaccount.google.com/apppasswords, en créer un nouveau.
2. **Telegram** : dans @BotFather, `/revoke` puis récupérer le nouveau token.
3. **Wi-Fi** : changer le mot de passe du Wi-Fi qui figurait dans le sketch si ce réseau est durable.
4. Mettre les nouvelles valeurs dans `project/local_settings.py` (copie de `local_settings.example.py`).

## Chemin MQTT en local (PowerShell)

Pré-requis : Mosquitto installé comme dans l'énoncé du TP (service + PATH, `listener 1883 0.0.0.0`, `allow_anonymous true`).

**Terminal A — serveur Django**
~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:COLD_DEMO = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py setup_monitor
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
~~~

**Terminal B — abonné MQTT** (attendu : `MQTT connecté • abonné à sensors/+/dht11`)
~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
$env:COLD_DEMO = "1"
.\.venv\Scripts\python.exe manage.py mqtt_subscriber
~~~

**Terminal C — escalades et notifications**
~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
$env:COLD_DEMO = "1"
.\.venv\Scripts\python.exe manage.py watch
~~~

**Terminal D — première mesure par MQTT**
~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
.\.venv\Scripts\python.exe scripts\simulate.py 5 52 --mqtt
~~~
Attendu dans B : `sensors/sim-001/dht11 → mesure #1 enregistrée : 5.0 °C, 52.0 % (aucun incident)`.
Vérification : `(Invoke-RestMethod http://127.0.0.1:8000/list/).data | Select-Object -First 1` doit montrer la même mesure.

La commande du professeur reste valable : `mosquitto_pub -h 127.0.0.1 -t sensors/test/dht11 -f mesure.json`
avec un fichier `mesure.json` contenant `{"temperature":25.0,"humidity":40}` (l'option `-f` évite les problèmes de guillemets).

**Avec l'ESP8266 :** le sketch du professeur (`esp8266_dht_led.ino`) publie le même JSON sur `sensors/esp8266-001/dht11`
et fonctionne sans modification côté Django. Renseigner Wi-Fi et IPv4 du PC, puis pour respecter le cahier changer
`SEND_INTERVAL_MS` en `20UL * 60UL * 1000UL`. Autoriser le port 1883 (PowerShell administrateur) :
`New-NetFirewallRule -DisplayName "Mosquitto 1883" -Direction Inbound -Protocol TCP -LocalPort 1883 -Action Allow`.

Limite connue : le modèle ne stocke pas l'identifiant du capteur (un seul réfrigérateur, comme dans le cahier).
Tous les topics `sensors/+/dht11` alimentent donc le même réfrigérateur.

## Pourquoi deux chemins (HTTP et MQTT) et comment les montrer ensemble

Le cahier privilégie MQTT ; votre première version utilisait HTTP. Les deux chemins appellent la même fonction `ingest()`.
PythonAnywhere ne peut pas héberger Mosquitto : pour montrer **le TP MQTT et l'application publiée en même temps**, Mosquitto reste sur votre PC
et `scripts/mqtt_bridge.py` transmet chaque mesure validée à l'application hébergée en HTTPS (voir `DEPLOIEMENT_PYTHONANYWHERE.md`).
Sans hébergement (soutenance 100 % locale), `manage.py mqtt_subscriber` écrit directement en base.

## Alarme sur téléphone, acquittement et équipe

L'application est dans le dossier `ColdChain_Mobile` (guide complet : `ColdChain_Mobile/GUIDE.md`).

1. Une alerte s'ouvre → le serveur crée une alerte (niveau 1, puis 2 après 4 rappels, puis 3 après 8) et envoie une notification push au téléphone du destinataire (service Expo, canal Android « Alarme »).
2. Tant que le destinataire n'a pas **acquitté**, le serveur relance toutes les 20 minutes (réglable : `NOTIFY_EVERY_MINUTES`). Les relances s'arrêtent à l'acquittement ou au retour à la normale.
3. Le journal de l'incident (tableau de bord) indique pour chaque niveau : nombre d'envois, **réception confirmée** ou non, **vue**, **acquittée** et la **note** de l'opérateur ; l'acquittement avec sa note est aussi ajouté aux interventions de l'incident.
4. Chaque envoi (Gmail, Telegram, téléphone) reste consigné dans la table des envois, avec son statut.

**Limite à annoncer au professeur, sans détour** : aucun système ne peut garantir qu'un téléphone sonne « quoi qu'il arrive » (éteint, sans réseau, silencieux total, application restreinte par la batterie).
Le serveur peut prouver l'envoi, l'ouverture et l'acquittement ; la « réception » est annoncée par le téléphone lui-même et reste *non confirmée* si Android a fermé l'application,
même si le téléphone a sonné. La parade du projet est organisationnelle et technique : relance jusqu'à l'acquittement, escalade vers un autre opérateur, alarme d'essai pour vérifier chaque téléphone à l'avance.

## Ce qui a été testé pour la version 2 (environnement de réalisation, Linux, Python 3.12, Node 22)

- **33 tests Django** réussis (13 de la première version + 20 nouveaux : jeton et limitation des essais, enregistrement des téléphones, push avec un faux serveur Expo reçu en HTTP réel, relances, plafond, arrêt à l'acquittement et à la clôture, escalade vers le téléphone de l'opérateur 2, téléphone désinstallé, service push injoignable, droits d'accès, alarme d'essai, chat, pont MQTT).
- **Chaîne réelle** avec Mosquitto 2.0.18 : MQTT → pont → serveur Django → `watch` → faux service Expo. Relances toutes les 6 s en test tant que l'alerte est vue mais non acquittée, arrêt net après l'acquittement, chat poussé vers l'autre membre seulement, escalade H+1 poussée vers l'opérateur 2, journal d'audit complet.
- **Tableau de bord** piloté dans un vrai Chromium : alerte marquée « vue » à l'ouverture, acquittement avec note, messages de chat dans les deux sens, aucune erreur JavaScript.
- **Application téléphone** : 5 tests de logique, 1 test de contrat (le vrai client de l'application contre le vrai serveur), compilation Android complète (670 modules, son inclus), configuration Expo résolue.
- Mode production : horloge de démonstration coupée, `/list/` protégé, clés capteur et ping obligatoires, hôtes inconnus refusés.

## Ce qui reste à vérifier chez vous (rien de tout cela n'a pu être essayé ici)

- **Sur un téléphone Android réel** : construction de l'APK avec EAS, réception d'une notification écran verrouillé, son d'alarme, passage de « Ne pas déranger », relance, acquittement. Utiliser l'onglet **Vérifier** et l'alarme d'essai.
- Dépôt des identifiants Firebase et Expo (`ColdChain_Mobile/GUIDE.md`) ; le service push Expo réel n'a jamais été appelé (seul un faux serveur local l'a été).
- Réception « confirmée » quand l'application est en arrière-plan : le format exact des données livrées par Android à la tâche de fond n'est pas vérifiable sans appareil. Le code accepte plusieurs formes, et l'échec est sans conséquence.
- Installation sous Windows et PowerShell (commandes non exécutées sous Windows).
- Sketch Arduino : **non compilé ici**. Comparer le moniteur série, `/list/` et l'écran React.
- Pont MQTT → HTTPS vers un vrai HTTPS (testé ici vers un serveur local en HTTP).
- Ouverture des exports dans votre Excel, envoi réel Gmail/Telegram avec vos nouveaux identifiants, et tout le déploiement PythonAnywhere.
