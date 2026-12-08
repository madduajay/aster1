# Product input

No new Product acceptance dataset or thresholds are supplied by this implementation.
Add version-1.0 JSON or YAML scenarios using the documented schema and existing fixture/evaluator IDs. Expected answers are optional for reference-free checks. `product_quality` requires an explicit reference; never derive one from the system's own answer. Keep private Product datasets and raw reports out of Git as appropriate.

Running this empty directory fails preflight with `Dataset has no scenarios`; it never reports 100% acceptance for zero cases.
