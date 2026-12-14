from ollama import embed
from git_agent.config import EMBEDDING_MODEL

response = embed(
    model=EMBEDDING_MODEL,
    input="How to undo the last Git commit?"
)

vector = response.embeddings[0]

print(f"Vector size: {len(vector)}")
print(f"First 5 numbers: {vector[:5]}")
