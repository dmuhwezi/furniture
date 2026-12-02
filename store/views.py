from urllib.parse import urlencode
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .cart import Cart
from .forms import (
    CheckoutForm,
    CustomerRegistrationForm,
    DeliveryIssueForm,
    PaymentReferenceForm,
    ProductCustomizationForm,
    SupportConversationForm,
    SupportReplyForm,
)
from .inventory import expire_unpaid_mobile_money_orders
from .models import (
    PRODUCT_STATIC_3D_MODELS,
    Category,
    CustomProductRequest,
    CustomerProfile,
    DeliveryIssuePhoto,
    DeliveryZone,
    LoyaltyTransaction,
    MarketingCampaign,
    Order,
    OrderItem,
    Product,
    PromotionCampaign,
    QualityInspection,
    RoomInspiration,
    StoreSettings,
    SupplierRequest,
    SupportConversation,
    SupportMessage,
)
from .loyalty import award_order_points
from .tracking import record_order_event


def product_list(request, slug=None):
    expire_unpaid_mobile_money_orders()
    in_stock_or_made_to_order = Q(stock__gt=0) | Q(made_to_order=True)
    catalog_visibility = in_stock_or_made_to_order | Q(
        slug__in=PRODUCT_STATIC_3D_MODELS
    )
    products = Product.objects.filter(
        available=True,
    ).filter(catalog_visibility).select_related("category")
    categories = Category.objects.all()
    category = None
    if slug:
        category = get_object_or_404(Category, slug=slug)
        products = products.filter(category=category)
    selected_category_slug = category.slug if category else request.GET.get(
        "category", ""
    ).strip()
    if not category and selected_category_slug:
        category = get_object_or_404(categories, slug=selected_category_slug)
        products = products.filter(category=category)
    query = request.GET.get("q", "").strip()
    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(category__name__icontains=query)
        )
    featured_products = Product.objects.filter(
        available=True, featured=True
    ).filter(in_stock_or_made_to_order).select_related("category")[:4]
    offer_products = Product.objects.filter(
        available=True, compare_at_price__gt=F("price")
    ).filter(in_stock_or_made_to_order).select_related("category")[:4]
    has_3d_products = (
        Product.objects.filter(available=True)
        .filter(catalog_visibility)
        .filter(Q(model_3d__gt="") | Q(slug__in=PRODUCT_STATIC_3D_MODELS))
        .exists()
    )
    return render(
        request,
        "store/product_list.html",
        {
            "products": products,
            "categories": categories,
            "current_category": category,
            "selected_category_slug": category.slug if category else "",
            "featured_products": featured_products,
            "offer_products": offer_products,
            "search_query": query,
            "has_3d_products": has_3d_products,
            "active_campaigns": PromotionCampaign.objects.filter(
                active=True, starts_at__lte=timezone.now()
            )
            .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=timezone.now()))
            .order_by("ends_at")[:3],
        },
    )


def product_collection(request, collection):
    expire_unpaid_mobile_money_orders()
    collection_details = {
        "featured": {
            "title": "Featured furniture",
            "eyebrow": "HANDPICKED FOR YOU",
            "description": "Explore every piece selected for our featured collection.",
        },
        "offers": {
            "title": "Special offers",
            "eyebrow": "A LITTLE SOMETHING EXTRA",
            "description": "Shop every available piece with a reduced price.",
        },
        "weekend-drop": {
            "title": "Weekend Room Drop",
            "eyebrow": "LIMITED-TIME PRICE DROP",
            "description": "Browse all selected furniture with reduced prices, while it lasts.",
        },
    }
    if collection not in collection_details:
        raise Http404

    products = Product.objects.filter(available=True).filter(
        Q(stock__gt=0) | Q(made_to_order=True)
    )
    if collection == "featured":
        products = products.filter(featured=True)
    else:
        products = products.filter(compare_at_price__gt=F("price"))
    products = products.select_related("category")
    has_3d_products = products.filter(
        Q(model_3d__gt="") | Q(slug__in=PRODUCT_STATIC_3D_MODELS)
    ).exists()
    return render(
        request,
        "store/product_collection.html",
        {
            "collection": collection_details[collection],
            "products": products,
            "has_3d_products": has_3d_products,
        },
    )


