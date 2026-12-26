# Application téléphone Cold Chain (alarme, acquittement, équipe)

## Ce que fait l'application

| Onglet | Rôle |
|---|---|
| **Alarme** | Dernière mesure et son ancienneté, incident en cours (rouge au-delà de 10 h), alertes qui vous sont adressées avec le bouton **Acquitter** et un champ **Note**. |
| **Conversations** | Liste des conversations, celle de l'incident en cours en premier. Les anciennes restent lisibles. Conversation entre l'administrateur et les opérateurs, ouverte uniquement pendant un incident (sur téléphone et sur le tableau de bord web). |
| **Vérifier** | État réel des réglages du téléphone et bouton **alarme d'essai** pour tester avant d'en avoir besoin. |

## Comment le téléphone sonne (Android)

Le serveur envoie un message prioritaire qui réveille l'application, **même fermée et téléphone verrouillé**. Elle allume l'écran,
affiche l'écran d'alarme rouge, fait vibrer et sonne en boucle au volume maximal de l'alarme. Le son s'arrête quand :
- on appuie sur **Couper le son** ou **Ouvrir l'alerte** ;
- quelqu'un de l'équipe prend l'alerte en charge, ou la température redevient normale ;
- 10 minutes passent sans réponse. Le serveur relance ensuite toutes les 20 minutes, puis prévient le supérieur
  (après 4 rappels) et l'administrateur (après 8).

**Téléphone complètement éteint, sans réseau ou en mode avion : aucune application ne peut le faire sonner.** Le message attend
jusqu'à 24 h ; au retour du téléphone (rallumé et déverrouillé une fois), il sonne seulement si l'alerte est toujours en cours.
En attendant, l'équipe voit « pas encore reçue » et peut appeler.

Sur iPhone, cette sonnerie n'existe pas : seule une notification normale est envoyée.

## Qui a reçu l'alerte ?

Affiché sur l'onglet Alarme et sur la page de l'incident du site :

| Coche | Sens |
|---|---|
| ✓ Envoyée, pas encore reçue | Le service push a accepté le message, le téléphone n'a pas répondu. Le numéro à appeler s'affiche. |
| ✓✓ Reçue par le téléphone | Le téléphone a confirmé lui-même, application fermée comprise. Cela ne prouve pas que la personne a entendu. |
| ✓✓ bleu Vue / Prise en charge | La personne a ouvert l'alerte / s'en occupe. |
| ✗ | Envoi refusé, ou aucun téléphone enregistré pour ce compte. |

Une réception peut rester « non confirmée » si le téléphone n'arrive pas à joindre le serveur du laboratoire.

## Installation (PowerShell, une seule fois)

Pré-requis : Node.js LTS, un téléphone **Android réel**, un compte gratuit sur https://expo.dev et un compte Google.
Expo Go ne reçoit plus les notifications push à distance sur Android : il faut construire l'application (APK).

**1. Firebase (gratuit)**
1. https://console.firebase.google.com → créer un projet → ajouter une application **Android** dont l'identifiant est exactement `ma.eheim.coldchain.expo`.
2. Télécharger `google-services.json` et le placer à la racine de ce dossier (à côté de `app.json`). Ne jamais le partager.
3. Paramètres du projet → Comptes de service → **Générer une nouvelle clé privée** : fichier JSON à garder hors du dossier du projet.

**2. Projet Expo et construction**
~~~powershell
Set-Location "$HOME\ColdChain_Mobile"
npm install
npm install --global eas-cli
eas login
eas init                       # crée le projet Expo et inscrit son identifiant dans app.json
eas credentials -p android     # Google Service Account → Push Notifications (FCM V1) → envoyer la clé privée du point 1.3
eas build -p android --profile preview
~~~
À la fin, EAS affiche un lien et un QR code : ouvrir le lien sur le téléphone, télécharger l'APK, l'installer
(autoriser les sources inconnues). La construction se fait dans le cloud d'Expo et peut prendre plusieurs minutes.
Si `eas credentials` réclame une configuration préalable, lancer d'abord `eas build:configure -p android`.

**3. Premier lancement**
1. Ouvrir l'application, **autoriser les notifications**.
2. Saisir l'adresse du serveur : `https://VOTRE_NOM.pythonanywhere.com` (ou `http://IPv4_DU_PC:8000` sur le réseau local, le téléphone et le PC étant sur le même Wi-Fi), puis `operateur1` et son mot de passe.
3. Onglet **Vérifier** : toutes les lignes doivent être cochées. Appuyer sur **Envoyer une alarme d'essai** : le téléphone verrouillé doit sonner et la ligne « Alarme d'essai reçue » se cocher à l'ouverture.
4. Réglages Android de l'application : *Batterie → Sans restriction*. L'onglet **Vérifier** propose les boutons utiles.

Si vous modifiez le son ou l'importance du canal après une première installation, désinstaller l'application : Android ne permet pas de modifier un canal existant.

## Développement et tests (sans téléphone)

~~~powershell
npm test            # 6 tests de logique ; le test de contrat s'ignore sans serveur
npm run check       # compile l'application pour Android (détecte les imports cassés)
~~~
Test de contrat contre un serveur Django lancé en mode démonstration :
~~~powershell
$env:COLDCHAIN_URL = "http://127.0.0.1:8000"; $env:COLDCHAIN_USER = "operateur1"
$env:COLDCHAIN_PASSWORD = "..."; $env:COLDCHAIN_SENSOR_KEY = "tp-local"; npm test
~~~

## Sécurité
- Le jeton de connexion est stocké dans le coffre sécurisé du téléphone (pas dans un fichier clair).
- Le trafic HTTP en clair n'est autorisé que pour la démonstration sur réseau local ; utiliser `https://` dès que le serveur est hébergé.
- Se déconnecter retire le téléphone du compte : il ne sonnera plus pour lui.
