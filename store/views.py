from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .cart import Cart
from .forms import (
    CheckoutForm,
    CustomerRegistrationForm,
    SupportConversationForm,
    SupportReplyForm,
)
from .models import (
    PRODUCT_STATIC_3D_MODELS,
    Category,
    Order,
    OrderItem,
    Product,
    SupportConversation,
    SupportMessage,
)


def product_list(request, slug=None):
    products = Product.objects.filter(available=True, stock__gt=0).select_related(
        "category"
    )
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
        available=True, stock__gt=0, featured=True
    ).select_related("category")[:4]
    offer_products = Product.objects.filter(
        available=True, stock__gt=0, compare_at_price__gt=F("price")
    ).select_related("category")[:4]
    has_3d_products = (
        Product.objects.filter(available=True, stock__gt=0)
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
        },
    )


def product_collection(request, collection):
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

    products = Product.objects.filter(available=True, stock__gt=0)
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
    product = get_object_or_404(Product, slug=slug, available=True)
    return render(request, "store/product_detail.html", {"product": product})


def about(request):
    return render(request, "store/about.html")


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
    profile = getattr(request.user, "customer_profile", None)
    orders = (
        Order.objects.filter(customer=request.user)
        .prefetch_related("items")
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
        },
    )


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
    cart = Cart(request)
    return render(request, "store/cart_detail.html", {"cart": cart})


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(Product, id=product_id, available=True)
    try:
        quantity = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        return HttpResponseBadRequest("Quantity must be a whole number.")
    if quantity < 1:
        return HttpResponseBadRequest("Quantity must be at least one.")
    if quantity > product.stock:
        messages.error(request, f"Only {product.stock} of this item are in stock.")
        return redirect(product.get_absolute_url())
    Cart(request).add(product.id, quantity)
    messages.success(request, f"{product.name} added to your cart.")
    return redirect("store:cart_detail")


@require_POST
def cart_update(request, product_id):
    product = get_object_or_404(Product, id=product_id, available=True)
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    try:
        quantity = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        if is_ajax:
            return JsonResponse({"error": "Quantity must be a whole number."}, status=400)
        return HttpResponseBadRequest("Quantity must be a whole number.")
    if quantity < 1:
        Cart(request).remove(product_id)
    elif quantity > product.stock:
        if is_ajax:
            return JsonResponse(
                {"error": f"Only {product.stock} of this item are in stock."},
                status=400,
            )
        messages.error(request, f"Only {product.stock} of this item are in stock.")
    else:
        Cart(request).add(product_id, quantity, replace=True)
        if is_ajax:
            cart_items = request.session.get("cart", {}).values()
            return JsonResponse(
                {
                    "quantity": quantity,
                    "line_total": str(product.price * quantity),
                    "cart_total": str(Cart(request).total),
                    "cart_count": sum(int(item_quantity) for item_quantity in cart_items),
                }
            )
        messages.success(request, "Cart updated.")
    if is_ajax:
        return JsonResponse(
            {
                "removed": True,
                "cart_total": str(Cart(request).total),
                "cart_count": sum(
                    int(item_quantity)
                    for item_quantity in request.session.get("cart", {}).values()
                ),
            }
        )
    return redirect("store:cart_detail")


@require_POST
def cart_remove(request, product_id):
    Cart(request).remove(product_id)
    messages.success(request, "Item removed from your cart.")
    return redirect("store:cart_detail")


@login_required
def checkout(request):
    cart = Cart(request)
    cart_items = list(cart)
    if not cart_items:
        messages.error(request, "Your cart is empty.")
        return redirect("store:product_list")

    if request.method == "POST":
        form = CheckoutForm(request.POST, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                locked_products = {
                    product.id: product
                    for product in Product.objects.select_for_update().filter(
                        id__in=[item["product"].id for item in cart_items],
                        available=True,
                    )
                }
                if len(locked_products) != len(cart_items):
                    messages.error(request, "A product in your cart is no longer available.")
                    return redirect("store:cart_detail")
                for item in cart_items:
                    product = locked_products[item["product"].id]
                    if product.stock < item["quantity"]:
                        messages.error(
                            request,
                            f"Not enough stock for {product.name}. Please update your cart.",
                        )
                        return redirect("store:cart_detail")

                order = form.save(commit=False)
                order.customer = request.user
                order.payment_method = Order.PaymentMethod.CASH_ON_DELIVERY
                order.payment_status = Order.PaymentStatus.PENDING
                order.save()
                for item in cart_items:
                    product = locked_products[item["product"].id]
                    OrderItem.objects.create(
                        order=order,
                        product=product,
                        product_name=product.name,
                        price=product.price,
                        quantity=item["quantity"],
                    )
                    Product.objects.filter(id=product.id).update(
                        stock=F("stock") - item["quantity"]
                    )

            cart.clear()
            return redirect("store:order_confirmation", order_id=order.id)
    else:
        form = CheckoutForm(user=request.user)

    return render(
        request, "store/checkout.html", {"form": form, "cart": cart_items, "total": cart.total}
    )


@login_required
def order_confirmation(request, order_id):
    orders = Order.objects.prefetch_related("items")
    if not request.user.is_staff:
        orders = orders.filter(customer=request.user)
    order = get_object_or_404(orders, id=order_id)
    return render(request, "store/order_confirmation.html", {"order": order})
