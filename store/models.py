from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.urls import reverse


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    class ModelGenerationStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        SUCCEEDED = "SUCCEEDED", "Succeeded"
        FAILED = "FAILED", "Failed"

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
    image_url = models.URLField(blank=True)
    model_3d = models.FileField(
        upload_to="product_models/",
        blank=True,
        validators=[FileExtensionValidator(["glb"])],
        help_text="Optional interactive 3D model. Upload a self-contained .glb furniture model.",
    )
    model_generation_task_id = models.CharField(max_length=100, blank=True)
    model_generation_status = models.CharField(
        max_length=16,
        choices=ModelGenerationStatus.choices,
        blank=True,
    )
    model_generation_progress = models.PositiveSmallIntegerField(default=0)
    model_generation_error = models.TextField(blank=True)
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
    def on_sale(self):
        return self.compare_at_price is not None and self.compare_at_price > self.price


class ProductReferenceImage(models.Model):
    product = models.ForeignKey(
        Product, related_name="reference_images", on_delete=models.CASCADE
    )
    image = models.FileField(
        upload_to="product_reference_images/",
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    sort_order = models.PositiveSmallIntegerField(
        default=0,
        help_text="Put the front view first by giving it the lowest number.",
    )

    class Meta:
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return f"{self.product.name} reference image {self.sort_order + 1}"


class Order(models.Model):
    class Status(models.TextChoices):
        PLACED = "placed", "Placed"
        PROCESSING = "processing", "Processing"
        SHIPPED = "shipped", "Shipped"
        CANCELLED = "cancelled", "Cancelled"

    customer_name = models.CharField(max_length=150)
    email = models.EmailField()
    address = models.TextField()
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

    @property
    def line_total(self):
        return self.price * self.quantity

    def __str__(self):
        return f"{self.quantity} × {self.product_name}"
