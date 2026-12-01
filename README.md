# sap-ontology-lift

Does [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology) help a model write correct SQL, compared with giving it only the schema? This repo builds the test data and questions to find out, on a synthetic German SAP-style procure-to-pay database.

**Status:** Module 1 (dataset) is done. The evaluation runs (schema-only floor vs Auto Ontology draft, with a hosted model and a small local model) are not done yet, so there are no results here.

## What is in the data

- 10 tables that imitate SAP technical names (`LFA1` vendors, `LFB1` vendor company data, `EKKO`/`EKPO` purchase orders, `RBKP` invoices, `BSIK`/`BSAK` open and cleared vendor items, and others). About 300 vendors, 2,000 orders, 5,900 order items, 4,000 invoices.
- **Everything is fake.** The names and meanings imitate SAP; this is not a real SAP extract and real systems differ.
- Two variants of the same rows: `sap_p2p_tech` (SAP names) and `sap_p2p_friendly` (readable names). Comparing them separates what the ontology adds from what plain naming gives.
- No foreign keys and no comments in the DDL, like a real SAP database. Use `sap-lift build --declare-fks` for an ablation with declared keys.
- Flags use SAP style: `'X'` is set, empty string is not set.
- All money values are multiples of 0.25, so sums are exact and do not depend on join order. The grader compares result sets by exact equality.

## Questions

100 answerable questions per variant (75 English plus 25 German paraphrases) with gold SQL, and 15 unanswerable questions (10 English plus 5 German) where the right behavior is to say the data cannot answer.

| Case type | English | What it needs |
|---|---:|---|
| `plain` | 15 | one table, one condition |
| `cryptic` | 25 | coded tables and columns interpreted |
| `definition` | 20 | a business rule that is not a column (blocked, active, overdue, ...) |
| `multihop` | 15 | 3 to 5 tables |
| `unanswerable` | 10 | none; the data cannot answer |

Business rules are written at the top of `src/sap_lift/questions.py`. Gold SQL is one template rendered for both variants, so the two variants are equivalent by construction (a test checks both return the same rows).

The split is stratified: 30 dev and 55 test base questions. German paraphrases follow their base question. The question and data files are committed, and a test fails if they no longer match a fresh build, so the test split stays frozen. Tune anything on dev only.

## Use

```bash
uv sync
uv run sap-lift build          # writes datasets/ (SQLite files are gitignored)
uv run pytest
```

Output follows the layout that [NVIDIA/auto-ontology-eval](https://github.com/NVIDIA/auto-ontology-eval) reads: `datasets/<name>/evaluation.json` and `datasets/<name>/<name>/<name>.sqlite`. `difficulty` holds the case type so reports group by it. `datasets/manifest.json` has hashes and the dev/test index ranges. `datasets/unanswerable.json` is scored separately.

## Module 0 helpers

`scripts/module0/` has the setup checks (`preflight.sh`, `check_endpoints.py`, `env.openrouter.example`), `docker-compose.postgres.yml` starts Postgres with pgvector, and `scripts/run_eval.py` runs the eval harness on these datasets. The step-by-step runbook is kept in the author's notes.

## License

Apache-2.0. Auto Ontology and its eval harness are Apache-2.0 and are used as pinned dependencies, not copied.
