"""store access, login sessions, stock audit, sales rollups

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _set_role_checks(user_roles: str, employee_roles: str) -> None:
    op.drop_constraint(op.f("ck_app_user_role"), "app_user", type_="check")
    op.create_check_constraint(op.f("ck_app_user_role"), "app_user", f"role IN ({user_roles})")
    op.drop_constraint(op.f("ck_employee_role"), "employee", type_="check")
    op.create_check_constraint(op.f("ck_employee_role"), "employee", f"role IN ({employee_roles})")


def upgrade() -> None:
    # ---- who may see which stores ----
    op.add_column(
        "app_user", sa.Column("all_stores", sa.Boolean(), server_default="false", nullable=False)
    )
    _set_role_checks(
        "'admin', 'area_manager', 'store_manager', 'pharmacist', 'viewer'",
        "'store_manager', 'pharmacist', 'assistant', 'admin', 'area_manager'",
    )
    op.create_table(
        "user_store_access",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"],
            name=op.f("fk_user_store_access_user_id_app_user"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"], ["store.id"],
            name=op.f("fk_user_store_access_store_id_store"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "store_id", name=op.f("pk_user_store_access")),
    )
    op.create_index(op.f("ix_user_store_access_store_id"), "user_store_access", ["store_id"])

    # Existing logins keep working: admins and viewers see everything, store staff see their own store.
    op.execute("UPDATE app_user SET all_stores = true WHERE role IN ('admin', 'viewer')")
    op.execute(
        """
        INSERT INTO user_store_access (user_id, store_id)
        SELECT u.id, e.store_id FROM app_user u
        JOIN employee e ON e.id = u.employee_id
        WHERE e.store_id IS NOT NULL AND NOT u.all_stores
        """
    )

    # ---- login sessions ----
    op.create_table(
        "auth_session",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"],
            name=op.f("fk_auth_session_user_id_app_user"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_auth_session")),
    )
    op.create_index(op.f("ix_auth_session_user_id"), "auth_session", ["user_id"])

    # ---- stock count audit trail ----
    op.create_table(
        "stock_adjustment",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("inventory_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("old_count", sa.Integer(), nullable=False),
        sa.Column("new_count", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("old_count >= 0", name=op.f("ck_stock_adjustment_old_count")),
        sa.CheckConstraint("new_count >= 0", name=op.f("ck_stock_adjustment_new_count")),
        sa.ForeignKeyConstraint(
            ["inventory_id"], ["inventory.id"],
            name=op.f("fk_stock_adjustment_inventory_id_inventory"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"],
            name=op.f("fk_stock_adjustment_user_id_app_user"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_adjustment")),
    )
    op.create_index(
        "ix_stock_adjustment_inventory_id_created_at", "stock_adjustment", ["inventory_id", "created_at"]
    )

    # ---- customer registration date (so customers can be filtered by date) ----
    op.add_column(
        "customer",
        sa.Column("registered_on", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False),
    )
    # Rows that already exist are synthetic seed customers: spread them over the sales history.
    op.execute(
        """
        UPDATE customer
        SET registered_on = DATE '2023-12-04' + (('x' || substr(md5(customer_code), 1, 7))::bit(28)::int % 728)
        """
    )

    # ---- rollups (sales history is load-only; scripts.seed refreshes these) ----
    op.execute(
        """
        CREATE MATERIALIZED VIEW store_day_sales AS
        SELECT store_id, sale_date,
               sum(units_sold)::integer AS units,
               sum(units_sold * unit_price)::numeric(14, 2) AS value,
               bool_and(is_open) AS is_open
        FROM daily_sales
        GROUP BY store_id, sale_date
        """
    )
    op.execute("CREATE UNIQUE INDEX uq_store_day_sales ON store_day_sales (store_id, sale_date)")
    op.execute("CREATE INDEX ix_store_day_sales_sale_date ON store_day_sales (sale_date)")
    # Days a store was open but had none of a drug to sell.
    op.execute(
        """
        CREATE MATERIALIZED VIEW stockout_day AS
        SELECT store_id, drug_id, sale_date
        FROM (
            SELECT store_id, drug_id, sale_date, units_sold, is_open,
                   lag(closing_stock) OVER (PARTITION BY store_id, drug_id ORDER BY sale_date) AS prev_stock
            FROM daily_sales
        ) d
        WHERE is_open AND units_sold = 0 AND prev_stock = 0
        """
    )
    op.execute("CREATE UNIQUE INDEX uq_stockout_day ON stockout_day (store_id, drug_id, sale_date)")
    op.execute("CREATE INDEX ix_stockout_day_sale_date ON stockout_day (sale_date)")


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW stockout_day")
    op.execute("DROP MATERIALIZED VIEW store_day_sales")
    op.drop_column("customer", "registered_on")
    op.drop_index("ix_stock_adjustment_inventory_id_created_at", table_name="stock_adjustment")
    op.drop_table("stock_adjustment")
    op.drop_index(op.f("ix_auth_session_user_id"), table_name="auth_session")
    op.drop_table("auth_session")
    op.drop_index(op.f("ix_user_store_access_store_id"), table_name="user_store_access")
    op.drop_table("user_store_access")
    # Area managers do not exist in the old role lists.
    op.execute("DELETE FROM app_user WHERE role = 'area_manager'")
    op.execute("DELETE FROM employee WHERE role = 'area_manager'")
    _set_role_checks(
        "'admin', 'store_manager', 'pharmacist', 'viewer'",
        "'store_manager', 'pharmacist', 'assistant', 'admin'",
    )
    op.drop_column("app_user", "all_stores")
