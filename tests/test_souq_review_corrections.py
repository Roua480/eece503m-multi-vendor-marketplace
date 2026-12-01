"""Targeted independent-review regressions: ownership of controls and local assets."""

from html.parser import HTMLParser
from pathlib import Path

import pytest
from sqlalchemy import select

from marketplace.models import Product, User, db
from scripts.build_styles import bundled_css
from tests.conftest import login
from tests.test_seller_orders import make_order


class Controls(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.forms = []
        self.controls = []
        self.links = []
        self.current_form = None
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "form":
            assert self.current_form is None, "Forms must not be nested."
            self.current_form = attrs
            self.forms.append(attrs)
        elif tag in {"input", "textarea", "select", "button"}:
            self.controls.append((tag, attrs, self.current_form))
        elif tag == "a":
            self.links.append(attrs)

    def handle_endtag(self, tag):
        if tag == "form":
            self.current_form = None


@pytest.mark.parametrize("account", [None, "buyer", "seller"])
def test_storefront_navigation_keeps_api_links_out_of_customer_pages(client, account):
    if account:
        login(client, account)
    response = client.get("/")
    assert response.status_code == 200
    links = Controls(response.text).links
    assert not any(link.get("href", "").startswith("/api/") for link in links)
    assert any(link.get("href") == "/#collection" for link in links)
    # The public product API still exists; removing a link does not change access.
    assert client.get("/api/products").status_code == 200


@pytest.mark.parametrize(
    "account,label,destination",
    [
        ("buyer", "Account", "/account"),
        ("finance", "API documentation", "/api/docs"),
    ],
)
def test_mobile_icon_only_account_links_keep_names_independent_of_hidden_spans(
    client, account, label, destination
):
    login(client, account)
    page = Controls(client.get("/").text)
    links = [a for a in page.links if "account-link" in a.get("class", "").split()]
    assert len(links) == 1
    assert links[0]["aria-label"] == label and links[0]["href"] == destination
    # Other icon-only controls have their own names; decorative SVGs are not names.
    theme = next(a for _, a, _ in page.controls if "data-theme-toggle" in a)
    assert theme["aria-label"] and theme["type"] == "button"


def test_search_feedback_has_intentional_punctuation_and_escaped_query(client):
    query = '<script>alert("search")</script>'
    page = client.get("/", query_string={"q": query})
    assert page.status_code == 200
    assert "Results for &ldquo;&lt;script&gt;" in page.text
    assert "&lt;/script&gt;&rdquo; &middot;" in page.text
    assert '<a href="/">Clear search</a>' in page.text
    assert query not in page.text and "Results for ?" not in page.text


def test_local_css_response_contains_bootstrap_before_souq_and_has_no_cdn_import(client):
    response = client.get("/assets/site.css")
    assert response.status_code == 200 and response.mimetype == "text/css"
    css = response.text
    # Git may check text out as CRLF on Windows; compare content, not transport newlines.
    assert css.replace("\r\n", "\n") == bundled_css()
    assert css.index("Bootstrap  v5.3.8") < css.index("Souq overrides follow Bootstrap")
    assert ".row{" in css and ".form-control{" in css and ".btn{" in css
    assert "@import" not in css and "sourceMappingURL" not in css
    assert "background-image: none" in css  # Used select avoids a CSP-blocked data image.
    assert ".form-control:focus-visible, .form-select:focus-visible, .btn:focus-visible" in css
    assert "outline: 3px solid var(--primary)" in css
    assert "unsafe-inline" not in response.headers["Content-Security-Policy"]
    assert (
        "The MIT License (MIT)"
        in Path("marketplace/assets/vendor/bootstrap-5.3.8/LICENSE").read_text()
    )


@pytest.mark.parametrize("path,form_id", [("/login", None), ("/register", "registration")])
def test_auth_fields_and_submit_button_remain_inside_their_form(client, path, form_id):
    page = Controls(client.get(path).text)
    form = page.forms[0]
    assert form.get("id") == form_id
    expected = (
        {"csrf_token", "email", "password"}
        if path == "/login"
        else {"full_name", "email", "phone", "password"}
    )
    for name in expected:
        matches = [
            (tag, attrs, owner) for tag, attrs, owner in page.controls if attrs.get("name") == name
        ]
        assert len(matches) == 1 and matches[0][2] is form
    submit = [
        (attrs, owner)
        for tag, attrs, owner in page.controls
        if tag == "button" and attrs.get("type", "submit") == "submit"
    ]
    assert len(submit) == 1 and submit[0][1] is form
    if path == "/login":
        assert form["method"] == "post"
        csrf = next(attrs for _, attrs, _ in page.controls if attrs.get("name") == "csrf_token")
        assert csrf["type"] == "hidden" and csrf["value"]


def test_checkout_inputs_and_submit_actions_keep_their_intended_form(client):
    login(client)
    page = Controls(client.get("/checkout").text)
    checkout = next(form for form in page.forms if form.get("id") == "checkout")
    for _tag, attrs, owner in page.controls:
        if "data-product" in attrs or attrs.get("id") in {
            "shipping_address",
            "coupon_code",
            "test_card_label",
            "pay",
            "preview",
        }:
            assert owner is checkout, attrs
        if attrs.get("id") in {"retry-payment", "change-checkout", "new-order", "logout"}:
            assert attrs["type"] == "button" and owner is None
        if owner and owner.get("id") in {
            "phone-start",
            "phone-check",
            "password-change",
            "seller-application",
        }:
            assert owner is not checkout
    assert any(
        attrs.get("id") == "pay" and attrs["type"] == "submit"
        for _, attrs, owner in page.controls
        if owner is checkout
    )
    assert {
        attrs["name"] for _, attrs, owner in page.controls if owner is checkout and "name" in attrs
    } == {"shipping_address", "coupon_code", "test_card_label"}
    account = Controls(client.get("/account").text)
    account_fields = {
        "phone-start": {"phone", "current_password"},
        "phone-check": {"code"},
        "password-change": {"current_password", "new_password"},
        "seller-application": {"store_name"},
    }
    for form_id, expected in account_fields.items():
        form = next(form for form in account.forms if form.get("id") == form_id)
        owned = [(tag, attrs) for tag, attrs, owner in account.controls if owner is form]
        assert {attrs["name"] for _, attrs in owned if "name" in attrs} == expected
        assert any(
            tag == "button" and attrs.get("type", "submit") == "submit" for tag, attrs in owned
        )


def test_seller_uses_bootstrap_grid_and_each_mutation_button_stays_with_its_inputs(app, client):
    login(client, "seller")
    page = Controls(client.get("/seller").text)
    for form in page.forms:
        kind = form.get("data-seller-form")
        owned = [(tag, attrs) for tag, attrs, owner in page.controls if owner is form]
        expected = (
            set()
            if kind in {"publish", "remove-image"}
            else {"image"}
            if kind == "image"
            else {"name", "description", "price_usd", "stock", "image"}
            if kind == "create"
            else {"name", "description", "price_usd", "stock"}
        )
        assert {attrs["name"] for _, attrs in owned if "name" in attrs} == expected
        assert any(
            tag == "button" and attrs.get("type", "submit") == "submit" for tag, attrs in owned
        )
        assert all(
            "form-control" in attrs["class"] for tag, attrs in owned if tag in {"input", "textarea"}
        )
    html = client.get("/seller").text
    assert 'class="row g-3"' in html and "col-sm-6" in html
    assert "btn btn-primary" in html and 'class="container seller-workspace"' in html
    with app.app_context():
        users = {u.seed_key: u.id for u in db.session.scalars(select(User))}
        product = db.session.scalar(select(Product.id).where(Product.name == "Demo Notebook"))
        make_order(db.session, users["buyer"], users["seller"], product)
        db.session.commit()
    shipping = Controls(client.get("/seller/orders").text)
    ship_form = next(form for form in shipping.forms if form.get("data-seller-form") == "ship")
    owned = [(tag, attrs) for tag, attrs, owner in shipping.controls if owner is ship_form]
    assert {attrs["name"] for _, attrs in owned if "name" in attrs} == {"tracking_number"}
    assert any(tag == "button" for tag, _ in owned)