def product_detail(request, slug):
    expire_unpaid_mobile_money_orders()
    product = get_object_or_404(
        Product.objects.prefetch_related("gallery_images"), slug=slug, available=True
    )
    return render(request, "store/product_detail.html", _product_detail_context(product))


def _product_detail_context(product, form=None):
    customization_form = form or ProductCustomizationForm(
        product=product, initial={"quantity": 1}
    )
    if product.stock and not product.made_to_order:
        customization_form.fields["quantity"].widget.attrs["max"] = product.stock
    return {
        "product": product,
        "gallery_images": product.gallery_images.all(),
        "customization_form": customization_form,
    }


def about(request):
    return render(request, "store/about.html")


def campaigns(request):
    now = timezone.now()
    promotions = (
        PromotionCampaign.objects.filter(active=True, starts_at__lte=now)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
        .prefetch_related("products", "products__gallery_images")
    )
    announcements = MarketingCampaign.objects.filter(
        channel=MarketingCampaign.Channel.WEBSITE,
        status=MarketingCampaign.Status.READY,
        publish_on_site=True,
    ).select_related("promotion")
    return render(
        request,
        "store/campaigns.html",
        {"campaigns": promotions, "announcements": announcements},
    )


def room_inspiration(request):
    rooms = RoomInspiration.objects.filter(active=True).prefetch_related(
        "products", "products__category", "products__gallery_images"
    )
    return render(request, "store/room_inspiration.html", {"rooms": rooms})


def register(request):
    if request.user.is_authenticated:
        return redirect("store:account")
    next_url = request.POST.get("next") or request.GET.get("next", "")
    form = CustomerRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        if url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("store:account")
    return render(request, "store/register.html", {"form": form, "next": next_url})


@login_required
def account(request):
    expire_unpaid_mobile_money_orders()
    profile = getattr(request.user, "customer_profile", None)
    cart = Cart(request)
    cart_items = list(cart)
    orders = (
        Order.objects.filter(customer=request.user)
        .prefetch_related("items", "tracking_events")
        .order_by("-created_at")[:10]
    )
    conversations = (
        SupportConversation.objects.filter(customer=request.user)
        .select_related("product")
        .annotate(
            unread_reply_count=Count(
                "messages",
                filter=Q(
                    messages__sender__is_staff=True,
                    messages__read_by_customer=False,
                ),
            )
        )
        .order_by("-updated_at")[:10]
    )
    return render(
        request,
        "store/account.html",
        {
            "orders": orders,
            "conversations": conversations,
            "customer_profile": profile,
            "cart_items": cart_items,
            "cart_total": cart.total,
            "loyalty_transactions": LoyaltyTransaction.objects.filter(
                customer=request.user
            )[:10],
        },
    )


@login_required
@require_POST
def update_marketing_preferences(request):
    profile = get_object_or_404(CustomerProfile, user=request.user)
    opted_in = request.POST.get("marketing_opt_in") == "on"
    profile.marketing_opt_in = opted_in
    profile.marketing_opt_in_at = timezone.now() if opted_in else None
    profile.save(update_fields=["marketing_opt_in", "marketing_opt_in_at"])
    messages.success(
        request,
        "Marketing preferences updated. External SMS/WhatsApp messages are not enabled yet."
        if opted_in
        else "You are unsubscribed from marketing updates.",
    )
    return redirect("store:account")


@login_required
def support_inbox(request):
    conversations = SupportConversation.objects.select_related(
        "customer", "product"
    ).prefetch_related("messages").annotate(
        unread_reply_count=Count(
            "messages",
            filter=Q(
                messages__sender__is_staff=True,
                messages__read_by_customer=False,
            ),
        )
    )
    if not request.user.is_staff:
        conversations = conversations.filter(customer=request.user)
    return render(
        request,
        "store/support_inbox.html",
        {"conversations": conversations},
    )


