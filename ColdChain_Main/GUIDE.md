> **Version 2** : voir LISEZ-MOI_V2.md (MQTT, hébergement, identifiants déplacés) et DEPLOIEMENT_PYTHONANYWHERE.md.

# IoT & Cold Chain Monitoring — guide du binôme EHEIM

## Architecture et étapes

1. Le simulateur ou le NodeMCU transmet le même JSON par Wi-Fi à POST /post/. DRF contrôle la clé du capteur, la présence des deux nombres et l’humidité entre 0 et 100. Django date la réception, écrit dans SQLite et renvoie la ligne avec son identifiant. GET /list/ permet de la relire. L’heure de réception représente l’heure de mesure pour cet envoi immédiat.
2. Dans la même transaction, Django applique les seuils et rattache la mesure à l’incident en cours. Un processus indépendant, « watch », vérifie les échéances toutes les cinq secondes. Après un arrêt il rattrape les alertes dues au prochain contrôle. La date d’une notification est celle de son émission effective.
3. React interroge Django toutes les cinq secondes. ApexCharts trace deux séries. L’opérateur consulte les mesures et le journal, signe ses interventions par sa session et exporte la période voulue. Les fichiers du frontend compilé sont déjà inclus pour une soutenance sans accès Internet après installation.

**Choix du protocole.** Le document GI5 attribue trois points à la démonstration ESP8266 → POST HTTP → code 201 sur le moniteur série → GET. HTTP est donc utilisé pour le capteur et le simulateur. Ce parcours fonctionne sans broker. En cas d’exigence MQTT ultérieure, placer Mosquitto sur une machine persistante, et un abonné sur cette même machine qui valide chaque publication avant d’appeler le service d’acquisition. Cet adaptateur reste une évolution.

**Modèle de données pour un réfrigérateur**

| Table ou modèle | Données et relations |
|---|---|
| Dht11 | Température, humidité, date UTC, incident facultatif. Les colonnes historiques temp, hum, dt restent compatibles avec la base fournie. |
| Settings | Bornes des deux grandeurs et décalage de l’horloge de démonstration. |
| User, Duty | Comptes Django, rôle obligatoire (opérateur 1, 2, 3 ou administrateur) et téléphone. |
| Sensor | Le nœud : identifiant, version du firmware, dernier message, état hors ligne ou défaillant. |
| EventLog | Journal d’audit en lecture seule. |
| Incident | Réfrigérateur, début, fin, dépassement initial avec ses bornes, maximum observé. Une contrainte SQLite limite à un incident ouvert. |
| Alert | Incident, niveau, destinataire au moment de l’envoi, texte et date. |
| Action | Incident, auteur au moment de l’intervention, texte, horodatage, marque de clôture. |

La durée vaut fin moins début, ou heure courante moins début tant que l’incident est ouvert. Les nombres d’alertes et de mesures proviennent des lignes liées. La mesure redevenue normale termine l’incident automatiquement. Le journal conserve la situation à ce moment, y compris le passage au rouge si l’excursion a dépassé dix heures.

## Première mesure sous Windows PowerShell

Prévoir Python 3.14 avec le lanceur Windows « py ». Télécharger ColdChain_EHEIM.zip dans Téléchargements. Utiliser un dossier neuf pour ce premier essai. Les commandes utilisent directement le Python de l’environnement virtuel, sans modifier la politique d’exécution PowerShell.

**Terminal A — installation et serveur**

~~~powershell
Expand-Archive "$HOME\Downloads\ColdChain_EHEIM.zip" -DestinationPath "$HOME\ColdChain-EHEIM"
Set-Location "$HOME\ColdChain-EHEIM"
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:COLD_DEMO = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py setup_monitor
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
~~~

Recopier les quatre identifiants (admin, operateur1, operateur2, operateur3) et leurs mots de passe affichés à la création. La commande setup_monitor peut être relancée. Les comptes existants gardent leurs mots de passe. Pour en réinitialiser un dans la base choisie, utiliser « .\.venv\Scripts\python.exe manage.py changepassword operateur1 ».

**Terminal B — preuve d’acquisition**

