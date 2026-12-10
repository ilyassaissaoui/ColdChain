# Alertes du TP

Dans project/local_settings.py (copie privée de local_settings.example.py) ou dans les variables d’environnement, renseigner EMAIL_HOST_USER (adresse Gmail expéditrice), EMAIL_HOST_PASSWORD (mot de passe d’application Google) et ALERT_EMAIL_TO (destinataire). Pour ajouter Telegram, renseigner TELEGRAM_TOKEN et TELEGRAM_CHAT_ID. Garder ces identifiants dans sa copie privée.

Avec la base livrée, démarrer Django normalement. Depuis la version 2, `manage.py watch` envoie aussi les notifications en attente : `send_alerts` n’est plus nécessaire sauf pour `--retry`. Chaque nouvelle mesure strictement supérieure à 25 °C déclenche les canaux renseignés après son enregistrement en SQLite. Consulter le statut dans le journal de l’incident. À une mesure toutes les dix secondes, un nouveau mail part à chaque dépassement.

Les anciennes affectations enregistrées en base, si présentes dans une autre installation, ont priorité et utilisent le service send_alerts. Pour revenir au fonctionnement direct configuré dans le fichier, retirer ces affectations. Le processus watch reste utile pour surveiller les échéances des incidents indépendamment des nouvelles mesures.
