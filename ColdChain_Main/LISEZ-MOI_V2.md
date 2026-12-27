# Cold Chain EHEIM — version 2 (MQTT + hébergement)

Cette version reprend intégralement ColdChain_EHEIM_Settings (modèles, incidents, escalade, React, exports,
détection d'anomalie). Rien n'a été réécrit ; on a ajouté ou corrigé ce qui suit.

## Règles de surveillance (version 3)

Un seul réfrigérateur, un seul capteur.

| Sujet | Règle |
|---|---|
| Fin d'un incident | Automatique, quand la mesure revient dans la plage. Personne ne peut clôturer, pas même l'administrateur. |
| Arrêt de l'alerte | Aucun opérateur, ni l'administrateur, ne peut arrêter l'alerte. Elle s'arrête toute seule quand la mesure redevient normale. Un opérateur réveillé peut seulement couper la sonnerie de **son** téléphone pendant 20 min ; elle reprend si l'incident dure encore. |
| Départ de l'alerte | Tout de suite, dès qu'un incident commence. Le boîtier relit le capteur toutes les 10 s et envoie immédiatement un changement (environ 20 s) ; sans changement, il envoie une mesure toutes les 20 min. Un problème nouveau pendant un incident alerte aussi tout de suite. |
| Ordre d'alerte | Opérateur 1 tout de suite, opérateur 2 après 1 h, opérateur 3 après 2 h. Les précédents restent alertés. Si l'incident dure, un rappel s'ajoute toutes les 20 min jusqu'au retour à la normale. |
| Excursion | Temps passé hors plage de **température**, par incident. Alerte à tous à 5 h, 8 h et 10 h (réactifs compromis). |
| Nœud hors ligne | Après 60 min sans message. |
| Capteur défaillant | Le nœud envoie `sensor_ok: false` au lieu d'ignorer la lecture. |
| Comptes | Créés uniquement par l'administrateur. Rôle obligatoire : opérateur 1, 2 ou 3 (une seule personne active par place) ou administrateur. Le site et l'application affichent le rôle, sans nom de personne. L'administrateur n'est alerté que s'il n'y a aucun opérateur actif. |
| Connexion | Par e-mail et mot de passe ; l'identifiant reste accepté pour un compte sans adresse. Le site garde une session, l'application utilise des jetons JWT. |
| Conversation | Liée à un incident : on écrit seulement tant qu'il est ouvert, puis elle reste lisible sur sa page. |
| Réception des alertes | « Qui a reçu l'alerte ? » sur la page de l'incident et l'application : ✓ envoyée, ✓✓ reçue, ✓✓ bleu vue. Numéro à appeler si elle n'est pas reçue. |
| Journal | Connexions, mesures hors plage, alertes, mots de passe, profils, seuils et comptes. Lecture seule. |

Réglages dans `project/settings.py` : `NOTIFY_EVERY_MINUTES` (20), `ESCALATE_EVERY_MINUTES` (60), `OFFLINE_AFTER_MINUTES` (60).
Capteur : `POST /api/measurements/` avec l'en-tête `X-Device-Key` (`/post/` et `X-Sensor-Key` restent acceptés).

Pages du site : `/` (vue d'ensemble), `/mesures/`, `/incidents/`, `/incidents/<n°>/` et `/profil/` pour tous ;
`/comptes/`, `/seuils/` et `/journal/` pour l'administrateur.

Données fictives (démonstration uniquement, `COLD_DEMO=1`) : `python manage.py demo_data --remplacer` crée 30 jours de mesures,
9 incidents, leurs conversations et le journal. La base de démonstration précédente est copiée dans `demo-sauvegarde-….sqlite3`.
Pour simuler un capteur qui tourne : `python scripts/simulate.py 5 52 --toutes 60`.

Mise à jour d'une base existante : la sauvegarder, installer `requirements.txt`, puis `python manage.py migrate`.
L'ancien niveau 3 devient administrateur ; les opérateurs actifs reçoivent les places 1, 2 et 3 dans l'ordre, et un quatrième est désactivé (jamais supprimé).

## Connexion, mot de passe oublié et profil

- **Mot de passe oublié** : lien sur la page de connexion et dans l'application. Un e-mail contient un lien valable 1 heure, utilisable une seule fois.
  La réponse est la même si l'adresse n'existe pas, pour ne pas révéler les comptes.
- **Envoi réel des e-mails** : sur PythonAnywhere gratuit, par Brevo (voir `DEPLOIEMENT_PYTHONANYWHERE.md`). Sur le PC, renseigner `EMAIL_HOST_USER` et `EMAIL_HOST_PASSWORD` (voir `ALERTES.md`). Sans ce réglage, en local, **le lien s'affiche dans le terminal de `runserver`**.
- **Profil** : téléphone, e-mail (avec le mot de passe actuel) et mot de passe. Le rôle et l'identifiant restent à l'administrateur.
- **JWT** : `POST /api/auth/token/` (`email`, `password`) renvoie `access` (30 min) et `refresh` (90 jours, prolongé à chaque usage) ; `POST /api/auth/refresh/`, `POST /api/auth/logout/`.
  Changer le mot de passe ou désactiver le compte annule tous ses jetons.
- **Essais limités** : 20 connexions par minute et 10 demandes de lien par heure, par adresse IP.
Un ancien compte sans rôle ne peut plus se connecter.

## Ce qui a changé (version 2)

| Changement | Pourquoi |
|---|---|
| `requirements.txt` : ajout de `truststore` et `paho-mqtt` | Sur une installation neuve, Django plantait : `notifications.py` importe `truststore`, absent de la liste. |
| `project/settings.py` : plus aucun identifiant en clair | Le mot de passe d'application Gmail, le token Telegram et les Wi-Fi étaient dans les fichiers partagés. Lecture dans les variables d'environnement ou dans `project/local_settings.py` (voir `local_settings.example.py`, fichier ignoré par Git). |
| `DHT/mqtt.py` + `manage.py mqtt_subscriber` | Chemin MQTT du TP du professeur : Mosquitto → abonné Django → même validation que le POST HTTP → `ingest()` → SQLite. Les seuils, incidents et escalades s'appliquent donc à l'identique. |
| `scripts/simulate.py --mqtt` | Simulateur qui publie sur Mosquitto, sans souci de guillemets PowerShell. |
| `manage.py watch` fait maintenant aussi l'envoi des notifications | Avant, il fallait deux processus (`watch` et `send_alerts`). Un seul suffit. |
| Route `GET/POST /api/tick/` (clé obligatoire) | Remplace `watch` quand l'hébergeur ne permet pas de processus permanent. Voir `DEPLOIEMENT_PYTHONANYWHERE.md`. |
| `firmware/ColdChain/ColdChain.ino` | Lecture toutes les 10 s, envoi immédiat à chaque changement d'état et envoi régulier toutes les 20 min, seuils reçus du serveur, nouvel essai après 10 s si l'envoi échoue, option HTTPS, Wi-Fi remplacé par des champs à remplir. |
| Alarme téléphone : `Device`, suivi `reçue / vue`, relance jusqu'au retour à la normale | Voir « Alarme sur téléphone » ci-dessous. API `/api/state/`, `/api/alarms/…`, `/api/devices/…`. |
| Conversation d'équipe : `/api/chat/` | Discussion entre l'administrateur et les opérateurs, web et téléphone (depuis la version 3 : pendant un incident). |
| `scripts/mqtt_bridge.py` | Relie le TP MQTT local à l'application hébergée (HTTPS). Voir `DEPLOIEMENT_PYTHONANYWHERE.md`. |
| Tableau de bord React reconstruit | Suivi de chaque alerte, interventions, chat, profil. |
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

## Alarme sur téléphone et équipe

L'application est dans le dossier `ColdChain_Mobile` (guide complet : `ColdChain_Mobile/GUIDE.md`).

1. Un incident s'ouvre → le serveur alerte l'opérateur 1, puis l'opérateur 2 après 1 h et l'opérateur 3 après 2 h, par notification push (service Expo, canal Android « Alarme »).
2. Tant que la mesure n'est pas revenue à la normale, le serveur relance toutes les 20 minutes chaque personne déjà alertée (réglable : `NOTIFY_EVERY_MINUTES`). Ouvrir l'alerte ne l'arrête pas ; « Je suis réveillé » coupe seulement la sonnerie de ce téléphone, sans rien changer sur le serveur.
3. La page de l'incident indique pour chaque opérateur : nombre d'envois, **réception confirmée** ou non, **vue**, et l'heure prévue pour ceux qui ne sont pas encore alertés.
4. Chaque envoi (Gmail, Telegram, téléphone) reste consigné dans la table des envois, avec son statut.

**Limite à annoncer au professeur, sans détour** : aucun système ne peut garantir qu'un téléphone sonne « quoi qu'il arrive » (éteint, sans réseau, silencieux total, application restreinte par la batterie).
Le serveur peut prouver l'envoi et l'ouverture ; la « réception » est annoncée par le téléphone lui-même et reste *non confirmée* si Android a fermé l'application,
même si le téléphone a sonné. La parade du projet est organisationnelle et technique : relance jusqu'au retour à la normale, opérateur suivant chaque heure, alarme d'essai pour vérifier chaque téléphone à l'avance.

## Ce qui a été testé pour la version 2 (historique : l'acquittement cité ici a été retiré depuis)

- **33 tests Django** réussis (13 de la première version + 20 nouveaux : jeton et limitation des essais, enregistrement des téléphones, push avec un faux serveur Expo reçu en HTTP réel, relances, plafond, arrêt à l'acquittement et à la clôture, escalade vers le téléphone de l'opérateur 2, téléphone désinstallé, service push injoignable, droits d'accès, alarme d'essai, chat, pont MQTT).
- **Chaîne réelle** avec Mosquitto 2.0.18 : MQTT → pont → serveur Django → `watch` → faux service Expo. Relances toutes les 6 s en test tant que l'alerte est vue mais non acquittée, arrêt net après l'acquittement, chat poussé vers l'autre membre seulement, escalade H+1 poussée vers l'opérateur 2, journal d'audit complet.
- **Tableau de bord** piloté dans un vrai Chromium : alerte marquée « vue » à l'ouverture, acquittement avec note, messages de chat dans les deux sens, aucune erreur JavaScript.
- **Application téléphone** : 5 tests de logique, 1 test de contrat (le vrai client de l'application contre le vrai serveur), compilation Android complète (670 modules, son inclus), configuration Expo résolue.
- Mode production : horloge de démonstration coupée, `/list/` protégé, clés capteur et ping obligatoires, hôtes inconnus refusés.

## Ce qui reste à vérifier chez vous (rien de tout cela n'a pu être essayé ici)

- **Sur un téléphone Android réel** : construction de l'APK avec EAS, réception d'une notification écran verrouillé, son d'alarme, passage de « Ne pas déranger », relance. Utiliser l'onglet **Vérifier** et l'alarme d'essai.
- Dépôt des identifiants Firebase et Expo (`ColdChain_Mobile/GUIDE.md`) ; le service push Expo réel n'a jamais été appelé (seul un faux serveur local l'a été).
- Réception « confirmée » quand l'application est en arrière-plan : le format exact des données livrées par Android à la tâche de fond n'est pas vérifiable sans appareil. Le code accepte plusieurs formes, et l'échec est sans conséquence.
- Installation sous Windows et PowerShell (commandes non exécutées sous Windows).
- Sketch Arduino : **non compilé ici**. Comparer le moniteur série, `/list/` et l'écran React.
- Pont MQTT → HTTPS vers un vrai HTTPS (testé ici vers un serveur local en HTTP).
- Ouverture des exports dans votre Excel, envoi réel Gmail/Telegram avec vos nouveaux identifiants, et tout le déploiement PythonAnywhere.
