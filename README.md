# sap-ontology-lift

Does [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology) help a model write correct SQL, compared with giving it only the schema? This repo is the test: synthetic German SAP-style factory data (maintenance, production, quality, spare parts, purchasing, machine states) and the questions that go with it.

A point below means the query ran and the rows matched the gold query. Both arms use `nvidia/nemotron-3.5-lightning-30b-a3b`. Embeddings use `nvidia/nemotron-3.5-embed-1b`. A number is included only when every question returned SQL. The harness withholds the headline when more than 5% of questions have no model output.

The runs used four local patches on the installed harness: a tool-call `index` strip, paced query embeddings, a disk cache for repeated query text, and a 180 second chat timeout.

## Result

![Correct SQL on dev and test, schema only versus Auto Ontology](docs/charts/overall.svg)

| Split | Variant | Schema only | Auto Ontology | Delta | Fixed | Broke |
|---|---|---:|---:|---:|---:|---:|
| Dev, 35 | tech (SAP-like names) | 13/35 (37.1%) | 21/35 (60.0%) | +22.9 | 11 | 3 |
| Dev, 35 | friendly (readable names) | 10/35 (28.6%) | 23/35 (65.7%) | +37.1 | 14 | 1 |
| Test, 65 | tech | 16/65 (24.6%) | 30/65 (46.2%) | +21.5 | 16 | 2 |
| Test, 65 | friendly | 22/65 (33.8%) | 40/65 (61.5%) | +27.7 | 18 | 0 |

Same model in both arms. Each friendly run used its own compiled catalog. Dev tech treatment averaged 8.1 model calls and 84,940 tokens per question. Test tech treatment averaged 7.3 calls and 63,571 tokens. Test friendly treatment averaged 5.4 calls and 41,065 tokens.

![Test split by question type](docs/charts/test-by-type.svg)

| Type | Tech, schema | Tech, ontology | Friendly, schema | Friendly, ontology |
|---|---:|---:|---:|---:|
| Plain | 9/14 (64.3%) | 13/14 (92.9%) | 14/14 (100%) | 14/14 (100%) |
| Cryptic | 5/21 (23.8%) | 11/21 (52.4%) | 7/21 (33.3%) | 19/21 (90.5%) |
| Definition | 0/17 (0.0%) | 3/17 (17.6%) | 1/17 (5.9%) | 3/17 (17.6%) |
| Multihop | 2/13 (15.4%) | 3/13 (23.1%) | 0/13 (0.0%) | 4/13 (30.8%) |

On the dev split the same cut is: tech plain 7/9 to 6/9, cryptic 4/12 to 10/12, definition 2/8 to 3/8, multihop 0/6 to 2/6. Friendly dev: plain 7/9 to 8/9, cryptic 2/12 to 10/12, definition 1/8 to 3/8, multihop 0/6 to 2/6.

Cryptic questions pick up the most correct SQL. Definition stays low on both variants: 3 of 17 on the test split. On the readable test set the schema-only arm already answers every plain question, so the ontology has nothing left to add there.

A separate quality check flags many treatment traces for a hollow turn or a long generation (21 of 35 dev tech, 23 of 35 dev friendly, 34 of 65 test tech). Those questions still returned SQL. The scores above include them.

Language is close. On the tech test the ontology arm gets German 8/16 (50.0%) and English 22/49 (44.9%). The schema-only arm gets 4/16 and 12/49.

## What is not in the table

An earlier tech test on `inclusionai/ling-3.0-flash` finished 65 of 65 questions and the harness withheld the number: 20 questions had no SQL. Free-tier runs on OpenRouter stopped on rate limits. Those files are not results.

The 15 unanswerable questions are scored apart from the table. A schema-only probe on the tech database did not settle a refusal rate. The saved replies were one exact `CANNOT_ANSWER`, four refusals wrapped in a SQL fence, and ten empty answer fields. None of the 15 was a real query.

## What is in the data

- 14 tables that imitate SAP technical names: `EQUI` machines, `ZMDE` daily machine states (run, setup, idle, planned stop, unplanned stop), `AFIH` maintenance orders, `RESB` spare parts used, `AFKO` production orders, `QMEL` quality notifications, `MARA`/`MARC`/`MARD` materials and stock, `LFA1` vendors, `EKKO`/`EKPO` purchase orders, plus plants and work centers. Three plants (two in Germany, one in Switzerland), 120 machines, 18,500 machine-state rows, 626 maintenance orders, 1,500 production orders, 430 quality notifications, 90 vendors, 700 purchase orders.
- Codes come with a text column where SAP would have a text table (a stop reason code and its text, for example), so a model that sees the data can learn what the codes mean. A model that sees only the schema cannot.
- **The data is fake.** The names imitate SAP. This is not a real SAP extract, and real systems differ.
- Two variants of the same rows: `sap_plant_tech` (SAP names) and `sap_plant_friendly` (readable names).
- No foreign keys and no comments in the DDL. `sap-lift build --declare-fks` builds a copy with declared keys.
- Flags use SAP style: `'X'` is set, empty string is not set.
- Money values are multiples of 0.25, so sums do not depend on join order. The grader compares result sets by exact equality.

## Questions

100 answerable questions per variant: 75 English and 25 German paraphrases. The file split is 35 dev and 65 test, German paraphrases included (26 English and 9 German in dev; 49 English and 16 German in test). 15 further questions are unanswerable (10 English and 5 German) and live in `datasets/unanswerable.json`.

| Case type | English | What it needs |
|---|---:|---|
| `plain` | 15 | one table, one condition |
| `cryptic` | 25 | coded tables and columns |
| `definition` | 20 | a business rule that is not a column |
| `multihop` | 15 | 2 to 4 tables |
| `unanswerable` | 10 | the data cannot answer |

Every question has a persona: maintenance, production, quality, purchasing, plant manager, or IT/OT. Business rules are at the top of `src/sap_lift/questions.py`. Gold SQL is one template rendered for both variants. A test checks that both variants return the same rows. The question files are committed, and a test fails if they no longer match a fresh build.

## Use

```bash
uv sync
uv run sap-lift build          # writes datasets/ (SQLite files are gitignored)
uv run pytest
```

`datasets/<name>/evaluation.json` and `datasets/<name>/<name>/<name>.sqlite` match the layout [NVIDIA/auto-ontology-eval](https://github.com/NVIDIA/auto-ontology-eval) reads. `difficulty` is the case type. `datasets/manifest.json` holds hashes and the dev/test index ranges.

- `scripts/run_eval.py` runs the harness on these datasets.
- `scripts/dry_run.py` runs the schema-only arm with a fake model that returns the gold SQL. No key and no cost.
- `sap-lift score <rollouts.jsonl> --variant tech` reports accuracy by case type, language, split, and German-English pair.
- `sap-lift unanswerable` runs the separate refusal probe.
- `scripts/module0/` holds endpoint checks, the local nemo-gym wheel build, and the patches named above. The pinned nemo-gym version is not on PyPI.

## License

Apache-2.0, copyright 2026 MbitAI. See `LICENSE` and `NOTICE`.

Need this applied to your own industrial or shopfloor pipelines? https://www.mbitai.com

Auto Ontology and its eval harness are Apache-2.0 and are pinned dependencies, not copied.
