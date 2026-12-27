# Mettre Cold Chain en ligne sur PythonAnywhere

Limites relevées sur le site officiel en décembre 2026. `VOTRE_NOM` = votre nom d'utilisateur PythonAnywhere.

## Ce que permet chaque compte

| | Gratuit | Developer (10 $/mois) |
|---|---|---|
| Site, base SQLite, mesures du capteur | Oui | Oui |
| Alarme sur téléphone (`exp.host`) et Telegram | Oui | Oui |
| E-mails | Par **Brevo** (Gmail est bloqué) | Gmail ou Brevo |
| Surveillance permanente (`watch`) | Non : réveil par cron-job.org (étape 5) | Oui, 1 tâche permanente |
| MQTT (Mosquitto) | Non : le capteur envoie en HTTPS | Non |
| Durée | À prolonger **chaque mois** dans l'onglet Web | Sans limite |

## 1. Envoyer le projet

1. Créer le compte sur https://www.pythonanywhere.com.
2. Onglet **Files** → **Upload a file** → `ColdChain_PythonAnywhere.zip`.
3. Onglet **Consoles** → **Bash**, puis :

~~~bash
unzip -o ColdChain_PythonAnywhere.zip
cd ColdChain
python3.12 installer_pythonanywhere.py
~~~

La commande installe tout, crée la base et affiche **les 4 mots de passe (une seule fois : les noter)**, la clé du capteur
et ce qu'il faut recopier à l'étape 2. Les clés secrètes sont tirées au hasard et gardées dans `ColdChain/.env`, à ne jamais partager.

## 2. Créer le site

Onglet **Web** → **Add a new web app** → **Manual configuration** (pas « Django ») → **Python 3.12**, puis recopier ce que la commande
a affiché : Source code, Virtualenv, Static files et les 3 lignes du fichier WSGI. Activer **Force HTTPS**, puis **Reload**.

Ouvrir `https://VOTRE_NOM.pythonanywhere.com` et se connecter avec `admin`.
Page **Comptes** : donner à chaque compte son adresse e-mail ; elle sert à se connecter et à récupérer le mot de passe.

## 3. Brancher le capteur

`firmware/ColdChain/ColdChain.ino` est déjà réglé sur `https://tabibi.pythonanywhere.com`. Remplir `ssid`, `password` (Wi-Fi 2,4 GHz)
et `sensorKey` (`COLD_SENSOR_KEY` dans `ColdChain/.env`), puis téléverser. Moniteur série à 115200 bauds : `HTTP 201` = mesure enregistrée.

Essai sans la carte, depuis le PC (PowerShell). Attendu : la mesure avec son `id`, visible aussitôt sur le site.

~~~powershell
Invoke-RestMethod https://VOTRE_NOM.pythonanywhere.com/api/measurements/ -Method Post -Headers @{ "X-Device-Key" = "LA_CLE_DU_CAPTEUR" } -ContentType "application/json" -Body '{"temperature":5,"humidity":52}'
~~~

La même commande avec `"temperature":15` ouvre un incident ; avec `5`, elle le termine.

Historique simulé du 5 au 26 décembre 2026 : la température d'une pièce à Oujda, d'après la météo réelle, avec 19 incidents (matinées froides, journée chaude, air sec, câble, coupures) :

~~~bash
cd ~/ColdChain
.venv/bin/python manage.py donnees_simulees
~~~

La commande règle aussi les seuils du site sur 15 à 25 °C et 35 à 70 % d'humidité (conservation à température ambiante) ; ils restent modifiables dans la page Seuils. Rien n'est envoyé aux opérateurs et l'incident réel en cours n'est pas touché. Chaque incident porte la mention « Incident simulé » et l'ajout est inscrit au journal. Relancer la commande remplace l'historique simulé ; `--retirer` l'enlève.

## 4. Brancher le téléphone

