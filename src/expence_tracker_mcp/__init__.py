from fastmcp import FastMCP
import json
import os
import sqlite3
import tempfile
from datetime import datetime

# ---------------- CONFIGURATION ----------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Use a writable directory for SQLite.
# You can override this by setting the DB_PATH environment variable.
# NOTE: The system temporary directory is NOT guaranteed to survive
# container restarts or redeployments. Use a persistent database for production.
DEFAULT_DB_DIR = os.path.join(tempfile.gettempdir(), "expence_tracker")
DB_PATH = os.environ.get(
    "DB_PATH",
    os.path.join(DEFAULT_DB_DIR, "expenses.db")
)

CATEGORIES_PATH = os.path.join(BASE_DIR, "categories.json")

# Ensure the database directory exists and is writable.
DB_DIR = os.path.dirname(os.path.abspath(DB_PATH))
os.makedirs(DB_DIR, exist_ok=True)

mcp = FastMCP("ExpenseTracker")


# ---------------- DATABASE CONNECTION ----------------

def get_db_connection():
    """Return a connection to the configured SQLite database."""
    return sqlite3.connect(DB_PATH, timeout=30)


# ---------------- DATABASE INITIALIZATION ----------------

def init_db():
    """Create the transactions table if it does not already exist."""
    with get_db_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                type TEXT NOT NULL CHECK(type IN ('expense', 'credit')),
                category TEXT NOT NULL,
                subcategory TEXT DEFAULT '',
                note TEXT DEFAULT ''
            )
        """)
        conn.commit()


init_db()


# ---------------- HELPER FUNCTIONS ----------------

def validate_date(date):
    """Validate date in YYYY-MM-DD format."""
    try:
        datetime.strptime(date, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def add_transaction(
    date,
    amount,
    transaction_type,
    category,
    subcategory="",
    note=""
):
    """Common function to insert expenses and credits."""

    if not validate_date(date):
        return {
            "status": "error",
            "message": "Invalid date. Use YYYY-MM-DD."
        }

    try:
        amount = float(amount)
    except (ValueError, TypeError):
        return {
            "status": "error",
            "message": "Amount must be numeric."
        }

    if amount <= 0:
        return {
            "status": "error",
            "message": "Amount must be greater than zero."
        }

    if transaction_type not in ("expense", "credit"):
        return {
            "status": "error",
            "message": "Transaction type must be expense or credit."
        }

    if not category or not category.strip():
        return {
            "status": "error",
            "message": "Category is required."
        }

    try:
        with get_db_connection() as conn:
            cursor = conn.execute("""
                INSERT INTO transactions
                (date, amount, type, category, subcategory, note)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                date,
                amount,
                transaction_type,
                category.strip(),
                (subcategory or "").strip(),
                (note or "").strip()
            ))
            transaction_id = cursor.lastrowid
            conn.commit()

        return {
            "status": "success",
            "message": f"{transaction_type.capitalize()} added successfully",
            "id": transaction_id
        }

    except sqlite3.Error as error:
        return {
            "status": "error",
            "message": f"Database error while adding transaction: {error}",
            "database_path": DB_PATH
        }


