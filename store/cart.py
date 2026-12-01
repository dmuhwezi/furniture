import hashlib
import json
from decimal import Decimal

from .models import CustomProductRequest, Product


class Cart:
    SESSION_KEY = "cart"
    ACTIVE_QUOTE_STATUSES = [
        CustomProductRequest.Status.PENDING,
        CustomProductRequest.Status.QUOTED,
        CustomProductRequest.Status.ACCEPTED,
    ]

    def __init__(self, request):
        self.request = request
        self.session = request.session
        raw_items = self.session.get(self.SESSION_KEY, {})
        self.items = {}

        if not isinstance(raw_items, dict):
            return

        for line_id, saved_item in raw_items.items():
            if isinstance(saved_item, dict):
                product_id = saved_item.get("product_id")
                quantity = saved_item.get("quantity")
                customizations = saved_item.get("customizations", {})
            else:
                product_id = line_id
                quantity = saved_item
                customizations = {}
            try:
                product_id = int(product_id)
                quantity = int(quantity)
            except (TypeError, ValueError):
                continue
            if product_id < 1 or quantity < 1:
                continue
            if not isinstance(customizations, dict):
                customizations = {}
            self.items[str(line_id)] = {
                "product_id": product_id,
                "quantity": quantity,
                "customizations": customizations,
            }

    def add(self, product_id, quantity=1, customizations=None, replace=False):
        customizations = customizations or {}
        if customizations:
            serialized = json.dumps(
                customizations, sort_keys=True, separators=(",", ":")
            )
            suffix = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:12]
            line_id = f"{product_id}-{suffix}"
        else:
            line_id = str(product_id)

        current = self.items.get(line_id, {}).get("quantity", 0)
        self.items[line_id] = {
            "product_id": int(product_id),
            "quantity": quantity if replace else current + quantity,
            "customizations": customizations,
        }
        self.save()
        return line_id

    def update(self, line_id, quantity):
        line = self.items.get(str(line_id))
        if not line:
            return False
        line["quantity"] = quantity
        self.save()
        return True

    def remove(self, line_id):
        self.items.pop(str(line_id), None)
        self.save()

    def clear(self):
        self.items = {}
        self.save()

    def save(self):
        self.session[self.SESSION_KEY] = self.items
        self.session.modified = True

    @property
    def count(self):
        regular_quantity = sum(item["quantity"] for item in self.items.values())
        quote_quantity = 0
        if self.request.user.is_authenticated:
            quote_quantity = sum(
                CustomProductRequest.objects.filter(
                    customer=self.request.user,
                    status__in=self.ACTIVE_QUOTE_STATUSES,
                ).values_list("quantity", flat=True)
            )
        return regular_quantity + quote_quantity

    def __iter__(self):
        products = Product.objects.filter(
            id__in=[item["product_id"] for item in self.items.values()],
            available=True,
        ).select_related("category").prefetch_related("gallery_images")
        products_by_id = {product.id: product for product in products}

        for line_id, saved_item in self.items.items():
            product = products_by_id.get(saved_item["product_id"])
            if not product:
                continue
            quantity = saved_item["quantity"]
            gallery_images = product.gallery_images.all()
            image_url = product.image_url or (
                gallery_images[0].image_url if gallery_images else ""
            )
            yield {
                "line_id": line_id,
                "product": product,
                "image_url": image_url,
                "quantity": quantity,
                "unit_price": product.price,
                "line_total": product.price * quantity,
                "customizations": saved_item["customizations"],
                "custom_details": "",
                "is_quote": False,
                "quote_request": None,
            }

        if self.request.user.is_authenticated:
            requests = (
                CustomProductRequest.objects.filter(
                    customer=self.request.user,
                    status__in=self.ACTIVE_QUOTE_STATUSES,
                )
                .select_related("product", "product__category")
                .prefetch_related("product__gallery_images")
                .order_by("created_at")
            )
            for quote_request in requests:
                accepted = quote_request.status == CustomProductRequest.Status.ACCEPTED
                unit_price = (
                    quote_request.quoted_unit_price if accepted else None
                )
                gallery_images = quote_request.product.gallery_images.all()
                image_url = quote_request.product.image_url or (
                    gallery_images[0].image_url if gallery_images else ""
                )
                yield {
                    "line_id": f"quote-{quote_request.id}",
                    "product": quote_request.product,
                    "image_url": image_url,
                    "quantity": quote_request.quantity,
                    "unit_price": unit_price,
                    "line_total": (
                        unit_price * quote_request.quantity if accepted else None
                    ),
                    "customizations": quote_request.customizations,
                    "custom_details": quote_request.custom_details,
                    "is_quote": True,
                    "quote_request": quote_request,
                }

    @property
    def checkout_items(self):
        return [
            item
            for item in self
            if not item["is_quote"]
            or item["quote_request"].status == CustomProductRequest.Status.ACCEPTED
        ]

    @property
    def fixed_total(self):
        return sum(
            (
                item["line_total"]
                for item in self
                if item["is_quote"] and item["line_total"] is not None
            ),
            Decimal("0"),
        )

    @property
    def total(self):
        return sum(
            (
                item["line_total"]
                for item in self.checkout_items
                if item["line_total"] is not None
            ),
            Decimal("0"),
        )

    @property
    def is_empty(self):
        return self.count == 0
