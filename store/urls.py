from django.contrib.auth.views import LoginView
from django.urls import path

from . import views
from .forms import CustomerAuthenticationForm

app_name = "store"

urlpatterns = [
    path("", views.product_list, name="product_list"),
    path(
        "featured/",
        views.product_collection,
        {"collection": "featured"},
        name="featured",
    ),
    path(
        "offers/",
        views.product_collection,
        {"collection": "offers"},
        name="offers",
    ),
    path(
        "weekend-drop/",
        views.product_collection,
        {"collection": "weekend-drop"},
        name="weekend_drop",
    ),
    path("about/", views.about, name="about"),
    path(
        "register/",
        views.register,
        name="register",
    ),
    path(
        "login/",
        LoginView.as_view(
            template_name="store/login.html",
            authentication_form=CustomerAuthenticationForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path("logout/", views.logout_customer, name="logout"),
    path("account/", views.account, name="account"),
    path("support/", views.support_inbox, name="support_inbox"),
    path("support/new/", views.support_new, name="support_new"),
    path(
        "support/<int:conversation_id>/",
        views.support_thread,
        name="support_thread",
    ),
    path("category/<slug:slug>/", views.product_list, name="category"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
    path("cart/", views.cart_detail, name="cart_detail"),
    path("cart/add/<int:product_id>/", views.cart_add, name="cart_add"),
    path("cart/update/<int:product_id>/", views.cart_update, name="cart_update"),
    path("cart/remove/<int:product_id>/", views.cart_remove, name="cart_remove"),
    path("checkout/", views.checkout, name="checkout"),
    path("order/<int:order_id>/", views.order_confirmation, name="order_confirmation"),
]