def edit_transaction(
    transaction_id,
    transaction_type,
    date=None,
    amount=None,
    category=None,
    subcategory=None,
    note=None
):
    """Common function to edit expenses and credits."""

    updates = {
        "date": date,
        "amount": amount,
        "category": category,
        "subcategory": subcategory,
        "note": note
    }

    fields = []
    values = []

    for field, value in updates.items():
        if value is None:
            continue

        if field == "date" and not validate_date(value):
            return {
                "status": "error",
                "message": "Invalid date format. Use YYYY-MM-DD."
            }

        if field == "amount":
            try:
                value = float(value)
            except (ValueError, TypeError):
                return {
                    "status": "error",
                    "message": "Amount must be numeric."
                }

            if value <= 0:
                return {
                    "status": "error",
                    "message": "Amount must be positive."
                }

        if field == "category":
            if not isinstance(value, str) or not value.strip():
                return {
                    "status": "error",
                    "message": "Category cannot be empty."
                }
            value = value.strip()

        if field in ("subcategory", "note"):
            value = value.strip() if isinstance(value, str) else value

        fields.append(f"{field} = ?")
        values.append(value)

    if not fields:
        return {
            "status": "error",
            "message": "No fields provided to update."
        }

    try:
        with get_db_connection() as conn:
            cursor = conn.execute(
                "SELECT id FROM transactions WHERE id = ? AND type = ?",
                (transaction_id, transaction_type)
            )

            if not cursor.fetchone():
                return {
                    "status": "error",
                    "message": "Transaction not found."
                }

            values.extend([transaction_id, transaction_type])

            conn.execute(
                f"""
                UPDATE transactions
                SET {', '.join(fields)}
                WHERE id = ? AND type = ?
                """,
                values
            )
            conn.commit()

        return {
            "status": "success",
            "message": f"{transaction_type.capitalize()} updated successfully",
            "id": transaction_id
        }

    except sqlite3.Error as error:
        return {
            "status": "error",
            "message": f"Database error while updating transaction: {error}"
        }


def delete_transaction(transaction_id, transaction_type):
    """Common function to delete expenses and credits."""

    try:
        with get_db_connection() as conn:
            cursor = conn.execute("""
                DELETE FROM transactions
                WHERE id = ? AND type = ?
            """, (transaction_id, transaction_type))
            conn.commit()

            if cursor.rowcount == 0:
                return {
                    "status": "error",
                    "message": "Transaction not found."
                }

        return {
            "status": "success",
            "message": f"{transaction_type.capitalize()} deleted successfully",
            "id": transaction_id
        }

    except sqlite3.Error as error:
        return {
            "status": "error",
            "message": f"Database error while deleting transaction: {error}"
        }


# ---------------- ADD EXPENSE ----------------

@mcp.tool()
def add_expense(date: str, amount: float, category: str,
                subcategory: str = "", note: str = ""):
    """Add a new expense. Date must use YYYY-MM-DD format."""
    return add_transaction(
        date, amount, "expense", category, subcategory, note
    )


# ---------------- ADD CREDIT ----------------

@mcp.tool()
def add_credit(date: str, amount: float, category: str,
               subcategory: str = "", note: str = ""):
    """Add income or money received. Date must use YYYY-MM-DD format."""
    return add_transaction(
        date, amount, "credit", category, subcategory, note
    )


# ---------------- LIST TRANSACTIONS ----------------

@mcp.tool()
def list_transactions(start_date: str, end_date: str,
                      transaction_type: str = None):
    """List transactions within an inclusive date range.
    Optionally filter by expense or credit.
    Dates must use YYYY-MM-DD format.
    """

    if not validate_date(start_date) or not validate_date(end_date):
        return {
            "status": "error",
            "message": "Dates must use YYYY-MM-DD."
        }

    if start_date > end_date:
        return {
            "status": "error",
            "message": "Start date cannot be after end date."
        }

    if transaction_type and transaction_type not in ("expense", "credit"):
        return {
            "status": "error",
            "message": "Type must be expense or credit."
        }

    query = """
        SELECT id, date, amount, type, category, subcategory, note
        FROM transactions
        WHERE date BETWEEN ? AND ?
    """
    params = [start_date, end_date]

    if transaction_type:
        query += " AND type = ?"
        params.append(transaction_type)

    query += " ORDER BY date DESC, id DESC"

    try:
        with get_db_connection() as conn:
            cursor = conn.execute(query, params)
            columns = [column[0] for column in cursor.description]
            return [
                dict(zip(columns, row))
                for row in cursor.fetchall()
            ]

    except sqlite3.Error as error:
        return {
            "status": "error",
            "message": f"Database error while listing transactions: {error}"
        }


# ---------------- SUMMARIZE ----------------

