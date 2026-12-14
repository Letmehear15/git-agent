from sqlalchemy import text
from git_agent.db.connection import engine

with engine.connect() as connection:
    result = connection.execute(text("SELECT 1"))
    print(result.scalar())