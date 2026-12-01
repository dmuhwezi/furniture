from django.conf import settings
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.templatetags.static import static
from django.urls import reverse


PRODUCT_STATIC_3D_MODELS = {"one-sitter": "store/models/one-sitter.glb"}


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category, related_name="products", on_delete=models.PROTECT
    )
    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)
    description = models.TextField()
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


class CustomerProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="customer_profile",
        on_delete=models.CASCADE,
    )
    phone = models.CharField(max_length=16, unique=True)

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


class Order(models.Model):
    class Status(models.TextChoices):
        PLACED = "placed", "Placed"
        PROCESSING = "processing", "Processing"
        SHIPPED = "shipped", "Shipped"
        CANCELLED = "cancelled", "Cancelled"

    class PaymentMethod(models.TextChoices):
        CASH_ON_DELIVERY = "cod", "Cash on delivery"

    class PaymentStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"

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
        max_length=12, choices=PaymentStatus.choices, default=PaymentStatus.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLACED
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order #{self.pk} — {self.customer_name}"

    @property
    def total(self):
        return sum((item.line_total for item in self.items.all()), start=0)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    product_name = models.CharField(max_length=180)
    price = models.DecimalField(
        max_digits=12, decimal_places=0, verbose_name="price (UGX)"
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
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
