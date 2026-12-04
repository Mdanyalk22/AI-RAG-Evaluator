"""Safe, caching client for the LiteratureExplorer endpoint.

Every response is appended to data/raw_responses.jsonl (a deliverable).
A question that already has a successful (HTTP 200) cached response is
never sent again, so re-running a script costs no extra requests.
"""
import hashlib
import json
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("ENDPOINT_BASE_URL")
HEADERS = {
    "Authorization": f"Bearer {os.getenv('ENDPOINT_API_KEY')}",
    "Content-Type": "application/json",
}
CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "raw_responses.jsonl"
RETRY_STATUSES = (429, 502)  # assignment rule: wait before retrying these


def _make_key(route, payload):
    """Same route + same request body -> same key."""
    text = route + json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _load_cache():
    """Read every cached record; a later record for the same key wins."""
    cache = {}
    if CACHE_FILE.exists():
        with CACHE_FILE.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    record = json.loads(line)
                    cache[record["key"]] = record
    return cache


def call(route, payload, max_attempts=4):
    """POST payload to route, or return the cached 200 response."""
    key = _make_key(route, payload)
    cached = _load_cache().get(key)
    if cached and cached["status"] == 200:
        cached["from_cache"] = True
        return cached

    for attempt in range(1, max_attempts + 1):
        start = time.perf_counter()
        try:
            r = requests.post(BASE_URL + route, headers=HEADERS, json=payload, timeout=120)
            status, text = r.status_code, r.text
        except requests.RequestException as e:  # timeout, no connection, ...
            status, text = None, repr(e)
        latency = time.perf_counter() - start

        if (status in RETRY_STATUSES or status is None) and attempt < max_attempts:
            time.sleep(5 * attempt)  # 5 s, 10 s, 15 s: never retry in a tight loop
            continue
        break

    try:
        body = json.loads(text)
    except (ValueError, TypeError):
        body = {"raw_text": text}

    record = {
        "key": key,
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "route": route,
        "request": payload,
        "status": status,
        "latency_s": round(latency, 3),
        "attempts": attempt,
        "response": body,
    }
    CACHE_FILE.parent.mkdir(exist_ok=True)
    with CACHE_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    record["from_cache"] = False
    return record


def ask(question):
    """Retrieval + generation: /v1/chat/completions."""
    return call("/v1/chat/completions", {"messages": [{"role": "user", "content": question}]})


def retrieve(query):
    """Retrieval only: /v1/context."""
    return call("/v1/context", {"query": query})


def requests_used():
    """How many real requests have been sent so far (budget: about 1,000)."""
    if not CACHE_FILE.exists():
        return 0
    with CACHE_FILE.open(encoding="utf-8") as f:
        return sum(json.loads(line)["attempts"] for line in f if line.strip())
