"""Phase 2: explore the endpoint by hand (about 15 questions, about 30 requests).

Usage (from the project folder):
    python src/explore.py
"""
from endpoint_client import ask, requests_used

# TODO: write about 15 questions of your own, at least two per category.
# Use the document list (Google Sheet) to pick real topics.
QUESTIONS = [
    # (category, question)
    # ("easy factual", "..."),            # a clear fact from one paper
    # ("vague", "..."),                   # unclear wording, like "what is this system about?"
    # ("out of scope", "..."),            # nothing to do with AI engineering
    # ("rare document", "..."),           # a paper from deep in the list
    # ("multi-document", "..."),          # needs two papers combined
    # ("other language", "..."),          # same question, e.g. in Finnish
]

for category, question in QUESTIONS:
    rec = ask(question)
    print("=" * 80)
    print(f"[{category}] {question}")
    print(f"status {rec['status']} | {rec['latency_s']} s | from cache: {rec['from_cache']}")
    body = rec["response"]
    if rec["status"] != 200:
        print("ERROR:", body)
        continue
    print("ANSWER:", body["choices"][0]["message"]["content"])
    for c in body.get("contexts", []):
        print(f"  {c['score']:.3f} | {c['source']} p.{c['page']}")

print(f"\nRequests used so far: {requests_used()} / ~1000")
