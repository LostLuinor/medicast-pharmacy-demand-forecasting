"""daily_sales stored in date order; BRIN index on sale_date replaces the B-tree

Sales arrive one day after another, so the table is kept in date order (scripts/seed.py loads it that way;
this migration reorders a database seeded before). In date order each 1 MB block range holds only a few
days, so a BRIN index (a min/max date per block range, about 24 kB) can skip everything outside a date
window. It matches the 26 MB B-tree on the queries we run and is 1,000x smaller, and the B-tree misled
the planner on store + period queries, so the B-tree is dropped. Evidence before and after: docs/query-plans.md (scripts/explain_indexes.py).

Revision ID: 0004
Revises: 0003
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # One-off rewrite (about a minute on 3.9M rows; locks the table meanwhile). New rows are appended in date
    # order, so it never has to run again.
    op.execute("CLUSTER daily_sales USING ix_daily_sales_sale_date")
    op.execute("CREATE INDEX ix_daily_sales_sale_date_brin ON daily_sales USING brin (sale_date)")
    op.execute("DROP INDEX ix_daily_sales_sale_date")
    op.execute("ANALYZE daily_sales")


def downgrade() -> None:
    op.execute("CREATE INDEX ix_daily_sales_sale_date ON daily_sales (sale_date)")
    op.execute("DROP INDEX ix_daily_sales_sale_date_brin")
