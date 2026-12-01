"""Upload trust boundary: real decoder, policy, CSRF, transactions and safe reads."""

import json
from io import BytesIO

import pytest
from PIL import Image, PngImagePlugin
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from marketplace import product_images
from marketplace.models import Product, ProductImage, User, db
from tests.conftest import csrf, login


def picture(format="PNG", *, size=(32, 24), color="red", **kwargs):
    stream = BytesIO()
    Image.new("RGB", size, color).save(stream, format=format, **kwargs)
    return stream.getvalue()


@pytest.fixture
def listing(app):
    with app.app_context():
        p = db.session.scalar(select(Product).where(Product.name == "Demo Notebook"))
        return p.id, p.seller_id


def put(client, product_id, data=None, mimetype="image/png", **kwargs):
    return client.put(
        f"/api/seller/products/{product_id}/image",
        data=picture() if data is None else data,
        content_type=mimetype,
        headers=csrf(client),
        **kwargs,
    )


def stored(app, product_id):
    with app.app_context():
        row = db.session.get(ProductImage, product_id)
        return row.data if row else None


@pytest.mark.parametrize(
    "format,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")]
)
def test_real_images_become_bounded_metadata_free_jpeg(app, client, listing, format, mime):
    pid, _ = listing
    login(client, "seller")
    response = put(client, pid, picture(format, size=(1800, 1200)), mime)
    assert response.status_code == 200
    assert response.json["product"]["image_url"] == f"/api/products/{pid}/image"
    raw = stored(app, pid)
    assert 0 < len(raw) <= 524288
    with Image.open(BytesIO(raw)) as decoded:
        assert decoded.format == "JPEG" and max(decoded.size) == 1024
        assert not any(key in decoded.info for key in ("exif", "icc_profile", "comment", "xmp"))
    visitor = app.test_client()
    image = visitor.get(f"/api/products/{pid}/image")
    assert image.status_code == 200 and image.data == raw
    assert image.mimetype == "image/jpeg"
    assert image.headers["Cache-Control"] == "no-store"
    assert image.headers["X-Content-Type-Options"] == "nosniff"
    assert image.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    assert "product.jpg" in image.headers["Content-Disposition"] and "ETag" not in image.headers


def test_metadata_and_appended_script_are_never_served_or_logged(app, client, listing):
    pid, _ = listing
    records = []

    class Recorder:
        def info(self, value):
            records.append(json.loads(value))

    app.extensions["audit_logger"] = Recorder()
    exif = Image.Exif()
    exif[270] = "PRIVATE GPS ADDRESS <script>alert(1)</script>"
    raw = picture("JPEG", exif=exif) + b"<script>UNTRUSTED TRAILER</script>"
    login(client, "seller")
    assert put(client, pid, raw, "image/jpeg").status_code == 200
    encoded = stored(app, pid)
    assert b"PRIVATE GPS" not in encoded and b"UNTRUSTED" not in encoded
    assert "PRIVATE GPS" not in json.dumps(records)
    assert len([r for r in records if r["event"] == "product_updated"]) == 1
    with Image.open(BytesIO(encoded)) as image:
        assert not image.getexif()


def test_replace_remove_and_optional_generic_illustration(app, client, listing):
    pid, _ = listing
    login(client, "seller")
    assert client.get(f"/api/products/{pid}").json["product"]["image_url"] is None
    assert client.get(f"/api/products/{pid}/image").status_code == 404
    assert put(client, pid).status_code == 200
    red = stored(app, pid)
    assert put(client, pid, picture(color="blue")).status_code == 200
    assert stored(app, pid) != red
    for path in ("/", "/seller"):
        assert f'src="/api/products/{pid}/image"' in client.get(path).text
    buyer = app.test_client()
    login(buyer)
    assert f'src="/api/products/{pid}/image"' in buyer.get("/checkout").text
    for _ in range(2):
        response = client.delete(f"/api/seller/products/{pid}/image", headers=csrf(client))
        assert response.status_code == 200 and response.json["product"]["image_url"] is None
    assert stored(app, pid) is None
    assert f'src="/api/products/{pid}/image"' not in client.get("/").text
    assert "Illustration" in client.get("/").text


@pytest.mark.parametrize(
    "account,expected",
    [(None, 401), ("buyer", 403), ("finance", 403), ("admin", 403), ("unverified", 403)],
)
@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_wrong_actor_is_denied_before_image_decode(
    app, client, listing, monkeypatch, account, expected, method
):
    pid, _ = listing
    if account:
        login(client, account)
    monkeypatch.setattr(
        product_images, "normalize_image", lambda *args: pytest.fail("decoded denied input")
    )
    response = client.open(
        f"/api/seller/products/{pid}/image",
        method=method,
        data=b"bad",
        content_type="image/png",
        headers=csrf(client),
    )
    assert response.status_code == expected
    assert stored(app, pid) is None


