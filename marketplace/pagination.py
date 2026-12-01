"""Shared keyset pagination for list endpoints (team format agreed 1 December 2026).

Request: ``?limit=`` from 1 to 100 (default 100) and ``?after=<id>``, the ``id`` of the
last item on the previous page. Response: ``{"items": [...], "next_after": "<id>"}``,
where ``next_after`` is null on the last page.

Rows are ordered by ID and each page is still capped at 100, so one request can never
read a whole table. Other query parameters are ignored, as elsewhere in this app (a
client-sent ``buyer_id`` or ``status`` never changes the owner filter). ``after`` is only
a position (``WHERE id > after`` on top of the endpoint's own filters, such as an owner
filter): an ID from rows the caller cannot see reveals nothing and is never looked up. Inserts between requests never make a page
repeat or skip a row already shown, unlike page numbers with OFFSET. IDs are random, so a
row inserted below the cursor during a walk appears only in a new walk from page one.
"""

import re
from dataclasses import dataclass

from sqlalchemy import select

from marketplace.services.errors import ValidationError

MAX_LIMIT = 100
PARAMETERS = frozenset({"limit", "after"})
# Digits only: rejects signs, spaces, decimals, "true" and leading zeros alike.
_LIMIT = re.compile(r"[1-9][0-9]{0,2}\Z", re.ASCII)
# Every row ID is str(uuid.uuid4()): lowercase canonical form.
_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z", re.ASCII)


@dataclass(frozen=True)
class Page:
    limit: int
    after: str | None


def parse_page(args):
    """Strictly read ``limit`` and ``after`` from ``request.args``; a bad value is a 422."""
    values = {}
    for name in PARAMETERS:
        given = args.getlist(name)
        if len(given) > 1:
            raise ValidationError(f"Send {name} at most once.")
        values[name] = given[0] if given else None
    limit = MAX_LIMIT
    if values["limit"] is not None:
        if not _LIMIT.fullmatch(values["limit"]) or int(values["limit"]) > MAX_LIMIT:
            raise ValidationError(f"limit must be a whole number from 1 to {MAX_LIMIT}.")
        limit = int(values["limit"])
    after = values["after"]
    if after is not None and not _ID.fullmatch(after):
        raise ValidationError("after must be the next_after value of the previous page.")
    return Page(limit, after)


def paginate(session, query, id_column, page):
    """Run an already filtered ``query`` one page at a time, ordered by ``id_column``.

    Returns ``(rows, next_after)``; ``next_after`` is null exactly on the last page. The
    "is there more?" check is an EXISTS query, so no row beyond the page is loaded.
    """
    if page.after is not None:
        query = query.where(id_column > page.after)
    rows = list(session.scalars(query.order_by(id_column).limit(page.limit)))
    if len(rows) < page.limit:
        return rows, None
    more = session.scalar(select(query.where(id_column > rows[-1].id).exists()))
    return rows, (rows[-1].id if more else None)
