from sqlalchemy import text

from .connection import engine
from ..embeddings.client import get_embedding


def save_section(section: dict, chunks: list[dict]) -> None:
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
                    file_path = EXCLUDED.file_path,
                    title = EXCLUDED.title,
                    content = EXCLUDED.content,
                    content_hash = EXCLUDED.content_hash
            """),
            section
        )

        existing_chunks = connection.execute(
            text("""
                SELECT chunk_index, content_hash
                FROM chunks
                WHERE section_id = :section_id
            """),
            {"section_id": section["section_id"]}
        ).fetchall()

        existing_hashes = {
            row.chunk_index: row.content_hash
            for row in existing_chunks
        }

        for chunk in chunks:
            index = chunk["chunk_index"]
            new_hash = chunk["content_hash"]

            if existing_hashes.get(index) == new_hash:
                continue

            embedding = get_embedding(chunk["content"])

            vector = "[" + ",".join(
                str(value) for value in embedding
            ) + "]"

            connection.execute(
                text("""
                    INSERT INTO chunks (
                        section_id, chunk_index, content,
                        content_hash, embedding
                    )
                    VALUES (
                        :section_id, :chunk_index, :content,
                        :content_hash, CAST(:embedding AS vector)
                    )
                    ON CONFLICT (section_id, chunk_index)
                    DO UPDATE SET
                        content = EXCLUDED.content,
                        content_hash = EXCLUDED.content_hash,
                        embedding = EXCLUDED.embedding
                """),
                {
                    **chunk,
                    "embedding": vector
                }
            )

        valid_indices = [chunk["chunk_index"] for chunk in chunks]

        connection.execute(
            text("""
                DELETE FROM chunks
                WHERE section_id = :section_id
                AND NOT (chunk_index = ANY(:valid_indices))
            """),
            {
                "section_id": section["section_id"],
                "valid_indices": valid_indices
            }
        )