@login_required
def support_new(request):
    product_id = (
        request.POST.get("product")
        if request.method == "POST"
        else request.GET.get("product")
    )
    initial = {}
    if product_id:
        initial["product"] = get_object_or_404(
            Product, pk=product_id, available=True
        )
    form = SupportConversationForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            conversation = SupportConversation.objects.create(
                customer=request.user,
                product=form.cleaned_data["product"],
                subject=form.cleaned_data["subject"],
            )
            SupportMessage.objects.create(
                conversation=conversation,
                sender=request.user,
                body=form.cleaned_data["message"],
            )
        messages.success(request, "Your message was sent to our team.")
        return redirect("store:support_thread", conversation_id=conversation.id)
    return render(request, "store/support_new.html", {"form": form})


@login_required
def support_thread(request, conversation_id):
    conversations = SupportConversation.objects.select_related(
        "customer", "product"
    )
    if not request.user.is_staff:
        conversations = conversations.filter(customer=request.user)
    conversation = get_object_or_404(conversations, id=conversation_id)
    if not request.user.is_staff:
        unread_replies = conversation.messages.filter(
            sender__is_staff=True, read_by_customer=False
        )
        has_unread_reply = unread_replies.exists()
        unread_replies.update(read_by_customer=True)
    else:
        has_unread_reply = False
    form = SupportReplyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            SupportMessage.objects.create(
                conversation=conversation,
                sender=request.user,
                body=form.cleaned_data["message"],
                read_by_customer=not request.user.is_staff,
            )
            conversation.status = (
                SupportConversation.Status.ANSWERED
                if request.user.is_staff
                else SupportConversation.Status.OPEN
            )
            conversation.save(update_fields=["status", "updated_at"])
        messages.success(request, "Your reply was sent.")
        return redirect("store:support_thread", conversation_id=conversation.id)
    return render(
        request,
        "store/support_thread.html",
        {
            "conversation": conversation,
            "thread_messages": conversation.messages.select_related("sender"),
            "form": form,
            "has_unread_reply": has_unread_reply,
        },
    )


@require_POST
def logout_customer(request):
    logout(request)
    return redirect("store:product_list")


def cart_detail(request):
    expire_unpaid_mobile_money_orders()
    cart = Cart(request)
    return render(request, "store/cart_detail.html", {"cart": cart})


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(Product, id=product_id, available=True)
    form = ProductCustomizationForm(request.POST, product=product)
    if not form.is_valid():
        return render(
            request,
            "store/product_detail.html",
            _product_detail_context(product, form),
            status=400,
        )

    quantity = form.cleaned_data["quantity"]
    if form.requires_quote:
        if not request.user.is_authenticated:
            messages.info(
                request,
                "Please sign in or create an account to request a custom furniture quote.",
            )
            next_url = product.get_absolute_url()
            return redirect(f"{reverse('store:login')}?{urlencode({'next': next_url})}")
        CustomProductRequest.objects.create(
            customer=request.user,
            product=product,
            customizations=form.customizations,
            custom_details=form.cleaned_data["custom_details"].strip(),
            quantity=quantity,
        )
        messages.success(
            request,
            "Your custom request was sent. We will add a quote to your cart when it is ready.",
        )
        return redirect("store:cart_detail")

    if quantity > product.stock and not product.made_to_order:
        messages.error(request, f"Only {product.stock} of this item are in stock.")
        return redirect(product.get_absolute_url())
    Cart(request).add(product.id, quantity, form.customizations)
    messages.success(request, f"{product.name} added to your cart.")
    return redirect("store:cart_detail")


