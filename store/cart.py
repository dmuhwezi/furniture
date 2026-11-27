from decimal import Decimal

from .models import Product


class Cart:
    SESSION_KEY = "cart"

    def __init__(self, request):
        self.session = request.session
        self.items = self.session.get(self.SESSION_KEY, {})

    def add(self, product_id, quantity=1, replace=False):
        key = str(product_id)
        current = int(self.items.get(key, 0))
        self.items[key] = quantity if replace else current + quantity
        self.save()

    def remove(self, product_id):
        self.items.pop(str(product_id), None)
        self.save()

    def clear(self):
        self.items = {}
        self.save()

    def save(self):
        self.session[self.SESSION_KEY] = self.items
        self.session.modified = True

    def __iter__(self):
        products = Product.objects.filter(
            id__in=self.items.keys(), available=True
        ).select_related("category")
        for product in products:
            quantity = int(self.items[str(product.id)])
            yield {
                "product": product,
                "quantity": quantity,
                "line_total": product.price * quantity,
            }

    @property
    def total(self):
        return sum((item["line_total"] for item in self), Decimal("0"))

    @property
    def is_empty(self):
        return not any(self.items.values())
