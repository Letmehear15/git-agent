from ..git_agent.ingestion.chunk_document import chunk_document

content = """
[[_first]]
=== First Section
Hello world!

[[_second]]
=== Second Section
Goodbye world!

=== Third Section
Final text.
"""

chunks = chunk_document("test.asc", content)

for chunk in chunks:
    print(chunk["section_id"], "->", chunk["title"])