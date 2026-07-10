# Python Fluency Trainer — Data Analyst Curriculum (v1)

31 topics across 8 phases, plus a diagnostic. Each topic has an `id` (used as
the primary key in `topic_progress` / `curriculum_topics`), prerequisites,
target libraries, and a mastery bar. Difficulty auto-scales within a topic —
"Beginner/Intermediate/Advanced" here refers to where the topic sits in the
overall arc, not a fixed challenge difficulty.

**Mastery rule (applies to every topic):** a topic flips to `mastered` when
the user hits a review score ≥ 80 on two separate submitted challenges (or a
single score ≥ 92). This avoids one lucky pass unlocking the next topic.

---

## Phase 0 — Diagnostic (topic id: `diag_000`)

No prerequisites. 6–8 short auto-graded problems sampled from Phases 1–3.
Any topic the user aces here (score ≥ 85) is marked `mastered` immediately,
letting experienced users skip straight to their actual skill edge instead
of grinding basics they already know.

---

## Phase 1 — Python Foundations

| id | Title | Prereqs | Focus | Sample challenge shape |
|---|---|---|---|---|
| `py_101` | Core syntax & types | — | variables, numbers, strings, booleans, type coercion | "Parse this messy input string into typed fields" |
| `py_102` | Control flow & functions | `py_101` | if/for/while, function args, default/kwargs, return values | "Write a function that buckets values into tiers" |
| `py_103` | Data structures | `py_102` | lists, dicts, sets, tuples, comprehensions | "Deduplicate and re-key a list of dict records" |
| `py_104` | Error handling & debugging | `py_102` | try/except, raising, reading tracebacks | "Fix this function so it fails gracefully on bad input" |
| `py_105` | File I/O & CSV basics | `py_103` | open/read/write, `csv` module, encodings | "Load a CSV with inconsistent line endings and summarize it" |

## Phase 2 — Data Wrangling Fundamentals

| id | Title | Prereqs | Focus | Sample challenge shape |
|---|---|---|---|---|
| `dw_201` | NumPy arrays & vectorization | `py_105` | ndarray, broadcasting, avoiding loops | "Vectorize this loop-based calculation" |
| `dw_202` | Pandas Series & DataFrame basics | `dw_201` | construction, dtypes, `.head/.info/.describe` | "Load and profile a raw sales export" |
| `dw_203` | Indexing & filtering | `dw_202` | `.loc/.iloc`, boolean masks, `query` | "Extract all transactions above a rolling threshold" |
| `dw_204` | GroupBy & aggregation | `dw_203` | `groupby`, `agg`, multi-key grouping | "Compute per-region, per-month revenue summaries" |
| `dw_205` | Merging & concatenation | `dw_203` | `merge`, join types, `concat`, handling mismatched keys | "Reconcile two tables with inconsistent customer IDs" |
| `dw_206` | Reshaping | `dw_204` | `pivot_table`, `melt`, `stack/unstack` | "Turn a wide monthly report into tidy long format" |

## Phase 3 — Data Cleaning & Prep

| id | Title | Prereqs | Focus | Sample challenge shape |
|---|---|---|---|---|
| `dc_301` | Missing data | `dw_205` | `isna`, `fillna`, `dropna`, imputation tradeoffs | "Decide and implement a missing-value strategy for this dataset" |
| `dc_302` | Dtypes & conversion | `dc_301` | `astype`, category dtype, numeric parsing | "Fix silently-wrong dtypes causing bad aggregates" |
| `dc_303` | String ops & regex | `dc_301` | `.str` accessor, `re`, text normalization | "Standardize inconsistent free-text company names" |
| `dc_304` | Dates & time series basics | `dc_302` | `to_datetime`, resampling, `dt` accessor | "Resample irregular timestamped events to daily totals" |

## Phase 4 — Analysis & Visualization

