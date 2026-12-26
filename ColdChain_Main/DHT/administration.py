"""API réservée à l'administrateur : comptes, seuils, journal d'événements."""
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from .mobile import BOTH
from .models import Duty, EventLog, Settings
from .roles import AdminOnly
from .services import log

PAGE = 50


class AccountSerializer(serializers.Serializer):
    """Création et modification d'un compte. Le rôle est obligatoire à la création et ne peut jamais être vidé."""
    username = serializers.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    first_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    last_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    email = serializers.EmailField()
    phone = serializers.RegexField(r"^\+?[0-9 .\-]{6,30}$", allow_blank=True, required=False,
                                   error_messages={"invalid": "Numéro de téléphone invalide."})
    role = serializers.ChoiceField(choices=Duty.ROLES)
    password = serializers.CharField(write_only=True, max_length=128)
    active = serializers.BooleanField(required=False)

    def validate_username(self, value):
        if self.instance:
            if value != self.instance.username:   # l'identifiant signe l'historique : il ne change pas
                raise serializers.ValidationError("L'identifiant ne peut pas être modifié.")
        elif User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Cet identifiant existe déjà.")
        return value

    def validate_email(self, value):
        others = User.objects.exclude(pk=self.instance.pk) if self.instance else User.objects.all()
        if others.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Cette adresse est déjà utilisée.")
        return value

    def validate_password(self, value):
        try:
            validate_password(value, self.instance)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from None
        return value


def account_dict(user):
    return {"id": user.pk, "username": user.username, "first_name": user.first_name, "last_name": user.last_name,
            "email": user.email, "phone": user.duty.phone, "role": user.duty.level,
            "role_label": user.duty.get_level_display(), "active": user.is_active}


def apply(user, data):
    for field in ("first_name", "last_name", "email"):
        if field in data:
            setattr(user, field, data[field])
    if "active" in data:
        user.is_active = data["active"]
    if "password" in data:
        user.set_password(data["password"])
    if "role" in data:   # le rôle administrateur ouvre aussi la consultation technique /admin/
        user.is_staff = user.is_superuser = data["role"] == Duty.ADMIN
    user.save()


@api_view(["GET", "POST"])
@authentication_classes(BOTH)
@permission_classes([AdminOnly])
@transaction.atomic
def users(request):
    if request.method == "GET":
        rows = User.objects.exclude(duty=None).select_related("duty").order_by("duty__level", "username")
        return Response({"users": [account_dict(u) for u in rows],
                         "roles": [{"value": value, "label": text} for value, text in Duty.ROLES]})
    form = AccountSerializer(data=request.data)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    user = User(username=data["username"])
    user._role_given = True   # le signal de createsuperuser n'a pas à choisir le rôle
    apply(user, data)
    Duty.objects.create(user=user, level=data["role"], phone=data.get("phone", ""))
    log("compte créé", actor=request.user.username, target=user.username, rôle=user.duty.get_level_display())
    return Response(account_dict(user), status=201)


@api_view(["PATCH"])
@authentication_classes(BOTH)
@permission_classes([AdminOnly])
@transaction.atomic
def user_detail(request, pk):
    user = User.objects.select_related("duty").exclude(duty=None).filter(pk=pk).first()
    if not user:
        return Response({"detail": "Compte introuvable."}, status=404)
    form = AccountSerializer(user, data=request.data, partial=True)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    loses_admin = user.duty.level == Duty.ADMIN and user.is_active and (
        data.get("role", Duty.ADMIN) != Duty.ADMIN or data.get("active") is False)
    if loses_admin and not Duty.objects.filter(level=Duty.ADMIN, user__is_active=True).exclude(user=user).exists():
        return Response({"detail": "Il doit rester au moins un administrateur actif."}, status=409)
    before = account_dict(user)
    apply(user, data)
    user.duty.level = data.get("role", user.duty.level)
    user.duty.phone = data.get("phone", user.duty.phone)
    user.duty.save()
    if data.get("active") is False or "password" in data:
        Token.objects.filter(user=user).delete()   # déconnecte aussi l'application téléphone
    after = account_dict(user)
    changes = {k: [before[k], after[k]] for k in after if after[k] != before[k] and k != "role"}
    if "password" in data:
        changes["mot de passe"] = "modifié"
    if changes:
        log("compte modifié", actor=request.user.username, target=user.username, changements=changes)
    return Response(after)


class ThresholdSerializer(serializers.ModelSerializer):
    class Meta:
        model = Settings
        fields = ["temp_min", "temp_max", "hum_min", "hum_max"]
        extra_kwargs = {"temp_min": {"min_value": -40, "max_value": 80}, "temp_max": {"min_value": -40, "max_value": 80},
                        "hum_min": {"min_value": 0, "max_value": 100}, "hum_max": {"min_value": 0, "max_value": 100}}

    def validate(self, data):
        value = lambda name: data.get(name, getattr(self.instance, name))
        if value("temp_min") >= value("temp_max") or value("hum_min") >= value("hum_max"):
            raise serializers.ValidationError("Le minimum doit être inférieur au maximum.")
        return data


@api_view(["GET", "PATCH"])
@authentication_classes(BOTH)
@permission_classes([AdminOnly])
@transaction.atomic
def thresholds(request):
    config = Settings.objects.get(pk=1)
    if request.method == "GET":
        return Response(ThresholdSerializer(config).data)
    before = ThresholdSerializer(config).data
    form = ThresholdSerializer(config, data=request.data, partial=True)
    form.is_valid(raise_exception=True)
    form.save()
    changes = {k: [before[k], form.data[k]] for k in before if before[k] != form.data[k]}
    if changes:
        log("seuils modifiés", actor=request.user.username, target="réfrigérateur 1", changements=changes)
    return Response(form.data)


@api_view(["GET"])
@authentication_classes(BOTH)
@permission_classes([AdminOnly])
def events(request):
    try:
        page = max(0, int(request.query_params.get("page", 0)))
    except ValueError:
        page = 0
    rows = EventLog.objects.order_by("-pk")
    if request.query_params.get("kind"):
        rows = rows.filter(kind=request.query_params["kind"])
    return Response({"count": rows.count(), "page": page, "page_size": PAGE,
                     "kinds": list(EventLog.objects.order_by("kind").values_list("kind", flat=True).distinct()),
                     "events": list(rows[page * PAGE:(page + 1) * PAGE].values(
                         "id", "at", "actor", "kind", "target", "details"))})
