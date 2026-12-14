from sqlalchemy import create_engine

DATABASE_URL = "postgresql+psycopg://git_agent:git_agent@localhost:5433/git_agent"

engine = create_engine(DATABASE_URL)
