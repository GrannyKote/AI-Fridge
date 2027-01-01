"""Freeze document sets and record separate participant decisions. No backfill."""
from alembic import op
import sqlalchemy as sa
from app.config import settings

revision = "0057"
down_revision = "0056"


def upgrade():
    schema = settings.db_schema
    op.create_table(
        "pilot_document_set",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("wave", sa.String(16), nullable=False),
        sa.Column("build", sa.String(80), nullable=False),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("documents", sa.JSON, nullable=False),
        sa.UniqueConstraint("wave", "build", "version", name="uq_pilot_doc_version"),
        schema=schema)
    op.create_table(
        "pilot_decision",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{schema}.user_group.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey(f"{schema}.user.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("bundle_digest", sa.String(64), sa.ForeignKey(f"{schema}.pilot_document_set.digest"),
                  nullable=False),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("""(code = 'privacy' AND decision = 'shown') OR
            (code IN ('participation','research') AND decision IN ('accepted','withdrawn')) OR
            (code IN ('F1','V1','M1','M2','M3') AND decision IN ('accepted','declined','withdrawn'))"""),
        sa.UniqueConstraint("group_id", "code", "decision", name="uq_pilot_decision"),
        schema=schema)
    op.create_index("uq_pilot_first_choice", "pilot_decision", ["group_id", "code"],
                    unique=True, schema=schema, postgresql_where=sa.text("decision <> 'withdrawn'"))
    # Corrections must not overwrite evidence. Deletion remains possible for erasure.
    quoted = op.get_bind().dialect.identifier_preparer.quote_schema(schema)
    op.execute(f"""CREATE FUNCTION {quoted}.pilot_reject_update() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Pilot records cannot be edited'; END $$""")
    for table in ("pilot_document_set", "pilot_decision"):
        op.execute(f"""CREATE TRIGGER pilot_no_edit BEFORE UPDATE ON {quoted}.{table}
            FOR EACH ROW EXECUTE FUNCTION {quoted}.pilot_reject_update()""")


def downgrade():
    schema = settings.db_schema
    if op.get_bind().scalar(sa.select(1).select_from(sa.table("pilot_decision", schema=schema)).limit(1)):
        raise RuntimeError("Сначала сохраните журнал подтверждений: откат с решениями запрещён")
    op.drop_table("pilot_decision", schema=schema)
    op.drop_table("pilot_document_set", schema=schema)
    quoted = op.get_bind().dialect.identifier_preparer.quote_schema(schema)
    op.execute(f"DROP FUNCTION {quoted}.pilot_reject_update()")
