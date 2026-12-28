
from fastmcp import FastMCP
import os
import sqlite3
import json
from datetime import datetime

# ---------------- CONFIGURATION ----------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(BASE_DIR, "expenses.db")
CATEGORIES_PATH = os.path.join(BASE_DIR, "categories.json")

mcp = FastMCP("ExpenseTracker")


# ---------------- DATABASE INITIALIZATION ----------------

def init_db():
    with sqlite3.connect(DB_PATH) as c:
        c.execute("""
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

init_db()


# ---------------- HELPER FUNCTIONS ----------------

def validate_date(date):
    """Validate date in YYYY-MM-DD format."""
    try:
        datetime.strptime(date, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def add_transaction(date, amount, transaction_type,
                    category, subcategory="", note=""):
    """Common function to insert transactions."""

    if not validate_date(date):
        return {"status": "error", "message": "Invalid date. Use YYYY-MM-DD."}

    try:
        amount = float(amount)
    except (ValueError, TypeError):
        return {"status": "error", "message": "Amount must be numeric."}

    if amount <= 0:
        return {"status": "error", "message": "Amount must be greater than zero."}

    if not category or not category.strip():
        return {"status": "error", "message": "Category is required."}

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute("""
            INSERT INTO transactions
            (date, amount, type, category, subcategory, note)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (date, amount, transaction_type, category, subcategory, note))

        return {
            "status": "success",
            "message": f"{transaction_type.capitalize()} added successfully",
            "id": cur.lastrowid
        }


def edit_transaction(transaction_id, transaction_type,
                     date=None, amount=None, category=None,
                     subcategory=None, note=None):
    """Common function to edit transactions."""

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

        if value is not None:

            if field == "date" and not validate_date(value):
                return {"status": "error", "message": "Invalid date format."}

            if field == "amount":
                try:
                    value = float(value)
                except (ValueError, TypeError):
                    return {"status": "error", "message": "Amount must be numeric."}

                if value <= 0:
                    return {"status": "error", "message": "Amount must be positive."}

            if field == "category" and not value.strip():
                return {"status": "error", "message": "Category cannot be empty."}

            fields.append(f"{field} = ?")
            values.append(value)

    if not fields:
        return {"status": "error", "message": "No fields provided to update."}

    with sqlite3.connect(DB_PATH) as c:

        cur = c.execute(
            "SELECT id FROM transactions WHERE id = ? AND type = ?",
            (transaction_id, transaction_type)
        )

        if not cur.fetchone():
            return {"status": "error", "message": "Transaction not found."}

        values.append(transaction_id)

        c.execute(
            f"UPDATE transactions SET {', '.join(fields)} WHERE id = ?",
            values
        )

    return {
        "status": "success",
        "message": f"{transaction_type.capitalize()} updated successfully",
        "id": transaction_id
    }


def delete_transaction(transaction_id, transaction_type):
    """Common function to delete transactions."""

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute("""
            DELETE FROM transactions
            WHERE id = ? AND type = ?
        """, (transaction_id, transaction_type))

        if cur.rowcount == 0:
            return {"status": "error", "message": "Transaction not found."}

    return {
        "status": "success",
        "message": f"{transaction_type.capitalize()} deleted successfully",
        "id": transaction_id
    }


# ---------------- ADD EXPENSE ----------------

@mcp.tool()
def add_expense(date, amount, category, subcategory="", note=""):
    """Add a new expense."""
    return add_transaction(
        date, amount, "expense", category, subcategory, note
    )


# ---------------- ADD CREDIT ----------------

@mcp.tool()
def add_credit(date, amount, category, subcategory="", note=""):
    """Add income or money received."""
    return add_transaction(
        date, amount, "credit", category, subcategory, note
    )


# ---------------- LIST TRANSACTIONS ----------------

@mcp.tool()
def list_transactions(start_date, end_date, transaction_type=None):
    """List transactions within an inclusive date range.
    Optionally filter by expense or credit.
    """

    if not validate_date(start_date) or not validate_date(end_date):
        return {"status": "error", "message": "Dates must use YYYY-MM-DD."}

    if start_date > end_date:
        return {"status": "error", "message": "Start date cannot be after end date."}

    if transaction_type and transaction_type not in ("expense", "credit"):
        return {"status": "error", "message": "Type must be expense or credit."}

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

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(query, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


# ---------------- SUMMARIZE ----------------

@mcp.tool()
def summarize(start_date, end_date, category=None):
    """Summarize expenses and credits by category within a date range."""

    if not validate_date(start_date) or not validate_date(end_date):
        return {"status": "error", "message": "Dates must use YYYY-MM-DD."}

    if start_date > end_date:
        return {"status": "error", "message": "Invalid date range."}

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

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(query, params)
        cols = [d[0] for d in cur.description]
        category_summary = [
            dict(zip(cols, row)) for row in cur.fetchall()
        ]

        totals = c.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN type = 'credit' THEN amount ELSE 0 END), 0)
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


# ---------------- EDIT EXPENSE ----------------

@mcp.tool()
def edit_expense(expense_id, date=None, amount=None,
                 category=None, subcategory=None, note=None):
    """Edit an existing expense."""
    return edit_transaction(
        expense_id, "expense", date, amount,
        category, subcategory, note
    )


# ---------------- EDIT CREDIT ----------------

@mcp.tool()
def edit_credit(credit_id, date=None, amount=None,
                category=None, subcategory=None, note=None):
    """Edit an existing credit."""
    return edit_transaction(
        credit_id, "credit", date, amount,
        category, subcategory, note
    )


# ---------------- DELETE EXPENSE ----------------

@mcp.tool()
def delete_expense(expense_id):
    """Delete an expense using its ID."""
    return delete_transaction(expense_id, "expense")


# ---------------- DELETE CREDIT ----------------

@mcp.tool()
def delete_credit(credit_id):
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

    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return f.read()


# ---------------- RUN SERVER ----------------

if __name__ == "__main__":
    mcp.run(transport="http",host="0.0.0.0",port=8000)
