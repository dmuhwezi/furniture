from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group
from django.db import transaction
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import path

from .forms import SupportReplyForm
from .models import (
    Category,
    Order,
    OrderItem,
    Product,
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
            "recent_orders": Order.objects.prefetch_related("items").order_by(
                "-created_at"
            )[:5],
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
        ]
        return custom_urls + super().get_urls()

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

    @admin.display(boolean=True, description="3D model")
    def model_preview_available(self, product):
        return product.has_3d_model


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ["product", "product_name", "price", "quantity"]


@admin.register(Order, site=store_admin_site)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        "id", "customer_name", "email", "phone", "payment_method",
        "payment_status", "status", "created_at",
    ]
    list_filter = ["status", "payment_method", "payment_status", "created_at"]
    search_fields = ["customer_name", "email", "phone"]
    inlines = [OrderItemInline]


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