def test_draft_image_visibility_and_unverified_seller_edits(app, client):
    login(client, "unverified")
    draft = client.post(
        "/api/seller/products",
        json={"name": "Private image", "description": "", "price_cents": 100, "stock": 1},
        headers=csrf(client),
    ).json["product"]
    pid = draft["id"]
    assert put(client, pid).status_code == 200
    assert client.get(f"/api/products/{pid}/image").status_code == 200
    for account in (None, "buyer", "seller", "finance"):
        other = app.test_client()
        if account:
            login(other, account)
        assert other.get(f"/api/products/{pid}/image").status_code == 404


def test_image_reads_follow_seller_suspension_and_current_verification(app, client, listing):
    pid, seller_id = listing
    login(client, "seller")
    assert put(client, pid).status_code == 200
    visitor = app.test_client()
    with app.app_context():
        db.session.get(User, seller_id).seller_verified = False
        db.session.commit()
    assert put(client, pid).status_code == 403
    assert (
        client.delete(f"/api/seller/products/{pid}/image", headers=csrf(client)).status_code == 403
    )
    assert visitor.get(f"/api/products/{pid}/image").status_code == 200
    with app.app_context():
        db.session.get(User, seller_id).suspended = True
        db.session.commit()
    assert visitor.get(f"/api/products/{pid}/image").status_code == 404
    # This is a public read: the revoked session becomes a Visitor, then P1/T42
    # hides the product with the same 404 instead of revealing its existence.
    assert client.get(f"/api/products/{pid}/image").status_code == 404
    assert client.get("/api/auth/me").status_code == 401
    with app.app_context():
        db.session.get(User, seller_id).suspended = False
        db.session.commit()
    assert visitor.get(f"/api/products/{pid}/image").status_code == 200


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_image_writes_require_csrf(client, listing, method):
    pid, _ = listing
    login(client, "seller")
    assert (
        client.open(
            f"/api/seller/products/{pid}/image",
            method=method,
            data=picture(),
            content_type="image/png",
        ).status_code
        == 400
    )


@pytest.mark.parametrize(
    "data,mime,expected",
    [
        (b"", "image/png", 422),
        (b"not an image", "image/png", 422),
        (
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            "image/svg+xml",
            415,
        ),
        (b"<script>alert(1)</script>", "image/png", 422),
        (b"https://example.invalid/picture.png", "image/png", 422),
        (b"PK\x03\x04", "image/png", 422),
    ],
)
def test_invalid_active_or_remote_input_cannot_replace_an_image(
    app, client, listing, data, mime, expected
):
    pid, _ = listing
    login(client, "seller")
    assert put(client, pid).status_code == 200
    before = stored(app, pid)
    assert put(client, pid, data, mime).status_code == expected
    assert stored(app, pid) == before


def test_spoofed_type_animation_truncation_and_png_metadata_bomb_are_rejected(app, client, listing):
    pid, _ = listing
    login(client, "seller")
    assert put(client, pid, picture(), "image/jpeg").status_code == 422
    assert put(client, pid, picture("GIF"), "image/png").status_code == 422
    animation = BytesIO()
    Image.new("RGB", (10, 10), "red").save(
        animation, format="PNG", save_all=True, append_images=[Image.new("RGB", (10, 10), "blue")]
    )
    assert put(client, pid, animation.getvalue()).status_code == 422
    assert put(client, pid, picture("JPEG")[:100], "image/jpeg").status_code == 422
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("comment", "x" * 100_000, zip=True)
    assert put(client, pid, picture(pnginfo=metadata)).status_code == 422
    assert stored(app, pid) is None


@pytest.mark.parametrize("size", [(4097, 1), (3000, 3000)])
def test_dimensions_and_pixel_budget_are_checked_before_pixel_load(
    client, listing, size, monkeypatch
):
    pid, _ = listing
    login(client, "seller")
    raw = picture(size=size)
    monkeypatch.setattr(Image.Image, "load", lambda *args: pytest.fail("oversized pixels decoded"))
    assert put(client, pid, raw).status_code == 422


def test_input_cap_is_route_specific_and_unknown_lengths_cannot_bypass_it(client, listing):
    pid, _ = listing
    login(client, "seller")
    assert put(client, pid, b"x" * (product_images.MAX_UPLOAD_BYTES + 1)).status_code == 413
    response = client.put(
        f"/api/seller/products/{pid}/image",
        input_stream=BytesIO(b"x" * (product_images.MAX_UPLOAD_BYTES + 1)),
        content_type="image/png",
        headers=csrf(client),
        environ_overrides={"CONTENT_LENGTH": "", "wsgi.input_terminated": True},
    )
    assert response.status_code == 413
    assert (
        client.patch(
            f"/api/seller/products/{pid}",
            data=b"x" * 70_000,
            content_type="application/json",
            headers=csrf(client),
        ).status_code
        == 413
    )


