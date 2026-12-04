"""Phase 4a: send every test-set question to the endpoint and save the results.

Usage (from the project folder; no VPN needed):
    python src/run_testset.py              # all questions
    python src/run_testset.py --limit 3    # first 3 only, as a dry run

Reads:   data/testset.csv
Writes:  results/endpoint_results.xlsx  one row per question, formatted table to read
         results/ragas_input.jsonl      one line per question, input for Ragas
Every raw response is also cached in data/raw_responses.jsonl (endpoint_client),
so running this again costs no extra requests.
"""
import argparse
import json
import re
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

from endpoint_client import ask, requests_used

ROOT = Path(__file__).resolve().parent.parent
TESTSET = ROOT / "data" / "testset.csv"
OUT_DIR = ROOT / "results"
REQUIRED = {"id", "question", "type", "reference_answer", "source_document", "page"}


def load_testset(path):
    """Read the CSV whether Excel saved it with commas or semicolons."""
    df = None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            df = pd.read_csv(path, sep=None, engine="python", encoding=encoding, dtype=str)
            break
        except UnicodeDecodeError:
            continue
    if df is None:
        raise SystemExit(f"Could not read {path}. Save it as 'CSV UTF-8' in Excel.")
    df = df.fillna("")
    df.columns = [c.strip().lower() for c in df.columns]
    missing = REQUIRED - set(df.columns)
    if missing:
        raise SystemExit(f"{path.name} is missing columns: {sorted(missing)}")
    return df[df["question"].str.strip() != ""].reset_index(drop=True)


def norm(text):
    """Lowercase letters and digits only, so 'ReAct: Synergizing' matches 'react synergizing'."""
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def expected_docs(cell):
    """'Title A | Title B (note)' -> ['Title A', 'Title B']"""
    cell = re.sub(r"\(.*?\)", "", cell)
    return [d.strip() for d in cell.split("|") if d.strip()]


def is_from(title, source):
    """Is this retrieved chunk (file name) from the paper with this title?"""
    key = norm(title)[:30]
    return bool(key) and key in norm(source)


def check_retrieval(row, contexts):
    """Did the endpoint retrieve the expected paper(s), and the expected page?"""
    docs = expected_docs(row["source_document"])
    if not docs:  # out-of-scope questions have no source paper
        return {"docs_found": "", "first_relevant_rank": "", "page_hit": ""}
    found = [any(is_from(d, c.get("source", "")) for c in contexts) for d in docs]
    ranks = [i + 1 for i, c in enumerate(contexts)
             if any(is_from(d, c.get("source", "")) for d in docs)]
    pages = {p.strip() for p in str(row["page"]).split("|") if p.strip()}
    page_hit = ""
    if pages:
        page_hit = "yes" if any(
            str(c.get("page")) in pages and any(is_from(d, c.get("source", "")) for d in docs)
            for c in contexts) else "no"
    return {
        "docs_found": f"{sum(found)}/{len(docs)}",
        "first_relevant_rank": ranks[0] if ranks else "none",
        "page_hit": page_hit,
    }


WIDTHS = {"id": 6, "type": 18, "question": 45, "status": 7, "latency_s": 9,
          "from_cache": 10, "answer": 60, "n_contexts": 9, "expected_docs": 35,
          "expected_page": 9, "docs_found": 10, "first_relevant_rank": 10,
          "page_hit": 8, "retrieved": 75}
GOOD, BAD, PART = (PatternFill("solid", fgColor=c) for c in ("C6EFCE", "FFC7CE", "FFEB9C"))


def write_xlsx(df, path):
    """Save results as a readable Excel table: wrapped text, filters, colours."""
    df.to_excel(path, index=False, sheet_name="Results")
    from openpyxl import load_workbook
    wb = load_workbook(path)
    ws = wb["Results"]
    cols = {cell.value: cell.column_letter for cell in ws[1]}
    for name, letter in cols.items():
        ws.column_dimensions[letter].width = WIDTHS.get(name, 12)
    for row in ws.iter_rows():
        for cell in row:
            cell.font = Font(name="Arial", size=10, bold=cell.row == 1,
                             color="FFFFFF" if cell.row == 1 else "000000")
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if cell.row == 1:
                cell.fill = PatternFill("solid", fgColor="1F3864")
    for r in range(2, ws.max_row + 1):
        found = ws[f"{cols['docs_found']}{r}"]
        if found.value:
            a, b = str(found.value).split("/")
            found.fill = GOOD if a == b else BAD if a == "0" else PART
        status = ws[f"{cols['status']}{r}"]
        status.fill = GOOD if str(status.value) == "200" else BAD
        hit = ws[f"{cols['page_hit']}{r}"]
        if hit.value in ("yes", "no"):
            hit.fill = GOOD if hit.value == "yes" else BAD
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, default=None, help="only the first N questions")
    args = parser.parse_args()

    testset = load_testset(TESTSET)
    if args.limit:
        testset = testset.head(args.limit)
    OUT_DIR.mkdir(exist_ok=True)
    print(f"{len(testset)} questions | requests used before: {requests_used()}")

    rows, ragas_lines = [], []
    for _, row in testset.iterrows():
        rec = ask(row["question"])  # one at a time: well within the 2-3 parallel limit
        body = rec["response"]
        ok = rec["status"] == 200 and "choices" in body
        answer = body["choices"][0]["message"]["content"] if ok else ""
        contexts = body.get("contexts", []) if ok else []

        result = {
            "id": row["id"], "type": row["type"], "question": row["question"],
            "status": rec["status"], "latency_s": rec["latency_s"],
            "from_cache": rec["from_cache"], "answer": answer,
            "n_contexts": len(contexts),
            "expected_docs": row["source_document"], "expected_page": row["page"],
            **check_retrieval(row, contexts),
            "retrieved": "\n".join(
                f"{c.get('source', '?')} p.{c.get('page', '?')} ({c.get('score', 0):.3f})"
                for c in contexts),
        }
        rows.append(result)
        print(f"{row['id']:>4} [{row['type']}] status {rec['status']} "
              f"{rec['latency_s']} s | docs found {result['docs_found'] or '-'}")

        if ok:
            ragas_lines.append({
                "id": row["id"], "type": row["type"],
                "user_input": row["question"],
                "response": answer,
                "retrieved_contexts": [c.get("text", "") for c in contexts],
                "reference": row["reference_answer"],
            })

    results = pd.DataFrame(rows)
    with (OUT_DIR / "ragas_input.jsonl").open("w", encoding="utf-8") as f:
        for line in ragas_lines:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    xlsx = OUT_DIR / "endpoint_results.xlsx"
    try:
        write_xlsx(results, xlsx)
    except PermissionError:  # the file is open in Excel
        xlsx = OUT_DIR / "endpoint_results_new.xlsx"
        write_xlsx(results, xlsx)
        print("endpoint_results.xlsx is open in Excel; saved endpoint_results_new.xlsx instead")

    # quick overview per question type
    with_doc = results[results["docs_found"] != ""].copy()
    with_doc["all_found"] = with_doc["docs_found"].apply(
        lambda s: s.split("/")[0] == s.split("/")[1])
    print("\nRetrieval of the expected paper(s), per type:")
    print(with_doc.groupby("type")["all_found"].agg(n="count", found="sum").to_string())
    print(f"\nLatency: median {results['latency_s'].median():.2f} s, "
          f"max {results['latency_s'].max():.2f} s (cached rows show their original latency)")
    print(f"Errors (status not 200): {(results['status'] != 200).sum()}")
    print(f"Requests used so far: {requests_used()} / ~1000")
    print(f"Saved: {xlsx} and {OUT_DIR / 'ragas_input.jsonl'}")


if __name__ == "__main__":
    main()
