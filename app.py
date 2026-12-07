"""Gradio web UI for the free, local Text-to-SQL Data Analyst.

    python app.py            # local
    python app.py --share    # public *.gradio.live link (use this on Colab)
"""
from __future__ import annotations

import argparse
import logging
import os
import tempfile
import time

import gradio as gr
import pandas as pd

from text2sql import (
    DatasetError, LocalLLM, SAMPLE_DATASETS, SAMPLE_QUESTIONS, Text2SQLAgent, connect_readonly,
    inspect_schema, load_dataset,
)

log = logging.getLogger("text2sql.app")
WORKDIR = tempfile.mkdtemp(prefix="t2s_app_")
DEFAULT_DATASET = next(iter(SAMPLE_DATASETS))
MODEL_CHOICES = ["auto", "Qwen/Qwen2.5-Coder-1.5B-Instruct", "Qwen/Qwen2.5-Coder-3B-Instruct",
                 "Qwen/Qwen2.5-Coder-7B-Instruct", "deepseek-ai/deepseek-coder-6.7b-instruct"]
_AGENTS: dict = {}


def get_agent(model_id: str, retries: int) -> Text2SQLAgent:
    llm = _AGENTS.get(model_id) or _AGENTS.setdefault(model_id, LocalLLM(model_id))
    return Text2SQLAgent(llm, max_retries=retries)


def prompts_for(ds: dict) -> list[str]:
    if ds["sample"]:
        return SAMPLE_QUESTIONS.get(ds["name"], [])
    return [q for t in ds["tables"][:2] for q in (f"How many rows are in {t}?", f"Show the first 10 rows of {t}")]


def schema_outputs(ds: dict):
    schema = inspect_schema(ds["path"], ds["metadata"])
    names = schema.table_names()
    first = names[0] if names else None
    return schema.to_markdown(), gr.update(choices=names, value=first), preview(ds, first)


def preview(ds: dict, table: str | None) -> pd.DataFrame:
    if not table:
        return pd.DataFrame()
    conn = connect_readonly(ds["path"])
    try:
        return pd.read_sql_query(f'SELECT * FROM "{table}" LIMIT 10', conn)
    finally:
        conn.close()


def activate(ds: dict, status: str):
    md, dd, prev = schema_outputs(ds)
    return (ds, status, md, dd, prev, gr.update(choices=prompts_for(ds), value=None))


def on_sample(name: str):
    ds = load_dataset(name, WORKDIR)
    return activate(ds, f"\u2705 Loaded **{name}** \u2014 {len(ds['tables'])} tables.")


def on_upload(file, current: dict):
    if file is None:
        return activate(current, "Upload cleared \u2014 still using the current dataset.")
    try:
        ds = load_dataset(getattr(file, "name", file), WORKDIR)
    except DatasetError as exc:
        return activate(current, f"\u26a0\ufe0f {exc}")
    except Exception:  # noqa: BLE001
        log.exception("upload failed")
        return activate(current, "\u26a0\ufe0f Something went wrong reading that file. Please check its format.")
    return activate(ds, f"\u2705 Loaded **{ds['name']}** \u2014 tables: {', '.join(ds['tables'])}.")


