
from sqlalchemy import text

from ..db.connection import engine


def read_section(section_id: str) -> dict:
    with engine.connect() as connection:
        row = connection.execute(
            text("""
                SELECT section_id, title, file_path, content
                FROM sections
                WHERE section_id = :section_id
            """),
            {"section_id": section_id}
        ).mappings().first()

    if row is None:
        return {"error": f"Section not found: {section_id}"}

    return dict(row)
