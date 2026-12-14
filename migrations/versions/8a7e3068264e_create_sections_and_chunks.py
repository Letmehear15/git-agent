"""create sections and chunks

Revision ID: 8a7e3068264e
Revises:
Create Date: 2026-11-17 13:07:04.880454

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8a7e3068264e'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.execute("""
        CREATE TABLE sections (
            section_id TEXT PRIMARY KEY,
            file_path TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            content_hash TEXT NOT NULL
        )
    """)

    op.execute("""
        CREATE TABLE chunks (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            section_id TEXT NOT NULL
                REFERENCES sections(section_id)
                ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            content TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            embedding vector(768),
            UNIQUE (section_id, chunk_index)
        )
    """)

    op.execute("""
        CREATE INDEX chunks_content_search_idx
        ON chunks
        USING GIN (to_tsvector('english', content))
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chunks")
    op.execute("DROP TABLE IF EXISTS sections")
