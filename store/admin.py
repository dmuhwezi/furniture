from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group
from django.db import transaction
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import path
from django.utils.crypto import constant_time_compare

from .forms import CustomQuoteForm, SupportReplyForm
from .models import (
    Category,
    CustomProductRequest,
    DeliveryIssue,
    DeliveryIssuePhoto,
    DeliveryZone,
    LoyaltyTransaction,
    MarketingCampaign,
    Order,
    OrderItem,
    Product,
    ProductCustomizationOption,
    ProductImage,
    PromotionCampaign,
    QualityInspection,
    QualityInspectionPhoto,
    RoomInspiration,
    StoreSettings,
    Supplier,
    SupplierRequest,
    SupportConversation,
    SupportMessage,
)
from .inventory import expire_unpaid_mobile_money_orders, release_order_reservations
from .loyalty import award_order_points
from .tracking import record_order_event


class StoreAdminSite(admin.AdminSite):
    site_header = "Modern Furniture administration"
    site_title = "Modern Furniture admin"
    index_title = "Store overview"
    index_template = "admin/store_index.html"

    def index(self, request, extra_context=None):
        expire_unpaid_mobile_money_orders()
        store_settings = StoreSettings.current()
        low_stock_threshold = (
            store_settings.low_stock_threshold if store_settings else 5
        )
        context = {
            "pending_order_count": Order.objects.filter(
                status__in=[Order.Status.PLACED, Order.Status.CONFIRMED]
            ).count(),
            "open_conversation_count": SupportConversation.objects.filter(
                status=SupportConversation.Status.OPEN
            ).count(),
            "available_product_count": Product.objects.filter(
                available=True, stock__gt=0
            ).count(),
            "made_to_order_count": Product.objects.filter(
                available=True, made_to_order=True
            ).count(),
            "out_of_stock_count": Product.objects.filter(
                available=True, stock=0, made_to_order=False
            ).count(),
            "out_of_stock_products": Product.objects.filter(
                available=True, stock=0, made_to_order=False
            ).order_by("name")[:8],
            "low_stock_threshold": low_stock_threshold,
            "low_stock_products": Product.objects.filter(
                available=True,
                stock__gt=0,
                stock__lte=low_stock_threshold,
            ).order_by("stock", "name")[:8],
            "reserved_unit_count": OrderItem.objects.filter(
                inventory_reserved=True,
                order__status__in=[
                    Order.Status.PLACED,
                    Order.Status.CONFIRMED,
                ],
            ).aggregate(total=Sum("quantity"))["total"]
            or 0,
            "reserved_items": OrderItem.objects.filter(
                inventory_reserved=True,
                order__status__in=[
                    Order.Status.PLACED,
                    Order.Status.CONFIRMED,
                ],
            )
            .select_related("product", "order")
            .order_by("product__name")[:10],
            "awaiting_payment_count": Order.objects.filter(
                status=Order.Status.PLACED,
                payment_status=Order.PaymentStatus.AWAITING_CONFIRMATION
            ).count(),
            "payment_review_orders": Order.objects.filter(
                status=Order.Status.PLACED,
                payment_status=Order.PaymentStatus.AWAITING_CONFIRMATION
            ).order_by("-created_at")[:8],
            "store_settings": store_settings,
            "customer_count": get_user_model().objects.filter(is_staff=False).count(),
            "custom_request_count": CustomProductRequest.objects.filter(
                status__in=[
                    CustomProductRequest.Status.PENDING,
                    CustomProductRequest.Status.QUOTED,
                ]
            ).count(),
            "supplier_request_count": SupplierRequest.objects.filter(
                status=SupplierRequest.Status.NEEDS_REVIEW
            ).count(),
            "supplier_requests": SupplierRequest.objects.filter(
                status=SupplierRequest.Status.NEEDS_REVIEW
            )
            .select_related("order_item", "order_item__order", "supplier")
            .order_by("-created_at")[:6],
            "open_delivery_issue_count": DeliveryIssue.objects.filter(
                status=DeliveryIssue.Status.OPEN
            ).count(),
            "open_delivery_issues": DeliveryIssue.objects.filter(
                status=DeliveryIssue.Status.OPEN
            )
            .select_related("order")
            .order_by("-created_at")[:6],
            "inspection_due_count": Order.objects.filter(
                status=Order.Status.PREPARING
            )
            .exclude(inspections__passed=True, inspections__matches_order=True)
            .distinct()
            .count(),
            "marketing_opt_in_count": get_user_model().objects.filter(
                customer_profile__marketing_opt_in=True, is_staff=False
            ).count(),
            "marketing_campaign_count": MarketingCampaign.objects.filter(
                status=MarketingCampaign.Status.DRAFT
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
            path(
                "order/<int:order_id>/confirm-payment/",
                self.admin_view(self.confirm_mobile_payment),
                name="confirm-mobile-payment",
            ),
            path(
                "order/<int:order_id>/reject-payment/",
                self.admin_view(self.reject_mobile_payment),
                name="reject-mobile-payment",
            ),
        ]
        return custom_urls + super().get_urls()

    def confirm_mobile_payment(self, request, order_id):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        with transaction.atomic():
            order = get_object_or_404(
                Order.objects.select_for_update(),
                pk=order_id,
                status=Order.Status.PLACED,
                payment_method__in=[
                    Order.PaymentMethod.MTN_MOBILE_MONEY,
                    Order.PaymentMethod.AIRTEL_MONEY,
                ],
                payment_status=Order.PaymentStatus.AWAITING_CONFIRMATION,
            )
            order.payment_status = Order.PaymentStatus.PAID
            order.save(update_fields=["payment_status"])
            record_order_event(
                order,
                note="Mobile Money payment verified by the store team.",
                user=request.user,
            )
            award_order_points(order)
        messages.success(request, f"Payment for order #{order.pk} verified.")
        return redirect("admin:index")

    def reject_mobile_payment(self, request, order_id):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        with transaction.atomic():
            order = get_object_or_404(
                Order.objects.select_for_update(),
                pk=order_id,
                status=Order.Status.PLACED,
                payment_method__in=[
                    Order.PaymentMethod.MTN_MOBILE_MONEY,
                    Order.PaymentMethod.AIRTEL_MONEY,
                ],
                payment_status=Order.PaymentStatus.AWAITING_CONFIRMATION,
            )
            release_order_reservations(order.pk, restock=True)
            order.status = Order.Status.CANCELLED
            order.payment_status = Order.PaymentStatus.EXPIRED
            order.save(update_fields=["status", "payment_status"])
            record_order_event(
                order,
                status=Order.Status.CANCELLED,
                note="Mobile Money payment could not be verified; order cancelled.",
                user=request.user,
            )
        messages.warning(
            request,
            f"Payment for order #{order.pk} was rejected and its reserved stock was released.",
        )
        return redirect("admin:index")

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


class ProductInventoryFilter(admin.SimpleListFilter):
    title = "inventory status"
    parameter_name = "inventory_status"

    def lookups(self, request, model_admin):
        return [
            ("in_stock", "In stock"),
            ("low_stock", "Low stock"),
            ("out_of_stock", "Out of stock"),
        ]

    def queryset(self, request, queryset):
        if self.value() == "in_stock":
            return queryset.filter(stock__gt=0)
        if self.value() == "out_of_stock":
            return queryset.filter(stock=0)
        if self.value() == "low_stock":
            store_settings = StoreSettings.current()
            threshold = store_settings.low_stock_threshold if store_settings else 5
            return queryset.filter(stock__gt=0, stock__lte=threshold)
        return queryset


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
        "available", "made_to_order", "model_preview_available",
    ]
    list_filter = ["available", "category", ProductInventoryFilter]
    list_editable = ["price", "compare_at_price", "stock", "featured", "available"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name", "description"]
    fieldsets = [
        (
            None,
            {
                "fields": [
                    "category",
                    "name",
                    "slug",
                    "description",
                    ("material", "dimensions", "quality_tier", "delivery_size"),
                    "price",
                    "compare_at_price",
                    "image_url",
                    "model_3d",
                    "stock",
                    "available",
                    "made_to_order",
                    "supplier",
                    "featured",
                ]
            },
        )
    ]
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
        "inventory_reserved",
    ]