@require_POST
def cart_update(request, line_id):
    cart = Cart(request)
    line = cart.items.get(str(line_id))
    if not line:
        raise Http404
    product = get_object_or_404(
        Product, id=line["product_id"], available=True
    )
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    try:
        quantity = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        if is_ajax:
            return JsonResponse({"error": "Quantity must be a whole number."}, status=400)
        return HttpResponseBadRequest("Quantity must be a whole number.")
    if quantity < 1:
        cart.remove(line_id)
    elif quantity > product.stock and not product.made_to_order:
        if is_ajax:
            return JsonResponse(
                {"error": f"Only {product.stock} of this item are in stock."},
                status=400,
            )
        messages.error(request, f"Only {product.stock} of this item are in stock.")
    else:
        cart.update(line_id, quantity)
        if is_ajax:
            return JsonResponse(
                {
                    "quantity": quantity,
                    "line_total": str(product.price * quantity),
                    "cart_total": str(cart.total),
                    "cart_count": cart.count,
                }
            )
        messages.success(request, "Cart updated.")
    if is_ajax:
        return JsonResponse(
            {
                "removed": True,
                "cart_total": str(cart.total),
                "cart_count": cart.count,
            }
        )
    return redirect("store:cart_detail")


@require_POST
def cart_remove(request, line_id):
    cart = Cart(request)
    if str(line_id) not in cart.items:
        raise Http404
    cart.remove(line_id)
    messages.success(request, "Item removed from your cart.")
    return redirect("store:cart_detail")


@login_required
@require_POST
def custom_request_accept(request, request_id):
    with transaction.atomic():
        quote_request = get_object_or_404(
            CustomProductRequest.objects.select_for_update(),
            id=request_id,
            customer=request.user,
            status=CustomProductRequest.Status.QUOTED,
        )
        quote_request.status = CustomProductRequest.Status.ACCEPTED
        quote_request.save(update_fields=["status", "updated_at"])
    messages.success(request, "Quote accepted. You can now check out.")
    return redirect("store:cart_detail")


@login_required
@require_POST
def custom_request_cancel(request, request_id):
    with transaction.atomic():
        quote_request = get_object_or_404(
            CustomProductRequest.objects.select_for_update(),
            id=request_id,
            customer=request.user,
            status__in=[
                CustomProductRequest.Status.PENDING,
                CustomProductRequest.Status.QUOTED,
                CustomProductRequest.Status.ACCEPTED,
            ],
        )
        quote_request.status = CustomProductRequest.Status.CANCELLED
        quote_request.save(update_fields=["status", "updated_at"])
    messages.success(request, "Custom request removed from your cart.")
    return redirect("store:cart_detail")


def _delivery_service_fees(delivery_option, store_settings):
    installation_fee = store_settings.installation_fee if store_settings else 0
    packaging_fee = (
        store_settings.packaging_removal_fee if store_settings else 0
    )
    if delivery_option == Order.DeliveryOption.DELIVERY_INSTALLATION_PACKAGING:
        return installation_fee, packaging_fee
    if delivery_option == Order.DeliveryOption.DELIVERY_INSTALLATION:
        return installation_fee, 0
    return 0, 0


def _required_vehicle_type(cart_items):
    size_order = {
        Product.DeliverySize.SMALL: (
            1,
            Order.VehicleType.SMALL_VAN,
        ),
        Product.DeliverySize.MEDIUM: (
            2,
            Order.VehicleType.MEDIUM_TRUCK,
        ),
        Product.DeliverySize.LARGE: (
            3,
            Order.VehicleType.LARGE_TRUCK,
        ),
    }
    if not cart_items:
        return ""
    largest_size = max(
        (size_order[item["product"].delivery_size] for item in cart_items),
        key=lambda item: item[0],
    )
    return largest_size[1]


