from ollama import embed

from git_agent.config import EMBEDDING_MODEL


def get_embedding(content: str, *, is_query: bool = False) -> list[float]:
    prefix = "search_query: " if is_query else "search_document: "

    response = embed(
        model=EMBEDDING_MODEL,
        input=prefix + content,
    )

    return response.embeddings[0]