class OrderAdminForm(forms.ModelForm):
    status_update_note = forms.CharField(
        required=False,
        label="Customer tracking update",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Optional note displayed in the customer's order timeline.",
    )
    delivery_code = forms.CharField(
        required=False,
        label="Customer delivery confirmation code",
        max_length=6,
        help_text="Required when marking an order delivered. Ask the customer for their code.",
    )

    class Meta:
        model = Order
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()
        if not self.instance.pk:
            return cleaned_data

        previous_status = Order.objects.filter(pk=self.instance.pk).values_list(
            "status", flat=True
        ).first()
        next_status = cleaned_data.get("status")
        if not next_status or next_status == previous_status:
            return cleaned_data

        allowed_transitions = {
            Order.Status.PLACED: {
                Order.Status.CONFIRMED,
                Order.Status.CANCELLED,
            },
            Order.Status.CONFIRMED: {
                Order.Status.PREPARING,
                Order.Status.CANCELLED,
            },
            Order.Status.PREPARING: {
                Order.Status.DISPATCHED,
                Order.Status.CANCELLED,
            },
            Order.Status.DISPATCHED: {
                Order.Status.OUT_FOR_DELIVERY,
                Order.Status.FAILED_DELIVERY,
            },
            Order.Status.OUT_FOR_DELIVERY: {
                Order.Status.DELIVERED,
                Order.Status.FAILED_DELIVERY,
            },
            Order.Status.FAILED_DELIVERY: {
                Order.Status.PREPARING,
                Order.Status.DISPATCHED,
                Order.Status.OUT_FOR_DELIVERY,
                Order.Status.CANCELLED,
            },
            Order.Status.DELIVERED: set(),
            Order.Status.CANCELLED: set(),
        }
        if next_status not in allowed_transitions.get(previous_status, set()):
            self.add_error(
                "status",
                "Choose the next valid fulfilment step, or cancel an eligible order.",
            )
            return cleaned_data

        if (
            next_status == Order.Status.CONFIRMED
            and cleaned_data.get("payment_method")
            in [
                Order.PaymentMethod.MTN_MOBILE_MONEY,
                Order.PaymentMethod.AIRTEL_MONEY,
            ]
            and cleaned_data.get("payment_status") != Order.PaymentStatus.PAID
        ):
            self.add_error(
                "status",
                "Verify Mobile Money payment before confirming this order.",
            )

        dispatch_statuses = {
            Order.Status.DISPATCHED,
            Order.Status.OUT_FOR_DELIVERY,
            Order.Status.DELIVERED,
        }
        if next_status in dispatch_statuses and not QualityInspection.objects.filter(
            order_id=self.instance.pk, passed=True, matches_order=True
        ).exists():
            self.add_error(
                "status",
                "Record a passed quality inspection that matches the order before dispatch.",
            )

        if next_status == Order.Status.DELIVERED:
            supplied_code = cleaned_data.get("delivery_code", "").strip()
            if not constant_time_compare(
                supplied_code, self.instance.delivery_confirmation_code
            ):
                self.add_error(
                    "delivery_code",
                    "Enter the delivery confirmation code provided by the customer.",
                )
        return cleaned_data


