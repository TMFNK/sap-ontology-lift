# sap-ontology-lift

People on a factory floor ask ordinary questions. Which machines stopped yesterday? Which spare parts went onto that order? The database does not store those questions in ordinary words. It stores them as short codes in tables with names like `ZMDE` and `AFIH`.

This repo tests one fix for that gap. Give a language model a short written guide to the codes, built with [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology), and compare it with the same model looking at the table list alone. The data is an invented German factory: maintenance, production, quality, spare parts, purchasing, and machine states. The names imitate SAP. The rows are made up.

## The question we asked

A correct answer means the query ran and the rows matched the known-correct query.

Both setups use `nvidia/nemotron-3.5-lightning-30b-a3b`. The search step uses `nvidia/nemotron-3.5-embed-1b`. One setup sees only the table and column names. The other also sees a compiled guide that says what those names mean in the factory. The model does not change.

We report a number only when every question returned a query. If more than 5% of questions come back empty, the headline stays out.

## Result

![Correct SQL on dev and test, schema only versus Auto Ontology](docs/charts/overall.svg)

The guide helps, and it helps most when the names are coded.

On the held-out questions (the test split, 65 questions) with SAP-like names, correct queries go from 16 of 65 (24.6%) to 30 of 65 (46.2%). With readable names, they go from 22 of 65 (33.8%) to 40 of 65 (61.5%). The practice set (dev, 35 questions) moves the same way, except one easy slice that gets slightly worse. "Fixed" counts questions the guide made correct. "Broke" counts questions it made wrong.

| Split | Variant | Table list only | Auto Ontology | Delta | Fixed | Broke |
|---|---|---:|---:|---:|---:|---:|
| Dev, 35 | tech (SAP-like names) | 13/35 (37.1%) | 21/35 (60.0%) | +22.9 | 11 | 3 |
| Dev, 35 | friendly (readable names) | 10/35 (28.6%) | 23/35 (65.7%) | +37.1 | 14 | 1 |
| Test, 65 | tech | 16/65 (24.6%) | 30/65 (46.2%) | +21.5 | 16 | 2 |
| Test, 65 | friendly | 22/65 (33.8%) | 40/65 (61.5%) | +27.7 | 18 | 0 |

![Test split by question type](docs/charts/test-by-type.svg)

The questions fall into four kinds. A plain question uses one table and one condition. A cryptic question hides the meaning in a code. A definition question needs a business rule that is not stored as its own column, such as what counts as an unplanned stop. A multihop question needs two to four tables.

| Type | Tech, table list | Tech, ontology | Friendly, table list | Friendly, ontology |
|---|---:|---:|---:|---:|
| Plain | 9/14 (64.3%) | 13/14 (92.9%) | 14/14 (100%) | 14/14 (100%) |
| Cryptic | 5/21 (23.8%) | 11/21 (52.4%) | 7/21 (33.3%) | 19/21 (90.5%) |
| Definition | 0/17 (0.0%) | 3/17 (17.6%) | 1/17 (5.9%) | 3/17 (17.6%) |
| Multihop | 2/13 (15.4%) | 3/13 (23.1%) | 0/13 (0.0%) | 4/13 (30.8%) |

On the readable test set, the table list already answers every plain question, so the guide has nothing left to add there. Cryptic questions move the most: 7 of 21 to 19 of 21. Definition stays low on both name styles, 3 of 17.

The practice set shows the same pattern, with one slip. SAP-like names: plain 7/9 to 6/9, cryptic 4/12 to 10/12, definition 2/8 to 3/8, multihop 0/6 to 2/6. Readable names: plain 7/9 to 8/9, cryptic 2/12 to 10/12, definition 1/8 to 3/8, multihop 0/6 to 2/6.

Each friendly run used its own compiled guide. The SAP-like practice run averaged 8.1 model calls and 84,940 tokens per question. The SAP-like test run averaged 7.3 calls and 63,571 tokens. The readable test run averaged 5.4 calls and 41,065 tokens.

A second check marks many guide-run traces for an empty-looking middle step or a reply that ran on too long: 21 of 35 on the SAP-like practice set, 23 of 35 on the readable practice set, and 34 of 65 on the SAP-like test set. Those questions still returned a query. The scores above include them.

German and English stay close. On the SAP-like test the guide run gets German 8/16 (50.0%) and English 22/49 (44.9%). The table-list run gets 4/16 and 12/49.

## What is not in the table

An earlier tech test on `inclusionai/ling-3.0-flash` finished all 65 questions, and we do not quote it: 20 questions had no query. Free-tier runs on OpenRouter stopped on rate limits. Those files are not results.

