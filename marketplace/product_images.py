"""Owner-controlled raster images, normalized before atomic database storage.

No filenames, filesystem paths, remote URLs or original uploaded bytes are stored.
The image read uses the same visibility loader and P1 as the product detail.
"""

from io import BytesIO

from flask import g, jsonify, request, send_file
from flask_login import current_user
from PIL import Image, ImageOps, PngImagePlugin, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import RequestEntityTooLarge

from marketplace.audit import emit
from marketplace.models import Product, ProductImage, User, db
from marketplace.policy import authorize, protected
from marketplace.services.errors import AuthorizationDenied, ValidationError
from shared.http import error

MAX_UPLOAD_BYTES = 3 * 1024 * 1024
MAX_PIXELS = 8_000_000
MAX_SIDE = 4096
MAX_STORED_BYTES = 512 * 1024
MAX_SELLER_IMAGES = 100
MIME_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
# Bound compressed PNG text/ICC metadata before Pillow decodes it. These limits
# are set once at import, never by a request or a thread-local warnings filter.
PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024
PngImagePlugin.MAX_TEXT_MEMORY = 256 * 1024


def normalize_image(raw, mimetype):
    if not raw:
        raise ValidationError("Choose a JPEG, PNG, or WebP image.")
    try:
        with Image.open(BytesIO(raw), formats=list(MIME_FORMATS.values())) as probe:
            if probe.format != MIME_FORMATS[mimetype]:
                raise ValueError("format mismatch")
            width, height = probe.size
            if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
                raise ValueError("dimensions")
            if width * height > MAX_PIXELS or getattr(probe, "n_frames", 1) != 1:
                raise ValueError("pixels or animation")
            probe.verify()
        with Image.open(BytesIO(raw), formats=list(MIME_FORMATS.values())) as source:
            source.load()  # verify() alone does not fully decode JPEG pixel data.
            oriented = ImageOps.exif_transpose(source)
            oriented.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            # A fresh RGB canvas discards EXIF, GPS, ICC, comments and appended data.
            clean = Image.new("RGB", oriented.size, "white")
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                rgba = oriented.convert("RGBA")
                clean.paste(rgba, mask=rgba.getchannel("A"))
            else:
                clean.paste(oriented.convert("RGB"))
            for quality in (85, 70, 55):
                output = BytesIO()
                clean.save(output, format="JPEG", quality=quality)
                encoded = output.getvalue()
                if len(encoded) <= MAX_STORED_BYTES:
                    return encoded
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
        ValueError,
    ):
        pass
    raise ValidationError(
        "Use a valid, still JPEG, PNG, or WebP image up to 4096 pixels per side and 8 megapixels."
    )


def register_product_images(app, product_json, product_context, seller_product_context):
    limiter = app.extensions["team_limiter"]

    @app.get("/api/products/<product_id>/image", endpoint="product.image")
    @protected("product.view", product_context)
    def image(product_id):
        product = g.policy_context["resource"]
        if product.image is None:
            return error("not_found", "Resource not found.", 404)
        response = send_file(
            BytesIO(product.image.data),
            mimetype="image/jpeg",
            download_name="product.jpg",
            conditional=False,
            etag=False,
            max_age=0,
        )
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        return response

    def mutate(product_id, *, remove=False):
        session = db.session()
        actor_id = current_user.id
        try:
            if remove:
                if request.get_data():
                    raise ValidationError("Removing an image does not accept a request body.")
                data = None
            else:
                if request.mimetype not in MIME_FORMATS:
                    return error(
                        "unsupported_media_type", "Upload a JPEG, PNG, or WebP image.", 415
                    )
                raw = request.get_data()
                if not request.content_length and len(raw) >= MAX_UPLOAD_BYTES:
                    raise RequestEntityTooLarge()
                data = normalize_image(raw, request.mimetype)
            # Exclusive actor lock serializes the per-Seller quota as well as
            # suspension/version changes. All product writes use user -> product.
            actor = session.scalar(
                select(User)
                .where(User.id == actor_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            product = session.scalar(
                select(Product)
                .where(Product.id == product_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if product is None:
                session.rollback()
                return error("not_found", "Resource not found.", 404)
            if not authorize(actor, "product.image_update", {"resource": product}).allowed:
                raise AuthorizationDenied()
            if not remove and product.image is None:
                count = session.scalar(
                    select(func.count())
                    .select_from(ProductImage)
                    .join(Product, Product.id == ProductImage.product_id)
                    .where(Product.seller_id == actor.id)
                )
                if count >= MAX_SELLER_IMAGES:
                    raise ValidationError("You can keep images on up to 100 products.")
            if remove:
                product.image = None
            elif product.image is None:
                product.image = ProductImage(data=data)
            else:
                product.image.data = data
            session.flush()
            body = {"product": product_json(product)}
            session.commit()
        except ValidationError as exc:
            session.rollback()
            return error("validation_error", str(exc), 422)
        except AuthorizationDenied:
            session.rollback()
            return error("forbidden", "This action is not permitted.", 403)
        except SQLAlchemyError:
            session.rollback()
            app.logger.error("Product image operation could not be persisted.")
            return error("internal_error", "An internal error occurred.", 500)
        # No filename, bytes, EXIF or client text enters the audit log.
        try:
            emit(
                "product_updated",
                actor_id=actor_id,
                action="product.image_update",
                resource_type="Product",
                resource_id=product_id,
            )
        except Exception:
            app.logger.error("Product image audit event could not be written.")
        return jsonify(body)

    @app.put("/api/seller/products/<product_id>/image", endpoint="product.image_upload")
    @protected("product.image_update", seller_product_context)
    @limiter.shared_limit(
        "30 per hour", key_func=lambda: current_user.get_id(), scope="product-images"
    )
    def upload(product_id):
        return mutate(product_id)

    @app.delete("/api/seller/products/<product_id>/image", endpoint="product.image_delete")
    @protected("product.image_update", seller_product_context)
    @limiter.shared_limit(
        "30 per hour", key_func=lambda: current_user.get_id(), scope="product-images"
    )
    def delete(product_id):
        return mutate(product_id, remove=True)
