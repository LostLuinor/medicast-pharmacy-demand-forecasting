"""What each login role may do. Which stores it may see is separate (app_user / user_store_access)."""

STOCK_WRITE = "stock:write"
CUSTOMERS_READ = "customers:read"
CUSTOMERS_WRITE = "customers:write"
STAFF_READ = "staff:read"
USERS_MANAGE = "users:manage"
FORECAST_MANAGE = "forecast:manage"   # choose which loaded forecast run the app serves

_STORE_WORK = frozenset({STOCK_WRITE, CUSTOMERS_READ, CUSTOMERS_WRITE})

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "admin": _STORE_WORK | {STAFF_READ, USERS_MANAGE, FORECAST_MANAGE},
    "area_manager": _STORE_WORK | {STAFF_READ},
    "store_manager": _STORE_WORK | {STAFF_READ},
    "pharmacist": _STORE_WORK,
    "viewer": frozenset(),  # read-only sales and stock
}