def _checkout_totals(cart_items, form, *, store_settings, cart_total):
    zone = form.cleaned_data.get("delivery_zone") if form.is_bound else None
    if zone:
        difficult_access = form.cleaned_data.get("difficult_access", False)
        delivery_fee = zone.calculate_fee(
            cart_items, difficult_access=difficult_access
        )
    elif DeliveryZone.objects.filter(active=True).exists():
        delivery_fee = 0
    else:
        delivery_fee = store_settings.delivery_fee if store_settings else 0
    delivery_option = (
        form.cleaned_data.get("delivery_option")
        if form.is_bound
        else Order.DeliveryOption.DELIVERY
    )
    installation_fee, packaging_fee = _delivery_service_fees(
        delivery_option, store_settings
    )
    campaign = (
        form.cleaned_data.get("promotion_code")
        if form.is_bound
        else None
    )
    promotion_discount = (
        campaign.calculate_discount(cart_items) if campaign else 0
    )
    points = (
        form.cleaned_data.get("points_to_redeem", 0) or 0
        if form.is_bound
        else 0
    )
    loyalty_discount = min(points, max(cart_total - promotion_discount, 0))
    return {
        "delivery_fee": delivery_fee,
        "installation_fee": installation_fee,
        "packaging_removal_fee": packaging_fee,
        "promotion_discount": promotion_discount,
        "loyalty_discount": loyalty_discount,
        "checkout_total": (
            cart_total
            + delivery_fee
            + installation_fee
            + packaging_fee
            - promotion_discount
            - loyalty_discount
        ),
        "selected_delivery_option": delivery_option,
        "selected_delivery_zone": zone,
        "selected_points": points,
        "campaign": campaign,
    }


