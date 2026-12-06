# tess-dataset

Canonical regulatory ground-truth datasets, deterministic validator, and read-only HTTP serving package for **Tess — The Trusted Vaccine Navigator**.

## Included Datasets (`data/`)

| File | Contents |
|------|----------|
| `frozen_pack_raw.json` | Raw sheet extraction from `02_Cantonal_table.xlsx` and `04_Sources_metadata.xlsx` |
| `cantonal_rules_208.json` | Normalized 208 cantonal rules (`26` cantons × `8` core vaccines), 26 cantonal profiles, 26 overview rows, 8 national `01.01.2027` KLV rules, `FR`/`VD` no-IPV flags, and `NE` cantonal override flags |
| `sources_catalog.json` | All 22 catalog sources (`D01`–`D05`, `T01`, `B1.1`–`B5.2`, `L01`–`L04`) plus curated verbatim official passages and localized summaries (`EN`, `ES`, `DE`, `FR`, `IT`) |
| `vaccine_clinical_rules.json` | Machine-readable schedules, booster intervals, KLV Art. 12a OKP rules, and `Art. 4a Abs. 1bis KLV` physician-order triggers for 8 core + 6 bonus vaccines |
| `booklets_ground_truth.json` | Verified OCR entries, Booklet Relay verification prompts, and clinical/insurance/canton assessments for fictional booklets `B1`–`B5` |
| `eval_golden_cases.json` | 12 end-to-end golden evaluation cases (`V01`–`V12`) |

## Prerequisites

- Python `>= 3.12`
- `uv` (optional, for lockfile and virtual environment management)
- Apple `container` CLI or Docker Compose (optional, for containerized local runs)

## Local Setup & Validation

1. Copy the environment template if customizing defaults:

```bash
cp .env.example .env
```

2. Run the pure stdlib integrity and HTTP test suite (`< 1s`):

```bash
python3 -m unittest discover -s tests
```

3. Run the CLI validator directly:

```bash
PYTHONPATH=src python3 -m tess_dataset.validator
```

4. Start the read-only HTTP service locally (default port `8085`):

```bash
uv run tess-dataset-server
```

Or without `uv`:

```bash
PYTHONPATH=src python3 -m tess_dataset.server
```

## HTTP Endpoints

- `GET /healthz` — Service health and dataset validation status
- `GET /v1/dataset/summary` — Dataset record counts, reference clocks, and supported languages
- `GET /v1/dataset/cantons` — All 208 cantonal rules (`?canton=NE&vaccine=pneumococcal` optional filters)
- `GET /v1/dataset/booklets` — Fictional booklet ground truth (`?id=B5` optional filter)
- `GET /v1/dataset/sources` — Sources catalog and verbatim passages (`?id=D02` optional filter)
- `GET /v1/dataset/clinical-rules` — Deterministic clinical and KLV Art. 12a rules
- `GET /v1/dataset/eval-cases` — 12 golden evaluation cases (`V01`–`V12`)

## Containerized Local Startup

`docker-compose.yml` is strictly for local development and verification; production deployments target Azure Container Apps or Kubernetes.

### Option A: Apple `container` CLI (macOS)

```bash
container build -t tess-dataset:0.1.0-dev -f Dockerfile .
container run --rm -p 8085:8085 --name tess-dataset tess-dataset:0.1.0-dev
```

Verify health in another terminal:

```bash
curl -fsS http://127.0.0.1:8085/healthz
```

### Option B: Docker Compose (Local Development)

```bash
docker compose up --build -d
curl -fsS http://127.0.0.1:8085/healthz
docker compose down
```
