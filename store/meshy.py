import json
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.files import File


API_URL = "https://api.meshy.ai/openapi/v1/multi-image-to-3d"
MAX_INPUT_IMAGE_BYTES = 20 * 1024 * 1024
MAX_GENERATED_MODEL_BYTES = 100 * 1024 * 1024


class MeshyError(Exception):
    pass


class MeshyTemporaryError(MeshyError):
    def __init__(self, message, retry_after=5):
        super().__init__(message)
        self.retry_after = retry_after


def _api_key():
    key = settings.MESHY_API_KEY.strip()
    if not key:
        raise MeshyError("Set MESHY_API_KEY before generating a 3D model.")
    return key


def _retry_after(headers):
    try:
        return max(1, int(headers.get("Retry-After", "5")))
    except (TypeError, ValueError):
        return 5


def _request_json(method, url, payload=None):
    headers = {
        "Authorization": f"Bearer {_api_key()}",
        "Accept": "application/json",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    request = Request(url, data=data, headers=headers, method=method)

    try:
        with urlopen(request, timeout=30) as response:
            response_data = json.loads(response.read())
            if not isinstance(response_data, dict):
                raise MeshyError("Meshy returned an invalid response.")
            return response_data, _retry_after(response.headers)
    except HTTPError as error:
        if error.code == 429 or error.code >= 500:
            message = (
                "Could not confirm task creation. Check Meshy's task history "
                "before retrying to avoid a duplicate generation."
                if method == "POST" and error.code >= 500
                else f"Meshy is temporarily unavailable (HTTP {error.code})."
            )
            raise MeshyTemporaryError(
                message,
                retry_after=_retry_after(error.headers),
            ) from error
        raise MeshyError(f"Meshy rejected the request (HTTP {error.code}).") from error
    except (URLError, TimeoutError) as error:
        message = (
            "Could not confirm task creation. Check Meshy's task history before "
            "retrying to avoid a duplicate generation."
            if method == "POST"
            else "Could not reach Meshy. Retry the request."
        )
        raise MeshyTemporaryError(message) from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise MeshyError("Meshy returned an invalid response.") from error


def product_image_urls(product):
    reference_images = list(product.reference_images.all())
    if reference_images:
        if len(reference_images) > 4:
            raise MeshyError("Upload no more than four reference images.")
        image_urls = []
        for reference in reference_images:
            if reference.image.size > MAX_INPUT_IMAGE_BYTES:
                raise MeshyError(
                    f"{reference.image.name} exceeds Meshy's 20 MB image limit."
                )
            image_urls.append(reference.image.url)
        return image_urls
    if product.image_url:
        return [product.image_url]
    raise MeshyError("Upload reference images or add a product image URL first.")


def create_multi_image_task(image_urls):
    if not 1 <= len(image_urls) <= 4:
        raise MeshyError("Meshy requires between one and four reference images.")
    response, _ = _request_json(
        "POST",
        API_URL,
        {
            "image_urls": image_urls,
            "ai_model": "meshy-7.1",
            "should_texture": True,
            "enable_pbr": True,
            "target_formats": ["glb"],
        },
    )
    task_id = response.get("result")
    if not isinstance(task_id, str) or not task_id:
        raise MeshyError("Meshy did not return a generation task ID.")
    return task_id


def get_multi_image_task(task_id):
    if not task_id:
        raise MeshyError("The Meshy generation task ID is missing.")
    url = f"{API_URL}/{quote(task_id, safe='')}"
    return _request_json("GET", url)


def save_generated_model(product, model_url):
    if not isinstance(model_url, str):
        raise MeshyError("Meshy returned an invalid model download URL.")
    parsed_url = urlsplit(model_url)
    if parsed_url.scheme != "https" or parsed_url.hostname != "assets.meshy.ai":
        raise MeshyError("Meshy returned an unexpected model download URL.")

    request = Request(model_url, headers={"Accept": "model/gltf-binary"})
    try:
        with urlopen(request, timeout=60) as response:
            content_length = response.headers.get("Content-Length")
            try:
                content_length = int(content_length) if content_length else 0
            except ValueError as error:
                raise MeshyError(
                    "Meshy returned an invalid model file size."
                ) from error
            if content_length > MAX_GENERATED_MODEL_BYTES:
                raise MeshyError("The generated GLB exceeds the 100 MB size limit.")

            with tempfile.SpooledTemporaryFile(
                max_size=8 * 1024 * 1024, mode="w+b"
            ) as model_file:
                total_size = 0
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    total_size += len(chunk)
                    if total_size > MAX_GENERATED_MODEL_BYTES:
                        raise MeshyError(
                            "The generated GLB exceeds the 100 MB size limit."
                        )
                    model_file.write(chunk)

                model_file.seek(0)
                if model_file.read(4) != b"glTF":
                    raise MeshyError("Meshy returned a file that is not a valid GLB.")
                model_file.seek(0)
                product.model_3d.save(
                    f"{product.slug}-generated.glb",
                    File(model_file, name=f"{product.slug}-generated.glb"),
                    save=False,
                )
    except HTTPError as error:
        if error.code == 429 or error.code >= 500:
            raise MeshyTemporaryError(
                f"The generated model is temporarily unavailable (HTTP {error.code}).",
                retry_after=_retry_after(error.headers),
            ) from error
        raise MeshyError(
            f"Meshy could not provide the generated model (HTTP {error.code})."
        ) from error
    except (URLError, TimeoutError) as error:
        raise MeshyTemporaryError(
            "Could not download the generated model. Retrying shortly."
        ) from error
