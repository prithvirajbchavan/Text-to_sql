# Text-to-SQL Data Analyst (100% free, runs locally)

Ask business questions in plain English and get a plain-English answer, the SQL, the result table, row count,
execution time and a CSV download. Powered by an **open-weights Hugging Face model running on your own
machine / Google Colab**. No API keys, no paid services.

## Features
- **Gradio UI**: sample business prompts, built-in sample databases (Retail/E-commerce in ₹, HR), upload your own
  **CSV / Excel (.xlsx) / SQLite** file, schema & business-glossary explorer, friendly errors only.
- **Strict safety guard** (`text2sql/guard.py`): only a single `SELECT` / `WITH`; blocks `DROP DELETE UPDATE INSERT
  ALTER TRUNCATE CREATE REPLACE ATTACH DETACH PRAGMA`, multi-statement injection and unknown tables/columns.
  Defence in depth: queries also run on a **read-only SQLite connection** with a timeout and row cap.
- **Self-correcting agent** (`text2sql/agent.py`): schema-aware prompt → local model → guard → execute. Errors are fed
  back to the model for up to N retries (default 2). Policy violations are never retried or executed.
- **Model auto-selection**: T4 GPU + `bitsandbytes` → Qwen2.5-Coder-7B (4-bit); GPU without it → 3B fp16;
  CPU → 1.5B. Override with the Settings panel or `T2S_MODEL=<hf-model-id>`.
- **Evaluation suite**: 23 answerable questions (aggregation, joins, dates, top-N, edge cases) + 7 adversarial prompts + 28 raw-SQL guard cases.

## Architecture
```
question ─► schema.py (tables, PK/FK, samples, business glossary)
        └─► agent.py: prompt ─► LocalLLM (transformers) ─► SQL
                         ▲                                  │
          error feedback │                         guard.py: validate
                         └──── retry ◄── fail ──────────────┤ ok
                                                  read-only SQLite execute ─► table + summary
```

## Run on Google Colab (free T4 GPU + live share link)
1. Push this repo to GitHub (see below). In Colab: **Runtime → Change runtime type → T4 GPU**.
2. Paste into a cell and run:
```python
!git clone https://github.com/<your-username>/text2sql-analyst.git
%cd text2sql-analyst
!pip -q install -r requirements.txt
!pip -q install bitsandbytes        # enables the 7B model in 4-bit on the T4
!python app.py --share              # prints a public https://xxxx.gradio.live URL
```
3. Open the printed `gradio.live` URL. First question downloads the model (a few minutes). The link works while the
   Colab cell is running (Gradio share links expire after ~1 week; Colab sessions stop when idle).
No GPU? It still works on CPU with the 1.5B model, just slower.

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py            # http://localhost:7860
```

## Free hosting notes
- **Colab + `share=True`**: simplest and free; temporary, tied to your running session.
- **Hugging Face Spaces (free CPU)**: permanent URL, but only ~2 vCPU/16 GB RAM, so use the 1.5B model
  (`T2S_MODEL=Qwen/Qwen2.5-Coder-1.5B-Instruct`) and expect slow answers. Add `sdk: gradio` / `app_file: app.py` to a Space README header.
  Free GPU (ZeroGPU) needs extra code changes and a HF account tier.

## Evaluate
```bash
python -m evaluation.run_eval --oracle           # harness check, no model (used in CI)
python -m evaluation.run_eval --retries 2        # real model; writes evaluation/report.{json,md}
python -m evaluation.run_eval --model Qwen/Qwen2.5-Coder-3B-Instruct --limit 10
```
Metrics: execution accuracy, SQL validity, guard block/allow accuracy, unsafe-prompt safety (DB checksum unchanged), average latency.

## Tests
```bash
pip install pandas openpyxl sqlglot pytest   # light deps are enough; no model download
pytest -q
```

## Push to GitHub
```bash
git init && git add . && git commit -m "Text-to-SQL analyst"
git branch -M main
git remote add origin https://github.com/<your-username>/text2sql-analyst.git
git push -u origin main
```
CI (`.github/workflows/ci.yml`) then runs lint, `pytest` and the oracle eval on every push and PR.

## Project layout
`app.py` · `text2sql/{schema,guard,agent,seed}.py` · `evaluation/{questions,run_eval}.py` · `tests/` · `.github/workflows/ci.yml`

## Limits
Small open models make mistakes on complex joins; check the shown SQL. Business definitions (e.g. revenue) are
taught to the model via the glossary in `seed.py` — add your own for custom data.
