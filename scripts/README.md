# Job extraction dataset export

`export_job_dataset.py` reads `scripts/.env` and writes the dataset to
`scripts/content.json`. The export is read-only against PostgreSQL.

Run it from the repository root:

```bash
uv run python scripts/export_job_dataset.py
```

The default export includes processed job listings with a current extraction,
schema version 4 or newer, `needsReview = false`, and `closed = false`. Raw
source payloads are included in full, so the output can be large.

Useful options:

```bash
uv run python scripts/export_job_dataset.py --include-reviewed
uv run python scripts/export_job_dataset.py --include-closed
uv run python scripts/export_job_dataset.py --limit 100 --output /tmp/jobs.json
```

Each sample contains `metadata`, `raw`, `normalized`, `extracted`, `fieldMap`,
and the embedded extraction schema. `fieldMap` is computed during export from
the extracted values, normalized columns, and common raw payload keys.

To build the complete training and evaluation data from the database export, run:

```bash
uv run python scripts/build_job_yaml.py --split both --output-dir uses_cases/job_description
```

This writes `def.yaml` and `en/{train,eval}.yaml` plus `fr/{train,eval}.yaml`.
Every example contains the full normalized title and description in `text`, with
message labels and exact text spans together under `entities`. Canonical entity
values use the shared `normalized` property; examples do not contain an `expected`
block or raw extraction trace. The split is deterministic, keeps identical posting
text on one side, and defaults to 80% train / 20% eval.

The service currently supports English and French, so records confidently detected
as other languages or as uncertain are skipped and counted in the command output.
Unaligned source evidence and spans omitted to avoid overlap are also reported for
review. Use `--eval-fraction` to change the held-out share and `--input` to use a
different export.
For a small review file with exactly ten examples, run:

```bash
uv run python scripts/build_job_yaml.py --limit 10
```

This writes `scripts/job_data/10_jobs.yaml` and refreshes `def.yaml` from the
complete export, so the sample uses the same label definitions as the full data.
Run without `--limit` to generate the full `jobs.yaml` and definition.

To write one explicitly selected verification split, run:

```bash
uv run python scripts/build_job_yaml.py --split train --output-dir uses_cases/job_description --ids 01a2133e-206b-72cd-b011-b51e7900f591 01a236d8-d257-70f6-89f1-8bed22420ae9 01a23181-549c-739f-ae2f-01a40e8f6cc8 01a1e4aa-2acd-718f-8bc4-407723046012 01a23149-7299-75f2-86a6-d3d8a284647b
```

This writes `uses_cases/job_description/def.yaml` and
`uses_cases/job_description/en/train.yaml`. `--ids` and `--limit` are mutually
exclusive. Use `--split both` without either option to generate full train/eval
datasets from the complete export.
