"""Neon PostgreSQL connection handling.

- Uses a small thread-safe pool (Neon free tier has connection limits; the
  pooled "-pooler" endpoint runs PgBouncer in transaction mode).
- Every unit of work runs inside ONE atomic transaction via `tx()`.
- `SET LOCAL TIME ZONE` is issued per transaction (startup `options` are not
  supported through Neon's pooler), so NOW()/CURRENT_DATE are in IST.
- Retries the first connection a few times because Neon computes can take a
  second or two to wake up from auto-suspend.
"""
import logging
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg2
import psycopg2.extras
from psycopg2.pool import ThreadedConnectionPool

from .config import settings

log = logging.getLogger("vocalvault.db")
_pool: ThreadedConnectionPool | None = None


class DatabaseNotConfigured(RuntimeError):
    pass


def _dsn() -> str:
    url = settings.DATABASE_URL
    if not url:
        raise DatabaseNotConfigured("DATABASE_URL is empty. Add your Neon connection string to backend/.env")
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def get_pool() -> ThreadedConnectionPool:
    global _pool
    if _pool is None:
        last_err = None
        for attempt in range(5):
            try:
                _pool = ThreadedConnectionPool(1, 5, dsn=_dsn(), connect_timeout=10)
                break
            except psycopg2.OperationalError as e:  # Neon cold start
                last_err = e
                log.warning("DB connect attempt %s failed: %s", attempt + 1, e)
                time.sleep(1.5 * (attempt + 1))
        if _pool is None:
            raise last_err  # type: ignore[misc]
    return _pool


@contextmanager
def tx():
    """Atomic transaction. Commits on success, rolls back on any exception."""
    pool = get_pool()
    conn = pool.getconn()
    broken = False
    try:
        if conn.closed:
            raise psycopg2.InterfaceError("connection closed")
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SET LOCAL TIME ZONE %s", (settings.TIMEZONE,))
            yield cur
        conn.commit()
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        broken = True
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn, close=broken)


SEED_CUSTOMERS = [
    ("Sharma ji", "919800000001", 460),
    ("Gupta ji", "919800000002", 220),
    ("Verma ji", "919800000003", 0),
    ("Ramesh Sharma", "919800000004", 150),
    ("Ramesh Verma", None, 90),
]
SEED_RESTOCK = ["Parle-G Biscuit", "Fortune Oil"]


def init_db() -> None:
    schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with tx() as cur:
        cur.execute(schema)
    if settings.SEED_ON_STARTUP:
        seed()
    log.info("Database ready")


def seed() -> None:
    with tx() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM customers")
        if cur.fetchone()["n"] == 0:
            psycopg2.extras.execute_values(
                cur, "INSERT INTO customers (name, phone, balance) VALUES %s", SEED_CUSTOMERS
            )
            log.info("Seeded %s customers", len(SEED_CUSTOMERS))
        cur.execute("SELECT COUNT(*) AS n FROM restock_items")
        if cur.fetchone()["n"] == 0:
            psycopg2.extras.execute_values(
                cur, "INSERT INTO restock_items (item_name) VALUES %s", [(i,) for i in SEED_RESTOCK]
            )
            log.info("Seeded %s restock items", len(SEED_RESTOCK))
