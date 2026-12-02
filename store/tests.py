import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.staticfiles.finders import find
from django.db.models import F
from django.forms.models import model_to_dict
from django.test import RequestFactory, TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone

from .inventory import expire_unpaid_mobile_money_orders
from .admin import OrderAdmin, OrderAdminForm, store_admin_site
from .forms import PaymentReferenceForm
from .models import (
    Category,
    CustomProductRequest,
    CustomerProfile,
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


class StorefrontTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Test Seating", slug="test-seating")
        self.delivery_date = (
            timezone.localdate() + timedelta(days=2)
        ).isoformat()
        self.product = Product.objects.create(
            category=self.category,
            name="Oak Lounge Chair",
            slug="oak-lounge-chair",
            description="A comfortable chair.",
            price="249000",
            stock=3,
        )

    def create_customer(self, email="alex@example.com", phone="+256741346207"):
        user = get_user_model().objects.create_user(
            username=email,
            email=email,
            first_name="Alex Customer",
            password="DramaticBloom!Furniture8472",
        )
        CustomerProfile.objects.create(user=user, phone=phone)
        return user

    def checkout_data(self, **overrides):
        data = {
            "customer_name": "Alex Customer",
            "email": "alex@example.com",
            "phone": "+256741346207",
            "address": "123 Main Street",
            "requested_delivery_date": self.delivery_date,
        }
        data.update(overrides)
        return data

    def test_product_list_and_detail_are_available(self):
        response = self.client.get(reverse("store:product_list"))
        self.assertContains(response, "Oak Lounge Chair")
        self.assertContains(response, "UGX 249,000")
        self.assertNotContains(
            response,
            f'class="nav-link" href="{reverse("store:featured")}"',
        )
        self.assertContains(response, "Room inspiration")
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

    def test_product_comparison_shows_verified_fields_and_missing_values(self):
        self.product.material = "Solid oak"
        self.product.dimensions = "90 × 75 × 80 cm"
        self.product.quality_tier = Product.QualityTier.PREMIUM
        self.product.save(update_fields=["material", "dimensions", "quality_tier"])
        second_product = Product.objects.create(
            category=self.category,
            name="Walnut Side Table",
            slug="walnut-side-table",
            description="A compact side table.",
            price="125000",
            stock=2,
        )

        response = self.client.get(
            reverse("store:product_comparison"),
            {"products": f"{self.product.pk},{second_product.pk}"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "UGX 249,000")
        self.assertContains(response, "Solid oak")
        self.assertContains(response, "90 × 75 × 80 cm")
        self.assertContains(response, "Premium")
        self.assertContains(response, "Not specified")

    def test_mobile_money_checkout_snapshots_fees_and_verifies_reference(self):
        StoreSettings.objects.create(
            mtn_payment_number="0770123456",
            mtn_payment_instructions="Use the merchant number shown above.",
            delivery_fee=25000,
            installation_fee=35000,
        )
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 1}
        )
        customer = self.create_customer()
        self.client.force_login(customer)

        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "phone": "+256741346207",
                "address": "123 Main Street",
                "requested_delivery_date": self.delivery_date,
                "payment_method": Order.PaymentMethod.MTN_MOBILE_MONEY,
                "delivery_option": Order.DeliveryOption.DELIVERY_INSTALLATION,
            },
        )

        order = Order.objects.get()
        self.assertRedirects(
            response, reverse("store:order_confirmation", args=[order.pk])
        )
        self.assertEqual(order.total, 309000)
        self.assertEqual(order.delivery_fee, 25000)
        self.assertEqual(order.installation_fee, 35000)
        self.assertIsNotNone(order.reservation_expires_at)
        self.assertTrue(OrderItem.objects.get(order=order).inventory_reserved)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)

        confirmation = self.client.get(
            reverse("store:order_confirmation", args=[order.pk])
        )
        self.assertContains(confirmation, "0770123456")
        self.assertContains(confirmation, "merchant number shown above")
        reference_response = self.client.post(
            reverse("store:submit_payment_reference", args=[order.pk]),
            {"reference": "MTN-TXN-9812"},
        )
        self.assertRedirects(
            reference_response,
            reverse("store:order_confirmation", args=[order.pk]),
        )
        order.refresh_from_db()
        self.assertEqual(
            order.payment_status, Order.PaymentStatus.AWAITING_CONFIRMATION
        )
        self.assertEqual(order.payment_reference, "MTN-TXN-9812")
        self.assertIsNone(order.reservation_expires_at)
        duplicate_order = Order.objects.create(
            customer=customer,
            customer_name="Alex Customer",
            email="alex@example.com",
            phone="+256741346207",
            address="123 Main Street",
            payment_method=Order.PaymentMethod.MTN_MOBILE_MONEY,
        )
        duplicate_form = PaymentReferenceForm(
            {"reference": "mtn-txn-9812"}, order=duplicate_order
        )
        self.assertFalse(duplicate_form.is_valid())

        staff = get_user_model().objects.create_superuser(
            username="staff@example.com",
            email="staff@example.com",
            password="DramaticBloom!Furniture8472",
        )
        self.client.force_login(staff)
        verification_response = self.client.post(
            reverse("admin:confirm-mobile-payment", args=[order.pk])
        )
        self.assertRedirects(verification_response, reverse("admin:index"))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)

    def test_expired_mobile_money_reservation_restores_available_stock(self):
        StoreSettings.objects.create(low_stock_threshold=3)
        order = Order.objects.create(
            customer_name="Alex Customer",
            email="alex@example.com",
            phone="+256741346207",
            address="123 Main Street",
            payment_method=Order.PaymentMethod.AIRTEL_MONEY,
            reservation_expires_at=timezone.now() - timedelta(seconds=1),
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            price=self.product.price,
            quantity=2,
            inventory_reserved=True,
        )
        Product.objects.filter(pk=self.product.pk).update(stock=1)

        expired_count = expire_unpaid_mobile_money_orders()

        order.refresh_from_db()
        item = OrderItem.objects.get(order=order)
        self.product.refresh_from_db()
        self.assertEqual(expired_count, 1)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.EXPIRED)
        self.assertFalse(item.inventory_reserved)
        self.assertEqual(self.product.stock, 3)
        Product.objects.create(
            category=self.category,
            name="Unavailable Desk",
            slug="unavailable-desk",
            description="A sold-out desk.",
            price="100000",
            stock=0,
        )
        staff = get_user_model().objects.create_superuser(
            username="inventory@example.com",
            email="inventory@example.com",
            password="DramaticBloom!Furniture8472",
        )
        self.client.force_login(staff)
        dashboard = self.client.get(reverse("admin:index"))
        self.assertIn(self.product, dashboard.context["low_stock_products"])
        self.assertEqual(dashboard.context["out_of_stock_count"], 1)
        self.assertEqual(dashboard.context["reserved_unit_count"], 0)
        self.assertContains(dashboard, "Oak Lounge Chair")
        self.assertContains(dashboard, "Unavailable Desk")

    def test_admin_cancellation_releases_reserved_stock_once(self):
        order = Order.objects.create(
            customer_name="Alex Customer",
            email="alex@example.com",
            phone="+256741346207",
            address="123 Main Street",
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            price=self.product.price,
            quantity=2,
            inventory_reserved=True,
        )
        Product.objects.filter(pk=self.product.pk).update(stock=1)
        staff = get_user_model().objects.create_superuser(
            username="orders@example.com",
            email="orders@example.com",
            password="DramaticBloom!Furniture8472",
        )
        request = RequestFactory().post("/admin/")
        request.user = staff
        order.status = Order.Status.CANCELLED
        order_admin = OrderAdmin(Order, store_admin_site)

        order_admin.save_model(request, order, None, change=True)
        order_admin.save_model(request, order, None, change=True)

        self.product.refresh_from_db()
        item = OrderItem.objects.get(order=order)
        self.assertEqual(self.product.stock, 3)
        self.assertFalse(item.inventory_reserved)

    def test_product_detail_uses_interactive_viewer_when_model_is_uploaded(self):
        self.product.model_3d = "product_models/oak-lounge-chair.glb"
        self.product.image_url = "https://images.example.com/oak-chair.jpg"
        self.product.save(update_fields=["model_3d", "image_url"])

        response = self.client.get(
            reverse("store:product_detail", args=[self.product.slug])
        )

        self.assertContains(response, "<model-viewer")
        self.assertContains(response, "data-gallery-model")
        self.assertLess(
            response.content.index(b"<model-viewer"),
            response.content.index(b'data-gallery-main'),
        )
        self.assertContains(response, 'data-gallery-main hidden')
        self.assertContains(response, "/media/product_models/oak-lounge-chair.glb")
        self.assertContains(response, "Drag to rotate")
        self.assertContains(response, 'data-viewer-angle="front"')
        self.assertContains(response, 'data-viewer-zoom="in"')
        self.assertContains(response, "data-viewer-variant")

    def test_product_detail_shows_gallery_and_customization_choices(self):
        ProductImage.objects.create(
            product=self.product,
            image_url="https://images.example.com/chair-side.jpg",
            alt_text="Oak chair from the side",
        )
        ProductCustomizationOption.objects.create(
            product=self.product,
            kind=ProductCustomizationOption.Kind.COLOR,
            value="Forest green",
        )

        response = self.client.get(
            reverse("store:product_detail", args=[self.product.slug])
        )

        self.assertContains(response, "Oak chair from the side")
        self.assertContains(response, "https://images.example.com/chair-side.jpg")
        self.assertContains(response, "Forest green")
        self.assertContains(response, "Other / request a custom quote")
        self.assertContains(response, "Make it yours")

        self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 1}
        )
        self.assertContains(
            self.client.get(reverse("store:cart_detail")),
            "https://images.example.com/chair-side.jpg",
        )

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
            featured=True,
        )
        self.assertTrue(find("store/models/one-sitter.glb"))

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
        self.assertContains(
            self.client.get(reverse("store:featured")),
            'src="/static/store/models/one-sitter.glb"',
        )

    def test_out_of_stock_one_sitter_stays_visible_in_shop_all(self):
        Product.objects.create(
            category=self.category,
            name="One Sitter",
            slug="one-sitter",
            description="A single-seat armchair.",
            price="500000",
            stock=0,
        )

        response = self.client.get(reverse("store:product_list"))

        self.assertContains(
            response, 'src="/static/store/models/one-sitter.glb"'
        )
        self.assertContains(
            response,
            "https://cdn.jsdelivr.net/npm/@google/model-viewer@4.1.0/dist/model-viewer.min.js",
        )
        content = response.content
        product_link = content.index(b'href="/product/one-sitter/"')
        card_start = content.rfind(b'<article class="product-card', 0, product_link)
        card_end = content.index(b"</article>", product_link)
        card = content[card_start:card_end]
        self.assertIn(b"Out of stock", card)
        self.assertNotIn(b"Add to cart", card)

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

    def test_collection_pages_show_all_matching_products(self):
        for index in range(5):
            Product.objects.create(
                category=self.category,
                name=f"Featured Piece {index}",
                slug=f"featured-piece-{index}",
                description="A featured test product.",
                price="100000",
                stock=1,
                featured=True,
            )
            Product.objects.create(
                category=self.category,
                name=f"Offer Piece {index}",
                slug=f"offer-piece-{index}",
                description="A discounted test product.",
                price="100000",
                compare_at_price="125000",
                stock=1,
            )

        featured_response = self.client.get(reverse("store:featured"))
        offers_response = self.client.get(reverse("store:offers"))
        weekend_response = self.client.get(reverse("store:weekend_drop"))
        home_response = self.client.get(reverse("store:product_list"))

        featured_products = Product.objects.filter(
            available=True, stock__gt=0, featured=True
        )
        offer_products = Product.objects.filter(
            available=True, stock__gt=0, compare_at_price__gt=F("price")
        )
        self.assertEqual(
            featured_response.context["products"].count(),
            featured_products.count(),
        )
        self.assertEqual(
            featured_response.context["products"].filter(
                name__startswith="Featured Piece"
            ).count(),
            5,
        )
        self.assertContains(featured_response, "Featured Piece 4")
        self.assertNotContains(featured_response, "Offer Piece 0")
        self.assertEqual(
            offers_response.context["products"].count(), offer_products.count()
        )
        self.assertEqual(
            offers_response.context["products"].filter(
                name__startswith="Offer Piece"
            ).count(),
            5,
        )
        self.assertContains(offers_response, "Offer Piece 4")
        self.assertEqual(
            weekend_response.context["products"].count(), offer_products.count()
        )
        self.assertContains(weekend_response, "Offer Piece 4")
        self.assertContains(home_response, f'href="{reverse("store:featured")}"')
        self.assertContains(home_response, f'href="{reverse("store:weekend_drop")}"')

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

        customer = self.create_customer()
        self.client.force_login(customer)
        self.assertContains(self.client.get(reverse("store:checkout")), "UGX 498,000")

        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "phone": "+256741346207",
                "address": "123 Main Street",
                "requested_delivery_date": self.delivery_date,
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
        self.assertEqual(order.customer, customer)
        self.assertEqual(order.phone, "+256741346207")
        self.assertEqual(order.payment_method, Order.PaymentMethod.CASH_ON_DELIVERY)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    def test_customization_is_saved_as_a_distinct_cart_line_and_order_item(self):
        ProductCustomizationOption.objects.create(
            product=self.product,
            kind=ProductCustomizationOption.Kind.COLOR,
            value="Forest green",
        )
        ProductCustomizationOption.objects.create(
            product=self.product,
            kind=ProductCustomizationOption.Kind.COLOR,
            value="Natural oak",
        )
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]),
            {"quantity": 1, "color": "Forest green"},
        )
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]),
            {"quantity": 1, "color": "Natural oak"},
        )

        cart_response = self.client.get(reverse("store:cart_detail"))
        self.assertContains(cart_response, "Forest green")
        self.assertContains(cart_response, "Natural oak")
        self.assertEqual(len(cart_response.context["cart"].items), 2)

        customer = self.create_customer()
        self.client.force_login(customer)
        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "phone": "+256741346207",
                "address": "123 Main Street",
                "requested_delivery_date": self.delivery_date,
            },
        )

        order = Order.objects.get()
        self.assertRedirects(
            response, reverse("store:order_confirmation", args=[order.id])
        )
        self.assertCountEqual(
            list(
                OrderItem.objects.filter(order=order).values_list(
                    "customizations__Color", flat=True
                )
            ),
            ["Forest green", "Natural oak"],
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)

    def test_custom_quote_is_approved_before_checkout_and_saved_to_order(self):
        customer = self.create_customer()
        self.client.force_login(customer)
        request_response = self.client.post(
            reverse("store:cart_add", args=[self.product.id]),
            {
                "quantity": 2,
                "color": "__custom__",
                "color_custom": "Deep navy velvet",
                "custom_details": "Please use a sturdy hardwood frame.",
            },
        )

        quote_request = CustomProductRequest.objects.get()
        self.assertRedirects(request_response, reverse("store:cart_detail"))
        self.assertEqual(quote_request.status, CustomProductRequest.Status.PENDING)
        self.assertEqual(quote_request.customizations, {"Color": "Deep navy velvet"})
        self.assertContains(
            self.client.get(reverse("store:cart_detail")), "Awaiting quote"
        )
        self.assertRedirects(
            self.client.get(reverse("store:checkout")),
            reverse("store:cart_detail"),
        )
        self.assertFalse(Order.objects.exists())

        staff = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="DramaticBloom!Furniture8472",
        )
        self.client.force_login(staff)
        product_admin_response = self.client.get(
            reverse("admin:store_product_change", args=[self.product.id])
        )
        self.assertEqual(product_admin_response.status_code, 200)
        dashboard_response = self.client.get(reverse("admin:index"))
        self.assertContains(dashboard_response, "Deep navy velvet")
        self.assertContains(dashboard_response, "Send quote")
        self.client.post(
            reverse("admin:custom-request-quote", args=[quote_request.id]),
            {"quoted_unit_price": "300000"},
        )
        quote_request.refresh_from_db()
        self.assertEqual(quote_request.status, CustomProductRequest.Status.QUOTED)
        self.assertEqual(quote_request.quoted_unit_price, 300000)
        self.assertEqual(
            self.client.get(
                reverse("admin:store_customproductrequest_changelist")
            ).status_code,
            200,
        )

        self.client.force_login(customer)
        self.assertContains(
            self.client.get(reverse("store:cart_detail")), "UGX 300,000 each"
        )
        self.client.post(
            reverse("store:custom_request_accept", args=[quote_request.id])
        )
        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "phone": "+256741346207",
                "address": "123 Main Street",
                "requested_delivery_date": self.delivery_date,
            },
        )

        order = Order.objects.get()
        order_item = OrderItem.objects.get(order=order)
        self.assertRedirects(
            response, reverse("store:order_confirmation", args=[order.id])
        )
        self.assertEqual(order_item.price, 300000)
        self.assertEqual(order_item.quantity, 2)
        self.assertEqual(order_item.customizations, {"Color": "Deep navy velvet"})
        self.assertEqual(order_item.custom_request, quote_request)
        confirmation = self.client.get(
            reverse("store:order_confirmation", args=[order.id])
        )
        self.assertContains(confirmation, "Deep navy velvet")
        self.assertContains(confirmation, "Please use a sturdy hardwood frame.")
        quote_request.refresh_from_db()
        self.assertEqual(quote_request.status, CustomProductRequest.Status.ORDERED)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

    def test_custom_quote_requires_a_customer_account(self):
        response = self.client.post(
            reverse("store:cart_add", args=[self.product.id]),
            {
                "quantity": 1,
                "color": "__custom__",
                "color_custom": "Ocean blue",
            },
        )

        self.assertRedirects(
            response,
            f'{reverse("store:login")}?next={self.product.get_absolute_url()}',
        )
        self.assertFalse(CustomProductRequest.objects.exists())

    def test_checkout_rejects_cart_quantity_above_current_stock(self):
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 2}
        )
        self.client.force_login(self.create_customer())
        self.product.stock = 1
        self.product.save(update_fields=["stock"])

        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "phone": "+256741346207",
                "address": "123 Main Street",
                "requested_delivery_date": self.delivery_date,
            },
        )

        self.assertRedirects(response, reverse("store:cart_detail"))
        self.assertFalse(Order.objects.exists())

    def test_checkout_requires_login_and_prefills_customer_details(self):
        response = self.client.get(reverse("store:checkout"))
        self.assertRedirects(
            response,
            f'{reverse("store:login")}?next={reverse("store:checkout")}',
        )

        self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 1}
        )
        self.assertContains(
            self.client.get(reverse("store:cart_detail")),
            "Sign in to checkout",
        )
        response = self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Guest Customer",
                "email": "guest@example.com",
                "phone": "+256741346207",
                "address": "123 Main Street",
                "requested_delivery_date": self.delivery_date,
            },
        )
        self.assertRedirects(
            response,
            f'{reverse("store:login")}?next={reverse("store:checkout")}',
        )
        self.assertFalse(Order.objects.exists())

        customer = self.create_customer()
        self.client.force_login(customer)
        response = self.client.get(reverse("store:checkout"))
        self.assertContains(response, 'value="Alex Customer"')
        self.assertContains(response, 'value="alex@example.com"')
        self.assertContains(response, 'value="+256741346207"')

    def test_customers_can_only_view_their_own_order_confirmation(self):
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]), {"quantity": 1}
        )
        customer = self.create_customer()
        self.client.force_login(customer)
        self.client.post(
            reverse("store:checkout"),
            {
                "customer_name": "Alex Customer",
                "email": "alex@example.com",
                "phone": "+256741346207",
                "address": "123 Main Street",
                "requested_delivery_date": self.delivery_date,
            },
        )
        order = Order.objects.get()
        self.client.force_login(
            self.create_customer(
                email="other@example.com", phone="+256700000001"
            )
        )

        response = self.client.get(
            reverse("store:order_confirmation", args=[order.id])
        )

        self.assertEqual(response.status_code, 404)

    def test_delivery_zone_campaign_and_reward_discounts_are_snapshotted(self):
        self.product.delivery_size = Product.DeliverySize.LARGE
        self.product.save(update_fields=["delivery_size"])
        StoreSettings.objects.create(
            installation_fee=5000,
            packaging_removal_fee=2500,
        )
        zone = DeliveryZone.objects.create(
            name="Mbarara North",
            distance_km="10",
            base_fee=5000,
            fee_per_km=1000,
            large_item_surcharge=10000,
            difficult_access_fee=5000,
        )
        campaign = PromotionCampaign.objects.create(
            name="Weekend offer",
            code="SAVE10",
            discount_type=PromotionCampaign.DiscountType.PERCENTAGE,
            discount_value=10,
        )
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]),
            {"quantity": 2},
        )
        customer = self.create_customer()
        profile = customer.customer_profile
        profile.points_balance = 1000
        profile.save(update_fields=["points_balance"])
        self.client.force_login(customer)

        response = self.client.post(
            reverse("store:checkout"),
            self.checkout_data(
                delivery_zone=zone.pk,
                difficult_access="on",
                delivery_option=Order.DeliveryOption.DELIVERY_INSTALLATION_PACKAGING,
                promotion_code="save10",
                points_to_redeem=500,
            ),
        )

        order = Order.objects.get()
        self.assertRedirects(
            response, reverse("store:order_confirmation", args=[order.pk])
        )
        self.assertEqual(order.delivery_fee, 40000)
        self.assertEqual(order.installation_fee, 5000)
        self.assertEqual(order.packaging_removal_fee, 2500)
        self.assertEqual(order.promotion, campaign)
        self.assertEqual(order.promotion_discount, 49800)
        self.assertEqual(order.redeemed_points, 500)
        self.assertEqual(order.total, 495200)
        self.assertEqual(order.required_vehicle_type, Order.VehicleType.LARGE_TRUCK)
        profile.refresh_from_db()
        self.assertEqual(profile.points_balance, 500)
        self.assertTrue(
            LoyaltyTransaction.objects.filter(
                order=order, kind=LoyaltyTransaction.Kind.REDEEM, points=500
            ).exists()
        )

        staff = get_user_model().objects.create_superuser(
            username="fulfilment@example.com",
            email="fulfilment@example.com",
            password="DramaticBloom!Furniture8472",
        )
        request = RequestFactory().post("/admin/")
        request.user = staff
        order.status = Order.Status.CANCELLED
        OrderAdmin(Order, store_admin_site).save_model(
            request, order, None, change=True
        )
        profile.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(profile.points_balance, 1000)
        self.assertEqual(self.product.stock, 3)
        self.assertTrue(
            LoyaltyTransaction.objects.filter(
                order=order, kind=LoyaltyTransaction.Kind.REFUND, points=500
            ).exists()
        )

    def test_made_to_order_checkout_creates_internal_supplier_request(self):
        supplier = Supplier.objects.create(
            name="Mbarara Furniture Works", lead_time_days=12
        )
        self.product.stock = 0
        self.product.made_to_order = True
        self.product.supplier = supplier
        self.product.save(update_fields=["stock", "made_to_order", "supplier"])
        self.assertContains(
            self.client.get(reverse("store:product_list")), "Oak Lounge Chair"
        )
        self.client.post(
            reverse("store:cart_add", args=[self.product.id]),
            {"quantity": 2},
        )
        customer = self.create_customer()
        self.client.force_login(customer)

        response = self.client.post(
            reverse("store:checkout"), self.checkout_data()
        )

        order = Order.objects.get()
        order_item = OrderItem.objects.get(order=order)
        supplier_request = SupplierRequest.objects.get(order_item=order_item)
        self.assertRedirects(
            response, reverse("store:order_confirmation", args=[order.pk])
        )
        self.assertEqual(supplier_request.supplier, supplier)
        self.assertEqual(supplier_request.quantity, 2)
        self.assertEqual(
            supplier_request.status, SupplierRequest.Status.NEEDS_REVIEW
        )
        self.assertFalse(order_item.inventory_reserved)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)

    def test_inspection_is_required_before_dispatch_and_delivery_code_awards_points(self):
        customer = self.create_customer()
        order = Order.objects.create(
            customer=customer,
            customer_name="Alex Customer",
            email="alex@example.com",
            phone="+256741346207",
            address="123 Main Street",
            payment_status=Order.PaymentStatus.PAID,
            status=Order.Status.PREPARING,
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            price=self.product.price,
            quantity=1,
        )
        staff = get_user_model().objects.create_superuser(
            username="inspection@example.com",
            email="inspection@example.com",
            password="DramaticBloom!Furniture8472",
        )
        request = RequestFactory().post("/admin/")
        request.user = staff
        order_admin = OrderAdmin(Order, store_admin_site)

        data = model_to_dict(order)
        data.update(status=Order.Status.DISPATCHED, delivery_code="")
        form = OrderAdminForm(data=data, instance=order)
        self.assertFalse(form.is_valid())
        self.assertIn("status", form.errors)

        inspection = QualityInspection.objects.create(
            order=order,
            inspector=staff,
            condition_notes="Frame and upholstery checked; matches the order.",
            matches_order=True,
            passed=True,
        )
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                QualityInspectionPhoto.objects.create(
                    inspection=inspection,
                    image=SimpleUploadedFile(
                        "inspection.jpg", b"evidence", content_type="image/jpeg"
                    ),
                    caption="Before dispatch",
                )
                self.assertEqual(inspection.photos.count(), 1)

        data = model_to_dict(order)
        data.update(status=Order.Status.DISPATCHED, delivery_code="")
        form = OrderAdminForm(data=data, instance=order)
        self.assertTrue(form.is_valid(), form.errors)
        order_admin.save_model(request, form.save(commit=False), form, change=True)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DISPATCHED)

        data = model_to_dict(order)
        data.update(status=Order.Status.OUT_FOR_DELIVERY, delivery_code="")
        form = OrderAdminForm(data=data, instance=order)
        self.assertTrue(form.is_valid(), form.errors)
        order_admin.save_model(request, form.save(commit=False), form, change=True)
        order.refresh_from_db()
        self.client.force_login(customer)
        response = self.client.get(
            reverse("store:order_confirmation", args=[order.pk])
        )
        self.assertContains(response, order.delivery_confirmation_code)
        self.assertContains(response, "Order tracking")

        data = model_to_dict(order)
        data.update(status=Order.Status.DELIVERED, delivery_code="000000")
        form = OrderAdminForm(data=data, instance=order)
        self.assertFalse(form.is_valid())
        self.assertIn("delivery_code", form.errors)
        data["delivery_code"] = order.delivery_confirmation_code
        form = OrderAdminForm(data=data, instance=order)
        self.assertTrue(form.is_valid(), form.errors)
        order_admin.save_model(request, form.save(commit=False), form, change=True)
        order.refresh_from_db()
        profile = customer.customer_profile
        profile.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERED)
        self.assertEqual(profile.points_balance, 2490)
        self.assertEqual(
            LoyaltyTransaction.objects.filter(
                order=order, kind=LoyaltyTransaction.Kind.EARN
            ).count(),
            1,
        )

    def test_customer_can_report_delivery_issue_with_photo_evidence(self):
        customer = self.create_customer()
        order = Order.objects.create(
            customer=customer,
            customer_name="Alex Customer",
            email="alex@example.com",
            phone="+256741346207",
            address="123 Main Street",
            status=Order.Status.OUT_FOR_DELIVERY,
        )
        self.client.force_login(customer)

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    reverse("store:report_delivery_issue", args=[order.pk]),
                    {
                        "reason": DeliveryIssue.Reason.DAMAGED,
                        "description": "The side panel arrived damaged.",
                        "photos": SimpleUploadedFile(
                            "damage.jpg", b"evidence", content_type="image/jpeg"
                        ),
                    },
                )
                issue = DeliveryIssue.objects.get(order=order)
                self.assertEqual(issue.photos.count(), 1)
                self.assertTrue(issue.photos.first().image.name.endswith(".jpg"))

        order.refresh_from_db()
        self.assertRedirects(
            response, reverse("store:order_confirmation", args=[order.pk])
        )
        self.assertEqual(order.status, Order.Status.FAILED_DELIVERY)
        self.assertEqual(
            DeliveryIssuePhoto.objects.get(issue=issue).caption,
            "",
        )

    def test_campaign_room_inspiration_and_marketing_preferences_are_visible(self):
        campaign = PromotionCampaign.objects.create(
            name="Weekend room drop",
            code="ROOM20",
            description="A short furniture promotion.",
            discount_type=PromotionCampaign.DiscountType.PERCENTAGE,
            discount_value=20,
        )
        announcement = MarketingCampaign.objects.create(
            title="New arrivals",
            channel=MarketingCampaign.Channel.WEBSITE,
            body="Fresh furniture is available.",
            status=MarketingCampaign.Status.READY,
            publish_on_site=True,
            promotion=campaign,
        )
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                campaign.products.add(self.product)
                campaign_image = ProductImage.objects.create(
                    product=self.product,
                    image_url="https://images.unsplash.com/photo-123",
                    alt_text="Oak chair campaign photo",
                )
                room = RoomInspiration.objects.create(
                    title="Warm dining room",
                    slug="warm-dining-room",
                    room_type=RoomInspiration.RoomType.DINING,
                    description="Natural wood and soft textures.",
                    image=SimpleUploadedFile(
                        "dining.jpg", b"room", content_type="image/jpeg"
                    ),
                )
                room.products.add(self.product)
                campaign_response = self.client.get(reverse("store:campaigns"))
                room_response = self.client.get(
                    reverse("store:room_inspiration")
                )
                self.assertContains(campaign_response, "ROOM20")
                self.assertContains(campaign_response, announcement.title)
                self.assertContains(campaign_response, "A dining space made for company")
                self.assertContains(campaign_response, 'alt="Welcoming dining room set for a shared meal"')
                self.assertContains(campaign_response, campaign_image.image_url)
                self.assertContains(campaign_response, campaign_image.alt_text)
                self.assertContains(room_response, room.title)
                self.assertContains(room_response, self.product.name)
                self.assertContains(room_response, "Make space to settle in")
                self.assertContains(room_response, "Shop curated rooms")
                self.assertContains(room_response, 'alt="Restful bedroom in soft colours with layered bedding"')

        customer = self.create_customer()
        self.client.force_login(customer)
        response = self.client.post(
            reverse("store:update_marketing_preferences"),
            {"marketing_opt_in": "on"},
        )
        self.assertRedirects(response, reverse("store:account"))
        customer.customer_profile.refresh_from_db()
        self.assertTrue(customer.customer_profile.marketing_opt_in)
        self.assertIsNotNone(customer.customer_profile.marketing_opt_in_at)

    def test_registration_creates_account_and_normalizes_uganda_phone(self):
        response = self.client.post(
            reverse("store:register"),
            {
                "full_name": "Mina Customer",
                "email": "Mina@example.com",
                "phone": "0741 346 207",
                "password1": "DramaticBloom!Furniture8472",
                "password2": "DramaticBloom!Furniture8472",
            },
        )

        self.assertRedirects(response, reverse("store:account"))
        user = get_user_model().objects.get(email="mina@example.com")
        self.assertEqual(user.customer_profile.phone, "+256741346207")
        self.assertContains(self.client.get(reverse("store:account")), "Mina Customer")

    def test_customer_can_sign_in_with_email_and_sign_out(self):
        self.create_customer()

        response = self.client.post(
            reverse("store:login"),
            {
                "username": "Alex@Example.com",
                "password": "DramaticBloom!Furniture8472",
            },
        )

        self.assertRedirects(response, reverse("store:account"))
        self.assertContains(self.client.get(reverse("store:account")), "My account")
        self.client.post(reverse("store:logout"))
        response = self.client.get(reverse("store:account"))
        self.assertRedirects(
            response,
            f'{reverse("store:login")}?next=%2Faccount%2F',
        )

    @override_settings(STORE_ADMIN_PHONE="+256741346207")
    def test_store_phone_is_a_click_to_call_link(self):
        response = self.client.get(reverse("store:product_list"))

        self.assertContains(response, 'href="tel:+256741346207"')
        self.assertContains(response, "Call us: +256741346207")

    def test_customer_support_inbox_is_private_and_admin_can_reply(self):
        customer = self.create_customer()
        self.client.force_login(customer)
        response = self.client.post(
            reverse("store:support_new"),
            {
                "product": str(self.product.id),
                "subject": "Question about the chair",
                "message": "Can you deliver this to Mbarara?",
            },
        )
        conversation = SupportConversation.objects.get()
        self.assertRedirects(
            response,
            reverse("store:support_thread", args=[conversation.id]),
        )
        self.assertEqual(conversation.product, self.product)
        self.assertEqual(
            SupportMessage.objects.get(conversation=conversation).sender, customer
        )

        other_customer = self.create_customer(
            email="other@example.com", phone="+256700000001"
        )
        self.client.force_login(other_customer)
        self.assertEqual(
            self.client.get(
                reverse("store:support_thread", args=[conversation.id])
            ).status_code,
            404,
        )
        self.assertNotContains(
            self.client.get(reverse("store:support_inbox")),
            "Question about the chair",
        )

        staff = get_user_model().objects.create_user(
            username="staff@example.com",
            email="staff@example.com",
            password="DramaticBloom!Furniture8472",
            is_staff=True,
        )
        self.client.force_login(staff)
        self.assertContains(
            self.client.get(reverse("store:support_inbox")),
            "Question about the chair",
        )
        response = self.client.post(
            reverse("store:support_thread", args=[conversation.id]),
            {"message": "Yes, we deliver in Mbarara."},
        )
        conversation.refresh_from_db()
        self.assertRedirects(
            response,
            reverse("store:support_thread", args=[conversation.id]),
        )
        self.assertEqual(conversation.status, SupportConversation.Status.ANSWERED)
        self.assertEqual(
            SupportMessage.objects.filter(conversation=conversation).count(), 2
        )
        admin_reply = SupportMessage.objects.get(sender=staff)
        self.assertFalse(admin_reply.read_by_customer)

        self.client.force_login(customer)
        account_response = self.client.get(reverse("store:account"))
        self.assertContains(account_response, "1 new reply from the Modern Furniture team")
        self.assertContains(
            account_response,
            'aria-label="Messages, 1 unread reply"',
        )
        inbox_response = self.client.get(reverse("store:support_inbox"))
        self.assertContains(inbox_response, "1 new admin reply")

        thread_response = self.client.get(
            reverse("store:support_thread", args=[conversation.id])
        )
        self.assertContains(thread_response, "New reply from the Modern Furniture team")
        self.assertContains(thread_response, "Yes, we deliver in Mbarara.")
        admin_reply.refresh_from_db()
        self.assertTrue(admin_reply.read_by_customer)
        self.assertNotContains(
            self.client.get(reverse("store:account")),
            "support-unread-badge",
        )

    def test_admin_dashboard_highlights_orders_and_customer_messages(self):
        customer = self.create_customer()
        order = Order.objects.create(
            customer=customer,
            customer_name="Alex Customer",
            email="alex@example.com",
            phone="+256741346207",
            address="123 Main Street",
        )
        conversation = SupportConversation.objects.create(
            customer=customer,
            subject="Question about delivery",
        )
        SupportMessage.objects.create(
            conversation=conversation,
            sender=customer,
            body="Can you deliver to Mbarara?",
        )
        staff = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="DramaticBloom!Furniture8472",
        )
        storefront_response = self.client.get(reverse("store:product_list"))
        self.assertContains(
            storefront_response,
            f'href="{reverse("store:login")}"',
        )
        self.assertContains(storefront_response, ">Login</a>")
        self.assertNotContains(storefront_response, "Admin dashboard")
        self.assertNotContains(storefront_response, "Admin sign in")
        login_response = self.client.post(
            reverse("store:login"),
            {
                "username": staff.username,
                "password": "DramaticBloom!Furniture8472",
            },
        )
        self.assertRedirects(login_response, reverse("admin:index"))

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "store-admin-dashboard")
        self.assertContains(response, "Store overview")
        self.assertContains(response, "Messages waiting for a reply")
        self.assertContains(response, "Quick links")
        self.assertContains(response, 'href="/static/store/admin.css"')
        self.assertTrue(find("store/admin.css"))
        self.assertNotContains(response, "recent-actions-module")
        self.assertContains(response, "New orders")
        self.assertContains(response, "Messages to reply")
        self.assertContains(response, "Alex Customer")
        self.assertContains(response, "Question about delivery")
        self.assertContains(response, "Can you deliver to Mbarara?")
        self.assertContains(
            response,
            reverse("admin:support-reply", args=[conversation.id]),
        )
        self.assertContains(
            response,
            reverse("admin:store_order_change", args=[order.id]),
        )
        self.assertContains(
            response,
            reverse("admin:store_supportconversation_change", args=[conversation.id]),
        )

        reply_response = self.client.post(
            reverse("admin:support-reply", args=[conversation.id]),
            {"message": "Yes, we deliver to Mbarara."},
        )
        self.assertRedirects(reply_response, reverse("admin:index"))
        conversation.refresh_from_db()
        self.assertEqual(conversation.status, SupportConversation.Status.ANSWERED)
        reply = SupportMessage.objects.get(
            conversation=conversation, sender=staff
        )
        self.assertFalse(reply.read_by_customer)

        self.client.force_login(customer)
        customer_inbox = self.client.get(reverse("store:support_inbox"))
        self.assertContains(customer_inbox, "1 new admin reply")
        self.assertContains(
            self.client.get(
                reverse("store:support_thread", args=[conversation.id])
            ),
            "Yes, we deliver to Mbarara.",
        )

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

    def test_existing_quantity_only_session_cart_is_preserved(self):
        session = self.client.session
        session["cart"] = {str(self.product.id): 2}
        session.save()

        response = self.client.get(reverse("store:cart_detail"))
        self.assertContains(response, "UGX 498,000")
        self.assertEqual(
            response.context["cart"].items[str(self.product.id)]["quantity"], 2
        )

        update_response = self.client.post(
            reverse("store:cart_update", args=[self.product.id]),
            {"quantity": 3},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.json()["cart_total"], "747000")
        self.assertEqual(
            self.client.session["cart"][str(self.product.id)]["quantity"], 3
        )
