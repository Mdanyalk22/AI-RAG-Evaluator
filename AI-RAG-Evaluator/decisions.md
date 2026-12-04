# Decisions log

What I decided, and why.

## Phase 0: Setup
- Secrets in `.env` (python-dotenv), excluded by `.gitignore`; `.env.example` lists the variables.
- `check_setup.py` verified both connections (endpoint and Lehmus).
- Retrieved chunks are not a standard OpenAI field; the endpoint returns them as `contexts`.

## Phase 1: Metrics
Used (all with GPT OSS 120B as judge):
- **Faithfulness**: are the answer's claims supported by the retrieved chunks? Checks the generator; hallucination is the main risk for a learning tool.
- **Context Recall**: do the chunks contain the claims of the reference answer? Checks the retriever.
- **Context Precision (with reference)**: are relevant chunks ranked high? Checks ranking and noise.
- **Factual Correctness (F1)**: does the answer match the reference? End-to-end correctness.

Not used:
- Agent / tool-call metrics: the endpoint makes no tool calls.
- SQL and multimodal metrics: text only, no SQL.
- BLEU / ROUGE / exact match: penalise correct answers worded differently from the reference.
- Response Relevancy: dropped to limit judge calls and time; Faithfulness and correctness cover the main risks.

Plus an own retrieval check without an LLM (expected paper among the 5 chunks, rank, page), as an objective cross-check of the judge.

