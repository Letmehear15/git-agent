"""Hybrid search: weighted titles, section-level RRF, and intent preservation."""
import re

from sqlalchemy import text

from ..db.connection import engine
from ..embeddings.client import get_embedding

CANDIDATE_LIMIT = 50
QUESTION_WORDS = set(
    'what which how can could do does did is are was were i my me the a an '
    'to of for in on with and or it this that git please explain difference between'.split()
)


def expand_query(query: str) -> str:
    """Supply the Git term for temporarily preserving work, not discarding it.

    This small domain glossary keeps the original question and adds a concept;
    it never selects a particular book section or alters the returned scores.
    """
    lower = query.lower()
    if re.search(r'\bstash\b|\bdiscard\b|\bdelete\b|\bremove\b', lower):
        return query
    temporary = re.search(r'temporar|shelv|set aside|put aside|park', lower)
    work = re.search(r'chang|work|edit|uncommitted', lower)
    preserve = re.search(r'sav|preserv|shelv|aside|park', lower)
    return query + ' git stash' if temporary and work and preserve else query


def lexical_query(query: str) -> str:
    words = re.findall(r'[\w]+(?:-[\w]+)*', query.lower())
    terms = list(dict.fromkeys(w for w in words if w not in QUESTION_WORDS))
    # Keep AND matching. Broad OR queries promoted incidental word matches in
    # evaluation; semantic retrieval handles questions without lexical matches.
    return ' '.join(terms or words)


SEARCH_SQL = text("""
    WITH documents AS (
        SELECT c.id, c.section_id,
            setweight(to_tsvector('english', s.title), 'A') ||
            setweight(to_tsvector('english', c.content), 'D') AS document
        FROM chunks c JOIN sections s USING (section_id)
    ), semantic_chunks AS (
        SELECT id, section_id, embedding <=> CAST(:embedding AS vector) distance,
            ROW_NUMBER() OVER (PARTITION BY section_id
                ORDER BY embedding <=> CAST(:embedding AS vector), id) section_rank
        FROM chunks WHERE embedding IS NOT NULL
    ), semantic AS (
        SELECT id, section_id,
            ROW_NUMBER() OVER (ORDER BY distance, id) rank
        FROM semantic_chunks WHERE section_rank = 1
        ORDER BY distance, id LIMIT :candidates
    ), lexical_chunks AS (
        SELECT id, section_id,
            ts_rank_cd(document, plainto_tsquery('english', :query), 32) relevance
        FROM documents
        WHERE document @@ plainto_tsquery('english', :query)
    ), lexical_sections AS (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY section_id
            ORDER BY relevance DESC, id) section_rank
        FROM lexical_chunks
    ), lexical AS (
        SELECT id, section_id,
            ROW_NUMBER() OVER (ORDER BY relevance DESC, id) rank
        FROM lexical_sections WHERE section_rank = 1
        ORDER BY relevance DESC, id LIMIT :candidates
    ), fused AS (
        SELECT COALESCE(s.section_id, l.section_id) section_id,
            COALESCE(s.id, l.id) id, s.rank semantic_rank, l.rank lexical_rank,
            COALESCE(1.0 / (60 + s.rank), 0) +
            COALESCE(1.0 / (60 + l.rank), 0) score
        FROM semantic s FULL JOIN lexical l USING (section_id)
    )
    SELECT c.id chunk_id, c.section_id, c.chunk_index, s.title, c.content,
        f.score, f.semantic_rank, f.lexical_rank
    FROM fused f JOIN chunks c ON c.id = f.id
    JOIN sections s ON s.section_id = c.section_id
    ORDER BY f.score DESC, c.id LIMIT 5
""")




def search_book(query: str) -> list[dict]:
    if not isinstance(query, str):
        raise ValueError('Search query must be a string')
    if not query.strip():
        return []
    if len(query) > 2000:
        raise ValueError('Search query must be at most 2000 characters')
    query = expand_query(query.strip())
    embedding = get_embedding(query, is_query=True)
    vector = '[' + ','.join(str(x) for x in embedding) + ']'
    with engine.connect() as connection:
        rows = connection.execute(SEARCH_SQL, {
            'query': lexical_query(query), 'embedding': vector,
            'candidates': CANDIDATE_LIMIT,
        }).mappings().all()
    return [{**dict(row), 'score': float(row['score'])} for row in rows]
