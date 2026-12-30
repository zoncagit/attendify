from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    get_settings().database_url,
    # Hosted databases go to sleep after about five idle minutes and drop their
    # connections. Replacing them in time is cheaper than testing each before use.
    pool_recycle=240,
    # Prepared statements get lost behind the connection poolers that hosts use.
    connect_args={"prepare_threshold": None},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    with SessionLocal() as db:
        if request.method == "GET":
            # Reading needs no transaction, which saves two trips to the database.
            db.connection(execution_options={"isolation_level": "AUTOCOMMIT"})
        yield db
