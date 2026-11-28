from django.test import TestCase
from django.urls import reverse

from .models import Category, Order, OrderItem, Product


class StorefrontTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Test Seating", slug="test-seating")
        self.product = Product.objects.create(
            category=self.category,
            name="Oak Lounge Chair",
            slug="oak-lounge-chair",
            description="A comfortable chair.",
            price="249000",
            stock=3,
        )

    def test_product_list_and_detail_are_available(self):
        response = self.client.get(reverse("store:product_list"))
        self.assertContains(response, "Oak Lounge Chair")
        self.assertContains(response, "UGX 249,000")
        self.assertContains(response, 'aria-label="Room inspiration"')
        self.assertEqual(response.content.count(b'class="room-carousel-slide"'), 10)
        for photo_id in (
            "photo-1600210492486-724fe5c67fb0",
            "photo-1600607687939-ce8a6c25118c",
            "photo-1616486338812-3dadae4b4ace",
            "photo-1600210492493-0946911123ea",
            "photo-1497366754035-f200968a6e72",
        ):
            self.assertContains(response, photo_id)
        self.assertNotContains(response, "<model-viewer")

        response = self.client.get(
            reverse("store:product_detail", args=[self.product.slug])
        )
        self.assertContains(response, "A comfortable chair.")
        self.assertContains(response, "UGX 249,000")
        self.assertNotContains(response, "<model-viewer")

    def test_product_detail_uses_interactive_viewer_when_model_is_uploaded(self):
        self.product.model_3d = "product_models/oak-lounge-chair.glb"
        self.product.save(update_fields=["model_3d"])

        response = self.client.get(
            reverse("store:product_detail", args=[self.product.slug])
        )

        self.assertContains(response, "<model-viewer")
        self.assertContains(response, "/media/product_models/oak-lounge-chair.glb")
        self.assertContains(response, "Drag to rotate")
        self.assertContains(response, 'data-viewer-angle="front"')
        self.assertContains(response, 'data-viewer-zoom="in"')
        self.assertContains(response, "data-viewer-variant")

    def test_product_list_previews_uploaded_3d_model(self):
        self.product.model_3d = "product_models/oak-lounge-chair.glb"
        self.product.save(update_fields=["model_3d"])

        response = self.client.get(reverse("store:product_list"))

        self.assertContains(response, "<model-viewer")
        self.assertContains(response, "/media/product_models/oak-lounge-chair.glb")
        self.assertContains(response, 'loading="lazy"')
        self.assertContains(
            response,
            "https://cdn.jsdelivr.net/npm/@google/model-viewer@4.1.0/dist/model-viewer.min.js",
        )

    def test_one_sitter_uses_bundled_model_on_list_and_detail_pages(self):
        product = Product.objects.create(
            category=self.category,
            name="One Sitter",
            slug="one-sitter",
            description="A single-seat armchair.",
            price="500000",
            stock=1,
        )

        list_response = self.client.get(reverse("store:product_list"))
        self.assertContains(
            list_response, 'src="/static/store/models/one-sitter.glb"'
        )

        detail_response = self.client.get(
            reverse("store:product_detail", args=[product.slug])
        )
        self.assertContains(
            detail_response, 'src="/static/store/models/one-sitter.glb"'
        )
        self.assertContains(detail_response, "Interactive 3D model of One Sitter")

    def test_about_page_shows_mbarara_location(self):
        response = self.client.get(reverse("store:about"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/about/"')
        self.assertContains(response, "ABOUT MODERN FURNITURE")
        self.assertContains(response, "Mbarara, Uganda")
        self.assertContains(response, "Explore Mbarara on Google Maps")

    def test_seeded_demo_prices_are_converted_to_ugx(self):
        response = self.client.get(
            reverse("store:product_detail", args=["cove-lounge-chair"])
        )
        self.assertContains(response, "UGX 1,365,300")

    def test_search_filters_products_and_shows_matching_offers(self):
        table = Product.objects.create(
            category=self.category,
            name="Walnut Side Table",
            slug="walnut-side-table",
            description="A small table for your living room.",
            price="1000000",
            compare_at_price="1250000",
            stock=2,
            featured=True,
        )

        response = self.client.get(reverse("store:product_list"), {"q": "walnut"})

        self.assertContains(response, "Walnut Side Table")
        self.assertNotContains(response, "Oak Lounge Chair")
        self.assertContains(response, "Results for “walnut”")
        self.assertNotContains(response, 'class="hero-banner"')
        self.assertContains(response, f'href="{table.get_absolute_url()}"')
        self.assertContains(response, 'value="walnut"')
        self.assertContains(response, "UGX 1,000,000")
        self.assertContains(response, "UGX 1,250,000")
        self.assertTrue(table.on_sale)

    def test_weekend_room_drop_is_shown_for_discounted_products(self):
        Product.objects.create(
            category=self.category,
            name="Weekend Side Table",
            slug="weekend-side-table",
            description="A small table for your living room.",
            price="1000000",
            compare_at_price="1250000",
            stock=2,
        )

        response = self.client.get(reverse("store:product_list"))

        self.assertContains(response, 'data-weekend-drop')
        self.assertContains(response, "Weekend Room Drop")
        self.assertContains(response, 'aria-label="Close weekend room drop announcement"')
        self.assertContains(response, "WEEKEND DROP")
        self.assertContains(response, "UGX 1,000,000")
        self.assertContains(response, "UGX 1,250,000")

    def test_weekend_room_drop_popup_is_hidden_without_discounted_products(self):
        Product.objects.update(compare_at_price=None)

        response = self.client.get(reverse("store:product_list"))

        self.assertNotContains(response, 'data-weekend-drop')

    def test_category_search_filters_products_and_preserves_selection(self):
        living = Category.objects.create(name="Test Living", slug="test-living")
        Product.objects.create(
            category=living,
            name="Walnut Coffee Table",
            slug="walnut-coffee-table",
            description="A wooden table.",
            price="500000",
            stock=2,
        )

        response = self.client.get(
            reverse("store:product_list"), {"category": living.slug}
        )

        self.assertContains(response, "Walnut Coffee Table")
        self.assertNotContains(response, "Oak Lounge Chair")
        self.assertEqual(response.context["selected_category_slug"], living.slug)
        self.assertContains(response, f'<option value="{living.slug}" selected>')

    def test_cart_add_and_checkout_create_order_and_decrement_stock(self):
        response = self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 2}
        )
        self.assertRedirects(response, reverse("store:cart_detail"))
        self.assertContains(self.client.get(reverse("store:cart_detail")), "UGX 498,000")
        self.assertContains(self.client.get(reverse("store:checkout")), "UGX 498,000")

        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "address": "123 Main Street",
            },
        )
        order = Order.objects.get()
        self.assertRedirects(
            response, reverse("store:order_confirmation", args=[order.id])
        )
        self.assertContains(
            self.client.get(reverse("store:order_confirmation", args=[order.id])),
            "UGX 498,000",
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)
        self.assertEqual(order.total, self.product.price * 2)
        self.assertEqual(OrderItem.objects.get(order=order).quantity, 2)

    def test_checkout_rejects_cart_quantity_above_current_stock(self):
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 2}
        )
        self.product.stock = 1
        self.product.save(update_fields=["stock"])

        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "address": "123 Main Street",
            },
        )

        self.assertRedirects(response, reverse("store:cart_detail"))
        self.assertFalse(Order.objects.exists())

    def test_ajax_cart_update_recalculates_line_and_cart_totals(self):
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 1}
        )

        response = self.client.post(
            reverse("store:cart_update", args=[self.product.id]),
            {"quantity": 2},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "quantity": 2,
                "line_total": "498000",
                "cart_total": "498000",
                "cart_count": 2,
            },
        )
        self.assertContains(
            self.client.get(reverse("store:cart_detail")), "UGX 498,000"
        )
