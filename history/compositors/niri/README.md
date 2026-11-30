# niri patch series

Base commit: `541d1389cda14ca9d97c76b16ce2dd5e241b0ce8`.

The 24 patches cover renderer-local resources, portable captures, output routing,
manual handoff, client-buffer migration, gamma, cursor composition, frame timing
and fresh-session adoption. Apply them in numeric order to the pinned base.

`complete-local-series.patch` is the combined change. `verify_series.py` compares
sequential application with the combined patch and current source through a
temporary Git index. It leaves the checkout's real index untouched.

The niri component also requires the pinned Smithay changes. Current CI uses the
combined recipe under `components/compositors/niri/recipe`, then builds and tests
the final source tree. Physical routing is provided by the matching driver and
coordinator modules.
