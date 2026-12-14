
from ..utils.get_content_hash import get_content_hash


def split_large_chunk(chunk: dict, max_chars: int = 4000) -> list[dict]:
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")

    content = chunk["content"].strip()

    if not content:
        return []

    if len(content) <= max_chars:
        return [{
            **chunk,
            "content": content,
            "content_hash": get_content_hash(content),
            "chunk_index": 0
        }]

    paragraphs = content.split("\n\n")

    parts = []
    current_part = ""

    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current_part:
                parts.append(current_part)
                current_part = ""

            for i in range(0, len(paragraph), max_chars):
                parts.append(paragraph[i:i + max_chars])

            continue

        separator = "\n\n" if current_part else ""
        candidate = current_part + separator + paragraph

        if len(candidate) <= max_chars:
            current_part = candidate
        else:
            parts.append(current_part)
            current_part = paragraph

    if current_part:
        parts.append(current_part)

    return [
        {
            **chunk,
            "content": part,
            "content_hash": get_content_hash(part),
            "chunk_index": index
        }
        for index, part in enumerate(parts)
    ]
