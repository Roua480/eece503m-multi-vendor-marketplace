"""Presentation regressions against the authorized, pre-redesign form inventory."""

import json
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import pytest
from jinja2 import TemplateNotFound

from tests.conftest import login

BASELINE = json.loads(Path("tests/fixtures/souq_form_contracts.json").read_text())
ATTRIBUTES = {
    "id",
    "name",
    "type",
    "value",
    "action",
    "method",
    "min",
    "max",
    "step",
    "maxlength",
    "minlength",
    "pattern",
    "autocomplete",
    "required",
    "hidden",
    "disabled",
}


class Forms(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.rows = []
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag not in {"form", "input", "textarea", "select", "option", "button"}:
            return
        if "data-theme-toggle" in attrs:
            return  # The only new control is a non-submitting visual-preference button.
        attrs = {k: v for k, v in attrs.items() if k in ATTRIBUTES or k.startswith("data-")}
        if attrs.get("name") == "csrf_token":
            attrs["value"] = "CSRF"
        self.rows.append([tag, attrs])


def inventory(rows):
    # Random server UUIDs and row ordering are independent of the form contract.
    return Counter(
        re.sub(
            r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", "UUID", json.dumps(row, sort_keys=True)
        )
        for row in rows
    )


@pytest.mark.parametrize("case", sorted(BASELINE))
def test_original_form_fields_constraints_methods_and_functional_ids_are_preserved(client, case):
    role, path = case.split(":", 1)
    if role != "visitor":
        login(client, role)
    page = client.get(path)
    assert page.status_code == 200
    rows = Forms(page.text).rows
    if path == "/checkout":
        # User-requested relocation: preserve every original control across the two pages.
        account = client.get("/account")
        assert account.status_code == 200
        rows += Forms(account.text).rows
    assert inventory(rows) == inventory(BASELINE[case])
    assert "Souq" in page.text and "Your everyday discoveries" in page.text
    assert "data-theme-toggle" in page.text
    assert "unsafe-inline" not in page.headers["Content-Security-Policy"]
    assert 'src="http' not in page.text


def test_search_and_generic_illustrations_do_not_interpret_untrusted_text(client):
    attack = '"><svg onload="alert(1)"><script>alert(2)</script>'
    page = client.get("/", query_string={"q": attack})
    assert page.status_code == 200
    assert attack not in page.text
    assert "&lt;script&gt;" in page.text
    assert "No published products found." in page.text
    assert "<svg onload=" not in page.text


def test_all_local_art_is_static_and_has_no_executable_or_external_references():
    for path in Path("marketplace/templates/visuals").glob("*.svg"):
        root = ElementTree.fromstring(path.read_text())
        for element in root.iter():
            assert element.tag.split("}")[-1] not in {"script", "foreignObject", "image"}, path
            assert all(not key.lower().startswith("on") for key in element.attrib), path
            for key, value in element.attrib.items():
                if key.split("}")[-1] == "href":
                    assert value.startswith("#"), path


def test_missing_decorative_art_does_not_break_catalog_or_its_search(app, client, monkeypatch):
    original = app.jinja_loader.get_source

    def missing_art(environment, template):
        if template.startswith("visuals/"):
            raise TemplateNotFound(template)
        return original(environment, template)

    monkeypatch.setattr(app.jinja_loader, "get_source", missing_art)
    app.jinja_env.cache.clear()
    page = client.get("/")
    assert page.status_code == 200
    assert "Demo Notebook" in page.text and "$20.00" in page.text
    assert 'id="q"' in page.text and "Souq" in page.text