@login_required
def checkout(request):
    expire_unpaid_mobile_money_orders()
    cart = Cart(request)
    all_cart_items = list(cart)
    if not all_cart_items:
        messages.error(request, "Your cart is empty.")
        return redirect("store:product_list")
    cart_items = cart.checkout_items
    if not cart_items:
        messages.error(
            request,
            "A custom quote must be accepted before its item can be checked out.",
        )
        return redirect("store:cart_detail")

    if request.method == "POST":
        form = CheckoutForm(request.POST, user=request.user)
        if form.is_valid():
            store_settings = StoreSettings.current()
            prepared_items = []
            with transaction.atomic():
                product_ids = {item["product"].id for item in cart_items}
                locked_products = {
                    product.id: product
                    for product in Product.objects.select_for_update().filter(
                        id__in=product_ids, available=True
                    )
                }
                if set(locked_products) != product_ids:
                    messages.error(
                        request, "A product in your cart is no longer available."
                    )
                    return redirect("store:cart_detail")

                regular_quantities = {}
                quote_ids = set()
                for item in cart_items:
                    if item["is_quote"]:
                        quote_ids.add(item["quote_request"].id)
                    else:
                        product_id = item["product"].id
                        regular_quantities[product_id] = (
                            regular_quantities.get(product_id, 0) + item["quantity"]
                        )

                supplier_product_ids = set()
                stock_quantities = {}
                for product_id, quantity in regular_quantities.items():
                    product = locked_products[product_id]
                    if product.stock < quantity:
                        if product.made_to_order:
                            supplier_product_ids.add(product_id)
                        else:
                            messages.error(
                                request,
                                f"Not enough stock for {product.name}. Please update your cart.",
                            )
                            return redirect("store:cart_detail")
                    else:
                        stock_quantities[product_id] = quantity

                locked_quotes = {
                    quote.id: quote
                    for quote in CustomProductRequest.objects.select_for_update().filter(
                        id__in=quote_ids,
                        customer=request.user,
                        status=CustomProductRequest.Status.ACCEPTED,
                    )
                }
                if set(locked_quotes) != quote_ids:
                    messages.error(
                        request,
                        "A custom quote changed. Please review your cart before checking out.",
                    )
                    return redirect("store:cart_detail")
                if any(
                    quote.quoted_unit_price is None
                    for quote in locked_quotes.values()
                ):
                    messages.error(
                        request,
                        "A custom quote is missing its price. Please contact our team before checking out.",
                    )
                    return redirect("store:cart_detail")

                for item in cart_items:
                    product = locked_products[item["product"].id]
                    quote_request = (
                        locked_quotes[item["quote_request"].id]
                        if item["is_quote"]
                        else None
                    )
                    unit_price = (
                        quote_request.quoted_unit_price
                        if quote_request
                        else product.price
                    )
                    prepared_items.append(
                        {
                            "product": product,
                            "quantity": item["quantity"],
                            "unit_price": unit_price,
                            "line_total": unit_price * item["quantity"],
                            "customizations": item["customizations"],
                            "quote_request": quote_request,
                        }
                    )

                campaign = form.cleaned_data.get("promotion_code")
                if campaign:
                    campaign = PromotionCampaign.objects.select_for_update().get(
                        pk=campaign.pk
                    )
                    if not campaign.is_live:
                        form.add_error(
                            "promotion_code",
                            "This promotion code is no longer valid.",
                        )
                        return render(
                            request,
                            "store/checkout.html",
                            _checkout_context(
                                form,
                                cart_items,
                                cart,
                                store_settings,
                            ),
                            status=400,
                        )
                item_subtotal = sum(
                    (item["line_total"] for item in prepared_items),
                    start=0,
                )
                promotion_discount = (
                    campaign.calculate_discount(prepared_items) if campaign else 0
                )
                points_to_redeem = form.cleaned_data["points_to_redeem"] or 0
                profile = CustomerProfile.objects.select_for_update().filter(
                    user=request.user
                ).first()
                available_points = profile.points_balance if profile else 0
                redeemable_limit = min(
                    available_points,
                    max(item_subtotal - promotion_discount, 0),
                )
                if points_to_redeem > redeemable_limit:
                    form.add_error(
                        "points_to_redeem",
                        f"You can redeem up to {redeemable_limit} points for this order.",
                    )
                    return render(
                        request,
                        "store/checkout.html",
                        _checkout_context(
                            form,
                            cart_items,
                            cart,
                            store_settings,
                        ),
                        status=400,
                    )

                zone = form.cleaned_data.get("delivery_zone")
                if zone:
                    zone = DeliveryZone.objects.select_for_update().get(pk=zone.pk)
                    delivery_fee = zone.calculate_fee(
                        prepared_items,
                        difficult_access=form.cleaned_data["difficult_access"],
                    )
                else:
                    delivery_fee = (
                        store_settings.delivery_fee if store_settings else 0
                    )
                delivery_option = form.cleaned_data["delivery_option"]
                installation_fee, packaging_removal_fee = _delivery_service_fees(
                    delivery_option, store_settings
                )

                order = form.save(commit=False)
                order.customer = request.user
                order.payment_method = form.cleaned_data["payment_method"]
                order.payment_status = Order.PaymentStatus.PENDING
                order.delivery_zone = zone
                order.delivery_fee = delivery_fee
                order.installation_fee = installation_fee
                order.packaging_removal_fee = packaging_removal_fee
                order.promotion = campaign
                order.promotion_discount = promotion_discount
                order.redeemed_points = points_to_redeem
                order.loyalty_discount = points_to_redeem
                order.required_vehicle_type = _required_vehicle_type(prepared_items)
                if order.payment_method in [
                    Order.PaymentMethod.MTN_MOBILE_MONEY,
                    Order.PaymentMethod.AIRTEL_MONEY,
                ]:
                    order.reservation_expires_at = timezone.now() + timedelta(
                        minutes=15
                    )
                order.save()

                for item in prepared_items:
                    product = item["product"]
                    quote_request = item["quote_request"]
                    order_item = OrderItem.objects.create(
                        order=order,
                        product=product,
                        product_name=product.name,
                        price=item["unit_price"],
                        quantity=item["quantity"],
                        inventory_reserved=(
                            not quote_request
                            and product.id not in supplier_product_ids
                        ),
                        customizations=item["customizations"],
                        custom_request=quote_request,
                    )
                    if quote_request:
                        quote_request.status = CustomProductRequest.Status.ORDERED
                        quote_request.save(update_fields=["status", "updated_at"])
                    if quote_request or product.id in supplier_product_ids:
                        SupplierRequest.objects.create(
                            order_item=order_item,
                            supplier=product.supplier,
                            quantity=item["quantity"],
                            notes=(
                                "Custom-made customer request."
                                if quote_request
                                else "Insufficient warehouse stock; contact supplier."
                            ),
                        )

                for product_id, quantity in stock_quantities.items():
                    Product.objects.filter(id=product_id).update(
                        stock=F("stock") - quantity
                    )

                if points_to_redeem:
                    LoyaltyTransaction.objects.create(
                        customer=request.user,
                        order=order,
                        kind=LoyaltyTransaction.Kind.REDEEM,
                        points=points_to_redeem,
                    )
                    profile.points_balance -= points_to_redeem
                    profile.save(update_fields=["points_balance"])
                record_order_event(
                    order,
                    status=Order.Status.PLACED,
                    note="Order received.",
                    user=request.user,
                )

            cart.clear()
            return redirect("store:order_confirmation", order_id=order.id)
    else:
        form = CheckoutForm(user=request.user)

    store_settings = StoreSettings.current()
    context = _checkout_context(form, cart_items, cart, store_settings)
    return render(
        request,
        "store/checkout.html",
        context,
    )


