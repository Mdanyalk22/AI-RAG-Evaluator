"""Phase 4b: score the endpoint's answers with Ragas (university VPN needed for Lehmus).

Usage (from the project folder):
    python src/run_ragas.py --judge small --limit 1    # 1-question test with Gemma
    python src/run_ragas.py --judge large              # main run with GPT OSS 120B
    python src/run_ragas.py --judge small              # optional second judge, to compare

Reads:   results/ragas_input.jsonl          (written by run_testset.py)
Writes:  results/ragas_scores_<judge>.jsonl one line per question; the run can be
                                            stopped and restarted, finished questions
                                            are skipped (judge outputs are cached)
         results/ragas_scores_<judge>.xlsx  the same, as a table, plus means per type
"""
import argparse
import json
import math
import os
import warnings
from pathlib import Path

os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")  # no usage analytics
warnings.filterwarnings("ignore", category=DeprecationWarning)  # Ragas v1.0 notices

import pandas as pd
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from ragas import EvaluationDataset, evaluate
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import (
    FactualCorrectness,
    Faithfulness,
    LLMContextPrecisionWithReference,
    LLMContextRecall,
)

try:
    from ragas import RunConfig
except ImportError:  # older Ragas versions
    from ragas.run_config import RunConfig

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / "results" / "ragas_input.jsonl"
# No meaningful reference answer or context for these: reviewed by hand instead.
SKIP_TYPES = {"out-of-scope", "absent-in-domain"}
FIELDS = ("user_input", "response", "retrieved_contexts", "reference")


def make_judge(size):
    model = os.getenv("JUDGE_MODEL_LARGE" if size == "large" else "JUDGE_MODEL_SMALL")
    chat = ChatOpenAI(
        model=model,
        base_url=os.getenv("LEHMUS_BASE_URL"),
        api_key=os.getenv("LEHMUS_API_KEY"),
        temperature=0,     # as repeatable as the judge allows
        timeout=300,
        max_retries=3,
    )
    return LangchainLLMWrapper(chat), model


def metric_list():
    return [
        Faithfulness(),                      # generator: answer supported by the chunks?
        LLMContextRecall(),                  # retriever: chunks contain the reference's claims?
        LLMContextPrecisionWithReference(),  # retriever: relevant chunks ranked high?
        FactualCorrectness(mode="f1"),       # end to end: answer matches the reference?
    ]


def load_done(path):
    done = {}
    if path.exists():
        for line in path.open(encoding="utf-8"):
            if line.strip():
                rec = json.loads(line)
                scores = [v for k, v in rec.items() if k not in ("id", "type", "judge")]
                if any(v is not None for v in scores):  # all failed -> try again
                    done[rec["id"]] = rec
    return done


def clean(value):
    """NaN (the judge's output could not be parsed) -> None, so it is valid JSON."""
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--judge", choices=["small", "large"], default="large")
    parser.add_argument("--limit", type=int, default=None, help="only the first N questions")
    args = parser.parse_args()

    _, model = make_judge(args.judge)
    out_jsonl = ROOT / "results" / f"ragas_scores_{args.judge}.jsonl"
    done = load_done(out_jsonl)
    samples = [json.loads(l) for l in INPUT.open(encoding="utf-8") if l.strip()]
    samples = [s for s in samples if s["type"] not in SKIP_TYPES]
    if args.limit:
        samples = samples[: args.limit]
    todo = [s for s in samples if s["id"] not in done]
    print(f"Judge: {model} | {len(samples)} questions, {len(done)} already scored, "
          f"{len(todo)} to do")

    run_config = RunConfig(max_workers=4, timeout=300, max_retries=3)
    for s in todo:
        dataset = EvaluationDataset.from_list([{k: s[k] for k in FIELDS}])
        llm, _ = make_judge(args.judge)  # fresh connection per question: avoids
                                         # "Event loop is closed" on Windows
        result = evaluate(dataset, metrics=metric_list(), llm=llm,
                          run_config=run_config, raise_exceptions=False,
                          show_progress=False)
        row = result.to_pandas().iloc[0].to_dict()
        scores = {k: clean(v) for k, v in row.items()
                  if k not in FIELDS and isinstance(v, (int, float))}
        rec = {"id": s["id"], "type": s["type"], "judge": model, **scores}
        if all(v is None for v in scores.values()):
            print(f"{s['id']} [{s['type']}] all metrics failed (connection or timeout); "
                  "run the command again later to retry it")
            continue
        with out_jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        done[s["id"]] = rec
        shown = ", ".join(f"{k} {v:.2f}" if v is not None else f"{k} FAILED"
                          for k, v in scores.items())
        print(f"{s['id']} [{s['type']}] {shown}")

    df = pd.DataFrame([done[s["id"]] for s in samples if s["id"] in done])
    if df.empty:
        print("Nothing scored.")
        return
    metric_cols = [c for c in df.columns if c not in ("id", "type", "judge")]
    by_type = df.groupby("type")[metric_cols].agg(["mean", "count"]).round(2)
    overall = df[metric_cols].agg(["mean", "median", "count"]).round(2)
    print("\nMean per question type (count = questions the judge could score):")
    print(by_type.to_string())
    print("\nOverall:")
    print(overall.to_string())
    failed = df[metric_cols].isna().sum()
    print("\nJudge failures (unparseable output) per metric:", failed.to_dict())

    out_xlsx = ROOT / "results" / f"ragas_scores_{args.judge}.xlsx"
    try:
        with pd.ExcelWriter(out_xlsx) as w:
            df.to_excel(w, sheet_name="Per question", index=False)
            by_type.to_excel(w, sheet_name="Per type")
            overall.to_excel(w, sheet_name="Overall")
        print(f"\nSaved {out_jsonl.name} and {out_xlsx.name}")
    except PermissionError:
        print(f"\n{out_xlsx.name} is open in Excel; close it and run again (no new judge calls).")


if __name__ == "__main__":
    main()
