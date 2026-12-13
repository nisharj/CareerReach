from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class SystemSetting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(primary_key=True)
    value_json: Mapped[str]
    updated_at: Mapped[str] = mapped_column(server_default=text("CURRENT_TIMESTAMP"))


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.engine: Engine = create_engine(URL.create("sqlite", database=str(path)))

        @event.listens_for(self.engine, "connect")
        def configure(connection, _record) -> None:
            cursor = connection.cursor()
            try:
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
            finally:
                cursor.close()

        self.sessions = sessionmaker(self.engine)

    @staticmethod
    def migration_config() -> Config:
        config = Config()
        config.set_main_option(
            "script_location",
            str(Path(__file__).with_name("migrations")).replace("%", "%%"),
        )
        return config

    def migrate(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        config = self.migration_config()
        with self.engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    def schema_revision(self) -> str | None:
        with self.engine.connect() as connection:
            revision = MigrationContext.configure(connection).get_current_revision()
            connection.execute(text("SELECT key FROM settings LIMIT 1"))
            connection.execute(text("SELECT id FROM candidate_profile LIMIT 1"))
            connection.execute(text("SELECT id FROM resume_documents LIMIT 1"))
            connection.execute(text("SELECT id FROM candidate_onboarding LIMIT 1"))
            connection.execute(text("SELECT id FROM agent_tasks LIMIT 1"))
            connection.execute(text("SELECT id FROM discovery_tasks LIMIT 1"))
            if revision == ScriptDirectory.from_config(self.migration_config()).get_current_head():
                return revision
        return None

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[Session]:
        with self.sessions.begin() as session:
            if write:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session
