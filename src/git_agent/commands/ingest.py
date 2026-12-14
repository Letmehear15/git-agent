import typer
from rich.console import Console

from ..ingestion.split_large_chunk import split_large_chunk
from ..ingestion.reader import reader
from ..ingestion.chunk_document import chunk_document
from ..db.repository import save_section

app = typer.Typer()
console = Console()


@app.callback()
def ingest(file_path: str):
    files = reader(file_path)

    total_sections = 0
    total_chunks = 0

    for file in files:
        sections = chunk_document(
            file["file_path"],
            file["content"]
        )

        for section in sections:
            chunks = split_large_chunk(section)

            save_section(section, chunks)

            total_sections += 1
            total_chunks += len(chunks)

            console.print(
                f"[green]Saved:[/green] {section['section_id']}"
            )

    console.print(
        f"\nDone! Sections: {total_sections}, "
        f"Chunks: {total_chunks}"
    )