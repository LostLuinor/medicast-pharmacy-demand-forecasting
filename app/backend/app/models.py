"""MediCast database tables. See docs/database-design.md."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

STORE_TYPES = ("chain", "independent", "govt_generic", "hospital")
EMPLOYEE_ROLES = ("store_manager", "pharmacist", "assistant", "admin", "area_manager")
USER_ROLES = ("admin", "area_manager", "store_manager", "pharmacist", "viewer")
GENDERS = ("female", "male", "other")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Organisation(TimestampMixin, Base):
    __tablename__ = "organisation"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    hq_address: Mapped[str | None] = mapped_column(String(255))
    hq_city: Mapped[str | None] = mapped_column(String(80))
    hq_state: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    website: Mapped[str | None] = mapped_column(String(255))

    stores: Mapped[list["Store"]] = relationship(back_populates="organisation")


class Store(TimestampMixin, Base):
    __tablename__ = "store"
    __table_args__ = (
        CheckConstraint(_in("store_type", STORE_TYPES), name="store_type"),
        CheckConstraint("catchment_population >= 0", name="catchment_population"),
        CheckConstraint("lead_time_days >= 0", name="lead_time_days"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(
        ForeignKey("organisation.id", ondelete="RESTRICT"), index=True
    )
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    store_type: Mapped[str] = mapped_column(String(20))
    region: Mapped[str] = mapped_column(String(40), index=True)
    address_line: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(80))
    pincode: Mapped[str | None] = mapped_column(String(6))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    phone: Mapped[str | None] = mapped_column(String(20))
    catchment_population: Mapped[int | None] = mapped_column(Integer)
    lead_time_days: Mapped[int | None] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")

    organisation: Mapped[Organisation] = relationship(back_populates="stores")
    inventory: Mapped[list["Inventory"]] = relationship(back_populates="store")
    employees: Mapped[list["Employee"]] = relationship(back_populates="store")


class Drug(TimestampMixin, Base):
    __tablename__ = "drug"
    __table_args__ = (
        CheckConstraint("shelf_life_weeks > 0", name="shelf_life_weeks"),
        CheckConstraint("list_price_inr >= 0", name="list_price_inr"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(60), index=True)
    launch_date: Mapped[date | None] = mapped_column(Date)
    shelf_life_weeks: Mapped[int | None] = mapped_column(SmallInteger)
    list_price_inr: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")

    inventory: Mapped[list["Inventory"]] = relationship(back_populates="drug")


class Inventory(Base):
    """Current stock of one drug at one store. One row per stocked store-drug pair."""

    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("store_id", "drug_id"),
        CheckConstraint("current_stock >= 0", name="current_stock"),
        CheckConstraint("reorder_level >= 0", name="reorder_level"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("store.id", ondelete="CASCADE"))
    drug_id: Mapped[int] = mapped_column(
        ForeignKey("drug.id", ondelete="RESTRICT"), index=True
    )
    current_stock: Mapped[int] = mapped_column(Integer, server_default="0")
    reorder_level: Mapped[int] = mapped_column(Integer, server_default="0")
    first_stocked_on: Mapped[date | None] = mapped_column(Date)
    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    store: Mapped[Store] = relationship(back_populates="inventory")
    drug: Mapped[Drug] = relationship(back_populates="inventory")


class DailySales(Base):
    """Daily sales history from the dataset (training data, load-only)."""

    __tablename__ = "daily_sales"
    __table_args__ = (
        ForeignKeyConstraint(
            ["store_id", "drug_id"],
            ["inventory.store_id", "inventory.drug_id"],
            name="fk_daily_sales_store_drug_inventory",
            ondelete="CASCADE",
        ),
        CheckConstraint("units_sold >= 0", name="units_sold"),
        CheckConstraint("closing_stock >= 0", name="closing_stock"),
        CheckConstraint("unit_price >= 0", name="unit_price"),
        # Stored in date order (seed loads it so; migration 0004), so a 24 kB BRIN index can skip whole block ranges.
        Index("ix_daily_sales_sale_date_brin", "sale_date", postgresql_using="brin"),
        Index("ix_daily_sales_drug_id_sale_date", "drug_id", "sale_date"),
    )

    store_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    drug_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    sale_date: Mapped[date] = mapped_column(Date, primary_key=True)
    units_sold: Mapped[int] = mapped_column(Integer)
    closing_stock: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    promo_flag: Mapped[bool] = mapped_column(Boolean)
    is_open: Mapped[bool] = mapped_column(Boolean)


class Employee(TimestampMixin, Base):
    __tablename__ = "employee"
    __table_args__ = (CheckConstraint(_in("role", EMPLOYEE_ROLES), name="role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(
        ForeignKey("organisation.id", ondelete="RESTRICT"), index=True
    )
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("store.id", ondelete="SET NULL"), index=True
    )  # NULL = head office
    employee_code: Mapped[str] = mapped_column(String(12), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    hired_on: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")

    store: Mapped[Store | None] = relationship(back_populates="employees")
    user: Mapped["AppUser | None"] = relationship(back_populates="employee")


class AppUser(TimestampMixin, Base):
    __tablename__ = "app_user"
    __table_args__ = (CheckConstraint(_in("role", USER_ROLES), name="role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employee.id", ondelete="SET NULL"), unique=True
    )
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    # True = every store (head office). Otherwise only the stores listed in user_store_access.
    all_stores: Mapped[bool] = mapped_column(Boolean, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    employee: Mapped[Employee | None] = relationship(back_populates="user")


class UserStoreAccess(Base):
    """A store one login may see. Not needed when app_user.all_stores is true."""

    __tablename__ = "user_store_access"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    store_id: Mapped[int] = mapped_column(
        ForeignKey("store.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AuthSession(Base):
    """A signed-in browser. Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "auth_session"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StockAdjustment(Base):
    """Audit trail of manual stock counts."""

    __tablename__ = "stock_adjustment"
    __table_args__ = (
        CheckConstraint("old_count >= 0", name="old_count"),
        CheckConstraint("new_count >= 0", name="new_count"),
        Index("ix_stock_adjustment_inventory_id_created_at", "inventory_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    inventory_id: Mapped[int] = mapped_column(ForeignKey("inventory.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    old_count: Mapped[int] = mapped_column(Integer)
    new_count: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Customer(TimestampMixin, Base):
    __tablename__ = "customer"
    __table_args__ = (
        CheckConstraint(f"gender IS NULL OR {_in('gender', GENDERS)}", name="gender"),
        CheckConstraint("birth_year BETWEEN 1900 AND 2026", name="birth_year"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(
        ForeignKey("organisation.id", ondelete="RESTRICT"), index=True
    )
    customer_code: Mapped[str] = mapped_column(String(12), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    gender: Mapped[str | None] = mapped_column(String(10))
    birth_year: Mapped[int | None] = mapped_column(SmallInteger)
    city: Mapped[str | None] = mapped_column(String(80))
    home_store_id: Mapped[int | None] = mapped_column(
        ForeignKey("store.id", ondelete="SET NULL"), index=True
    )
    registered_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())


class ForecastRun(Base):
    """One loaded forecast release (Forecasting/outputs/release). Only one is active: the one the app serves."""

    __tablename__ = "forecast_run"
    __table_args__ = (
        CheckConstraint("window_end >= window_start", name="window"),
        Index("uq_forecast_run_active", "is_active", unique=True, postgresql_where="is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model: Mapped[str] = mapped_column(String(60))
    about: Mapped[str | None] = mapped_column(String(255))
    window_start: Mapped[date] = mapped_column(Date)
    window_end: Mapped[date] = mapped_column(Date)
    trained_through: Mapped[date] = mapped_column(Date)
    rows: Mapped[int] = mapped_column(Integer)
    model_card: Mapped[dict] = mapped_column(JSONB)
    file_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="false")
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DemandForecast(Base):
    """Daily forecast for one store and drug: the point forecast (scored by WAPE), its 80% range, expected units
    (a mean forecast, for totals and reorders) and a "don't trust" flag with its reason."""

    __tablename__ = "demand_forecast"
    __table_args__ = (
        CheckConstraint("forecast >= 0 AND expected >= 0", name="non_negative"),
        CheckConstraint("low >= 0 AND high >= low", name="bounds"),
        Index("ix_demand_forecast_run_id_drug_id_forecast_date", "run_id", "drug_id", "forecast_date"),
    )

    run_id: Mapped[int] = mapped_column(ForeignKey("forecast_run.id", ondelete="CASCADE"), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("store.id", ondelete="CASCADE"), primary_key=True)
    drug_id: Mapped[int] = mapped_column(ForeignKey("drug.id", ondelete="CASCADE"), primary_key=True)
    forecast_date: Mapped[date] = mapped_column(Date, primary_key=True)
    forecast: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    low: Mapped[int] = mapped_column(Integer)
    high: Mapped[int] = mapped_column(Integer)
    expected: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    dont_trust: Mapped[bool] = mapped_column(Boolean, server_default="false")
    reason: Mapped[str | None] = mapped_column(String(80))