~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
$env:COLD_DEMO = "1"
.\.venv\Scripts\python.exe scripts\simulate.py 5 52
(Invoke-RestMethod http://127.0.0.1:8000/list/).data | Select-Object -First 1
.\.venv\Scripts\python.exe manage.py shell -c "from DHT.models import Dht11; print(Dht11.objects.order_by('-id').values('id','temp','hum','dt').first())"
~~~

Résultat attendu sur une base neuve — HTTP 201, identifiant 1, température 5, humidité 52, date serveur, incident null. Comparer les trois sorties. Ouvrir http://127.0.0.1:8000/ et se connecter. Les dernières valeurs doivent correspondre même si l’on change la période du graphique.

**Terminal C — service d’escalade**

~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
$env:COLD_DEMO = "1"
.\.venv\Scripts\python.exe manage.py watch
~~~

Laisser A et C ouverts. B sert aux commandes de simulation. Ctrl+C arrête chacun des deux processus. Pour reproduire les tests Django dans B, exécuter « .\.venv\Scripts\python.exe manage.py test ». Les tests utilisent une base temporaire.

## Scénario de soutenance (terminal B)

Se connecter comme operateur1. Prévoir cinq secondes pour chaque contrôle du service, puis cinq secondes pour le rafraîchissement du navigateur. La commande advance avance uniquement l’horloge dans demo.sqlite3. A, B et C doivent tous utiliser COLD_DEMO=1.

| Étape | Commande ou action | Preuve à montrer |
|---|---|---|
| 1 | Envoyer 5 °C / 52 % avec la commande précédente. | 201, même ligne dans GET, SQLite et les deux graphiques. Aucun incident sur une base neuve. |
| 2 | .\.venv\Scripts\python.exe scripts\simulate.py 10 52 | Un incident ouvert. Alerte interne à l’opérateur 1. |
| 3 | .\.venv\Scripts\python.exe manage.py advance 20 puis, séparément, .\.venv\Scripts\python.exe scripts\simulate.py 12 56 | Même identifiant d’incident, deux mesures liées, maximum 12 °C, deuxième rappel. |
| 4 | Fermer l’onglet. Exécuter .\.venv\Scripts\python.exe manage.py advance 60 et attendre 6 secondes. | À la réouverture, l’opérateur 2 a été alerté (plus d’une heure), en l’absence de tableau de bord. |
| 5 | .\.venv\Scripts\python.exe manage.py advance 80 puis attendre 6 secondes. | Opérateur 3 alerté (plus de deux heures), trois destinataires horodatés. |
| 6 | .\.venv\Scripts\python.exe manage.py advance 441 | Plus de 10 h hors plage. Incident rouge, réactifs compromis. Le nœud est aussi signalé hors ligne. |
| 7 | Ouvrir l’incident, saisir l’intervention « Porte refermée et joint remplacé » puis Enregistrer. | Intervention signée. L’incident reste ouvert et l’alerte continue : personne ne peut l’arrêter. |
| 8 | .\.venv\Scripts\python.exe scripts\simulate.py 5 52, puis .\.venv\Scripts\python.exe scripts\simulate.py 11 52 | La première mesure termine l’incident automatiquement, la seconde en ouvre un deuxième. |
| 9 | Choisir un début avant la première mesure et une fin après la dernière, cliquer Appliquer, puis Exporter CSV et Exporter Excel. | Même période et mêmes identifiants dans le tableau et les deux fichiers. L’heure de saisie est locale, les exports indiquent UTC. |

Pour rejouer depuis zéro, arrêter A et C, renommer demo.sqlite3 en demo-session1.sqlite3, puis relancer migrate et setup_monitor en mode démo. L’ancienne démonstration reste disponible dans le fichier renommé.

**Seuils et notifications.** Dans la section Administration du tableau de bord, l’administrateur gère les comptes, leurs rôles et les seuils. Valeurs de démonstration : température de 2 à 8 °C et humidité de 30 à 80 %, bornes incluses. Ces nombres ne qualifient aucun produit réel. Un dépassement sur une seule grandeur suffit. Le message est déposé dans le journal applicatif avec le nom du destinataire. Aucune preuve de lecture n’est déduite. La configuration Gmail et Telegram figure dans ALERTES.md. Le mode tp distribue chaque dépassement strict de 25 °C. Le mode incident distribue l’alerte de chaque opérateur.

## Essai du NodeMCU avec le DHT11

| Broche marquée sur le module à trois broches | NodeMCU |
|---|---|
| VCC ou + | 3V3 |
| DATA, OUT ou S | D1 (GPIO5) |
| GND ou − | GND |

Suivre les inscriptions sur le module, car l’ordre physique varie. Couper l’alimentation pendant le câblage. Pour un DHT11 nu à quatre broches, suivre son brochage et ajouter une résistance de rappel entre DATA et 3V3 selon sa fiche technique.

1. Arrêter le serveur et le service de démonstration. Dans A, utiliser les commandes ci-dessous. Relever dans ipconfig l’IPv4 de la carte Wi-Fi et remplacer 192.168.1.20 par cette adresse.
2. Pour un premier essai matériel sur une base neuve, créer les comptes dans db.sqlite3. Pour reprendre la base du professeur, copier son db.sqlite3 dans le dossier neuf **avant** la migration et en conserver une sauvegarde. La migration a été essayée sur une copie de la base fournie (sept lignes historiques). Les routes /api/post et /api/get conservent les noms de champs temp et hum. L’envoi exige désormais aussi X-Sensor-Key.
3. Dans C, retirer également COLD_DEMO et démarrer watch. Les mesures matérielles et l’horloge normale se trouvent dans db.sqlite3.

~~~powershell
Set-Location "$HOME\ColdChain-EHEIM"
Remove-Item Env:COLD_DEMO -ErrorAction SilentlyContinue
ipconfig
$env:COLD_HOSTS = "127.0.0.1,localhost,192.168.1.20"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py setup_monitor
.\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
~~~

4. Dans Arduino IDE, ajouter https://arduino.esp8266.com/stable/package_esp8266com_index.json aux URL du gestionnaire de cartes. Installer « esp8266 by ESP8266 Community », sélectionner NodeMCU 1.0 (ESP-12E Module) et le port USB. Installer « DHT sensor library » et « Adafruit Unified Sensor ». ESP8266WiFi et ESP8266HTTPClient sont livrées avec le support de carte.
5. Ouvrir firmware/ColdChain/ColdChain.ino. Renseigner ssid, password et serverUrl avec la vraie IPv4 du PC, le port 8000 et /api/measurements/. Sur le LAN de TP, la clé par défaut est tp-local. Pour la changer, régler COLD_SENSOR_KEY côté A et B et sensorKey côté Arduino. Connecter carte et PC au même Wi-Fi 2,4 GHz. Autoriser le port 8000 sur le réseau privé Windows si nécessaire.
6. Téléverser, ouvrir le moniteur série à 115200 bauds, puis réinitialiser la carte. Après la connexion et le démarrage du capteur, la première lecture est immédiate. Les envois réguliers suivants sont espacés de 20 minutes ; un incident ou un retour à la normale est envoyé tout de suite (environ 20 secondes). Copier l’identifiant et les deux valeurs de la réponse 201, retrouver cette ligne dans /list/, puis la comparer à l’écran React. Une mesure ambiante peut légitimement déclencher un incident avec les bornes de démonstration.
7. Si le moniteur indique une erreur de lecture, vérifier D1/GPIO5 et les inscriptions sur le module. Si le code vaut 403, vérifier la clé. Pour un code négatif, tester http://IP_DU_PC:8000/list/ depuis un téléphone sur le même Wi-Fi. Un HTTP 400 avec DisallowedHost indique que l’IPv4 doit être ajoutée à COLD_HOSTS avant de relancer A. L’acquisition actuelle ne rejoue pas les mesures perdues pendant une panne Wi-Fi.

## Détection d’un réchauffement inhabituel

La fonction anomaly() utilise les neuf dernières températures. Elle calcule huit variations ramenées à vingt minutes. La médiane des sept variations précédentes représente l’évolution habituelle. La limite supérieure ajoute à cette référence le maximum entre 1 °C et trois écarts robustes (1,4826 × écart absolu médian). Une dernière variation supérieure à cette limite déclenche l’indication. Des intervalles hors de 15 à 25 minutes ou un historique trop court suspendent le diagnostic. Cette analyse statistique adaptative est une proposition pour la partie IA à faire valider. Elle ne prédit ni la détérioration d’un aliment ni sa durée de conservation.

Pour la démontrer sur une base de démo initialisée, utiliser B. Cette séquence produit huit mesures stables puis une hausse de 3 °C dans les bornes de démonstration. Observer « Réchauffement inhabituel » même sans nouvel incident de seuil.

~~~powershell
1..8 | ForEach-Object {
    .\.venv\Scripts\python.exe scripts\simulate.py 4 52
    .\.venv\Scripts\python.exe manage.py advance 20
}
.\.venv\Scripts\python.exe scripts\simulate.py 7 52
~~~

## Hébergement et vérifications

Le déploiement local livre déjà React compilé sous la même origine que Django. Pour modifier React, exécuter dans frontend : npm.cmd ci puis npm.cmd run build. Le navigateur charge le bundle depuis Django. Aucune installation Node n’est nécessaire pour exécuter la version fournie.

Pour héberger l’ensemble en conservant SQLite, choisir une VM avec disque local persistant. Dans deux services supervisés utilisant le même dossier, la même base et le même environnement Python, lancer un serveur WSGI pointant sur project.wsgi:application et python manage.py watch. Avec Gunicorn sous Linux, après installation de gunicorn, utiliser « gunicorn --bind 127.0.0.1:8000 project.wsgi:application ». Configurer le proxy HTTPS pour servir /static/ depuis staticfiles, puis transmettre les autres requêtes au WSGI. Définir COLD_PRODUCTION=1, DJANGO_SECRET_KEY, COLD_SENSOR_KEY et COLD_HOSTS avec le domaine réel. Effectuer migrate, setup_monitor et collectstatic --noinput. Le compte de service doit pouvoir écrire la base et son journal SQLite. Pour un ESP exposé à Internet, adapter le sketch à HTTPS avec validation de certificat, ou conserver l’envoi HTTP sur le LAN via une passerelle privée. Le sketch livré cible le réseau de classe.

PythonAnywhere accepte une application Django WSGI et des fichiers statiques. Le processus watch requiert une tâche permanente proposée sur un compte payant. Le fournisseur signale des problèmes possibles avec SQLite sur son système de fichiers réseau et plusieurs processus. Une VM à disque local correspond mieux à la contrainte SQLite. Vercel peut distribuer les fichiers statiques React. Le modèle de fonctions à durée limitée ne convient pas à watch ni à un broker TCP permanent. Une séparation frontend/backend demanderait d’adapter la page d’entrée Django et de préparer les routes, les cookies de session et la protection CSRF. Avec HTTP, aucun Mosquitto n’est à héberger ; si MQTT devient obligatoire, prévoir un broker sur la VM ou un service MQTT dédié.

Sources : https://help.pythonanywhere.com/pages/DeployExistingDjangoProject/ • https://help.pythonanywhere.com/pages/AlwaysOnTasks/ • https://help.pythonanywhere.com/pages/MySiteIsSlow/ • https://vercel.com/docs/functions/configuring-functions/duration

**À vérifier sur place.** Installer sous Windows, tester l’interface dans le navigateur de soutenance, comparer le moniteur série au GET et à React, puis vérifier une deuxième acquisition après vingt minutes. Pour un serveur distant, contrôler après redémarrage la persistance des lignes, la reprise du worker et la connexion du capteur. Aucun compte d’hébergement externe n’a été déployé.

## Résultats des vérifications sur la version livrée

| Étape | Vérifié dans l’environnement de réalisation | À vérifier sur votre installation |
|---|---|---|
| Acquisition | Simulateur via HTTP réel, réponse 201, puis lecture du même identifiant par GET et directement en SQLite. | Refaire sous PowerShell et avec la carte sur le Wi-Fi de la salle. |
| Incidents | Deux mesures dans le même incident, trois destinataires sans doublons, rattrapage des alertes par le processus indépendant sans onglet ouvert. | Laisser watch actif dans un terminal distinct. |
| Interface | Connexion opérateur sous Chromium, rendu des deux graphiques, incident rouge à 601 minutes, maximum 12 °C, saisie d’une intervention puis clôture. Nouveau dépassement vérifié via HTTP. | Vérifier l’heure locale et les valeurs du capteur sur votre navigateur. |
| Historique et analyse | Migration des sept mesures existantes. Tests de l’intervalle personnalisé, du contenu CSV et du classeur XLSX, et de la détection d’une hausse sur neuf températures. | Ouvrir les fichiers avec votre version d’Excel. |
| Matériel et hébergement | Sketch et procédure préparés. | Compiler, téléverser et comparer deux acquisitions à 20 minutes d’intervalle. Déployer et tester sur le serveur retenu. |
