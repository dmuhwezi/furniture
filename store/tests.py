import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .meshy import MeshyError, create_multi_image_task, product_image_urls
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

    def test_existing_product_image_can_be_used_for_model_generation(self):
        self.product.image_url = "https://images.example.com/chair.png"
        self.product.save(update_fields=["image_url"])

        self.assertEqual(
            product_image_urls(self.product),
            ["https://images.example.com/chair.png"],
        )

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
        self.assertContains(response, "UGX 1,000,000")
        self.assertContains(response, "UGX 1,250,000")
        self.assertTrue(table.on_sale)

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


class MeshyClientTests(TestCase):
    @patch("store.meshy.urlopen")
    def test_create_multiview_task_requests_glb_output(self, mocked_urlopen):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"result":"mesh-task-123"}'
        response.headers = {}
        mocked_urlopen.return_value = response

        with self.settings(MESHY_API_KEY="test-api-key"):
            task_id = create_multi_image_task(
                [
                    "https://images.example.com/front.png",
                    "https://images.example.com/side.png",
                ]
            )

        request = mocked_urlopen.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(task_id, "mesh-task-123")
        self.assertEqual(request.method, "POST")
        self.assertEqual(len(payload["image_urls"]), 2)
        self.assertEqual(payload["target_formats"], ["glb"])
        self.assertTrue(payload["should_texture"])

    @patch("store.meshy.urlopen")
    def test_create_task_fails_clearly_without_api_key(self, mocked_urlopen):
        with self.settings(MESHY_API_KEY=""):
            with self.assertRaisesRegex(MeshyError, "MESHY_API_KEY"):
                create_multi_image_task(["https://images.example.com/front.png"])
        mocked_urlopen.assert_not_called()


class ProductAdminGenerationTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Admin Seating", slug="admin-seating")
        self.product = Product.objects.create(
            category=self.category,
            name="Admin Chair",
            slug="admin-chair",
            description="A chair for admin tests.",
            price="100000",
            stock=1,
            model_generation_task_id="mesh-task-123",
            model_generation_status=Product.ModelGenerationStatus.IN_PROGRESS,
        )
        self.admin_user = get_user_model().objects.create_superuser(
            username="store-admin",
            email="admin@example.com",
            password="test-password",
        )
        self.client.force_login(self.admin_user)

    def test_product_admin_exposes_reference_upload_and_generation_button(self):
        response = self.client.get(
            reverse("admin:store_product_change", args=[self.product.pk])
        )

        self.assertContains(response, 'name="_generate_3d_model"')
        self.assertContains(response, "Product reference images")

    @patch("store.admin.get_multi_image_task")
    @patch("store.admin.save_generated_model")
    def test_completed_task_saves_glb_and_reports_success(
        self, save_model, get_task
    ):
        get_task.return_value = (
            {
                "status": "SUCCEEDED",
                "model_urls": {
                    "glb": "https://assets.meshy.ai/tasks/model.glb?signature=temporary"
                },
            },
            5,
        )

        def save_generated_file(product, _model_url):
            product.model_3d = "product_models/admin-chair-generated.glb"

        save_model.side_effect = save_generated_file
        response = self.client.post(
            reverse(
                "admin:store_product_generation_status",
                args=[self.product.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "SUCCEEDED")
        self.product.refresh_from_db()
        self.assertEqual(
            self.product.model_3d.name,
            "product_models/admin-chair-generated.glb",
        )

    def test_generation_status_endpoint_requires_post(self):
        response = self.client.get(
            reverse(
                "admin:store_product_generation_status",
                args=[self.product.pk],
            )
        )

        self.assertEqual(response.status_code, 405)
