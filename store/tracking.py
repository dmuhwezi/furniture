from .models import OrderTrackingEvent


def record_order_event(order, *, status=None, note="", user=None):
    return OrderTrackingEvent.objects.create(
        order=order,
        status=status,
        note=note.strip(),
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )
