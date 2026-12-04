# AI-RAG-Evaluator

Evaluation of the LiteratureExplorer RAG endpoint (XYZ Inc.): Ragas evaluation of its
answers, plus black-box tests of the API (errors, consistency, coverage, latency).
AI Engineering, Assignment 2.

## Setup

1. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   ```
2. Install the dependencies:
   ```bash
   pip install -r requirements.txt
   ```
   `requirements-lock.txt` lists the exact versions used for the reported results
   (Ragas changes its API between versions).
3. Copy `.env.example` to `.env` and fill in the URLs, API keys and model IDs.
4. Lehmus (judge models) is only reachable from the university network or VPN.
   Only `run_ragas.py` and `check_setup.py` need it.

Check the setup (one question to the endpoint, one to the judge):
```bash
python src/check_setup.py
```

## Run the evaluation

Run from the project folder, in this order:

| Step | Command | Needs VPN | Output |
|---|---|---|---|
| 1. Ask the endpoint every test question | `python src/run_testset.py` | no | `results/endpoint_results.xlsx`, `results/ragas_input.jsonl` |
| 2. Score the answers with Ragas | `python src/run_ragas.py --judge large` | yes | `results/ragas_scores_large.jsonl` / `.xlsx` |
| 3. Test the API as a system | `python src/run_system_tests.py` | no | `results/system_tests.jsonl` / `.xlsx` |

Options:
- `run_testset.py --limit 3`: dry run with the first 3 questions.
- `run_ragas.py --judge small --limit 1`: quick test with the small judge.
- `run_system_tests.py --skip-coverage`: errors and consistency only (about 35 requests).
- `run_system_tests.py --coverage-from-log`: rebuild the coverage result from `results/system_tests.jsonl`
  (0 requests), written to `results/coverage.xlsx`. Papers are matched by their file number.

All three scripts can be stopped and restarted: answers already received or scored are reused.

## Reproduce without calling the endpoint

Every endpoint response is cached in `data/raw_responses.jsonl`. Running
`run_testset.py` again reads from this cache and sends no requests.
`run_ragas.py` skips questions already in `results/ragas_scores_<judge>.jsonl`;
delete that file to score again.

Note: the judge models used (Gemma 4 26B MoE, GPT OSS 120B) are removed from Lehmus
on 11 Dec 2026. To re-run Ragas after that, set `JUDGE_MODEL_SMALL` / `JUDGE_MODEL_LARGE`
in `.env` to the replacements (e.g. Gemma 4 31B). Scores may differ from the reported ones.

## Files

| Path | Contents |
|---|---|
| `src/endpoint_client.py` | calls the endpoint: caching, retries on 429/502, request count |
| `src/check_setup.py` | connection test for the endpoint and Lehmus |
| `src/explore.py` | first manual exploration of the endpoint |
| `src/run_testset.py` | asks all test questions, checks whether the right paper was retrieved |
| `src/run_ragas.py` | Ragas metrics with an LLM judge on Lehmus |
| `src/run_system_tests.py` | error handling, consistency, coverage of all papers, latency |
| `data/testset.csv` | test set: question, type, reference answer, source paper, page |
| `data/documents.csv` | the 183 papers in the collection (from XYZ Inc.'s list) |
| `data/raw_responses.jsonl` | raw endpoint responses of the test-set run |
| `results/endpoint_results.xlsx` | answers, retrieved chunks and retrieval check per question |
| `results/ragas_scores_large.*` | Ragas scores (GPT OSS 120B); `ragas_scores_small.*` is a 1-question test with Gemma |
| `results/system_tests.*` | error handling, consistency, coverage, latency (`.jsonl` = every raw request) |
| `results/coverage.xlsx` | coverage of the 183 papers, corrected matching (177/183 found) |
| `results/judge_check.xlsx` | 10 answers reviewed against their chunks, compared with the judge (8/10 agree) |
| `decisions.md` | evaluation decisions and observations |

Request budget: about 300 of the allowed ~1,000 endpoint requests were used.