class QualityInspectionInline(admin.TabularInline):
    model = QualityInspection
    extra = 1
    fields = ["condition_notes", "matches_order", "passed", "inspected_at"]
    readonly_fields = ["inspected_at"]


class DeliveryIssueInline(admin.TabularInline):
    model = DeliveryIssue
    extra = 0
    fields = [
        "reason",
        "description",
        "status",
        "requested_delivery_date",
        "resolution_notes",
        "created_at",
    ]
    readonly_fields = ["created_at"]


@admin.register(Order, site=store_admin_site)
class OrderAdmin(admin.ModelAdmin):
    form = OrderAdminForm
    list_display = [
        "id", "customer_name", "email", "phone", "payment_method",
        "payment_status", "status", "created_at",
    ]
    list_filter = ["status", "payment_method", "payment_status", "created_at"]
    search_fields = ["customer_name", "email", "phone"]
    inlines = [OrderItemInline, QualityInspectionInline, DeliveryIssueInline]
    exclude = ["delivery_confirmation_code"]
    readonly_fields = [
        "payment_reference",
        "reservation_expires_at",
    ]

    def save_model(self, request, obj, form, change):
        previous_status = None
        previous_payment_status = None
        previous_delivery_date = None
        previous_driver = None
        previous_vehicle = None
        if change:
            previous_values = Order.objects.filter(pk=obj.pk).values(
                "status",
                "payment_status",
                "requested_delivery_date",
                "assigned_driver",
                "vehicle_registration",
            ).first()
            if previous_values:
                previous_status = previous_values["status"]
                previous_payment_status = previous_values["payment_status"]
                previous_delivery_date = previous_values["requested_delivery_date"]
                previous_driver = previous_values["assigned_driver"]
                previous_vehicle = previous_values["vehicle_registration"]
        if (
            previous_status != Order.Status.CANCELLED
            and obj.status == Order.Status.CANCELLED
        ):
            release_order_reservations(obj.pk, restock=True)
            if (
                obj.payment_method
                in [
                    Order.PaymentMethod.MTN_MOBILE_MONEY,
                    Order.PaymentMethod.AIRTEL_MONEY,
                ]
                and obj.payment_status
                in [
                    Order.PaymentStatus.PENDING,
                    Order.PaymentStatus.AWAITING_CONFIRMATION,
                ]
            ):
                obj.payment_status = Order.PaymentStatus.EXPIRED
        super().save_model(request, obj, form, change)
        if obj.status in [
            Order.Status.PREPARING,
            Order.Status.DISPATCHED,
            Order.Status.OUT_FOR_DELIVERY,
            Order.Status.DELIVERED,
        ] and previous_status != obj.status:
            release_order_reservations(obj.pk, restock=False)
        notes = []
        if previous_status != obj.status:
            note = getattr(form, "cleaned_data", {}).get(
                "status_update_note", ""
            ) or obj.get_status_display()
            record_order_event(obj, status=obj.status, note=note, user=request.user)
        else:
            status_note = getattr(form, "cleaned_data", {}).get(
                "status_update_note", ""
            )
            if status_note:
                notes.append(status_note)
        if previous_delivery_date != obj.requested_delivery_date and change:
            if obj.requested_delivery_date:
                notes.append(
                    "Preferred delivery date updated to "
                    f"{obj.requested_delivery_date:%d %B %Y}."
                )
            else:
                notes.append("Preferred delivery date was cleared.")
        if (
            previous_driver != obj.assigned_driver
            or previous_vehicle != obj.vehicle_registration
        ) and change:
            assignment = "Delivery assignment updated."
            if obj.assigned_driver:
                assignment += f" Driver: {obj.assigned_driver}."
            if obj.vehicle_registration:
                assignment += f" Vehicle: {obj.vehicle_registration}."
            notes.append(assignment)
        if notes:
            record_order_event(obj, note=" ".join(notes), user=request.user)
        if (
            previous_payment_status
            and previous_payment_status != obj.payment_status
        ):
            record_order_event(
                obj,
                note=f"Payment status updated: {obj.get_payment_status_display()}.",
                user=request.user,
            )
        award_order_points(obj)

    def save_formset(self, request, form, formset, change):
        if formset.model is not QualityInspection:
            return super().save_formset(request, form, formset, change)
        inspections = formset.save(commit=False)
        for deleted_inspection in formset.deleted_objects:
            deleted_inspection.delete()
        for inspection in inspections:
            if inspection._state.adding:
                inspection.inspector = request.user
            inspection.save()
        formset.save_m2m()


