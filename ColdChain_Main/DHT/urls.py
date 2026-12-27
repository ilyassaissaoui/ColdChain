from django.urls import path
from rest_framework_simplejwt.views import TokenBlacklistView, TokenRefreshView
from . import accounts, administration, api, mobile, views
from .serializers import LegacySerializer

urlpatterns = [
    path("test/", views.test),
    path("post/", api.Dhtviews.as_view()),
    path("list/", api.Dlist),
    path("api/measurements/", api.Dhtviews.as_view()),
    path("api/tick/", api.Tick),
    path("api/users/", administration.users),
    path("api/users/<int:pk>/", administration.user_detail),
    path("api/thresholds/", administration.thresholds),
    path("api/events/", administration.events),
    path("api/auth/token/", accounts.login),
    path("api/auth/refresh/", TokenRefreshView.as_view()),
    path("api/auth/logout/", TokenBlacklistView.as_view()),
    path("api/auth/forgot/", accounts.forgot_password),
    path("api/profile/", accounts.profile),
    path("api/profile/password/", accounts.change_password),
    path("api/devices/", mobile.devices),
    path("api/devices/test/", mobile.test_alarm),
    path("api/state/", mobile.state),
    path("api/alarms/receipt/", mobile.receipt),
    path("api/conversations/", mobile.conversations),
    path("api/alarms/<int:pk>/<str:action>/", mobile.alarm_event),
    path("api/chat/", mobile.chat),
    path("api/get", api.Dlist),
    path("api/post", api.Dhtviews.as_view(serializer_class=LegacySerializer)),
]

from django.contrib.auth.views import LogoutView

urlpatterns += [
    path("", views.home),
    path("mesures/", views.home),
    path("incidents/", views.home),
    path("incidents/<int:pk>/", views.home),
    path("profil/", views.home),
    path("comptes/", views.admin_page),
    path("seuils/", views.admin_page),
    path("journal/", views.admin_page),
    path("api/incidents/", views.incident_list),
    path("api/incidents/<int:pk>/", views.incident_detail),
    path("login/", accounts.SiteLogin.as_view()),
    path("mot-de-passe-oublie/", accounts.ForgotPassword.as_view()),
    path("nouveau-mot-de-passe/<uidb64>/<token>/", accounts.NewPassword.as_view(), name="nouveau-mot-de-passe"),
    path("logout/", LogoutView.as_view()),
    path("dashboard/", views.dashboard),
    path("incidents/<int:pk>/actions/", views.intervene),
    path("export/<str:kind>/", views.export),
]
