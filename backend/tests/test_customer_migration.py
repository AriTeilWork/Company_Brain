import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine
from models import Customer, SupportGuideRevision


BACKEND = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0044_support_guide_revisions"
REVISION = "0036_customers"

CUSTOMERS = (
    ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
    ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
    ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
)


class CustomerMigrationTests(unittest.TestCase):
    def verify_migration(self, engine) -> None:
        config = Config(str(BACKEND / "alembic.ini"))
        with patch("database.session.get_engine", return_value=engine):
            command.upgrade(config, PREVIOUS_REVISION)
            existing_tables = set(inspect(engine).get_table_names())
            with Session(engine) as session:
                session.add(SupportGuideRevision(
                    guide_id="GUIDE-101",
                    version="1.0",
                    title="Draft guide",
                    status="draft",
                    markdown_body="# Guide",
                    source_path="drafts/guide.md",
                ))
                session.commit()

            command.upgrade(config, REVISION)
            self.assertEqual(set(inspect(engine).get_table_names()), existing_tables | {"customers"})

            with Session(engine) as session:
                session.add_all([
                    Customer(
                        customer_id=customer_id,
                        organisation_name=organisation_name,
                        support_email=support_email,
                        site=site,
                    )
                    for customer_id, organisation_name, support_email, site in CUSTOMERS
                ])
                session.commit()
                rows = session.execute(
                    select(
                        Customer.customer_id,
                        Customer.organisation_name,
                        Customer.support_email,
                        Customer.site,
                    ).order_by(Customer.customer_id)
                ).all()
                self.assertEqual(rows, list(CUSTOMERS))

            table = Customer.__table__
            valid = {
                "customer_id": "CUST-004",
                "organisation_name": "Example organisation",
                "support_email": "it@example.example",
                "site": "Example office",
            }
            with self.assertRaises(IntegrityError), engine.begin() as connection:
                connection.execute(table.insert().values(valid | {"customer_id": "CUST-001"}))

            for field in valid:
                for value in (None, "", "   "):
                    with self.subTest(field=field, value=value), self.assertRaises(IntegrityError):
                        with engine.begin() as connection:
                            connection.execute(table.insert().values(valid | {field: value}))

            with engine.begin() as connection:
                connection.execute(table.insert().values(valid))

            command.downgrade(config, PREVIOUS_REVISION)
            self.assertEqual(set(inspect(engine).get_table_names()), existing_tables)
            with Session(engine) as session:
                guide = session.get(SupportGuideRevision, ("GUIDE-101", "1.0"))
                self.assertEqual(guide.markdown_body, "# Guide")

            command.upgrade(config, REVISION)
            with Session(engine) as session:
                self.assertEqual(session.scalars(select(Customer)).all(), [])

    def test_sqlite_migration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            engine = create_engine(f"sqlite:///{Path(directory) / 'customers.db'}")
            try:
                self.verify_migration(engine)
            finally:
                engine.dispose()

    @unittest.skipUnless(
        os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") == "1",
        "Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test migrations in an isolated PostgreSQL schema.",
    )
    def test_postgresql_migration(self) -> None:
        admin = get_engine()
        self.addCleanup(get_engine.cache_clear)
        self.addCleanup(admin.dispose)
        schema = f"customer_test_{uuid4().hex}"
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))

        engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
        try:
            self.verify_migration(engine)
        finally:
            engine.dispose()
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
