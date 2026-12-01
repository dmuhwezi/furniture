from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .loyalty import refund_order_points
from .models import Order, OrderItem, Product
from .tracking import record_order_event


@transaction.atomic
def release_order_reservations(order_id, *, restock):
    items = list(
        OrderItem.objects.select_for_update()
        .filter(order_id=order_id, inventory_reserved=True)
        .order_by("pk")
    )
    for item in items:
        if restock:
            Product.objects.filter(pk=item.product_id).update(
                stock=F("stock") + item.quantity
            )
        item.inventory_reserved = False
        item.save(update_fields=["inventory_reserved"])
    if restock:
        refund_order_points(order_id)
    return len(items)


@transaction.atomic
def expire_unpaid_mobile_money_orders(now=None):
    now = now or timezone.now()
    expired_orders = list(
        Order.objects.select_for_update()
        .filter(
            status=Order.Status.PLACED,
            payment_method__in=[
                Order.PaymentMethod.MTN_MOBILE_MONEY,
                Order.PaymentMethod.AIRTEL_MONEY,
            ],
            payment_status=Order.PaymentStatus.PENDING,
            reservation_expires_at__lte=now,
        )
        .order_by("pk")
    )
    for order in expired_orders:
        release_order_reservations(order.pk, restock=True)
        order.status = Order.Status.CANCELLED
        order.payment_status = Order.PaymentStatus.EXPIRED
        order.save(update_fields=["status", "payment_status"])
        record_order_event(
            order,
            status=Order.Status.CANCELLED,
            note="Unpaid Mobile Money reservation expired.",
        )
    return len(expired_orders)
