"""Installe ou met à jour Cold Chain sur PythonAnywhere. Dans une console Bash, depuis ce dossier :

    python3.12 installer_pythonanywhere.py

Peut être relancé sans risque : les clés, la base et les comptes existants sont gardés.
"""
import getpass
import os
import secrets
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV = HERE / ".env"
VENV = HERE / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

WSGI = """import sys
sys.path.insert(0, '{here}')
from project.wsgi import application
"""

GUIDE = """
================ À FAIRE MAINTENANT DANS PYTHONANYWHERE ================

1. Onglet « Web » → « Add a new web app » → « Manual configuration » → Python {version}
2. Source code et Working directory : {here}
3. Virtualenv :                       {venv}
4. Static files :  URL /static/   →   Directory {here}/staticfiles
5. « WSGI configuration file » : tout effacer et coller ces 3 lignes :

{wsgi}
6. Activer « Force HTTPS », puis bouton vert « Reload »
7. Ouvrir https://{host}

Clé du capteur (sensorKey dans ColdChain.ino) :
   {sensor}
Clé du réveil chaque minute (en-tête X-Tick-Key sur cron-job.org) :
   {tick}

Ces clés sont gardées dans {env} : ne jamais partager ce fichier.
"""


def settings():
    """Clés du serveur, tirées au hasard au premier lancement."""
    if not ENV.exists():
        domain = os.environ.get("PYTHONANYWHERE_DOMAIN", "pythonanywhere.com")
        key = lambda: secrets.token_urlsafe(32)
        with os.fdopen(os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
            stream.write(f"""COLD_PRODUCTION=1
COLD_HOSTS={getpass.getuser().lower()}.{domain}
DJANGO_SECRET_KEY={secrets.token_urlsafe(48)}
COLD_SENSOR_KEY={key()}
COLD_TICK_KEY={key()}
# E-mails (mot de passe oublié, alertes) : voir DEPLOIEMENT_PYTHONANYWHERE.md, puis enlever les # et faire Reload.
#EMAIL_HOST_USER=adresse.expediteur@gmail.com
#BREVO_API_KEY=
""")
    lines = ENV.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def run(*command):
    subprocess.run([str(part) for part in command], cwd=HERE, check=True)


def main():
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 ou plus récent est nécessaire : python3.12 installer_pythonanywhere.py")
    values = settings()
    if not PYTHON.exists():
        run(sys.executable, "-m", "venv", VENV)
    run(PYTHON, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", "requirements.txt")
    run(PYTHON, "manage.py", "migrate", "--verbosity", "0")
    print("\nMots de passe des nouveaux comptes, affichés une seule fois : les noter maintenant.", flush=True)
    run(PYTHON, "manage.py", "setup_monitor")
    run(PYTHON, "manage.py", "collectstatic", "--noinput", "--verbosity", "0")
    print(GUIDE.format(here=HERE.as_posix(), venv=VENV.as_posix(), env=ENV.as_posix(), host=values["COLD_HOSTS"].split(",")[0],
                       wsgi=WSGI.format(here=HERE.as_posix()), sensor=values["COLD_SENSOR_KEY"], tick=values["COLD_TICK_KEY"],
                       version=f"{sys.version_info.major}.{sys.version_info.minor}"))


if __name__ == "__main__":
    main()
