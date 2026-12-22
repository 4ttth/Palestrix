"""Upgrading a database made by an older version, on the dialect that is deployed."""

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects import postgresql

from palestrix import migrations
from palestrix.models import GradingScheme, LabTemplate, Submission


def _ddl(model, name):
    return migrations.add_column_ddl(model.__table__, model.__table__.c[name], postgresql.dialect())


def test_defaults_are_valid_postgresql():
    assert _ddl(LabTemplate, "audited") == "ALTER TABLE lab_templates ADD COLUMN audited BOOLEAN DEFAULT FALSE"
    assert _ddl(GradingScheme, "target_percent").endswith("INTEGER DEFAULT 100")
    assert _ddl(Submission, "status").endswith("DEFAULT 'submitted'")
    assert "DEFAULT" not in _ddl(Submission, "turned_in_at")


def test_upgrade_adds_a_missing_boolean_and_fills_old_rows(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE lab_templates (id VARCHAR(32) PRIMARY KEY)"))
        conn.execute(text("INSERT INTO lab_templates VALUES ('old')"))
    assert any("audited" in ddl for ddl in migrations.upgrade(engine))
    with engine.connect() as conn:
        assert conn.execute(text("SELECT audited FROM lab_templates")).scalar() == 0
    assert "audited" in {c["name"] for c in inspect(engine).get_columns("lab_templates")}
    assert migrations.upgrade(engine) == []
    engine.dispose()
