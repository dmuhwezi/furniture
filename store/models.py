from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string


PRODUCT_STATIC_3D_MODELS = {"one-sitter": "store/models/one-sitter.glb"}


def generate_delivery_confirmation_code():
    return get_random_string(6, allowed_chars="0123456789")


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    class QualityTier(models.TextChoices):
        BASIC = "basic", "Basic"
        STANDARD = "standard", "Standard"
        PREMIUM = "premium", "Premium"
        LUXURY = "luxury", "Luxury"

    class DeliverySize(models.TextChoices):
        SMALL = "small", "Small"
        MEDIUM = "medium", "Medium"
        LARGE = "large", "Large / bulky"

    category = models.ForeignKey(
        Category, related_name="products", on_delete=models.PROTECT
    )
    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)
    description = models.TextField()
    material = models.CharField(
        max_length=120,
        blank=True,
        help_text="Primary furniture material, used in product comparisons.",
    )
    dimensions = models.CharField(
        max_length=120,
        blank=True,
        help_text="Product dimensions and units, for example 180 × 90 × 75 cm.",
    )
    quality_tier = models.CharField(
        max_length=12,
        choices=QualityTier.choices,
        blank=True,
        help_text="Quality tier shown in product comparisons.",
    )
    delivery_size = models.CharField(
        max_length=8,
        choices=DeliverySize.choices,
        default=DeliverySize.MEDIUM,
        help_text="Used to estimate delivery vehicle and handling charges.",
    )
    price = models.DecimalField(
        max_digits=12, decimal_places=0, verbose_name="price (UGX)"
    )
    compare_at_price = models.DecimalField(
        max_digits=12, decimal_places=0, null=True, blank=True,
        verbose_name="compare-at price (UGX)",
        validators=[MinValueValidator(0)],
        help_text="Optional original price. Set higher than the sale price to show a discount.",
    )
    image_url = models.URLField(
        blank=True,
        help_text="Use a clear photo of this furniture item alone, not a room scene or collage.",
    )
    model_3d = models.FileField(
        upload_to="product_models/",
        blank=True,
        validators=[FileExtensionValidator(["glb"])],
        help_text="Optional interactive 3D model. Upload a self-contained .glb furniture model.",
    )
    stock = models.PositiveIntegerField(default=0)
    available = models.BooleanField(default=True)
    made_to_order = models.BooleanField(
        default=False,
        help_text="Allow checkout when stock is insufficient and create a supplier/custom-production request for staff.",
    )
    supplier = models.ForeignKey(
        "Supplier",
        related_name="products",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("store:product_detail", args=[self.slug])

    @property
    def has_3d_model(self):
        return self.slug in PRODUCT_STATIC_3D_MODELS or bool(self.model_3d)

    @property
    def model_3d_url(self):
        static_model = PRODUCT_STATIC_3D_MODELS.get(self.slug)
        if static_model:
            return static(static_model)
        return self.model_3d.url if self.model_3d else ""

    @property
    def on_sale(self):
        return self.compare_at_price is not None and self.compare_at_price > self.price


class ProductImage(models.Model):
    product = models.ForeignKey(
        Product, related_name="gallery_images", on_delete=models.CASCADE
    )
    image_url = models.URLField(
        help_text="Link to a clear photo showing only this product."
    )
    alt_text = models.CharField(max_length=180, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.product.name} photo {self.pk}"


class ProductCustomizationOption(models.Model):
    class Kind(models.TextChoices):
        COLOR = "color", "Color"
        MATERIAL = "material", "Material"
        STYLE = "style", "Style"

    product = models.ForeignKey(
        Product, related_name="customization_options", on_delete=models.CASCADE
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    value = models.CharField(max_length=100)

    class Meta:
        ordering = ["kind", "value"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "kind", "value"],
                name="unique_product_customization_option",
            )
        ]

    def __str__(self):
        return f"{self.product.name}: {self.get_kind_display()} - {self.value}"


