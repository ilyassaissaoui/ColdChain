"""Connexion par e-mail, jetons JWT de l'application téléphone, mot de passe oublié et profil."""
from django.conf import settings
from django.contrib.auth import authenticate, update_session_auth_hash
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView, PasswordResetConfirmView, PasswordResetView
from django.db import transaction
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from .administration import AccountSerializer, account_dict
from .roles import BOTH, RoleAuthenticationForm, is_admin, level_of
from .services import log


class EmailBackend(ModelBackend):
    """Accepte l'adresse e-mail ; l'identifiant reste valable pour un compte sans adresse (createsuperuser, setup_monitor)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username and "@" in username:
            found = list(User.objects.filter(email__iexact=username.strip()).values_list("username", flat=True)[:2])
            if len(found) == 1:
                username = found[0]
        return super().authenticate(request, username=username, password=password, **kwargs)


# --- Freins aux essais répétés (par adresse IP, ou par compte une fois connecté) ---

class LoginThrottle(AnonRateThrottle):
    scope, rate = "login", "20/min"


class ResetThrottle(AnonRateThrottle):
    scope, rate = "reset", "10/hour"


class PasswordThrottle(UserRateThrottle):
    scope, rate = "password", "10/min"


# --- Application téléphone ----------------------------------------------------

def token_pair(user):
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
@throttle_classes([LoginThrottle])
def login(request):
    user = authenticate(request, username=str(request.data.get("email", "")), password=str(request.data.get("password", "")))
    if not user or level_of(user) is None:
        return Response({"detail": "E-mail ou mot de passe incorrect."}, status=400)
    log("connexion", actor=user.username, target="application téléphone")
    return Response({**token_pair(user), "username": user.username, "role": user.duty.get_level_display(),
                     "admin": is_admin(user)})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
@throttle_classes([ResetThrottle])
def forgot_password(request):
    """Même réponse que l'adresse existe ou non, pour ne pas révéler les comptes."""
    form = PasswordResetForm(request.data)
    if not form.is_valid():
        return Response({"detail": "Adresse e-mail invalide."}, status=400)
    form.save(request=request, **RESET_MAIL)
    return Response({"detail": "Si un compte utilise cette adresse, un e-mail vient d'être envoyé. Le lien est valable 1 heure."})


# --- Profil -------------------------------------------------------------------

class ProfileSerializer(AccountSerializer):
    """Ce que chacun peut changer lui-même. Le rôle et l'identifiant restent à l'administrateur."""
    username = role = password = active = None


def profile_dict(user):
    return {**account_dict(user), "admin": is_admin(user)}


@api_view(["GET", "PATCH"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
@throttle_classes([])
@transaction.atomic
def profile(request):
    user = request.user
    if level_of(user) is None:
        return Response({"detail": "Ce compte n'a pas de rôle."}, status=403)
    if request.method == "GET":
        return Response(profile_dict(user))
    form = ProfileSerializer(user, data=request.data, partial=True)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    # L'adresse sert à se connecter et à récupérer le mot de passe : la changer demande le mot de passe actuel.
    if data.get("email", user.email) != user.email:
        if not PasswordThrottle().allow_request(request, None):
            return Response({"detail": "Trop d'essais. Réessayer dans une minute."}, status=429)
        if not user.check_password(str(request.data.get("current_password", ""))):
            return Response({"current_password": ["Mot de passe actuel incorrect."]}, status=400)
    before = profile_dict(user)
    user.email = data.get("email", user.email)
    user.save(update_fields=["email"])
    user.duty.phone = data.get("phone", user.duty.phone)
    user.duty.save(update_fields=["phone"])
    after = profile_dict(user)
    changes = {k: [before[k], after[k]] for k in after if after[k] != before[k]}
    if changes:
        log("profil modifié", actor=user.username, target=user.username, changements=changes)
    return Response(after)


@api_view(["POST"])
@authentication_classes(BOTH)
@permission_classes([IsAuthenticated])
@throttle_classes([PasswordThrottle])
@transaction.atomic
def change_password(request):
    """Les autres appareils connectés avec l'ancien mot de passe sont déconnectés ; celui-ci reste connecté."""
    user = request.user
    if level_of(user) is None:
        return Response({"detail": "Ce compte n'a pas de rôle."}, status=403)
    if not user.check_password(str(request.data.get("current_password", ""))):
        return Response({"current_password": ["Mot de passe actuel incorrect."]}, status=400)
    form = AccountSerializer(user, data={"password": request.data.get("password", "")}, partial=True)
    form.is_valid(raise_exception=True)
    user.set_password(form.validated_data["password"])
    user.save(update_fields=["password"])
    log("mot de passe modifié", actor=user.username, target=user.username)
    if request.auth:   # application téléphone : ses anciens jetons ne valent plus rien, en voici de nouveaux
        return Response(token_pair(user))
    update_session_auth_hash(request, user)
    return Response({"ok": True})


# --- Pages web de connexion et de mot de passe oublié ---------------------------

class Limited:
    """Applique aux formulaires web le même frein qu'à l'API."""
    throttle = None

    def post(self, request, *args, **kwargs):
        if not self.throttle().allow_request(request, self):
            return self.render_to_response(self.get_context_data(form=self.get_form_class()(), limited=True), status=429)
        return super().post(request, *args, **kwargs)


class SiteLogin(Limited, LoginView):
    authentication_form = RoleAuthenticationForm
    throttle = LoginThrottle


# Hors mode DEBUG, le site est servi en HTTPS derrière un proxy : le lien doit l'être aussi.
RESET_MAIL = {"subject_template_name": "compte/oublie_objet.txt", "email_template_name": "compte/oublie_email.txt",
              "use_https": not settings.DEBUG}


class ForgotPassword(Limited, PasswordResetView):
    template_name = "compte/oublie.html"
    throttle = ResetThrottle

    def form_valid(self, form):
        form.save(request=self.request, **RESET_MAIL)
        return self.render_to_response({"sent": True})


class NewPassword(PasswordResetConfirmView):
    template_name = "compte/nouveau.html"
    success_url = "/login/?modifie=1"

    def form_valid(self, form):
        response = super().form_valid(form)
        log("mot de passe réinitialisé", actor=self.user.username, target=self.user.username)
        return response