@pytest.mark.parametrize("change", ["suspension", "version", "verification", "owner"])
def test_write_rechecks_fresh_actor_product_after_decode(app, client, listing, monkeypatch, change):
    pid, seller_id = listing
    login(client, "seller")
    original = product_images.normalize_image

    def concurrent_change(*args):
        with Session(db.engine) as writer:
            seller = writer.get(User, seller_id)
            if change == "suspension":
                seller.suspended = True
            elif change == "version":
                seller.session_version += 1
            elif change == "verification":
                seller.seller_verified = False
            else:
                other = writer.scalar(select(User).where(User.seed_key == "unverified"))
                writer.get(Product, pid).seller_id = other.id
            writer.commit()
        return original(*args)

    monkeypatch.setattr(product_images, "normalize_image", concurrent_change)
    assert put(client, pid).status_code == 403
    assert stored(app, pid) is None


def test_quota_and_atomic_failed_replace_keep_previous_image(app, client, listing, monkeypatch):
    pid, _ = listing
    login(client, "seller")
    assert put(client, pid).status_code == 200
    previous = stored(app, pid)
    monkeypatch.setattr(product_images, "MAX_SELLER_IMAGES", 1)
    draft = client.post(
        "/api/seller/products",
        json={"name": "Second", "description": "", "price_cents": 1, "stock": 1},
        headers=csrf(client),
    ).json["product"]
    assert put(client, draft["id"]).status_code == 422
    assert put(client, pid, picture(color="blue")).status_code == 200
    previous = stored(app, pid)
    original = db.session.session_factory.class_.commit

    def fail(session):
        raise SQLAlchemyError("private database error")

    monkeypatch.setattr(db.session.session_factory.class_, "commit", fail)
    response = put(client, pid, picture(color="green"))
    assert response.status_code == 500 and "private" not in response.text
    monkeypatch.setattr(db.session.session_factory.class_, "commit", original)
    assert stored(app, pid) == previous


@pytest.mark.parametrize("size", [0, 524289])
def test_database_enforces_stored_byte_cap(app, listing, size):
    pid, _ = listing
    with app.app_context():
        db.session.add(ProductImage(product_id=pid, data=b"x" * size))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_catalog_never_loads_image_bytes_or_uses_client_filename(app, client, listing):
    pid, _ = listing
    login(client, "seller")
    headers = csrf(client) | {"Content-Disposition": 'attachment; filename="../../shell.php"'}
    assert (
        client.put(
            f"/api/seller/products/{pid}/image",
            data=picture(),
            content_type="image/png",
            headers=headers,
        ).status_code
        == 200
    )
    statements = []
    with app.app_context():
        engine = db.engine

    def capture(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        body = app.test_client().get("/api/products").json
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert "shell.php" not in json.dumps(body) and "data" not in json.dumps(body)
    assert not any("product_images.data" in statement for statement in statements)


@pytest.mark.parametrize("app", [True], indirect=True)
def test_early_ip_budget_counts_unauthenticated_uploads(app, client, listing):
    pid, _ = listing
    token = csrf(client)
    statuses = [
        client.put(
            f"/api/seller/products/{pid}/image",
            data=b"bad",
            content_type="image/png",
            headers=token,
        ).status_code
        for _ in range(11)
    ]
    assert statuses == [401] * 10 + [429]


@pytest.mark.parametrize("app", [True], indirect=True)
def test_seller_upload_budget_survives_ip_rotation(app, client, listing):
    pid, _ = listing
    login(client, "seller")
    statuses = [
        put(client, pid, environ_overrides={"REMOTE_ADDR": f"192.0.2.{i + 1}"}).status_code
        for i in range(31)
    ]
    assert statuses == [200] * 30 + [429]


@pytest.mark.parametrize("chunked", [False, True])
@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_payload_boundary_after_real_waitress_parsing(app, client, listing, chunked, offset):
    from tests.test_startup_limits import parse_wire_body

    pid, _ = listing
    login(client, "seller")
    jpeg = picture("JPEG")
    size = product_images.MAX_UPLOAD_BYTES + offset
    raw = jpeg + b"\x00" * (size - len(jpeg))
    parser = parse_wire_body(product_images.MAX_UPLOAD_BYTES, raw, chunked=chunked)
    assert parser.completed and parser.error is None
    assert parser.headers["CONTENT_LENGTH"] == str(size)
    forwarded = parser.get_body_stream().read()
    parser.close()
    response = put(client, pid, forwarded, "image/jpeg")
    assert response.status_code == (413 if offset > 0 else 200)
    if offset > 0:
        assert stored(app, pid) is None
    else:
        assert len(stored(app, pid)) <= product_images.MAX_STORED_BYTES