@admin.register(StoreSettings, site=store_admin_site)
class StoreSettingsAdmin(admin.ModelAdmin):
    fieldsets = [
        (
            "Mobile Money",
            {
                "fields": [
                    "mtn_payment_number",
                    "mtn_payment_instructions",
                    "airtel_payment_number",
                    "airtel_payment_instructions",
                ]
            },
        ),
        (
            "Delivery and inventory",
            {
                "fields": [
                    "delivery_fee",
                    "installation_fee",
                    "packaging_removal_fee",
                    "low_stock_threshold",
                ]
            },
        ),
    ]

    def has_add_permission(self, request):
        return not StoreSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DeliveryZone, site=store_admin_site)
class DeliveryZoneAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "distance_km",
        "base_fee",
        "fee_per_km",
        "active",
    ]
    list_filter = ["active"]
    search_fields = ["name"]


@admin.register(Supplier, site=store_admin_site)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ["name", "contact_name", "phone", "lead_time_days", "active"]
    list_filter = ["active"]
    search_fields = ["name", "contact_name", "email", "phone"]


@admin.register(SupplierRequest, site=store_admin_site)
class SupplierRequestAdmin(admin.ModelAdmin):
    list_display = [
        "order_item",
        "supplier",
        "quantity",
        "status",
        "expected_date",
        "updated_at",
    ]
    list_filter = ["status", "supplier", "created_at"]
    search_fields = [
        "order_item__product_name",
        "order_item__order__customer_name",
        "supplier__name",
        "supplier_reference",
    ]
    readonly_fields = ["order_item", "quantity", "created_at", "updated_at"]


