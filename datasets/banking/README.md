# Banking sample data (SIMULATED)

Everything in this folder is **simulated**. No real applicants, loans or bank staff.

| File | What it is |
|---|---|
| `loan_events.csv` | Loan Approval event log, 200 applications, seed 42. Raw source format: columns follow `field_mapping` in `backend/domain_config/banking/loan_approval.yaml`; timestamps are local Asia/Bangkok with `+07:00`; about 5% of `step` values are raw aliases (e.g. `doc_check`) to exercise activity normalization. |
| `ground_truth.json` | Which problems were embedded (GT-B1 to GT-B3 in `docs/Evaluation.md`), the case ids for GT-B2 and GT-B3, and the statistics measured on this exact file. |

Regenerate (deterministic for the same `--cases` and `--seed`):

```bash
python scripts/generate_banking_data.py --cases 200
python scripts/generate_banking_data.py --cases 2000 --seed 7 --out /tmp/big
```

Embedded problems:

| Code | Problem | How it is generated |
|---|---|---|
| GT-B1 | Branch BR-07 is slow in Manual Review | lognormal wait median 24 h vs 8 h, work median 9 h vs 3 h |
| GT-B2 | Credit assessor is also the approver (~0.5%, at least 1 case) | listed case ids |
| GT-B3 | Document Verification repeated more for `channel=online` | exact quota: 30% online vs 6% elsewhere |

Application dates run from 1 Oct to 30 Nov 2026 (local time). This domain was added
without changing anything under `backend/core/` (Phase 6 Definition of Done).
