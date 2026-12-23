from django.urls import path
from .views import CookieRefreshView, LoginView, LogoutView, csrf_cookie, me

urlpatterns = [
    path("csrf/", csrf_cookie, name="csrf-cookie"),
    path("login/", LoginView.as_view(), name="login"),
    path("refresh/", CookieRefreshView.as_view(), name="token-refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("me/", me, name="me"),
]