@admin.register(PromotionCampaign, site=store_admin_site)
class PromotionCampaignAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "code",
        "discount_type",
        "discount_value",
        "starts_at",
        "ends_at",
        "active",
    ]
    list_filter = ["active", "discount_type", "starts_at"]
    search_fields = ["name", "code", "description"]
    filter_horizontal = ["products"]


@admin.register(MarketingCampaign, site=store_admin_site)
class MarketingCampaignAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "channel",
        "status",
        "publish_on_site",
        "opted_in_customer_count",
        "created_at",
    ]
    list_filter = ["channel", "status", "publish_on_site"]
    search_fields = ["title", "body"]
    readonly_fields = ["created_at"]

    @admin.display(description="Opted-in customers")
    def opted_in_customer_count(self, campaign):
        return get_user_model().objects.filter(
            customer_profile__marketing_opt_in=True, is_staff=False
        ).count()


@admin.register(RoomInspiration, site=store_admin_site)
class RoomInspirationAdmin(admin.ModelAdmin):
    list_display = ["title", "room_type", "active", "sort_order"]
    list_filter = ["room_type", "active"]
    search_fields = ["title", "description"]
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ["products"]


class QualityInspectionPhotoInline(admin.TabularInline):
    model = QualityInspectionPhoto
    extra = 1


@admin.register(QualityInspection, site=store_admin_site)
class QualityInspectionAdmin(admin.ModelAdmin):
    list_display = ["order", "inspector", "matches_order", "passed", "inspected_at"]
    list_filter = ["passed", "matches_order", "inspected_at"]
    search_fields = ["order__customer_name", "order__email", "condition_notes"]
    readonly_fields = ["inspector", "inspected_at"]
    inlines = [QualityInspectionPhotoInline]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.inspector = request.user
        super().save_model(request, obj, form, change)


class DeliveryIssuePhotoInline(admin.TabularInline):
    model = DeliveryIssuePhoto
    extra = 1


@admin.register(DeliveryIssue, site=store_admin_site)
class DeliveryIssueAdmin(admin.ModelAdmin):
    list_display = ["order", "reason", "status", "reported_by", "created_at"]
    list_filter = ["reason", "status", "created_at"]
    search_fields = ["order__customer_name", "order__email", "description"]
    readonly_fields = ["order", "reported_by", "created_at", "updated_at"]
    inlines = [DeliveryIssuePhotoInline]

    def save_model(self, request, obj, form, change):
        previous_date = None
        if change:
            previous_date = DeliveryIssue.objects.filter(pk=obj.pk).values_list(
                "requested_delivery_date", flat=True
            ).first()
        super().save_model(request, obj, form, change)
        if (
            not change
            and obj.order.status
            not in [Order.Status.DELIVERED, Order.Status.CANCELLED]
        ):
            obj.order.status = Order.Status.FAILED_DELIVERY
            obj.order.save(update_fields=["status"])
            record_order_event(
                obj.order,
                status=Order.Status.FAILED_DELIVERY,
                note=f"Delivery issue recorded: {obj.get_reason_display()}.",
                user=request.user,
            )
        elif (
            change
            and obj.status == DeliveryIssue.Status.RESOLVED
            and obj.requested_delivery_date
            and obj.requested_delivery_date != previous_date
        ):
            Order.objects.filter(pk=obj.order_id).update(
                requested_delivery_date=obj.requested_delivery_date
            )
            record_order_event(
                obj.order,
                note=(
                    "Delivery rescheduled to "
                    f"{obj.requested_delivery_date:%d %B %Y}."
                ),
                user=request.user,
            )


@admin.register(LoyaltyTransaction, site=store_admin_site)
class LoyaltyTransactionAdmin(admin.ModelAdmin):
    list_display = ["customer", "order", "kind", "points", "created_at"]
    list_filter = ["kind", "created_at"]
    search_fields = ["customer__email", "customer__first_name"]
    readonly_fields = ["customer", "order", "kind", "points", "created_at"]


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
