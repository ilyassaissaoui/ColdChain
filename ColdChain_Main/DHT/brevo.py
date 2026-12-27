"""Envoi des e-mails par l'API HTTPS de Brevo.

Un compte PythonAnywhere gratuit ne peut pas joindre Gmail ; api.brevo.com fait partie des sites autorisés.
"""
import json
import ssl
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import truststore
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class BrevoBackend(BaseEmailBackend):
    def send_messages(self, messages):
        sent = 0
        for message in messages:
            body = {"sender": {"name": "Cold Chain", "email": message.from_email}, "to": [{"email": a} for a in message.to],
                    "subject": message.subject, "textContent": message.body}
            request = Request(settings.BREVO_URL, data=json.dumps(body).encode("utf-8"), headers={
                "api-key": settings.BREVO_API_KEY, "Content-Type": "application/json", "Accept": "application/json"})
            try:
                with urlopen(request, timeout=10, context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)):
                    sent += 1
            except HTTPError as error:
                if not self.fail_silently:   # Brevo dit pourquoi : clé refusée, expéditeur non validé…
                    raise ValueError(f"Brevo {error.code} : {error.read(200).decode('utf-8', 'replace')}") from None
            except OSError:
                if not self.fail_silently:
                    raise
        return sent
