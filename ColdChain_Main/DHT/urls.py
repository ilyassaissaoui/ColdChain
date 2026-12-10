from django.urls import path
from . import api, mobile, views
from .serializers import LegacySerializer

urlpatterns = [
    path("test/", views.test),
    path("post/", api.Dhtviews.as_view()),
    path("list/", api.Dlist),
    path("api/tick/", api.Tick),
    path("api/auth/token/", mobile.login),
    path("api/devices/", mobile.devices),
    path("api/devices/test/", mobile.test_alarm),
    path("api/state/", mobile.state),
    path("api/alarms/<int:pk>/<str:action>/", mobile.alarm_event),
    path("api/chat/", mobile.chat),
    path("api/get", api.Dlist),
    path("api/post", api.Dhtviews.as_view(serializer_class=LegacySerializer)),
]

from django.contrib.auth.views import LoginView, LogoutView

urlpatterns += [
    path("", views.home),
    path("login/", LoginView.as_view()),
    path("logout/", LogoutView.as_view()),
    path("dashboard/", views.dashboard),
    path("incidents/<int:pk>/actions/", views.intervene),
    path("export/<str:kind>/", views.export),
]
