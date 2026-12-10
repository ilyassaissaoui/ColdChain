# Application téléphone Cold Chain (alarme, acquittement, équipe)

## Ce que fait l'application

| Onglet | Rôle |
|---|---|
| **Alarme** | Dernière mesure et son ancienneté, incident en cours (rouge au-delà de 10 h), alertes qui vous sont adressées avec le bouton **Acquitter** et un champ **Note**. |
| **Équipe** | Conversation ouverte entre l'administrateur et les 3 opérateurs (sur téléphone et sur le tableau de bord web). |
| **Vérifier** | État réel des réglages du téléphone et bouton **alarme d'essai** pour tester avant d'en avoir besoin. |

Application ouverte : sonnerie en boucle + vibration jusqu'à l'acquittement. Application fermée ou téléphone verrouillé :
le serveur envoie une notification push sur un canal Android « Alarme » (importance maximale, flux audio *alarme*,
visible écran verrouillé, demande de passer outre « Ne pas déranger »), **relancée toutes les 2 minutes tant que l'alerte
n'est pas acquittée**, puis escalade vers l'opérateur 2 (1 h) et 3 (2 h).

## Ce que le serveur peut prouver, et ce qu'il ne peut pas

| Information affichée dans le journal | Fiabilité |
|---|---|
| « envoi(s) au service push » | Certaine : le service Expo a accepté le message (consigné dans la table des envois). |
| « réception confirmée » | Au mieux : le téléphone l'annonce lui-même quand l'application tourne (premier plan ou arrière-plan). Si le système a fermé l'application, la mention reste « non confirmée » **même si le téléphone a sonné**. |
| « vue » | Certaine : l'opérateur a ouvert l'alerte (téléphone ou tableau de bord). |
| « acquittée + note » | Certaine : action volontaire, horodatée, ajoutée au journal d'audit de l'incident. |

Personne ne peut prouver qu'un téléphone a *sonné* : c'est pourquoi le système relance jusqu'à l'acquittement et escalade.

**« Sonner quoi qu'il arrive » n'existe pas sur un téléphone.** Un téléphone éteint, sans réseau, en mode avion, en mode silencieux
total ou avec l'application restreinte par l'économie de batterie peut ne rien recevoir. L'onglet **Vérifier** et l'alarme d'essai
servent à s'assurer que les réglages de votre téléphone sont bons.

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
4. Réglages Android de l'application : *Notifications → Alarme Cold Chain → Ignorer Ne pas déranger* ; *Batterie → Sans restriction*.

Si vous modifiez le son ou l'importance du canal après une première installation, désinstaller l'application : Android ne permet pas de modifier un canal existant.

## Développement et tests (sans téléphone)

~~~powershell
npm test            # 5 tests de logique ; le test de contrat s'ignore sans serveur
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
