from decimal import Decimal

from django.db import transaction

from .models import CustomerProfile, LoyaltyTransaction, Order


@transaction.atomic
def award_order_points(order):
    if (
        order.status != Order.Status.DELIVERED
        or order.payment_status != Order.PaymentStatus.PAID
        or not order.customer_id
    ):
        return 0

    profile = CustomerProfile.objects.select_for_update().filter(
        user_id=order.customer_id
    ).first()
    if not profile or LoyaltyTransaction.objects.filter(
        order=order, kind=LoyaltyTransaction.Kind.EARN
    ).exists():
        return 0

    eligible_spend = max(
        sum((item.line_total for item in order.items.all()), start=Decimal("0"))
        - order.promotion_discount,
        Decimal("0"),
    )
    points = int(eligible_spend // Decimal("100"))
    if not points:
        return 0

    LoyaltyTransaction.objects.create(
        customer_id=order.customer_id,
        order=order,
        kind=LoyaltyTransaction.Kind.EARN,
        points=points,
    )
    profile.points_balance += points
    profile.save(update_fields=["points_balance"])
    return points


@transaction.atomic
def refund_order_points(order_id):
    redemption = LoyaltyTransaction.objects.filter(
        order_id=order_id, kind=LoyaltyTransaction.Kind.REDEEM
    ).first()
    if not redemption or LoyaltyTransaction.objects.filter(
        order_id=order_id, kind=LoyaltyTransaction.Kind.REFUND
    ).exists():
        return 0

    profile = CustomerProfile.objects.select_for_update().filter(
        user_id=redemption.customer_id
    ).first()
    if not profile:
        return 0

    LoyaltyTransaction.objects.create(
        customer_id=redemption.customer_id,
        order_id=order_id,
        kind=LoyaltyTransaction.Kind.REFUND,
        points=redemption.points,
    )
    profile.points_balance += redemption.points
    profile.save(update_fields=["points_balance"])
    return redemption.points
