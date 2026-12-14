
from sqlalchemy import text

from git_agent.db.connection import engine
from git_agent.embeddings.client import get_embedding

section_id = "test.asc#git-status"
content = "The git status command shows the current state of the working tree."
content_hash = "test-hash"

embedding = get_embedding(content)

vector = "[" + ",".join(str(value) for value in embedding) + "]"

with engine.begin() as connection:
    connection.execute(
        text("""
            INSERT INTO sections (
                section_id, file_path, title, content, content_hash
            )
            VALUES (
                :section_id, :file_path, :title, :content, :content_hash
            )
            ON CONFLICT (section_id) DO UPDATE SET
                content = EXCLUDED.content,
                content_hash = EXCLUDED.content_hash
        """),
        {
            "section_id": section_id,
            "file_path": "test.asc",
            "title": "Git Status",
            "content": content,
            "content_hash": content_hash,
        },
    )

    connection.execute(
        text("""
            INSERT INTO chunks (
                section_id, chunk_index, content, content_hash, embedding
            )
            VALUES (
                :section_id, :chunk_index, :content,
                :content_hash, CAST(:embedding AS vector)
            )
            ON CONFLICT (section_id, chunk_index) DO UPDATE SET
                content = EXCLUDED.content,
                content_hash = EXCLUDED.content_hash,
                embedding = EXCLUDED.embedding
        """),
        {
            "section_id": section_id,
            "chunk_index": 0,
            "content": content,
            "content_hash": content_hash,
            "embedding": vector,
        },
    )

print(f"Saved section: {section_id}")
print(f"Embedding dimensions: {len(embedding)}")
