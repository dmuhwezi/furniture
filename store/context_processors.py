from django.conf import settings

from .models import SupportMessage


def cart_count(request):
    cart = request.session.get("cart", {})
    support_unread_count = 0
    if request.user.is_authenticated and not request.user.is_staff:
        support_unread_count = SupportMessage.objects.filter(
            conversation__customer=request.user,
            sender__is_staff=True,
            read_by_customer=False,
        ).count()
    return {
        "cart_count": sum(int(quantity) for quantity in cart.values()),
        "support_unread_count": support_unread_count,
        "store_admin_phone": settings.STORE_ADMIN_PHONE,
    }
