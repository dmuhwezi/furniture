from django.contrib.auth import get_user_model
from django.contrib.staticfiles.finders import find
from django.db.models import F
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse

from .models import (
    Category,
    CustomProductRequest,
    CustomerProfile,
    Order,
    OrderItem,
    Product,
    ProductCustomizationOption,
    ProductImage,
    SupportConversation,
    SupportMessage,
)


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

    def create_customer(self, email="alex@example.com", phone="+256741346207"):
        user = get_user_model().objects.create_user(
            username=email,
            email=email,
            first_name="Alex Customer",
            password="DramaticBloom!Furniture8472",
        )
        CustomerProfile.objects.create(user=user, phone=phone)
        return user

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
