from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.models import Base

if settings.database_url.startswith("sqlite"):
    kwargs = {"connect_args": {"check_same_thread": False}}
    if settings.database_url in {"sqlite://", "sqlite:///:memory:"}:
        kwargs["poolclass"] = StaticPool
    engine = create_engine(settings.database_url, **kwargs)
else:
    engine = create_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    from app.seed import ensure_sample_flow, seed_if_empty

    db = SessionLocal()
    try:
        seed_if_empty(db)
        ensure_sample_flow(db)
    finally:
        db.close()