def run_query(question: str, ds: dict, retries: int, model_id: str, progress=gr.Progress()):
    empty = ("", "", pd.DataFrame(), "", None)
    question = (question or "").strip()
    if not question:
        return (*empty, "\u26a0\ufe0f Please type a question first.")
    try:
        agent = get_agent(model_id, int(retries))
        progress(0.1, desc="Loading model (first run downloads weights, ~1-5 min)\u2026")
        getattr(agent.llm, "ensure_loaded", lambda: None)()
        progress(0.5, desc="Writing and checking SQL\u2026")
        res = agent.ask(question, ds["path"], metadata=ds["metadata"])
    except Exception:  # noqa: BLE001 - never show raw stack traces
        log.exception("query failed")
        return (*empty, "\u26a0\ufe0f The model could not be run. If you're on Colab, make sure the runtime is "
                        "a GPU (T4) and try again, or pick a smaller model.")
    if not res.ok:
        icon = "\U0001f6e1\ufe0f" if res.blocked else "\u26a0\ufe0f"
        return ("", res.sql, pd.DataFrame(), f"Attempts: {len(res.attempts)} \u00b7 {res.elapsed_s}s", None,
                f"{icon} {res.error}")
    csv_path = os.path.join(WORKDIR, f"result_{int(time.time())}.csv")
    res.df.to_csv(csv_path, index=False)
    stats = (f"**{res.row_count:,}** rows{' (truncated)' if res.truncated else ''} \u00b7 "
             f"**{res.elapsed_s}s** \u00b7 attempts: {len(res.attempts)} \u00b7 model: `{agent.llm.describe()}`")
    return res.summary, res.sql, res.df, stats, csv_path, ""


def build_ui() -> gr.Blocks:
    first = load_dataset(DEFAULT_DATASET, WORKDIR)
    with gr.Blocks(title="Text-to-SQL Data Analyst", theme=gr.themes.Soft()) as demo:
        gr.Markdown("# \U0001f50d Text-to-SQL Data Analyst\nAsk business questions in plain English. "
                    "Runs a free open-weights model locally \u2014 no API keys. Queries are read-only and validated.")
        ds_state = gr.State(first)
        with gr.Tabs():
            with gr.Tab("Ask"):
                with gr.Row():
                    sample_dd = gr.Dropdown(list(SAMPLE_DATASETS), value=DEFAULT_DATASET, label="Sample database")
                    upload = gr.File(label="\u2026or upload CSV / Excel / SQLite",
                                     file_types=[".csv", ".xlsx", ".xls", ".db", ".sqlite", ".sqlite3"])
                status = gr.Markdown(f"\u2705 Loaded **{DEFAULT_DATASET}** \u2014 {len(first['tables'])} tables.")
                prompt_dd = gr.Dropdown(prompts_for(first), label="Sample business questions", value=None)
                question = gr.Textbox(label="Your question", lines=2,
                                      placeholder="e.g. Which product category earns the highest gross profit?")
                with gr.Accordion("Settings", open=False):
                    model_dd = gr.Dropdown(MODEL_CHOICES, value="auto", label="Model (auto = best for this hardware)")
                    retries = gr.Slider(0, 4, value=2, step=1, label="Self-correction retries")
                go = gr.Button("Run", variant="primary")
                error = gr.Markdown()
                answer = gr.Markdown(label="Answer")
                sql_out = gr.Code(label="SQL", language="sql", interactive=False)
                stats = gr.Markdown()
                table = gr.Dataframe(label="Result", interactive=False, wrap=True)
                csv_out = gr.File(label="Download result as CSV")
            with gr.Tab("Schema & business context"):
                schema_md = gr.Markdown(inspect_schema(first["path"], first["metadata"]).to_markdown())
                table_dd = gr.Dropdown(first["tables"], value=first["tables"][0], label="Preview table")
                preview_df = gr.Dataframe(preview(first, first["tables"][0]), interactive=False)

        sync_outs = [ds_state, status, schema_md, table_dd, preview_df, prompt_dd]
        sample_dd.change(on_sample, sample_dd, sync_outs)
        upload.change(on_upload, [upload, ds_state], sync_outs)
        table_dd.change(preview, [ds_state, table_dd], preview_df)
        prompt_dd.change(lambda q: q or gr.update(), prompt_dd, question)
        run_outs = [answer, sql_out, table, stats, csv_out, error]
        go.click(run_query, [question, ds_state, retries, model_dd], run_outs)
        question.submit(run_query, [question, ds_state, retries, model_dd], run_outs)
    return demo


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--share", action="store_true", help="create a public gradio.live link")
    ap.add_argument("--port", type=int, default=7860)
    a = ap.parse_args()
    build_ui().queue().launch(share=a.share, server_name="0.0.0.0", server_port=a.port)
