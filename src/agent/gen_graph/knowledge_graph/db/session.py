import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

# Supabase's pooler closes idle connections, so pooled connections can go
# stale during the long LLM calls between retrievals. pool_pre_ping discards
# dead connections on checkout, and pool_recycle retires them before the
# pooler's idle timeout.
_connect_args = {}
if DATABASE_URL and "pooler.supabase.com" in DATABASE_URL:
    # Transaction-mode pooling (port 6543) does not support prepared statements.
    _connect_args["prepare_threshold"] = None

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=180,
    connect_args=_connect_args,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