def _checkout_context(form, cart_items, cart, store_settings):
    totals = _checkout_totals(
        cart_items,
        form,
        store_settings=store_settings,
        cart_total=cart.total,
    )
    active_zones = DeliveryZone.objects.filter(active=True)
    zone_fee_options = {
        str(zone.pk): {
            "standard": str(zone.calculate_fee(cart_items)),
            "difficult": str(
                zone.calculate_fee(cart_items, difficult_access=True)
            ),
        }
        for zone in active_zones
    }
    totals.update(
        {
            "form": form,
            "cart": cart_items,
            "total": cart.total,
            "store_settings": store_settings,
            "zone_fee_options": zone_fee_options,
            "loyalty_balance": (
                CustomerProfile.objects.filter(user=cart.request.user)
                .values_list("points_balance", flat=True)
                .first()
                or 0
            ),
        }
    )
    return totals


@login_required
def order_confirmation(request, order_id):
    expire_unpaid_mobile_money_orders()
    orders = Order.objects.prefetch_related(
        "items",
        "tracking_events__created_by",
        "delivery_issues__photos",
    )
    if not request.user.is_staff:
        orders = orders.filter(customer=request.user)
    order = get_object_or_404(orders, id=order_id)
    store_settings = StoreSettings.current()
    payment_details = None
    if order.payment_method == Order.PaymentMethod.MTN_MOBILE_MONEY:
        payment_details = {
            "number": store_settings.mtn_payment_number if store_settings else "",
            "instructions": (
                store_settings.mtn_payment_instructions if store_settings else ""
            ),
        }
    elif order.payment_method == Order.PaymentMethod.AIRTEL_MONEY:
        payment_details = {
            "number": store_settings.airtel_payment_number if store_settings else "",
            "instructions": (
                store_settings.airtel_payment_instructions if store_settings else ""
            ),
        }
    reference_form = None
    if (
        order.customer_id == request.user.id
        and order.payment_method
        in [
            Order.PaymentMethod.MTN_MOBILE_MONEY,
            Order.PaymentMethod.AIRTEL_MONEY,
        ]
        and order.payment_status == Order.PaymentStatus.PENDING
    ):
        reference_form = PaymentReferenceForm(order=order)
    return render(
        request,
        "store/order_confirmation.html",
        {
            "order": order,
            "payment_details": payment_details,
            "reference_form": reference_form,
            "delivery_issue_form": (
                DeliveryIssueForm()
                if order.customer_id == request.user.id
                and order.status
                in [
                    Order.Status.DISPATCHED,
                    Order.Status.OUT_FOR_DELIVERY,
                    Order.Status.FAILED_DELIVERY,
                    Order.Status.DELIVERED,
                ]
                else None
            ),
            "show_delivery_code": (
                order.customer_id == request.user.id
                and order.status == Order.Status.OUT_FOR_DELIVERY
            ),
        },
    )


