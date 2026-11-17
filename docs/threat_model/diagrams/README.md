# Threat-model diagrams

Seven editable Mermaid sources and their rendered standalone SVGs:

- `context`: external actors and system scope.
- `level1`: two processes, stores, numbered flows and trust boundaries.
- `checkout`: coordinator new-request sequence, with early replay behavior noted.
- `attack-payment`, `attack-data`, `attack-limits`, `attack-privilege`: four attacker goals.

Open an SVG directly to zoom at full resolution; the detailed DFD is intentionally
wider than a narrow Markdown column. SVG export uses plain text/shapes rather than
HTML foreignObject labels. The `.mmd` files are the editable source; update and
render the SVG together. Diagram branches do not automatically prove mitigations.

Original rendering used Mermaid 12.3.0 with a headless browser, strict security,
`htmlLabels: false`, Arial/sans-serif, linear flow edges and explicit white background.
Tooling was installed only in ignored local scratch space, not application dependencies.
Any Mermaid renderer supporting these sources can regenerate them; preserve readable
labels and verify actual output, not just syntax. PNG previews were for visual QA,
not extra submission artifacts.