Dans l'application, adresse du serveur : `https://VOTRE_NOM.pythonanywhere.com`. Le téléphone n'a plus besoin d'être sur le Wi-Fi du PC.

## 5. Réveil chaque minute (obligatoire avec le compte gratuit)

L'opérateur 1 est alerté dès la mesure anormale, sans rien de plus. Mais **les opérateurs 2 et 3, les rappels, « nœud hors ligne »
et les e-mails d'alerte** dépendent du temps qui passe : il faut réveiller le serveur chaque minute.

Sur https://cron-job.org (gratuit) : nouvelle tâche, toutes les minutes, adresse `https://VOTRE_NOM.pythonanywhere.com/api/tick/`,
et dans les en-têtes : `X-Tick-Key` = la clé affichée à l'étape 1. Réponse attendue : `{"ok":true,"deliveries_processed":0}` ; une mauvaise clé donne 403.

Avec le compte Developer, remplacer cela par une tâche **Always-on** (onglet Tasks) :
`/home/VOTRE_NOM/ColdChain/.venv/bin/python /home/VOTRE_NOM/ColdChain/manage.py watch`

## 6. E-mails : mot de passe oublié et alertes

Sans cette étape le reste fonctionne, mais « Mot de passe oublié » n'envoie rien ; l'administrateur peut toujours changer un mot de passe dans **Comptes**.

1. Créer un compte gratuit sur https://www.brevo.com, valider l'adresse d'expéditeur, créer une **clé API**.
2. Onglet **Files** → `ColdChain/.env` : enlever les `#` et compléter `EMAIL_HOST_USER` (l'adresse validée) et `BREVO_API_KEY`.
3. Onglet **Web** → **Reload**, puis essayer « Mot de passe oublié ? ».

Telegram, facultatif : ajouter `TELEGRAM_TOKEN` et `TELEGRAM_CHAT_ID` dans le même fichier (voir `ALERTES.md`).

## Mettre à jour

Envoyer le nouveau zip, refaire les 3 commandes de l'étape 1, puis **Reload**. La base, les comptes et les clés sont gardés.
Sauvegarde : onglet **Files**, télécharger `ColdChain/db.sqlite3`.

## En cas de problème

| Ce qu'on voit | Quoi faire |
|---|---|
| « Something went wrong » | Onglet Web → **Error log**, lire la dernière ligne |
| Page sans couleurs | Vérifier Static files (`/static/`), puis Reload |
| « Bad Request (400) » | `COLD_HOSTS` dans `.env` doit être l'adresse exacte du site, puis Reload |
| Capteur : HTTP 403 | `sensorKey` différente de `COLD_SENSOR_KEY` dans `.env` |
| L'opérateur 2 n'est jamais alerté | Vérifier la tâche cron-job.org (étape 5) |
| L'e-mail n'arrive pas | Error log : « Brevo 401 » = clé refusée, « Brevo 400 » = expéditeur non validé |

## À savoir pour la soutenance

- L'horloge accélérée (`COLD_DEMO`, commandes `advance` et `demo_data`) ne marche que **sur le PC**. Le site en ligne démarre avec une base vide.
- MQTT se montre sur le PC. Pour l'associer au site en ligne :
  `python scripts\mqtt_bridge.py --url https://VOTRE_NOM.pythonanywhere.com/post/ --key LA_CLE_DU_CAPTEUR`. Le capteur utilise MQTT **ou** HTTPS, jamais les deux.
- Le firmware chiffre les envois mais ne vérifie pas le certificat du serveur (`setInsecure`) : acceptable pour un TP, à signaler comme limite.

Sources : [tarifs](https://www.pythonanywhere.com/pricing/), [compte gratuit](https://help.pythonanywhere.com/pages/FreeAccountsFeatures/),
[sites autorisés](https://www.pythonanywhere.com/whitelist/), [versions de Python](https://help.pythonanywhere.com/pages/PythonVersions/),
[adresse du client](https://help.pythonanywhere.com/pages/WebAppClientIPAddresses/).