@login_required
@require_POST
def report_delivery_issue(request, order_id):
    orders = Order.objects.filter(customer=request.user)
    order = get_object_or_404(orders, pk=order_id)
    if order.status not in [
        Order.Status.DISPATCHED,
        Order.Status.OUT_FOR_DELIVERY,
        Order.Status.FAILED_DELIVERY,
        Order.Status.DELIVERED,
    ]:
        messages.error(
            request,
            "Delivery concerns can be reported once your order is being prepared.",
        )
        return redirect("store:order_confirmation", order_id=order.pk)

    form = DeliveryIssueForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "Please check the delivery issue details and try again.")
        return redirect("store:order_confirmation", order_id=order.pk)

    with transaction.atomic():
        issue = form.save(commit=False)
        issue.order = order
        issue.reported_by = request.user
        issue.save()
        for photo in form.cleaned_data["photos"]:
            DeliveryIssuePhoto.objects.create(issue=issue, image=photo)
        if order.status != Order.Status.DELIVERED:
            order.status = Order.Status.FAILED_DELIVERY
            order.save(update_fields=["status"])
            record_order_event(
                order,
                status=Order.Status.FAILED_DELIVERY,
                note=f"Customer reported: {issue.get_reason_display()}.",
                user=request.user,
            )
        else:
            record_order_event(
                order,
                note=f"Customer reported after delivery: {issue.get_reason_display()}.",
                user=request.user,
            )
    messages.success(
        request,
        "Your delivery concern was sent to the store team for follow-up.",
    )
    return redirect("store:order_confirmation", order_id=order.pk)


@login_required
@require_POST
def submit_payment_reference(request, order_id):
    expire_unpaid_mobile_money_orders()
    order = get_object_or_404(
        Order.objects.filter(customer=request.user),
        id=order_id,
    )
    if (
        order.status != Order.Status.PLACED
        or order.payment_method
        not in [
            Order.PaymentMethod.MTN_MOBILE_MONEY,
            Order.PaymentMethod.AIRTEL_MONEY,
        ]
        or order.payment_status != Order.PaymentStatus.PENDING
    ):
        messages.error(
            request,
            "This order is no longer waiting for a Mobile Money reference.",
        )
        return redirect("store:order_confirmation", order_id=order.pk)
    form = PaymentReferenceForm(request.POST, order=order)
    if not form.is_valid():
        messages.error(request, form.errors.get("reference", ["Enter a valid reference."])[0])
        return redirect("store:order_confirmation", order_id=order.pk)
    with transaction.atomic():
        try:
            order = Order.objects.select_for_update().get(
                pk=order.pk,
                customer=request.user,
                status=Order.Status.PLACED,
                payment_status=Order.PaymentStatus.PENDING,
            )
        except Order.DoesNotExist:
            messages.error(
                request,
                "This reservation expired before the reference could be submitted.",
            )
            return redirect("store:order_confirmation", order_id=order_id)
        order.payment_reference = form.cleaned_data["reference"]
        order.payment_status = Order.PaymentStatus.AWAITING_CONFIRMATION
        order.reservation_expires_at = None
        order.save(
            update_fields=[
                "payment_reference",
                "payment_status",
                "reservation_expires_at",
            ]
        )
        record_order_event(
            order,
            note="Mobile Money reference submitted for staff verification.",
            user=request.user,
        )
    messages.success(
        request,
        "Payment reference submitted. The store team will verify your payment.",
    )
    return redirect("store:order_confirmation", order_id=order.pk)


def product_comparison(request):
    expire_unpaid_mobile_money_orders()
    requested_ids = []
    for raw_id in request.GET.get("products", "").split(",")[:3]:
        if raw_id.isdigit() and int(raw_id) not in requested_ids:
            requested_ids.append(int(raw_id))
    products_by_id = {
        product.pk: product
        for product in Product.objects.filter(
            pk__in=requested_ids, available=True
        ).select_related("category")
    }
    products = [
        products_by_id[product_id]
        for product_id in requested_ids
        if product_id in products_by_id
    ]
    return render(
        request,
        "store/product_comparison.html",
        {"products": products},
    )
