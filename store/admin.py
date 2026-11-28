from django.contrib import admin

from .models import Category, Order, OrderItem, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        "name", "category", "price", "compare_at_price", "stock", "featured",
        "available", "model_preview_available",
    ]
    list_filter = ["available", "category"]
    list_editable = ["price", "compare_at_price", "stock", "featured", "available"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name", "description"]

    @admin.display(boolean=True, description="3D model")
    def model_preview_available(self, product):
        return product.has_3d_model


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ["product", "product_name", "price", "quantity"]


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["id", "customer_name", "email", "status", "created_at"]
    list_filter = ["status", "created_at"]
    search_fields = ["customer_name", "email"]
    inlines = [OrderItemInline]
