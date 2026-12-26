# Déploiement sur PythonAnywhere

Ce document tient compte des limites d'hébergement relevées en novembre 2026 (sources en bas). Elles peuvent changer :
vérifier la page https://www.pythonanywhere.com/pricing/ avant de choisir le compte.

## Ce qui peut tourner où

| Composant | PythonAnywhere gratuit | PythonAnywhere payant (≈ 5–10 $/mois) |
|---|---|---|
| Django + React compilé (application WSGI) | Oui, 1 application sur `VOTRE_NOM.pythonanywhere.com` | Oui |
| SQLite | Oui (petit volume) | Oui |
| Réception capteur / simulateur par HTTP(S) | Oui | Oui |
| Mosquitto (broker MQTT) | **Non** : pas de port TCP 1883 entrant | **Non** pour la même raison |
| `manage.py watch` en permanence | **Non** (pas de tâche permanente) | Oui, 1 tâche permanente |
| Envois sortants du serveur | Liste blanche : **Telegram (api.telegram.org) et le service push Expo (exp.host) y figurent** ; **Gmail SMTP n'y figure pas** | Sans restriction |
| Vercel | Fichiers statiques seulement : ne convient ni à `watch` ni à un broker TCP | — |

Conséquences : l'application hébergée reçoit les mesures en **HTTP(S)**, l'escalade et les relances d'alarme ne reposent pas
sur `watch` mais sur la route `/api/tick/`, et les alertes passent par l'application, le téléphone (push) et Telegram, pas par Gmail.

## MQTT et hébergement en même temps : le pont

Pour montrer au professeur le TP MQTT **et** publier l'application, on garde Mosquitto sur votre PC et on relie les deux
avec `scripts/mqtt_bridge.py` :

~~~
ESP8266 --MQTT--> Mosquitto (PC) --> mqtt_bridge.py --HTTPS--> VOTRE_NOM.pythonanywhere.com --> SQLite --> React / téléphone
~~~

~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
.\.venv\Scripts\python.exe scripts\mqtt_bridge.py --url https://VOTRE_NOM.pythonanywhere.com/post/ --key VOTRE_COLD_SENSOR_KEY
~~~
Attendu : `Pont actif • 127.0.0.1:1883 sensors/+/dht11  →  https://…` puis, à chaque mesure, `… → OK HTTP 201`.
Le capteur ne doit utiliser qu'**un** des deux chemins (MQTT *ou* HTTP direct) : les deux en même temps enregistreraient chaque mesure deux fois.
Si le serveur est injoignable, le pont réessaie 3 fois (2, 5, 10 s) puis écrit `PERDUE` : l'API n'accepte pas de date envoyée par le capteur,
une mesure rejouée plus tard serait donc mal datée. Le PC et Mosquitto doivent rester allumés pendant la démonstration.

## Escalade sans tâche permanente (compte gratuit)

`/api/tick/` exécute exactement ce que fait `watch` : vérifier que le nœud répond, faire avancer les rappels et l'escalade, puis envoyer les notifications.
Un service de ping externe l'appelle chaque minute ; l'escalade, les relances de l'alarme du téléphone (toutes les 20 min tant que l'alerte n'est pas acquittée)
et l'envoi des notifications fonctionnent donc même si personne n'ouvre le tableau de bord.
Chaque niveau reste enregistré une seule fois (contrainte unique en base, déjà testée).

1. Choisir une clé longue et aléatoire (`COLD_TICK_KEY`).
2. Créer sur un service de ping gratuit (cron-job.org, UptimeRobot…) une requête chaque minute vers
   `https://VOTRE_NOM.pythonanywhere.com/api/tick/` avec l'en-tête `X-Tick-Key: <clé>`.
   Si le service ne permet pas d'en-tête personnalisé, utiliser `…/api/tick/?key=<clé>` (la clé apparaîtra dans les journaux).
3. Réponse attendue : `{"ok":true,"deliveries_processed":0}`. Sans clé ou avec une mauvaise clé : HTTP 403.