Fifteen questions cannot be answered from this data. They are scored apart from the table. A table-list probe on the SAP-like database did not settle a refusal rate. The saved replies were one exact `CANNOT_ANSWER`, four refusals wrapped in a SQL code block, and ten empty answer fields. None of the 15 was a real query.

## What is in the data

- 14 tables that imitate SAP technical names: `EQUI` machines, `ZMDE` daily machine states (run, setup, idle, planned stop, unplanned stop), `AFIH` maintenance orders, `RESB` spare parts used, `AFKO` production orders, `QMEL` quality notifications, `MARA`/`MARC`/`MARD` materials and stock, `LFA1` vendors, `EKKO`/`EKPO` purchase orders, plus plants and work centers. Three plants (two in Germany, one in Switzerland), 120 machines, 18,573 machine-state rows, 626 maintenance orders, 1,500 production orders, 430 quality notifications, 90 vendors, 700 purchase orders.
- Where SAP would keep a code in one place and its text in another, this data puts the text beside the code. A model that can see the rows can learn what a stop reason means. A model that sees only the table list cannot.
- The rows are invented. The names imitate SAP. A real system will differ.
- Two copies of the same rows: `sap_plant_tech` (SAP-like names) and `sap_plant_friendly` (readable names).
- The table definitions do not declare links between tables, and they have no comments. `sap-lift build --declare-fks` writes a copy that does declare those links.
- Flags follow SAP style: `'X'` means set, and an empty string means not set.
- Money values are multiples of 0.25, so a sum does not change with join order. The grader compares the returned rows for an exact match.

The same questions and both databases are on Hugging Face: [mbitai/sap-ontology-lift](https://huggingface.co/datasets/mbitai/sap-ontology-lift). `tech` and `friendly` each have a `dev` split (35) and a `test` split (65). `unanswerable` has the 15 questions the data cannot answer (7 practice, 8 held out). The SQLite files and one parquet file per table are in that repo too.

```python
from datasets import load_dataset
tech = load_dataset("mbitai/sap-ontology-lift", "tech")
friendly = load_dataset("mbitai/sap-ontology-lift", "friendly")
```

## Questions

100 answerable questions per name style: 75 English and 25 German paraphrases. The file split is 35 practice and 65 held out, German paraphrases included (26 English and 9 German in practice; 49 English and 16 German held out). 15 further questions cannot be answered from the data (10 English and 5 German). They live in `datasets/unanswerable.json`.

Each question is written as one of six people would ask it: maintenance, production, quality, purchasing, a plant manager, or IT. The business rules are at the top of `src/sap_lift/questions.py`. The known-correct query is one template, filled in for both name styles. A test checks that both copies return the same rows. The question files are committed, and a test fails if they no longer match a fresh build.

| Case type | English | What it needs |
|---|---:|---|
| `plain` | 15 | one table, one condition |
| `cryptic` | 25 | coded tables and columns |
| `definition` | 20 | a business rule that is not a column |
| `multihop` | 15 | 2 to 4 tables |
| `unanswerable` | 10 | the data cannot answer |

## Use

```bash
uv sync
uv run sap-lift build          # writes datasets/ (SQLite files are gitignored)
uv run pytest
```

`datasets/<name>/evaluation.json` and `datasets/<name>/<name>/<name>.sqlite` match the layout [NVIDIA/auto-ontology-eval](https://github.com/NVIDIA/auto-ontology-eval) reads. `difficulty` is the case type. `datasets/manifest.json` holds hashes and the practice and held-out index ranges.

The measured runs used four local patches on the installed test program: a tool-call `index` strip, slower repeated embedding calls, a disk cache for repeated question text, and a 180 second wait for a reply.

- `scripts/run_eval.py` runs the test program on these datasets.
- `scripts/dry_run.py` runs the table-list setup with a stand-in model that returns the known-correct query. No key and no cost.
- `sap-lift score <rollouts.jsonl> --variant tech` reports accuracy by case type, language, split, and German-English pair.
- `sap-lift unanswerable` runs the separate refusal probe.
- `scripts/module0/` holds endpoint checks, the local nemo-gym wheel build, and the patches named above. The pinned nemo-gym version is not on PyPI.

## License

Apache-2.0, copyright 2026 MbitAI. See `LICENSE` and `NOTICE`.

Need this applied to your own industrial or shopfloor pipelines? https://www.mbitai.com

Auto Ontology and its eval program are Apache-2.0 and are pinned dependencies, not copied.