| id | Title | Prereqs | Focus | Sample challenge shape |
|---|---|---|---|---|
| `viz_401` | Descriptive statistics | `dc_304` | mean/median/std, quantiles, outlier spotting | "Summarize and flag anomalies in a metrics table" |
| `viz_402` | Matplotlib fundamentals | `viz_401` | figure/axes API, labeling, subplots | "Build a labeled multi-panel comparison chart" |
| `viz_403` | Seaborn & statistical plots | `viz_402` | distributions, categorical plots, `pairplot` | "Visualize the relationship between three variables" |
| `viz_404` | Choosing the right chart | `viz_403` | chart-type judgment, avoiding misleading visuals | "Given this dataset and question, pick and justify a chart" |

## Phase 5 — Statistical Reasoning

| id | Title | Prereqs | Focus | Sample challenge shape |
|---|---|---|---|---|
| `st_501` | Probability distributions | `viz_401` | normal/binomial/poisson basics, `scipy.stats` | "Fit and compare a distribution to observed data" |
| `st_502` | Correlation & covariance | `st_501` | Pearson/Spearman, spurious correlation traps | "Investigate whether two metrics are meaningfully related" |
| `st_503` | Hypothesis testing | `st_502` | t-test, chi-square, p-values, effect size | "Test whether a product change actually moved a metric" |
| `st_504` | Intro to regression | `st_503` | `statsmodels`/`sklearn` linear regression, interpreting coefficients | "Model revenue drivers and interpret the coefficients" |

## Phase 6 — SQL + Python Integration

| id | Title | Prereqs | Focus | Sample challenge shape |
|---|---|---|---|---|
| `sql_601` | SQL fundamentals | `dw_206` | SELECT/WHERE/JOIN/GROUP BY, window functions | "Write a query answering a specific business question" |
| `sql_602` | Python ↔ database | `sql_601` | `sqlalchemy`, `pandas.read_sql`, connection hygiene | "Pull data from a live DB into a DataFrame for analysis" |
| `sql_603` | Push-down vs. pandas tradeoffs | `sql_602` | when to filter/aggregate in SQL vs. pandas | "Optimize a slow pipeline by moving work into the query" |

## Phase 7 — Automation & Real-World Workflow

| id | Title | Prereqs | Focus | Sample challenge shape |
|---|---|---|---|---|
| `auto_701` | Scripting & automation | `dc_304` | `pathlib`, `os`, batch processing files | "Automate a folder of daily exports into one clean table" |
| `auto_702` | APIs & web data | `auto_701` | `requests`, JSON parsing, pagination, auth basics | "Pull and normalize data from a public API" |
| `auto_703` | Reusable code structure | `auto_702` | functions → modules, basic project layout, config | "Refactor a notebook-style script into reusable functions" |

## Phase 8 — Capstone

| id | Title | Prereqs | Focus |
|---|---|---|---|
| `cap_801` | End-to-end capstone | all Phase 1–7 topics `mastered` | Ingest (file or API or SQL) → clean → analyze → visualize → written summary of findings, reviewed like a real deliverable rather than a single-function challenge |

---

## Design notes

- **Branching, not a strict line.** `viz_*` and `st_*` both only depend on
  `dc_304`, so once cleaning is mastered the user (or an adaptive picker)
  can interleave visualization and stats rather than forcing a rigid order.
- **SQL starts late on purpose.** `sql_601` requires `dw_206` — SQL syntax
  is easy, but it's far more useful once the learner already understands
  what "tidy data" and aggregation look like in pandas, so they can compare
  the two mentally.
- **Difficulty within a topic still auto-scales** the same way your current
  `generate_challenge` does — use `attempts` and `best_score` from
  `topic_progress` to bias the LLM prompt toward easier/harder variants,
  independent of which topic is active.
- **~31 topics** is deliberately sized to feel finishable — roughly 2-4
  challenges each to mastery is 60-120 challenges end-to-end, a few months
  at a steady pace rather than an open-ended backlog.
