# Bootstrap 5.3.8 (CSS only)

Pinned upstream sources:
- https://raw.githubusercontent.com/twbs/bootstrap/v5.3.8/dist/css/bootstrap.min.css
- https://raw.githubusercontent.com/twbs/bootstrap/v5.3.8/LICENSE

License: MIT, copyright 2011-2025 The Bootstrap Authors. The original license and
CSS notice are retained. No Bootstrap JavaScript or Popper is required.

The upstream CSS is stored unchanged. SHA256: `d85327d99c7a3ee1f9b5d0500d1370acea3ad2db39c163c2f51f232baedbdede`.
Run `python scripts/build_styles.py` after editing `marketplace/assets/souq.css`.
`--check` verifies the checked-in bundle. `/assets/site.css` serves Bootstrap first,
then Souq overrides, through the existing protected route; no new URL is introduced.
The builder removes only the unserved source-map reference and relocates @charset.
There are no runtime CDN requests. Souq overrides the used form-select data-image
arrow with its CSS chevron, preserving the existing CSP.

Bootstrap adoption is explicitly required by the user for this redesign; this does
not rewrite the repository's optional-Bootstrap contract or assert a team-wide decision.