Limite à annoncer au professeur : si le service de ping est arrêté, une escalade due n'est émise qu'à la prochaine mesure
du capteur (toutes les 20 min) ou au prochain ping. Avec un compte payant, remplacer le ping par une tâche permanente
`python manage.py watch` (à tester : les variables d'environnement doivent être passées dans la commande de la tâche).

## Installation (console Bash de PythonAnywhere)

~~~bash
cd ~
# envoyer ColdChain_EHEIM.zip via l'onglet Files, puis :
unzip ColdChain_EHEIM.zip -d ColdChain_EHEIM && cd ColdChain_EHEIM
mkvirtualenv cold --python=python3.12      # Django 5.2 exige Python 3.10 ou plus récent
pip install -r requirements.txt
~~~

Choisir 3 valeurs secrètes (ex. `python -c "import secrets; print(secrets.token_urlsafe(40))"`) et les ajouter
**à la fin de `~/.bashrc`**, puis `source ~/.bashrc` (les commandes de gestion en ont besoin) :

~~~bash
export COLD_PRODUCTION=1
export DJANGO_SECRET_KEY='...'
export COLD_SENSOR_KEY='...'          # même valeur dans le sketch (sensorKey) ou le simulateur
export COLD_TICK_KEY='...'
export COLD_HOSTS='VOTRE_NOM.pythonanywhere.com'
~~~

~~~bash
python manage.py migrate
python manage.py setup_monitor         # recopier les 3 mots de passe affichés
python manage.py collectstatic --noinput
~~~

**Onglet Web** : « Add a new web app » → Manual configuration → Python 3.12. Renseigner :
- Source code et Working directory : `/home/VOTRE_NOM/ColdChain_EHEIM`
- Virtualenv : `/home/VOTRE_NOM/.virtualenvs/cold`
- Static files : URL `/static/` → dossier `/home/VOTRE_NOM/ColdChain_EHEIM/staticfiles`
- Fichier WSGI : remplacer son contenu par

~~~python
import os, sys
path = '/home/VOTRE_NOM/ColdChain_EHEIM'
if path not in sys.path:
    sys.path.append(path)
os.environ['COLD_PRODUCTION'] = '1'
os.environ['DJANGO_SECRET_KEY'] = '...'
os.environ['COLD_SENSOR_KEY'] = '...'
os.environ['COLD_TICK_KEY'] = '...'
os.environ['COLD_HOSTS'] = 'VOTRE_NOM.pythonanywhere.com'
# facultatif : EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, ALERT_EMAIL_TO, TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
os.environ['DJANGO_SETTINGS_MODULE'] = 'project.settings'
from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
~~~

Cliquer **Reload**. Sur un compte gratuit, penser à prolonger l'application depuis l'onglet Web : elle expire après un mois.

## Vérifications à faire (depuis votre PC, PowerShell)

~~~powershell
$h = @{ "X-Sensor-Key" = "VOTRE_COLD_SENSOR_KEY" }
Invoke-RestMethod https://VOTRE_NOM.pythonanywhere.com/post/ -Method Post -Headers $h `
  -ContentType "application/json" -Body '{"temperature":5,"humidity":52}'
~~~
Attendu : un objet avec `id`, `temperature` 5, `humidity` 52. Puis ouvrir `https://VOTRE_NOM.pythonanywhere.com/`,
se connecter en `operateur1` et retrouver la même mesure. En production, `/list/` exige une connexion : c'est voulu.

Capteur : dans le sketch, `serverUrl = "https://VOTRE_NOM.pythonanywhere.com/post/"`, `USE_HTTPS 1`, `sensorKey` identique.
Le sketch active `setInsecure()` (trafic chiffré, certificat non validé) : acceptable pour un TP, à signaler comme limite.
Selon la configuration « Force HTTPS » de l'onglet Web, `http://` peut être redirigé ; avec HTTPS activé dans le sketch ce n'est pas un problème.

Notifications : d'après la liste blanche des comptes gratuits, `api.telegram.org` et `exp.host` sont joignables, Gmail SMTP non.
Vérification depuis une console PythonAnywhere : `curl -sS -o /dev/null -w "%{http_code}\n" https://exp.host` (une réponse HTTP, quelle qu'elle soit,
prouve que la connexion sortante passe). Sans Gmail, les alertes restent visibles dans l'application et en base (hypothèse de départ du cahier),
arrivent sur le téléphone (application Cold Chain, voir `ColdChain_Mobile/GUIDE.md`) et sur Telegram si configuré.
Le service push Expo ne demande aucune variable d'environnement ; `EXPO_ACCESS_TOKEN` n'est utile que si vous activez la sécurité renforcée sur expo.dev.

## Démonstration : horloge accélérée uniquement en local

L'horloge de démonstration (`COLD_DEMO=1`, commande `advance`) est volontairement désactivée en production.
Le scénario d'escalade et des 10 h se montre donc **sur le PC** ; la version hébergée sert à montrer l'acquisition réelle
(simulateur ou ESP), le tableau de bord, les graphiques, les exports et l'accès par plusieurs comptes.

## Sources consultées

- https://www.pythonanywhere.com/pricing/ (tâches permanentes, tâches planifiées, accès Internet sortant selon l'offre)
- https://help.pythonanywhere.com/pages/FreeAccountsFeatures/ (limites du compte gratuit, expiration à un mois)
- https://help.pythonanywhere.com/pages/DeployExistingDjangoProject/ et https://help.pythonanywhere.com/pages/AlwaysOnTasks/
- https://www.pythonanywhere.com/whitelist/ (sites joignables depuis un compte gratuit)
- Plusieurs sources secondaires divergent sur les tâches planifiées du compte gratuit (une tâche quotidienne ou aucune) :
  ne pas en dépendre, d'où le choix du ping externe.
