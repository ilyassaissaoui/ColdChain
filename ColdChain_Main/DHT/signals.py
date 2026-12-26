from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Duty
from .services import log


@receiver(user_logged_in)
def log_login(sender, request, user, **kwargs):
    log("connexion", actor=user.username, target="site web")


@receiver(post_save, sender=User)
def role_for_command_line_admin(sender, instance, created, raw, **kwargs):
    """« manage.py createsuperuser » ne demande pas de rôle : ce compte est administrateur."""
    if created and not raw and instance.is_superuser and not getattr(instance, "_role_given", False):
        Duty.objects.create(user=instance, level=Duty.ADMIN)
