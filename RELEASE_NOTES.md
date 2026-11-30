# KAANIX Restaurant Online POS 2026.10.15.1

- Preserves the Restaurant-7 Dine-In, KDS, split-payment, refund, receipt, offline and UI work through migration 0049.
- Adds migration 0050 for branch-scoped delivery zones, independent fulfillment/payment status and immutable Rider cash custody.
- Adds idempotent COD collection and partial Rider-to-cashier handover; Rider cash reaches a POS drawer only at handover into the receiving cashier's open session.
- Adds configurable company tax settings for name, rate, inclusive/exclusive pricing, branches, order types and effective dates. Payment-method-specific tax is intentionally not enabled without an approved accounting rule.
- Adds release-scoped asset caching and a deterministic, tenant-neutral Control Portal ZIP builder.
- Adds the unified five-tab New Order screen. Dine-in, Takeaway, Pickup and Delivery create authoritative Restaurant orders and reuse the existing placement, KDS, stock, tax and settlement services; Walk-in retains the offline-capable Quick Sale engine.
- Adds migration 0051 so item-level Restaurant discounts remain distinct from order discounts and are preserved in settlement totals.
- Prevents the off-canvas POS cart from causing horizontal page scrolling at tablet and mobile breakpoints.

Upgrade prerequisite: back up the tenant database, configure deployment secrets outside the ZIP, run `alembic upgrade head`, and verify `/health/ready` before exposing the instance.
