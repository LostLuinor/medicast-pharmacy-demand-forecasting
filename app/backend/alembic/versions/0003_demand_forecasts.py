"""demand forecasts: one row per loaded model run, one per store x drug x day

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "forecast_run",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("model", sa.String(length=60), nullable=False),
        sa.Column("about", sa.String(length=255), nullable=True),
        sa.Column("window_start", sa.Date(), nullable=False),
        sa.Column("window_end", sa.Date(), nullable=False),
        sa.Column("trained_through", sa.Date(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("model_card", postgresql.JSONB(), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("window_end >= window_start", name=op.f("ck_forecast_run_window")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forecast_run")),
        sa.UniqueConstraint("file_sha256", name=op.f("uq_forecast_run_file_sha256")),
    )
    # at most one run is the one the app serves
    op.create_index("uq_forecast_run_active", "forecast_run", ["is_active"], unique=True,
                    postgresql_where=sa.text("is_active"))

    op.create_table(
        "demand_forecast",
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.SmallInteger(), nullable=False),
        sa.Column("drug_id", sa.SmallInteger(), nullable=False),
        sa.Column("forecast_date", sa.Date(), nullable=False),
        sa.Column("forecast", sa.Numeric(10, 2), nullable=False),
        sa.Column("low", sa.Integer(), nullable=False),
        sa.Column("high", sa.Integer(), nullable=False),
        sa.Column("expected", sa.Numeric(10, 2), nullable=False),
        sa.Column("dont_trust", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("reason", sa.String(length=80), nullable=True),
        sa.CheckConstraint("forecast >= 0 AND expected >= 0", name=op.f("ck_demand_forecast_non_negative")),
        sa.CheckConstraint("low >= 0 AND high >= low", name=op.f("ck_demand_forecast_bounds")),
        sa.ForeignKeyConstraint(["run_id"], ["forecast_run.id"],
                                name=op.f("fk_demand_forecast_run_id_forecast_run"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["store_id"], ["store.id"],
                                name=op.f("fk_demand_forecast_store_id_store"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["drug_id"], ["drug.id"],
                                name=op.f("fk_demand_forecast_drug_id_drug"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("run_id", "store_id", "drug_id", "forecast_date", name=op.f("pk_demand_forecast")),
    )
    op.create_index("ix_demand_forecast_run_id_drug_id_forecast_date", "demand_forecast",
                    ["run_id", "drug_id", "forecast_date"])


def downgrade() -> None:
    op.drop_index("ix_demand_forecast_run_id_drug_id_forecast_date", table_name="demand_forecast")
    op.drop_table("demand_forecast")
    op.drop_index("uq_forecast_run_active", table_name="forecast_run")
    op.drop_table("forecast_run")