@mcp.tool()
def summarize(start_date: str, end_date: str, category: str = None):
    """Summarize expenses and credits by category within a date range."""

    if not validate_date(start_date) or not validate_date(end_date):
        return {
            "status": "error",
            "message": "Dates must use YYYY-MM-DD."
        }

    if start_date > end_date:
        return {
            "status": "error",
            "message": "Invalid date range."
        }

    query = """
        SELECT
            type,
            category,
            SUM(amount) AS total_amount
        FROM transactions
        WHERE date BETWEEN ? AND ?
    """
    params = [start_date, end_date]

    if category:
        query += " AND category = ?"
        params.append(category)

    query += " GROUP BY type, category ORDER BY type, category"

    try:
        with get_db_connection() as conn:
            cursor = conn.execute(query, params)
            columns = [column[0] for column in cursor.description]
            category_summary = [
                dict(zip(columns, row))
                for row in cursor.fetchall()
            ]

            totals = conn.execute("""
                SELECT
                    COALESCE(
                        SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END),
                        0
                    ),
                    COALESCE(
                        SUM(CASE WHEN type = 'credit' THEN amount ELSE 0 END),
                        0
                    )
                FROM transactions
                WHERE date BETWEEN ? AND ?
            """, (start_date, end_date)).fetchone()

        total_expenses, total_credits = totals

        return {
            "start_date": start_date,
            "end_date": end_date,
            "category_filter": category,
            "total_expenses": total_expenses,
            "total_credits": total_credits,
            "balance": total_credits - total_expenses,
            "category_summary": category_summary
        }

    except sqlite3.Error as error:
        return {
            "status": "error",
            "message": f"Database error while summarizing transactions: {error}"
        }


# ---------------- EDIT EXPENSE ----------------

@mcp.tool()
def edit_expense(expense_id: int, date: str = None, amount: float = None,
                 category: str = None, subcategory: str = None,
                 note: str = None):
    """Edit an existing expense."""
    return edit_transaction(
        expense_id, "expense", date, amount,
        category, subcategory, note
    )


# ---------------- EDIT CREDIT ----------------

@mcp.tool()
def edit_credit(credit_id: int, date: str = None, amount: float = None,
                category: str = None, subcategory: str = None,
                note: str = None):
    """Edit an existing credit."""
    return edit_transaction(
        credit_id, "credit", date, amount,
        category, subcategory, note
    )


# ---------------- DELETE EXPENSE ----------------

@mcp.tool()
def delete_expense(expense_id: int):
    """Delete an expense using its ID."""
    return delete_transaction(expense_id, "expense")


# ---------------- DELETE CREDIT ----------------

@mcp.tool()
def delete_credit(credit_id: int):
    """Delete a credit using its ID."""
    return delete_transaction(credit_id, "credit")


# ---------------- CATEGORIES RESOURCE ----------------

@mcp.resource("expences://categories", mime_type="application/json")
def categories():
    """Return available expense and income categories."""

    if not os.path.exists(CATEGORIES_PATH):
        return json.dumps({
            "expense": [],
            "income": []
        })

    try:
        with open(CATEGORIES_PATH, "r", encoding="utf-8") as file:
            return file.read()
    except OSError as error:
        return json.dumps({
            "status": "error",
            "message": f"Could not read categories file: {error}"
        })


# ---------------- DATABASE DIAGNOSTICS ----------------

@mcp.tool()
def database_status():
    """Check the configured SQLite database path and write access."""

    try:
        with get_db_connection() as conn:
            conn.execute("SELECT 1")
            count = conn.execute(
                "SELECT COUNT(*) FROM transactions"
            ).fetchone()[0]

        return {
            "status": "success",
            "database_path": DB_PATH,
            "database_exists": os.path.exists(DB_PATH),
            "database_directory_writable": os.access(DB_DIR, os.W_OK),
            "transaction_count": count
        }

    except (sqlite3.Error, OSError) as error:
        return {
            "status": "error",
            "database_path": DB_PATH,
            "database_directory_writable": os.access(DB_DIR, os.W_OK),
            "message": str(error)
        }


# ---------------- RUN SERVER ----------------

def main():
    mcp.run(
        transport="http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000"))
    )


if __name__ == "__main__":
    main()