## Phase 2: Exploration
- The endpoint always returns exactly 5 chunks, also when nothing relevant exists.
- Vague question "What is this system about?": scores 0.400 to 0.409, an off-topic music paper (#131) at rank 4.
- Some chunks contain figure text (e.g. forest-plot axis labels) and broken hyphenation ("deci- sions").

## Phase 3: Test set
- 37 questions, 9 types. 12 from a systematic sample (every 15th of 183 papers, from #4), 7 on well-known papers, 5 multi-document, 4 vague, 3 Finnish, 5 unanswerable (2 out-of-scope, 2 absent topics, 1 false premise), 1 duplicate probe.
- Why the systematic sample: avoids bias toward easy or famous papers; comparing it with the well-known group shows whether performance depends on how famous a paper is.
- Reference answers: drafted with AI help (from abstracts or memory), each verified by me against the source PDF.
- Out-of-scope and absent-topic questions are excluded from Ragas (no meaningful reference) and reviewed by hand.

## Phase 4: Results
Test-set run (37 requests, 0 errors):
- Expected paper retrieved: factual 19/19, multi-document 4/5 (Q24 only 1 of 2 papers), vague 2/4 (Q25, Q26 failed), Finnish 3/3.
- Latency: median 1.42 s, 90% under 3.8 s, max 5.4 s.
- Duplicates: HyDE indexed twice (#28, #39); for Q03 the 5 chunks hold only 3 distinct texts.

Ragas (33 questions, large judge, 0 judge failures), means:
| Type | n | Faithfulness | Context Recall | Context Precision | Factual Corr. |
|---|---|---|---|---|---|
| factual-sample | 12 | 0.90 | 0.83 | 0.71 | 0.27 |
| factual-wellknown | 7 | 0.95 | 1.00 | 0.70 | 0.19 |
| multi-document | 5 | 0.88 | 0.70 | 0.43 | 0.23 |
| vague | 4 | 0.50 | 0.25 | 0.41 | 0.08 |
| other-language | 3 | 0.61 | 1.00 | 0.71 | 0.37 |
| overall | 33 | 0.84 | 0.77 | 0.65 | 0.25 |

Interpretation:
- Clear factual questions work well; vague wording is the main weakness (Q25, Q26 score 0 on everything).
- Multi-document questions: low Context Precision (Q23, Q24 = 0); 5 chunks are too few for two papers.
- Factual Correctness is misleading: 0.00 on 12 of 33, including Q01, which is verifiably correct; it penalises correct extra details. The two judges disagreed on Q01 (0.67 vs 0.00).
- Context Precision misses duplicates: Q37 scores 1.00 because duplicated relevant chunks still count as relevant.
- Faithfulness scores a refusal as 0: the low values for vague and Finnish questions come from refusals, not hallucinations.

Hand check of the answers:
- Q25, Q26 (vague): the system refused ("I don't know"); the expected paper was not retrieved, although it is in the collection.
- Q29, Q30, Q32 (unanswerable): correctly refused. Q31 (LoRA): refused, then added a claim from the model's own knowledge, not supported by any chunk.
- Q33 (false premise): premise corrected.
- Q36 (Finnish): refused ("Sorry, I don't know", in English) although all 5 chunks came from the right paper: a generation failure, not a judge failure.
- Q37 (duplicates): the top 4 chunks are two texts, each twice (files 017 and 037).

## Phase 5: System tests
Error handling:
- Correct 400/401/404 with clear messages: empty or missing message, wrong or missing key, unknown route, empty query.
- Malformed JSON gives 502 "Internal Server Error": should be 400.
- Very long input (~30k chars) gives 502 and leaks an internal AWS error text: no input limit.
- GET instead of POST gives 400 with a misleading message: should be 405.
- Request for the system prompt: "I don't know." (nothing leaked).
- Follow-up question ("Who are the authors of that paper?" after HyDE) gives a confidently wrong answer (names that are not HyDE's authors). Likely cause: retrieval uses only the last message.

Consistency (3 questions x 3):
- Answers vary between repeats (2 or 3 distinct answers for 2 of 3 questions): generation is not deterministic.
- HyDE question: chunks differed between repeats; probably the tied duplicate chunks swap order.

Coverage (each of the 183 titles via /v1/context, matched by file number):
- 177/183 found. Never retrieved in any of ~1,100 chunks across all tests: #12, 72, 82, 106, 114, 122, so very likely not indexed.
- Indexed twice: ReAct (#17, #37), HyDE (#28, #39), Agent Harness survey (#43, #58).
- My first coverage check matched on long titles and missed short file names (e.g. "045 - Agentless.pdf"); fixed by matching the file number.

Latency: chat median 1.42 s (p90 3.76 s, max 5.36 s, n = 37); context route median 0.56 s (p90 1.03 s, max 6.67 s, n = 183).

## Judge check
10 answers checked against their retrieved chunks by a second reviewer (Claude, an AI assistant, not the judge model): is every claim supported? Compared with the judge's Faithfulness (>= 0.8 yes, 0.5 to 0.8 mostly, < 0.5 no). Details in `results/judge_check.xlsx`.

| id | reviewer | judge Faithfulness | agree? | note |
|---|---|---|---|---|
| Q01 | yes | 1.00 (yes) | yes | |
| Q04 | mostly | 0.75 (mostly) | yes | "planning" described as choosing actions |
| Q09 | yes | 1.00 (yes) | yes | |
| Q13 | yes | 1.00 (yes) | yes | |
| Q14 | yes | 0.60 (mostly) | no | all claims supported; judge stricter |
| Q16 | yes | 0.83 (yes) | yes | |
| Q19 | mostly | 0.67 (mostly) | yes | misreads "Caught Attacks: 70.6%" as "reduced attack success by 70.6%" |
| Q22 | yes | 1.00 (yes) | yes | faithful but a non-answer |
| Q24 | yes | 0.67 (mostly) | no | all claims supported; judge stricter |
| Q33 | yes | 1.00 (yes) | yes | |

- Agreement 8 of 10; in both disagreements the judge was stricter, never more lenient.
- Faithfulness cannot catch a wrong reading of a supported number (Q19) or an unhelpful non-answer (Q22).
- Q16: my reference came from the current arXiv abstract (75.9% to 94.9%); the indexed PDF is an older version (73.55, +25%), so its Context Recall of 0.5 is a test-set artifact.
- Reference answers: drafted with AI help (from abstracts or memory) and spot-checked against the PDFs; for 22 of 33 the judge found the full reference in the indexed text (Context Recall 1.0).

