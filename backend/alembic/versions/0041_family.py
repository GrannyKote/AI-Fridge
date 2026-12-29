"""Роли, разовые приглашения, участники меню и ответственный за закупку."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0041"
down_revision = "0040"
S = settings.db_schema


def group_id(primary=True):
    return sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id"),
                     nullable=False, primary_key=primary)


def user_id(name="user_id", primary=False, nullable=False):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{S}.user.id"),
                     nullable=nullable, primary_key=primary)


def upgrade():
    op.create_table("family_owner", group_id(), user_id(), schema=S)
    op.create_table(
        "family_profile", group_id(), user_id(primary=True),
        sa.Column("preferences", sa.JSON, nullable=False),
        sa.Column("exclusions", sa.JSON, nullable=False),
        sa.Column("allergens", sa.JSON, nullable=False),
        schema=S,
    )
    op.create_table(
        "family_invitation",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        group_id(primary=False), user_id("created_by"),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        user_id("accepted_by", nullable=True),
        schema=S,
    )
    op.create_index("ix_family_invitation_group_id", "family_invitation", ["group_id"], schema=S)
    op.create_table(
        "purchase_assignee",
        sa.Column("group_id", sa.Integer, primary_key=True),
        sa.Column("purchase_id", sa.Integer, primary_key=True),
        user_id(),
        sa.ForeignKeyConstraint(
            ["purchase_id", "group_id"],
            [f"{S}.user_group_purchase.id", f"{S}.user_group_purchase.id_user_group"],
            ondelete="CASCADE",
        ),
        schema=S,
    )


def downgrade():
    for name in ("purchase_assignee", "family_invitation", "family_profile", "family_owner"):
        table = sa.table(name, sa.column("group_id"), schema=S)
        if op.get_bind().scalar(sa.select(table.c.group_id).limit(1)) is not None:
            raise RuntimeError("Откат 0041 удалит семейные данные")
        op.drop_table(name, schema=S)
