"""Rôles : opérateurs 1, 2 et 3, administrateur. Un compte sans rôle n'a accès à rien."""
from functools import wraps
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import Duty


BOTH = [JWTAuthentication, SessionAuthentication]   # application téléphone (JWT) et site web (session)


def level_of(user):
    return Duty.objects.filter(user_id=user.pk).values_list("level", flat=True).first()


def is_admin(user):
    return level_of(user) == Duty.ADMIN


def role_required(view):
    @wraps(view)
    def guarded(request, *args, **kwargs):
        if level_of(request.user) is None:
            return JsonResponse({"error": "Ce compte n'a pas de rôle : contacter l'administrateur."}, status=403)
        return view(request, *args, **kwargs)
    return login_required(guarded)


class AdminOnly(BasePermission):
    message = "Réservé à l'administrateur."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and is_admin(request.user))


class RoleAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "E-mail (ou identifiant)"

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if level_of(user) is None:
            raise ValidationError("Ce compte n'a pas de rôle : contacter l'administrateur.", code="no_role")
