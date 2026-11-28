from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from django.views.decorators.http import require_POST

from .meshy import (
    MeshyError,
    MeshyTemporaryError,
    create_multi_image_task,
    get_multi_image_task,
    product_image_urls,
    save_generated_model,
)

from .models import Category, Order, OrderItem, Product, ProductReferenceImage


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name"]


class ProductReferenceImageInline(admin.TabularInline):
    model = ProductReferenceImage
    fields = ["sort_order", "image"]
    extra = 1
    max_num = 4


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    change_form_template = "admin/store/product/change_form.html"
    list_display = [
        "name", "category", "price", "compare_at_price", "stock", "featured",
        "available", "has_3d_model",
    ]
    list_filter = ["available", "category"]
    list_editable = ["price", "compare_at_price", "stock", "featured", "available"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name", "description"]
    readonly_fields = [
        "model_generation_status",
        "model_generation_progress",
        "model_generation_error",
    ]
    exclude = ["model_generation_task_id"]
    inlines = [ProductReferenceImageInline]

    @admin.display(boolean=True, description="3D model")
    def has_3d_model(self, product):
        return bool(product.model_3d)

    def get_urls(self):
        custom_urls = [
            path(
                "<path:object_id>/generation-status/",
                self.admin_site.admin_view(
                    require_POST(self.generation_status_view)
                ),
                name="store_product_generation_status",
            ),
        ]
        return custom_urls + super().get_urls()

    def response_change(self, request, obj):
        if "_generate_3d_model" in request.POST:
            if (
                obj.model_generation_status
                in (
                    Product.ModelGenerationStatus.PENDING,
                    Product.ModelGenerationStatus.IN_PROGRESS,
                )
            ):
                messages.warning(request, "A 3D model is already being generated.")
            else:
                try:
                    task_id = create_multi_image_task(product_image_urls(obj))
                except MeshyError as error:
                    messages.error(request, str(error))
                else:
                    obj.model_generation_task_id = task_id
                    obj.model_generation_status = Product.ModelGenerationStatus.PENDING
                    obj.model_generation_progress = 0
                    obj.model_generation_error = ""
                    obj.save(
                        update_fields=[
                            "model_generation_task_id",
                            "model_generation_status",
                            "model_generation_progress",
                            "model_generation_error",
                        ]
                    )
                    messages.success(
                        request,
                        "3D generation started. Keep this page open to follow progress.",
                    )
            return HttpResponseRedirect(request.path)
        return super().response_change(request, obj)

    def generation_status_view(self, request, object_id):
        product = get_object_or_404(Product, pk=object_id)
        if not self.has_change_permission(request, product):
            raise PermissionDenied
        if not product.model_generation_task_id:
            return JsonResponse({"status": "", "progress": 0, "error": ""})

        try:
            task, retry_after = get_multi_image_task(product.model_generation_task_id)
        except MeshyTemporaryError as error:
            return JsonResponse(
                {
                    "status": product.model_generation_status,
                    "progress": product.model_generation_progress,
                    "retry_after": error.retry_after,
                }
            )
        except MeshyError as error:
            return JsonResponse({"error": str(error)}, status=502)

        status = task.get("status")
        if status in (
            Product.ModelGenerationStatus.PENDING,
            Product.ModelGenerationStatus.IN_PROGRESS,
        ):
            progress = task.get("progress", product.model_generation_progress)
            if isinstance(progress, int) and 0 <= progress <= 100:
                product.model_generation_progress = progress
            product.model_generation_status = status
            product.save(
                update_fields=["model_generation_status", "model_generation_progress"]
            )
        elif status == Product.ModelGenerationStatus.FAILED:
            task_error = task.get("task_error")
            if isinstance(task_error, dict):
                task_error = task_error.get("message") or task_error.get("code")
            product.model_generation_status = Product.ModelGenerationStatus.FAILED
            product.model_generation_error = (
                str(task_error)[:1000]
                if task_error
                else "Meshy could not generate a model from these images."
            )
            product.save(
                update_fields=["model_generation_status", "model_generation_error"]
            )
        elif status == Product.ModelGenerationStatus.SUCCEEDED:
            model_url = (task.get("model_urls") or {}).get("glb")
            if not model_url:
                product.model_generation_status = Product.ModelGenerationStatus.FAILED
                product.model_generation_error = (
                    "Meshy completed the task but returned no GLB model."
                )
                product.save(
                    update_fields=[
                        "model_generation_status",
                        "model_generation_error",
                    ]
                )
            else:
                try:
                    save_generated_model(product, model_url)
                except MeshyTemporaryError as error:
                    return JsonResponse(
                        {
                            "status": product.model_generation_status,
                            "progress": product.model_generation_progress,
                            "retry_after": error.retry_after,
                        }
                    )
                except MeshyError as error:
                    product.model_generation_status = (
                        Product.ModelGenerationStatus.FAILED
                    )
                    product.model_generation_error = str(error)
                    product.save(
                        update_fields=[
                            "model_generation_status",
                            "model_generation_error",
                        ]
                    )
                else:
                    product.model_generation_status = (
                        Product.ModelGenerationStatus.SUCCEEDED
                    )
                    product.model_generation_progress = 100
                    product.model_generation_error = ""
                    product.save(
                        update_fields=[
                            "model_3d",
                            "model_generation_status",
                            "model_generation_progress",
                            "model_generation_error",
                        ]
                    )
        else:
            return JsonResponse(
                {"error": "Meshy returned an unknown generation status."},
                status=502,
            )

        return JsonResponse(
            {
                "status": product.model_generation_status,
                "progress": product.model_generation_progress,
                "error": product.model_generation_error,
                "retry_after": retry_after,
            }
        )


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ["product", "product_name", "price", "quantity"]


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["id", "customer_name", "email", "status", "created_at"]
    list_filter = ["status", "created_at"]
    search_fields = ["customer_name", "email"]
    inlines = [OrderItemInline]