class Supplier(models.Model):
    name = models.CharField(max_length=180, unique=True)
    contact_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(default=0)
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CustomerProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="customer_profile",
        on_delete=models.CASCADE,
    )
    phone = models.CharField(max_length=16, unique=True)
    points_balance = models.PositiveIntegerField(default=0)
    marketing_opt_in = models.BooleanField(default=False)
    marketing_opt_in_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.email} ({self.phone})"


class SupportConversation(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ANSWERED = "answered", "Answered"
        CLOSED = "closed", "Closed"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="support_conversations",
        on_delete=models.CASCADE,
    )
    product = models.ForeignKey(
        Product,
        related_name="support_conversations",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    subject = models.CharField(max_length=180)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.OPEN
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name_plural = "support conversations"

    def __str__(self):
        return self.subject


class SupportMessage(models.Model):
    conversation = models.ForeignKey(
        SupportConversation, related_name="messages", on_delete=models.CASCADE
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="support_messages",
        on_delete=models.CASCADE,
    )
    body = models.TextField(max_length=4000)
    read_by_customer = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Message in conversation #{self.conversation_id}"


class CustomProductRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting quote"
        QUOTED = "quoted", "Quote ready"
        ACCEPTED = "accepted", "Accepted"
        CANCELLED = "cancelled", "Cancelled"
        ORDERED = "ordered", "Ordered"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="custom_product_requests",
        on_delete=models.CASCADE,
    )
    product = models.ForeignKey(
        Product, related_name="custom_requests", on_delete=models.PROTECT
    )
    customizations = models.JSONField(default=dict, blank=True)
    custom_details = models.TextField(max_length=1000, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    quoted_unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "custom furniture request"
        verbose_name_plural = "custom furniture requests"

    def __str__(self):
        return f"Custom {self.product.name} request #{self.pk}"


class DeliveryZone(models.Model):
    name = models.CharField(max_length=120, unique=True)
    distance_km = models.DecimalField(
        max_digits=7,
        decimal_places=1,
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Estimated one-way road distance from the Mbarara warehouse.",
    )
    base_fee = models.DecimalField(
        max_digits=12, decimal_places=0, default=0, validators=[MinValueValidator(0)]
    )
    fee_per_km = models.DecimalField(
        max_digits=10, decimal_places=0, default=0, validators=[MinValueValidator(0)]
    )
    small_item_surcharge = models.DecimalField(
        max_digits=10, decimal_places=0, default=0, validators=[MinValueValidator(0)]
    )
    medium_item_surcharge = models.DecimalField(
        max_digits=10, decimal_places=0, default=0, validators=[MinValueValidator(0)]
    )
    large_item_surcharge = models.DecimalField(
        max_digits=10, decimal_places=0, default=0, validators=[MinValueValidator(0)]
    )
    difficult_access_fee = models.DecimalField(
        max_digits=10, decimal_places=0, default=0, validators=[MinValueValidator(0)]
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["distance_km", "name"]

    def __str__(self):
        return self.name

    def calculate_fee(self, cart_items, *, difficult_access=False):
        size_fees = {
            Product.DeliverySize.SMALL: self.small_item_surcharge,
            Product.DeliverySize.MEDIUM: self.medium_item_surcharge,
            Product.DeliverySize.LARGE: self.large_item_surcharge,
        }
        fee = self.base_fee + self.distance_km * self.fee_per_km
        for item in cart_items:
            fee += size_fees[item["product"].delivery_size] * item["quantity"]
        if difficult_access:
            fee += self.difficult_access_fee
        return fee.quantize(Decimal("1"))


class PromotionCampaign(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE = "percentage", "Percentage"
        FIXED = "fixed", "Fixed amount"

    name = models.CharField(max_length=180)
    code = models.CharField(max_length=32, unique=True)
    description = models.TextField(blank=True)
    discount_type = models.CharField(max_length=12, choices=DiscountType.choices)
    discount_value = models.DecimalField(
        max_digits=12, decimal_places=0, validators=[MinValueValidator(1)]
    )
    products = models.ManyToManyField(
        Product, related_name="promotion_campaigns", blank=True
    )
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-starts_at", "name"]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def clean(self):
        super().clean()
        if (
            self.discount_type == self.DiscountType.PERCENTAGE
            and self.discount_value > 100
        ):
            raise ValidationError(
                {"discount_value": "A percentage discount cannot exceed 100%."}
            )
        if self.ends_at and self.starts_at and self.ends_at <= self.starts_at:
            raise ValidationError(
                {"ends_at": "The campaign end must be after its start."}
            )

    @property
    def is_live(self):
        now = timezone.now()
        return (
            self.active
            and self.starts_at <= now
            and (self.ends_at is None or self.ends_at > now)
        )

    def calculate_discount(self, cart_items):
        eligible_product_ids = set(self.products.values_list("pk", flat=True))
        eligible_total = sum(
            (
                item["line_total"]
                for item in cart_items
                if not eligible_product_ids
                or item["product"].pk in eligible_product_ids
            ),
            start=0,
        )
        if self.discount_type == self.DiscountType.PERCENTAGE:
            return (eligible_total * self.discount_value / 100).quantize(1)
        return min(eligible_total, self.discount_value)


class MarketingCampaign(models.Model):
    class Channel(models.TextChoices):
        WEBSITE = "website", "Website announcement"
        SMS = "sms", "SMS draft"
        WHATSAPP = "whatsapp", "WhatsApp draft"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        READY = "ready", "Ready for review"

    title = models.CharField(max_length=180)
    channel = models.CharField(max_length=12, choices=Channel.choices)
    body = models.TextField(max_length=4000)
    status = models.CharField(
        max_length=8, choices=Status.choices, default=Status.DRAFT
    )
    publish_on_site = models.BooleanField(default=False)
    promotion = models.ForeignKey(
        PromotionCampaign,
        related_name="marketing_campaigns",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class RoomInspiration(models.Model):
    class RoomType(models.TextChoices):
        LIVING = "living", "Living room"
        DINING = "dining", "Dining room"
        BEDROOM = "bedroom", "Bedroom"
        OUTDOOR = "outdoor", "Outdoor"
        OFFICE = "office", "Office"
        OTHER = "other", "Other"

    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)
    room_type = models.CharField(
        max_length=12, choices=RoomType.choices, default=RoomType.LIVING
    )
    description = models.TextField(blank=True)
    image = models.FileField(
        upload_to="room_inspiration/",
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
        help_text="Upload a room inspiration photo (JPG, PNG, or WebP).",
    )
    products = models.ManyToManyField(
        Product, related_name="room_inspirations", blank=True
    )
    active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "title"]

    def __str__(self):
        return self.title


class Order(models.Model):
    class Status(models.TextChoices):
        PLACED = "placed", "Placed"
        CONFIRMED = "confirmed", "Order confirmed"
        PREPARING = "preparing", "Furniture being prepared"
        DISPATCHED = "dispatched", "Dispatched"
        OUT_FOR_DELIVERY = "out_for_delivery", "Out for delivery"
        DELIVERED = "delivered", "Delivered"
        FAILED_DELIVERY = "failed_delivery", "Delivery issue"
        CANCELLED = "cancelled", "Cancelled"

    class VehicleType(models.TextChoices):
        SMALL_VAN = "small_van", "Small van"
        MEDIUM_TRUCK = "medium_truck", "Medium truck"
        LARGE_TRUCK = "large_truck", "Large truck"

    class PaymentMethod(models.TextChoices):
        CASH_ON_DELIVERY = "cod", "Cash on delivery"
        MTN_MOBILE_MONEY = "mtn", "MTN Mobile Money"
        AIRTEL_MONEY = "airtel", "Airtel Money"

    class PaymentStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        AWAITING_CONFIRMATION = "awaiting_confirmation", "Awaiting payment verification"
        PAID = "paid", "Paid"
        EXPIRED = "expired", "Expired"

    class DeliveryOption(models.TextChoices):
        DELIVERY = "delivery", "Delivery"
        DELIVERY_INSTALLATION = "delivery_installation", "Delivery and installation"
        DELIVERY_INSTALLATION_PACKAGING = (
            "delivery_installation_packaging",
            "Delivery, installation, and packaging removal",
        )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="orders",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    customer_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=16, blank=True)
    address = models.TextField()
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH_ON_DELIVERY,
    )
    payment_status = models.CharField(
        max_length=24, choices=PaymentStatus.choices, default=PaymentStatus.PENDING
    )
    payment_reference = models.CharField(max_length=100, blank=True)
    delivery_option = models.CharField(
        max_length=40,
        choices=DeliveryOption.choices,
        default=DeliveryOption.DELIVERY,
    )
    delivery_zone = models.ForeignKey(
        DeliveryZone,
        related_name="orders",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    requested_delivery_date = models.DateField(null=True, blank=True)
    difficult_access = models.BooleanField(default=False)
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    installation_fee = models.DecimalField(
        max_digits=12, decimal_places=0, default=0
    )
    packaging_removal_fee = models.DecimalField(
        max_digits=12, decimal_places=0, default=0
    )
    required_vehicle_type = models.CharField(
        max_length=16, choices=VehicleType.choices, blank=True
    )
    assigned_driver = models.CharField(max_length=150, blank=True)
    vehicle_registration = models.CharField(max_length=32, blank=True)
    delivery_confirmation_code = models.CharField(
        max_length=6,
        default=generate_delivery_confirmation_code,
        editable=False,
    )
    promotion = models.ForeignKey(
        PromotionCampaign,
        related_name="orders",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    promotion_discount = models.DecimalField(
        max_digits=12, decimal_places=0, default=0
    )
    redeemed_points = models.PositiveIntegerField(default=0)
    loyalty_discount = models.DecimalField(
        max_digits=12, decimal_places=0, default=0
    )
    reservation_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLACED
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                Lower("payment_reference"),
                condition=~Q(payment_reference=""),
                name="unique_nonempty_payment_reference",
            )
        ]

    def __str__(self):
        return f"Order #{self.pk} — {self.customer_name}"

    @property
    def total(self):
        service_fees = (
            self.delivery_fee + self.installation_fee + self.packaging_removal_fee
        )
        return sum(
            (item.line_total for item in self.items.all()),
            start=service_fees,
        ) - self.promotion_discount - self.loyalty_discount


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    product_name = models.CharField(max_length=180)
    price = models.DecimalField(
        max_digits=12, decimal_places=0, verbose_name="price (UGX)"
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    inventory_reserved = models.BooleanField(default=False)
    customizations = models.JSONField(default=dict, blank=True)
    custom_request = models.ForeignKey(
        CustomProductRequest,
        related_name="order_items",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    @property
    def line_total(self):
        return self.price * self.quantity

    def __str__(self):
        return f"{self.quantity} × {self.product_name}"


class OrderTrackingEvent(models.Model):
    order = models.ForeignKey(
        Order, related_name="tracking_events", on_delete=models.CASCADE
    )
    status = models.CharField(
        max_length=20, choices=Order.Status.choices, null=True, blank=True
    )
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="order_tracking_events",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"Order #{self.order_id} update"


class QualityInspection(models.Model):
    order = models.ForeignKey(
        Order, related_name="inspections", on_delete=models.CASCADE
    )
    inspector = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="furniture_inspections",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    condition_notes = models.TextField()
    matches_order = models.BooleanField(default=False)
    passed = models.BooleanField(default=False)
    inspected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-inspected_at", "-pk"]

    def clean(self):
        super().clean()
        if self.passed and not self.matches_order:
            raise ValidationError(
                {"passed": "An inspection can pass only when the item matches the order."}
            )

    def __str__(self):
        return f"Inspection for order #{self.order_id}"


class QualityInspectionPhoto(models.Model):
    inspection = models.ForeignKey(
        QualityInspection, related_name="photos", on_delete=models.CASCADE
    )
    image = models.FileField(
        upload_to="quality_inspections/",
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    caption = models.CharField(max_length=180, blank=True)

    def __str__(self):
        return f"Inspection photo for order #{self.inspection.order_id}"


class SupplierRequest(models.Model):
    class Status(models.TextChoices):
        NEEDS_REVIEW = "needs_review", "Needs supplier review"
        ORDERED = "ordered", "Supplier order placed"
        RECEIVED = "received", "Items received"
        CANCELLED = "cancelled", "Cancelled"

    order_item = models.OneToOneField(
        OrderItem, related_name="supplier_request", on_delete=models.CASCADE
    )
    supplier = models.ForeignKey(
        Supplier,
        related_name="requests",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    quantity = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.NEEDS_REVIEW
    )
    supplier_reference = models.CharField(max_length=120, blank=True)
    expected_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Supply request for {self.order_item.product_name}"


class DeliveryIssue(models.Model):
    class Reason(models.TextChoices):
        CUSTOMER_UNAVAILABLE = "customer_unavailable", "Customer unavailable"
        DAMAGED = "damaged", "Furniture damaged"
        INCORRECT_ITEM = "incorrect_item", "Incorrect furniture delivered"
        VEHICLE_BREAKDOWN = "vehicle_breakdown", "Vehicle breakdown"
        ADDRESS_CHANGED = "address_changed", "Delivery location changed"
        DELAYED = "delayed", "Delivery delayed"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"

    order = models.ForeignKey(
        Order, related_name="delivery_issues", on_delete=models.CASCADE
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reported_delivery_issues",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    reason = models.CharField(max_length=24, choices=Reason.choices)
    description = models.TextField(max_length=2000)
    status = models.CharField(
        max_length=8, choices=Status.choices, default=Status.OPEN
    )
    requested_delivery_date = models.DateField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_reason_display()} for order #{self.order_id}"


class DeliveryIssuePhoto(models.Model):
    issue = models.ForeignKey(
        DeliveryIssue, related_name="photos", on_delete=models.CASCADE
    )
    image = models.FileField(
        upload_to="delivery_issues/",
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    caption = models.CharField(max_length=180, blank=True)

    def __str__(self):
        return f"Delivery evidence for order #{self.issue.order_id}"


class LoyaltyTransaction(models.Model):
    class Kind(models.TextChoices):
        EARN = "earn", "Points earned"
        REDEEM = "redeem", "Points redeemed"
        REFUND = "refund", "Redemption refunded"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="loyalty_transactions",
        on_delete=models.CASCADE,
    )
    order = models.ForeignKey(
        Order,
        related_name="loyalty_transactions",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    kind = models.CharField(max_length=8, choices=Kind.choices)
    points = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "kind"],
                condition=Q(order__isnull=False),
                name="unique_order_loyalty_transaction_kind",
            )
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.points} points"


class StoreSettings(models.Model):
    mtn_payment_number = models.CharField(
        max_length=32,
        blank=True,
        help_text="Merchant number customers should use for MTN Mobile Money.",
    )
    mtn_payment_instructions = models.TextField(
        blank=True,
        help_text="Instructions displayed to customers paying by MTN Mobile Money.",
    )
    airtel_payment_number = models.CharField(
        max_length=32,
        blank=True,
        help_text="Merchant number customers should use for Airtel Money.",
    )
    airtel_payment_instructions = models.TextField(
        blank=True,
        help_text="Instructions displayed to customers paying by Airtel Money.",
    )
    delivery_fee = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Standard delivery fee in UGX.",
    )
    installation_fee = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Additional installation fee in UGX.",
    )
    packaging_removal_fee = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Additional fee for removing furniture packaging.",
    )
    low_stock_threshold = models.PositiveIntegerField(
        default=5,
        help_text="Show an admin alert when a product has this many available units or fewer.",
    )

    class Meta:
        verbose_name = "store settings"
        verbose_name_plural = "store settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        return super().save(*args, **kwargs)

    @classmethod
    def current(cls):
        return cls.objects.filter(pk=1).first()

    def __str__(self):
        return "Store settings"
