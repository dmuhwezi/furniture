from django.contrib import messages
from django.db import transaction
from django.db.models import F, Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .cart import Cart
from .forms import CheckoutForm
from .models import (
    PRODUCT_STATIC_3D_MODELS,
    Category,
    Order,
    OrderItem,
    Product,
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


def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug, available=True)
    return render(request, "store/product_detail.html", {"product": product})


def about(request):
    return render(request, "store/about.html")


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


def checkout(request):
    cart = Cart(request)
    cart_items = list(cart)
    if not cart_items:
        messages.error(request, "Your cart is empty.")
        return redirect("store:product_list")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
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

                order = form.save()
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
        form = CheckoutForm()

    return render(
        request, "store/checkout.html", {"form": form, "cart": cart_items, "total": cart.total}
    )


def order_confirmation(request, order_id):
    order = get_object_or_404(Order.objects.prefetch_related("items"), id=order_id)
    return render(request, "store/order_confirmation.html", {"order": order})
