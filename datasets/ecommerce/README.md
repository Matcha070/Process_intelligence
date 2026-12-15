# E-commerce sample data (SIMULATED)

Everything in this folder is **simulated**. No real customers, orders or staff.

| File | What it is |
|---|---|
| `orders_events.csv` | Order-to-Delivery event log, 200 orders, seed 42. Raw source format: columns follow `field_mapping` in `backend/domain_config/ecommerce/order_to_delivery.yaml`; timestamps are local Asia/Bangkok with `+07:00`; about 5% of `event_name` values are raw aliases (e.g. `packed`) to exercise activity normalization. |
| `ground_truth.json` | Which problems were embedded (GT-E1 to GT-E6 in `docs/Evaluation.md`), the case ids for GT-E3 and GT-E4, and the statistics measured on this exact file. |

Regenerate (deterministic for the same `--cases` and `--seed`):

```bash
python scripts/generate_ecommerce_data.py --cases 200 --validate
python scripts/generate_ecommerce_data.py --cases 5000 --seed 7 --out /tmp/big
```

Embedded problems:

| Code | Problem | How it is generated |
|---|---|---|
| GT-E1 | WH-B waits ~3x longer before Packing | lognormal wait, median 180 min at WH-B vs 60 min elsewhere |
| GT-E2 | CARRIER-C first delivery attempt fails ~15% (others ~3%) | exact quota per carrier |
| GT-E3 | ~1% Handed to Carrier before Payment Confirmed | listed case ids |
| GT-E4 | ~2% cycle time > 5x the median | delay injected at one step, listed case ids |
| GT-E5 | Re-picking far more common for `fragile` (35% vs 4%) | exact quota per category |
| GT-E6 | 11.11 week (9 to 15 Nov 2026): 3x orders/day, waits x2.5 | arrival weights + wait factor |

Order dates run from 1 Oct to 30 Nov 2026 (local time).
