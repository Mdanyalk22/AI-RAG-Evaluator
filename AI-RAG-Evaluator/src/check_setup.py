import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()   # reads your .env file

# ---------- 1. The endpoint (system under test) ----------
endpoint = OpenAI(
    base_url=os.getenv("ENDPOINT_BASE_URL") + "/v1",
    api_key=os.getenv("ENDPOINT_API_KEY"),
)

# TODO 1
response = endpoint.chat.completions.create(
    model="literatureexplorer",
    messages=[{"role": "user", "content": "What is WOLF?"}],
)
print("ENDPOINT:", response.choices[0].message.content)
# The retrieved chunks are not a standard OpenAI field; they are in model_extra
print("Extra fields:", list(response.model_extra.keys()))

# ---------- 2. Lehmus (the judge) ----------
# TODO 2a
judge = OpenAI(
    base_url=os.getenv("LEHMUS_BASE_URL"),
    api_key=os.getenv("LEHMUS_API_KEY"),
)

# TODO 2b
response = judge.chat.completions.create(
    model=os.getenv("JUDGE_MODEL_SMALL"),
    messages=[{"role": "user", "content": "Why are bananas yellow?"}],
)
print("JUDGE:", response.choices[0].message.content)