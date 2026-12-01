from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group
from django.db import transaction
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import path

from .forms import CustomQuoteForm, SupportReplyForm
from .models import (
    Category,
    CustomProductRequest,
    Order,
    OrderItem,
    Product,
    ProductCustomizationOption,
    ProductImage,
    SupportConversation,
    SupportMessage,
)


class StoreAdminSite(admin.AdminSite):
    site_header = "Modern Furniture administration"
    site_title = "Modern Furniture admin"
    index_title = "Store overview"
    index_template = "admin/store_index.html"

    def index(self, request, extra_context=None):
        context = {
            "pending_order_count": Order.objects.filter(
                status=Order.Status.PLACED
            ).count(),
            "open_conversation_count": SupportConversation.objects.filter(
                status=SupportConversation.Status.OPEN
            ).count(),
            "available_product_count": Product.objects.filter(
                available=True, stock__gt=0
            ).count(),
            "customer_count": get_user_model().objects.filter(is_staff=False).count(),
            "custom_request_count": CustomProductRequest.objects.filter(
                status__in=[
                    CustomProductRequest.Status.PENDING,
                    CustomProductRequest.Status.QUOTED,
                ]
            ).count(),
            "recent_orders": Order.objects.prefetch_related("items").order_by(
                "-created_at"
            )[:5],
            "custom_requests": CustomProductRequest.objects.filter(
                status__in=[
                    CustomProductRequest.Status.PENDING,
                    CustomProductRequest.Status.QUOTED,
                ]
            )
            .select_related("customer", "product")
            .order_by("-updated_at")[:5],
            "open_conversations": SupportConversation.objects.filter(
                status=SupportConversation.Status.OPEN
            )
            .select_related("customer", "product")
            .prefetch_related("messages__sender")
            .order_by("-updated_at")[:5],
        }
        context.update(extra_context or {})
        return super().index(request, context)

    def get_urls(self):
        custom_urls = [
            path(
                "support/<int:conversation_id>/reply/",
                self.admin_view(self.reply_to_conversation),
                name="support-reply",
            ),
            path(
                "custom-request/<int:request_id>/quote/",
                self.admin_view(self.quote_custom_request),
                name="custom-request-quote",
            ),
        ]
        return custom_urls + super().get_urls()

    def quote_custom_request(self, request, request_id):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        form = CustomQuoteForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Enter a valid quoted price in UGX.")
            return redirect("admin:index")

        with transaction.atomic():
            quote_request = get_object_or_404(
                CustomProductRequest.objects.select_for_update(),
                pk=request_id,
                status__in=[
                    CustomProductRequest.Status.PENDING,
                    CustomProductRequest.Status.QUOTED,
                ],
            )
            quote_request.quoted_unit_price = form.cleaned_data["quoted_unit_price"]
            quote_request.status = CustomProductRequest.Status.QUOTED
            quote_request.save(
                update_fields=["quoted_unit_price", "status", "updated_at"]
            )
        messages.success(
            request,
            f"Quote for {quote_request.product.name} saved. The customer can review it in their cart.",
        )
        return redirect("admin:index")

    def reply_to_conversation(self, request, conversation_id):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        conversation = get_object_or_404(
            SupportConversation, pk=conversation_id
        )
        form = SupportReplyForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Enter a reply of no more than 4,000 characters.")
            return redirect("admin:index")

        with transaction.atomic():
            SupportMessage.objects.create(
                conversation=conversation,
                sender=request.user,
                body=form.cleaned_data["message"],
                read_by_customer=False,
            )
            conversation.status = SupportConversation.Status.ANSWERED
            conversation.save(update_fields=["status", "updated_at"])
        messages.success(
            request,
            "Your reply was sent. The customer will see it in their message inbox.",
        )
        return redirect("admin:index")


store_admin_site = StoreAdminSite(name="admin")
store_admin_site.register(get_user_model(), UserAdmin)
store_admin_site.register(Group, GroupAdmin)


@admin.register(Category, site=store_admin_site)
class CategoryAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name"]


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ["image_url", "alt_text", "sort_order"]


class ProductCustomizationOptionInline(admin.TabularInline):
    model = ProductCustomizationOption
    extra = 1
    fields = ["kind", "value"]


@admin.register(Product, site=store_admin_site)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        "name", "category", "price", "compare_at_price", "stock", "featured",
        "available", "model_preview_available",
    ]
    list_filter = ["available", "category"]
    list_editable = ["price", "compare_at_price", "stock", "featured", "available"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name", "description"]
    inlines = [ProductImageInline, ProductCustomizationOptionInline]

    @admin.display(boolean=True, description="3D model")
    def model_preview_available(self, product):
        return product.has_3d_model


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = [
        "product",
        "product_name",
        "price",
        "quantity",
        "customizations",
        "custom_request",
    ]


@admin.register(Order, site=store_admin_site)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        "id", "customer_name", "email", "phone", "payment_method",
        "payment_status", "status", "created_at",
    ]
    list_filter = ["status", "payment_method", "payment_status", "created_at"]
    search_fields = ["customer_name", "email", "phone"]
    inlines = [OrderItemInline]


@admin.register(CustomProductRequest, site=store_admin_site)
class CustomProductRequestAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "product",
        "customer",
        "quantity",
        "status",
        "quoted_unit_price",
        "updated_at",
    ]
    list_filter = ["status", "created_at"]
    search_fields = ["product__name", "customer__email", "custom_details"]
    readonly_fields = [
        "customer",
        "product",
        "customizations",
        "custom_details",
        "quantity",
        "quoted_unit_price",
        "status",
        "created_at",
        "updated_at",
    ]


class SupportMessageInline(admin.TabularInline):
    model = SupportMessage
    extra = 1
    fields = ["sender", "body", "created_at"]
    readonly_fields = ["sender", "created_at"]


@admin.register(SupportConversation, site=store_admin_site)
class SupportConversationAdmin(admin.ModelAdmin):
    list_display = ["subject", "customer", "product", "status", "updated_at"]
    list_filter = ["status", "created_at"]
    search_fields = ["subject", "customer__email", "customer__first_name"]
    readonly_fields = ["customer", "product", "created_at", "updated_at"]
    inlines = [SupportMessageInline]

    def save_formset(self, request, form, formset, change):
        if formset.model is not SupportMessage:
            return super().save_formset(request, form, formset, change)

        messages_to_save = formset.save(commit=False)
        has_new_message = False
        for deleted_message in formset.deleted_objects:
            deleted_message.delete()
        for support_message in messages_to_save:
            if support_message._state.adding:
                support_message.sender = request.user
                support_message.read_by_customer = False
                has_new_message = True
            support_message.save()
        formset.save_m2m()
        if has_new_message:
            form.instance.status = SupportConversation.Status.ANSWERED
            form.instance.save(update_fields=["status", "updated_at"])
