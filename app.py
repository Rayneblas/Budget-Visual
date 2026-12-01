import calendar
import math
from datetime import date, datetime

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, url_for

import auth
import db

app = Flask(__name__)
db.init_app(app)    # closes each request's database connection when the request ends
auth.init_app(app)  # login cookies, and sends logged-out visitors to /login

def is_valid_month(month):
    """True if month looks like "2026-11" (a real year and month)."""
    try:
        datetime.strptime(month, "%Y-%m")
        return len(month) == 7
    except ValueError:
        return False


def text_of(value):
    """Turn a form value into trimmed text ("" if it's missing)."""
    return "" if value is None else str(value).strip()


def parse_money(text):
    """Turn text like "1,200.50" or "$900" into a number.

    Returns None if the text isn't a real number.
    """
    try:
        value = float(text.replace("$", "").replace(",", ""))
    except ValueError:
        return None
    # float() also accepts "inf" and "nan", which aren't real amounts
    return value if math.isfinite(value) else None


def validate_budget(data):
    """Check a submitted budget. Returns (errors, spending_limit, planned).

    errors is empty when everything is OK. Otherwise it looks like:
        {"spending_limit": "message",
         "categories": {"2": {"name": "message", "amount": "message"}}}
    where "2" is the row number (counting from 0). The setup page uses the
    same shape for its own checks, so it can show either kind inline.
    """
    errors = {}

    # ----- Spending limit: a number greater than 0 -----
    limit_text = text_of(data.get("spending_limit"))
    limit = parse_money(limit_text)
    if limit_text == "":
        errors["spending_limit"] = "Enter your monthly spending limit."
    elif limit is None:
        errors["spending_limit"] = "Enter a number, like 2000."
    elif limit <= 0:
        errors["spending_limit"] = "Your spending limit must be more than $0."

    # ----- Category rows -----
    rows = data.get("categories")
    if not isinstance(rows, list):
        rows = []

    planned = {}        # the clean result: {"Rent": 900.0, ...}
    row_errors = {}
    names_seen = set()  # lowercase names, to catch "Rent" and "rent"

    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        name = text_of(row.get("name"))
        amount_text = text_of(row.get("amount"))

        # Completely empty rows are ignored
        if name == "" and amount_text == "":
            continue

        problems = {}
        amount = 0  # a named row with no amount is planned as $0
        if amount_text:
            amount = parse_money(amount_text)
            if amount is None:
                problems["amount"] = "Enter a number."
            elif amount < 0:
                problems["amount"] = "Amounts can't be negative."

        if name == "":
            problems["name"] = "Give this category a name."
        elif name.lower() in names_seen:
            problems["name"] = "You already have a category with this name."
        names_seen.add(name.lower())

        if problems:
            row_errors[str(i)] = problems
        else:
            planned[name] = round(amount, 2)

    if row_errors:
        errors["categories"] = row_errors

    return errors, limit, planned


def validate_expected_income(data):
    """Check the optional expected income from the setup form.

    Returns (error, value): empty means None (saved as NULL), otherwise it
    must be a number of $0 or more.
    """
    text = text_of(data.get("expected_income"))
    if text == "":
        return None, None
    value = parse_money(text)
    if value is None:
        return "Enter a number, like 2500, or leave it empty.", None
    if value < 0:
        return "Expected income can't be negative.", None
    return None, round(value, 2)


# ---------- Login, sign up, log out ----------

@app.route("/login", methods=["GET", "POST"])
def login():
    """Log in with email and password."""
    if auth.current_user_id():
        return redirect(url_for("home"))  # already logged in

    # Where to go after logging in: the page they were trying to open,
    # but only if it's a page on this site (see auth.safe_next)
    next_page = auth.safe_next(request.values.get("next", ""))

    email = ""
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not email or not password:
            error = "Enter your email and password."
        else:
            try:
                auth.remember_user(auth.log_in(email, password))
                return redirect(next_page)
            except auth.LoginError as e:
                error = str(e)

    # email is sent back so the field stays filled in after an error
    return render_template("login.html", mode="login", email=email, error=error, next_page=next_page)


@app.route("/signup", methods=["GET", "POST"])
def signup():
    """Create an account with email, password and confirm password."""
    if auth.current_user_id():
        return redirect(url_for("home"))  # already logged in

    email = ""
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        # Check the form here first, then let Supabase create the account
        error = auth.signup_problem(email, password, confirm)
        if error is None:
            try:
                user = auth.sign_up(email, password)
                if user:
                    auth.remember_user(user)  # logged in right after signing up
                    return redirect(url_for("home"))
                # Only if "Confirm email" is still on in Supabase
                flash(f"Check your email: we sent a confirmation link to {email}. "
                      "Click it, then log in.")
                return redirect(url_for("login"))
            except auth.LoginError as e:
                error = str(e)

    return render_template("login.html", mode="signup", email=email, error=error, next_page="")


@app.route("/logout", methods=["POST"])
def logout():
    """Log out. (POST, not GET, so a link on another site can't log you out.)"""
    auth.forget_user()
    flash("You've been logged out.")
    return redirect(url_for("login"))


# ---------- Pages ----------

@app.route("/")
@auth.login_required
def home():
    """Home page: a grid of month cards."""
    return render_template("home.html")


@app.route("/month/<month>")
@auth.login_required
def month_dashboard(month):
    """Dashboard for one month, e.g. /month/2026-11."""
    if not is_valid_month(month):
        abort(404)
    # The template reads the month from here to know which data to load
    return render_template("index.html", month=month, back_url=home_url_for(month),
                           income_sources=INCOME_SOURCES)


def home_url_for(month):
    """The home page showing this month's year, e.g. "2027-03" -> "/?year=2027".

    Used by the "← All months" and Cancel links, so they go back to the
    right year instead of always to this year.
    """
    return f"/?year={month[:4]}"


def month_label_for(month):
    """Turn "2026-12" into "December 2026"."""
    return datetime.strptime(month, "%Y-%m").strftime("%B %Y")


# ---------- Reading budgets from the database ----------

def data_owner_id():
    """Whose budgets to read and save: the logged-in user's id.

    Every query on budgets filters by this, either directly or by using a
    budget id from find_budget() / find_previous_budget(), so each person
    only ever sees and changes their own budgets. All routes that touch
    budgets need @auth.login_required, so this is never None there.
    """
    return auth.current_user_id()


def to_float(value):
    """Postgres returns money columns (numeric) as Decimal. JSON needs a plain number."""
    return float(value)


def no_budget():
    """The reply when a month has no budget."""
    return jsonify({"error": "No budget for this month"}), 404


def find_budget(month):
    """This user's budget row for one month, or None if there isn't one."""
    # The budgets table allows only one row per (user_id, month), so this
    # finds at most one row.
    return db.query(
        "select id, month, spending_limit, expected_income from budgets "
        "where user_id = %s and month = %s",
        (data_owner_id(), month), one=True)


def find_previous_budget(month):
    """The latest budget before this month (usually last month), or None."""
    # "YYYY-MM" text sorts in date order, so month < '2026-12' means "earlier".
    # Newest first, keep only the first row: the closest earlier month.
    # If a month was skipped, this goes back further.
    return db.query(
        "select id, month, spending_limit, expected_income from budgets "
        "where user_id = %s and month < %s "
        "order by month desc limit 1",
        (data_owner_id(), month), one=True)


def planned_categories(budget_id):
    """A budget's categories and planned amounts, in their saved order."""
    # position is the order they were entered in, which decides each
    # category's chart color.
    return db.query(
        "select category, amount from planned_expenses "
        "where budget_id = %s order by position",
        (budget_id,))


def money_or_none(value):
    """Like to_float(), but keeps NULL (None) as None. For optional money columns."""
    return None if value is None else float(value)


def form_data(budget):
    """A budget row in the shape the setup form uses (limit plus a list of rows)."""
    return {
        "spending_limit": to_float(budget["spending_limit"]),
        "expected_income": money_or_none(budget["expected_income"]),
        "categories": [{"name": row["category"], "amount": to_float(row["amount"])}
                       for row in planned_categories(budget["id"])],
    }


def current_and_next_month():
    """Today's month and next month as "YYYY-MM", e.g. ("2026-12", "2027-01")."""
    today = date.today()
    if today.month == 12:
        following = date(today.year + 1, 1, 1)
    else:
        following = date(today.year, today.month + 1, 1)
    return today.strftime("%Y-%m"), following.strftime("%Y-%m")


@app.route("/setup/<month>")
@auth.login_required
def setup(month):
    """Set up a new budget, or edit an existing one, e.g. /setup/2026-12."""
    if not is_valid_month(month):
        abort(404)

    # If this month already has a budget, send it to the page to fill in the form
    budget = find_budget(month)
    existing = form_data(budget) if budget else None

    # For a new budget, also send last month's budget so it can be copied
    previous = None
    if existing is None:
        previous_budget = find_previous_budget(month)
        if previous_budget:
            previous = form_data(previous_budget)
            previous["month_label"] = month_label_for(previous_budget["month"])

    if existing:
        heading = f"Edit your {month_label_for(month)} budget"
    else:
        heading = f"Set up your {month_label_for(month)} budget"

    # Income that already counts toward this month, for the hint under
    # "Expected income" (only spread entries are mentioned there)
    spread_income = [item for item in income_for_month(month) if item["months"] > 1]

    return render_template("setup.html", month=month, heading=heading,
                           existing=existing, previous=previous,
                           spread_income=spread_income,
                           back_url=home_url_for(month))


# ---------- Data (JSON) ----------

@app.route("/budgets")
@auth.login_required
def list_budgets():
    """Every month with a budget, plus this month and next month, oldest first.

    The home page picks out the months in the year it's showing.
    """
    # Each budget with the total of all its expenses.
    # LEFT JOIN keeps budgets that have no expenses yet: their sum is NULL,
    # and coalesce() turns that into 0.
    rows = db.query(
        "select b.month, b.spending_limit, coalesce(sum(e.amount), 0) as spent "
        "from budgets b "
        "left join expenses e on e.budget_id = b.id "
        "where b.user_id = %s "
        "group by b.id, b.month, b.spending_limit "
        "order by b.month",
        (data_owner_id(),))

    months = {row["month"]: {"month": row["month"], "set_up": True,
                             "spending_limit": to_float(row["spending_limit"]),
                             "spent": to_float(row["spent"])}
              for row in rows}

    # Always include this month and next month, so there's somewhere to start
    # a new budget. Without a budget they show as "Not set up".
    for month in current_and_next_month():
        if month not in months:
            months[month] = {"month": month, "set_up": False,
                             "spending_limit": None, "spent": 0}

    return jsonify([months[m] for m in sorted(months)])


@app.route("/budgets", methods=["POST"])
@auth.login_required
def save_budget():
    """Save a budget from the setup page, then tell the page where to go next.

    Creates the month's budget, or updates it if one already exists:
    the limit is changed and the categories are replaced.
    """
    data = request.get_json(silent=True) or {}

    month = text_of(data.get("month"))
    if not is_valid_month(month):
        return jsonify({"errors": {"form": "That month isn't valid."}}), 400

    # Check everything again here: never trust the browser's checks alone
    errors, limit, planned = validate_budget(data)
    income_error, expected_income = validate_expected_income(data)
    if income_error:
        errors["expected_income"] = income_error
    if errors:
        return jsonify({"errors": errors}), 400

    conn = db.get_db()
    # Everything inside this block is one transaction: when it ends, it's all
    # saved together. If any step fails, psycopg undoes all of it, so a
    # budget is never left half-saved.
    with conn.transaction():
        existing = find_budget(month)

        if existing:
            # Categories that already have expenses can't be removed or renamed,
            # or those expenses would no longer match any category.
            # DISTINCT lists each category once, however many expenses it has.
            rows = db.query(
                "select distinct category from expenses "
                "where budget_id = %s order by category",
                (existing["id"],))
            missing = [row["category"] for row in rows if row["category"] not in planned]
            if missing:
                return jsonify({"errors": {"form": in_use_message(missing)}}), 400

        # Create the budget, or update its limit and expected income if this
        # user already has one for this month. (user_id, month) is unique in
        # the table, so "on conflict" catches an existing budget and updates
        # it instead. "returning id" gives back the budget's id either way.
        budget_id = db.query(
            "insert into budgets (user_id, month, spending_limit, expected_income) "
            "values (%s, %s, %s, %s) "
            "on conflict (user_id, month) do update set "
            "spending_limit = excluded.spending_limit, "
            "expected_income = excluded.expected_income "
            "returning id",
            (data_owner_id(), month, round(limit, 2), expected_income), one=True)["id"]

        # Replace the categories: remove the old list...
        db.query("delete from planned_expenses where budget_id = %s", (budget_id,))
        # ...then insert the new one, numbering them 0, 1, 2... in form order
        for position, (category, amount) in enumerate(planned.items()):
            db.query(
                "insert into planned_expenses (budget_id, category, amount, position) "
                "values (%s, %s, %s, %s)",
                (budget_id, category, amount, position))

    conn.commit()  # make sure it's saved before telling the browser it worked

    # The setup page sends the browser here after saving
    return jsonify({"redirect": f"/month/{month}"})


def in_use_message(categories):
    """The error for trying to remove or rename categories that have expenses."""
    names = ", ".join(f'"{c}"' for c in categories)
    if len(categories) == 1:
        return (f"{names} already has expenses logged this month, so it can't be "
                f"removed or renamed. Add it back to save your changes.")
    return (f"{names} already have expenses logged this month, so they can't be "
            f"removed or renamed. Add them back to save your changes.")


def category_totals(budget_id):
    """Each planned category with its planned amount and total spent.

    Used by the dashboard summary and the statement.
    """
    # One row per planned category, with the total spent in it.
    # LEFT JOIN keeps categories with no expenses yet (total 0).
    # GROUP BY adds up each category's expenses; ORDER BY position keeps
    # the categories in their saved order, so their colors stay the same.
    return db.query(
        "select p.category, p.amount as planned, coalesce(sum(e.amount), 0) as actual "
        "from planned_expenses p "
        "left join expenses e on e.budget_id = p.budget_id and e.category = p.category "
        "where p.budget_id = %s "
        "group by p.id, p.category, p.amount, p.position "
        "order by p.position",
        (budget_id,))


@app.route("/budgets/<month>/summary")
@auth.login_required
def summary(month):
    """Planned vs. actual for each category in one month (used by the dashboard)."""
    budget = find_budget(month) if is_valid_month(month) else None
    if budget is None:
        return no_budget()

    rows = category_totals(budget["id"])

    limit = to_float(budget["spending_limit"])
    actual = [to_float(row["actual"]) for row in rows]
    return jsonify({
        "month": month,
        "spending_limit": limit,
        "categories": [row["category"] for row in rows],
        "planned": [to_float(row["planned"]) for row in rows],
        "actual": actual,
        "remaining": limit - sum(actual),
        "income": income_total(income_for_month(month)),
        "expected_income": money_or_none(budget["expected_income"]),
    })


# ---------- Expenses: list, add, edit, delete ----------
#
# Every expense route starts with find_budget(month), which only finds the
# logged-in user's budget. Expenses are then only read or changed through
# that budget's id, so nobody can see or change another person's expenses,
# even by guessing an expense id.

NOTE_MAX_LENGTH = 200


def expense_not_found():
    """The reply when an expense id doesn't belong to this user's month."""
    return jsonify({"error": "Expense not found"}), 404


def default_spent_on(month):
    """The date for an expense with no date: today in the current month, else the 1st."""
    this_month, _ = current_and_next_month()
    if month == this_month:
        return date.today()
    year, month_number = map(int, month.split("-"))
    return date(year, month_number, 1)


def positive_amount(raw_amount):
    """Check an amount sent by the browser. Returns (error, amount).

    The amount must be a real number above 0; it's rounded to cents.
    Used by both expenses and income.
    """
    try:
        if isinstance(raw_amount, bool):  # JSON true/false would otherwise count as 1/0
            raise ValueError
        amount = round(float(raw_amount), 2)
    except (TypeError, ValueError):
        return "Amount must be a number.", None
    if not math.isfinite(amount):  # float() also accepts "inf" and "nan"
        return "Amount must be a number.", None
    if amount <= 0:
        return "Amount must be greater than zero.", None
    return None, amount


def validate_expense(body, budget, month):
    """Check an expense sent by the browser, for adding or editing.

    Returns (error, expense):
    - error is a message to show, or None if everything is OK
    - expense is {"amount", "category", "spent_on", "note"}, ready to save
    """
    # Amount: a real number above 0, rounded to cents
    error, amount = positive_amount(body.get("amount"))
    if error:
        return error, None

    # Category: must be one of this month's planned categories
    category = body.get("category")
    categories = [row["category"] for row in planned_categories(budget["id"])]
    if category not in categories:
        return "Pick a valid category.", None

    # Date: optional "YYYY-MM-DD", and it has to fall inside this month
    date_text = text_of(body.get("spent_on"))
    if date_text == "":
        spent_on = default_spent_on(month)
    else:
        try:
            spent_on = datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError:
            return "Enter a valid date.", None
        if spent_on.strftime("%Y-%m") != month:
            return f"Pick a date in {month_label_for(month)}.", None

    # Note: optional, at most 200 characters. An empty note is saved as NULL.
    note = text_of(body.get("note"))
    if len(note) > NOTE_MAX_LENGTH:
        return f"Keep the note under {NOTE_MAX_LENGTH} characters.", None

    return None, {"amount": amount, "category": category,
                  "spent_on": spent_on, "note": note or None}


def expense_json(row):
    """An expense row in the shape the dashboard uses (money as a number, date as text)."""
    return {"id": row["id"], "category": row["category"], "amount": to_float(row["amount"]),
            "spent_on": row["spent_on"].isoformat(), "note": row["note"]}


@app.route("/budgets/<month>/expenses")
@auth.login_required
def list_expenses(month):
    """All of this month's expenses, newest first."""
    budget = find_budget(month) if is_valid_month(month) else None
    if budget is None:
        return no_budget()

    # Only this budget's expenses. Newest date first; for the same date, the
    # one added last (highest id) first.
    rows = db.query(
        "select id, category, amount, spent_on, note from expenses "
        "where budget_id = %s order by spent_on desc, id desc",
        (budget["id"],))
    return jsonify([expense_json(row) for row in rows])


@app.route("/budgets/<month>/expenses", methods=["POST"])
@auth.login_required
def add_expense(month):
    """Record an expense in one of this month's categories."""
    budget = find_budget(month) if is_valid_month(month) else None
    if budget is None:
        return no_budget()

    error, e = validate_expense(request.get_json(silent=True) or {}, budget, month)
    if error:
        return jsonify({"error": error}), 400

    row = db.query(
        "insert into expenses (budget_id, category, amount, spent_on, note) "
        "values (%s, %s, %s, %s, %s) "
        "returning id, category, amount, spent_on, note",
        (budget["id"], e["category"], e["amount"], e["spent_on"], e["note"]), one=True)
    db.get_db().commit()  # make sure it's saved before telling the browser it worked
    return jsonify(expense_json(row)), 201


@app.route("/budgets/<month>/expenses/<int:expense_id>", methods=["PATCH"])
@auth.login_required
def edit_expense(month, expense_id):
    """Change an expense's amount, category, date and note."""
    budget = find_budget(month) if is_valid_month(month) else None
    if budget is None:
        return no_budget()

    error, e = validate_expense(request.get_json(silent=True) or {}, budget, month)
    if error:
        return jsonify({"error": error}), 400

    # "and budget_id = %s" means only an expense in THIS user's month can
    # match. Someone else's expense id matches nothing, so no row changes.
    row = db.query(
        "update expenses set amount = %s, category = %s, spent_on = %s, note = %s "
        "where id = %s and budget_id = %s "
        "returning id, category, amount, spent_on, note",
        (e["amount"], e["category"], e["spent_on"], e["note"], expense_id, budget["id"]), one=True)
    if row is None:
        return expense_not_found()
    db.get_db().commit()
    return jsonify(expense_json(row))


@app.route("/budgets/<month>/expenses/<int:expense_id>", methods=["DELETE"])
@auth.login_required
def delete_expense(month, expense_id):
    """Delete an expense."""
    budget = find_budget(month) if is_valid_month(month) else None
    if budget is None:
        return no_budget()

    # Same ownership check as editing: the id must be in this user's month
    row = db.query(
        "delete from expenses where id = %s and budget_id = %s returning id",
        (expense_id, budget["id"]), one=True)
    if row is None:
        return expense_not_found()
    db.get_db().commit()
    return jsonify({"deleted": row["id"]})


# ---------- Income: list, add, edit, delete ----------
#
# Income belongs to the user, not to a budget: one entry (say, $3,000 of
# financial aid) can count toward one month or be spread evenly over up to
# 12 months, starting with the month it was added in (start_month).
# Every query filters by user_id = data_owner_id(), so nobody can see or
# change another person's income, even by guessing an id.

INCOME_SOURCES = ["Paycheck", "Financial aid", "Scholarship", "Family", "Side job", "Other"]
MAX_SPREAD_MONTHS = 12


def add_months(month, count):
    """Move a "YYYY-MM" month forward by count months, across years if needed.

    add_months("2026-11", 2) -> "2027-01"
    It counts every month since year 0 (year * 12 + month), adds count,
    then turns that count back into a year and a month.
    """
    year, number = map(int, month.split("-"))
    total = year * 12 + (number - 1) + count
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def months_after(start, month):
    """How many months month is after start: ("2026-08", "2026-11") -> 3."""
    start_year, start_number = map(int, start.split("-"))
    year, number = map(int, month.split("-"))
    return (year - start_year) * 12 + (number - start_number)


def short_month(month, with_year=True):
    """"2026-08" -> "Aug 2026" (or just "Aug")."""
    label = datetime.strptime(month, "%Y-%m").strftime("%b %Y")
    return label if with_year else label[:3]


def range_labels(start, months):
    """The months an entry covers, as text. Returns (with years, without).

    ("2026-08", 5) -> ("Aug – Dec 2026", "Aug – Dec")
    ("2026-11", 4) -> ("Nov 2026 – Feb 2027", "Nov – Feb")
    ("2026-08", 1) -> ("Aug 2026", "Aug")
    """
    end = add_months(start, months - 1)
    if months == 1:
        return short_month(start), short_month(start, False)
    short = f"{short_month(start, False)} – {short_month(end, False)}"
    if start[:4] == end[:4]:
        return f"{short} {end[:4]}", short   # same year: write it once
    return f"{short_month(start)} – {short_month(end)}", short


def month_share(amount, months, part):
    """One month's share of an entry spread over months (part counts from 1).

    Works in whole cents so nothing is lost: each month gets the amount
    divided evenly, rounded down to the cent, and the last month also gets
    the leftover cents. $100 over 3 months -> $33.33, $33.33, $33.34.
    """
    cents = round(amount * 100)
    each = cents // months
    if part == months:
        return (cents - each * (months - 1)) / 100
    return each / 100


def income_for_month(month):
    """Every income entry that counts toward month, with this month's share.

    Each item: id, source, note, received_on, amount, months, start_month,
    share (this month's part), part ("4 of 5"), range ("Aug – Dec 2026")
    and short_range ("Aug – Dec").
    """
    # Entries that start in or before this month ("YYYY-MM" text sorts in
    # date order). Whether they reach this month is checked below, because
    # the end month (start + months - 1) is easier to work out in Python.
    rows = db.query(
        "select id, source, amount, received_on, start_month, months, note from income "
        "where user_id = %s and start_month <= %s "
        "order by received_on, id",
        (data_owner_id(), month))

    items = []
    for row in rows:
        offset = months_after(row["start_month"], month)  # 0 = its first month
        if offset >= row["months"]:
            continue  # it ended before this month
        amount = to_float(row["amount"])
        part = offset + 1
        full_range, short_range = range_labels(row["start_month"], row["months"])
        items.append({
            "id": row["id"],
            "source": row["source"],
            "note": row["note"],
            "received_on": row["received_on"].isoformat(),
            "amount": amount,
            "months": row["months"],
            "start_month": row["start_month"],
            "share": month_share(amount, row["months"], part),
            "part": f"{part} of {row['months']}",
            "range": full_range,
            "short_range": short_range,
        })
    return items


def income_total(items):
    """The total of this month's shares, rounded to cents."""
    return round(sum(item["share"] for item in items), 2)


def validate_income(body):
    """Check an income entry sent by the browser, for adding or editing.

    Returns (error, income): error is a message or None; income is
    {"amount", "source", "received_on", "months", "note"}, ready to save.
    """
    error, amount = positive_amount(body.get("amount"))
    if error:
        return error, None

    source = body.get("source")
    if source not in INCOME_SOURCES:
        return "Pick a source from the list.", None

    try:
        received_on = datetime.strptime(text_of(body.get("received_on")), "%Y-%m-%d").date()
    except ValueError:
        return "Enter a valid date.", None

    # A whole number from 1 to 12 (true/false and 2.5 aren't allowed)
    months = body.get("months")
    if isinstance(months, str) and months.strip().isdigit():
        months = int(months)
    if isinstance(months, bool) or not isinstance(months, int) or not 1 <= months <= MAX_SPREAD_MONTHS:
        return f"Spread it over 1 to {MAX_SPREAD_MONTHS} months.", None

    note = text_of(body.get("note"))
    if len(note) > NOTE_MAX_LENGTH:
        return f"Keep the note under {NOTE_MAX_LENGTH} characters.", None

    return None, {"amount": amount, "source": source, "received_on": received_on,
                  "months": months, "note": note or None}


def income_not_found():
    """The reply when an income id isn't one of this user's entries."""
    return jsonify({"error": "Income not found"}), 404


def bad_month():
    """The reply when the month in the URL isn't a real "YYYY-MM" month."""
    return jsonify({"error": "That month isn't valid."}), 404


@app.route("/budgets/<month>/income")
@auth.login_required
def list_income(month):
    """The income counting toward this month, its total and the expected income."""
    if not is_valid_month(month):
        return bad_month()
    items = income_for_month(month)
    budget = find_budget(month)  # expected income lives on the budget (if there is one)
    return jsonify({
        "items": items,
        "total": income_total(items),
        "expected_income": money_or_none(budget["expected_income"]) if budget else None,
    })


@app.route("/budgets/<month>/income", methods=["POST"])
@auth.login_required
def add_income(month):
    """Add an income entry. It starts in this month (start_month = month)."""
    if not is_valid_month(month):
        return bad_month()
    error, i = validate_income(request.get_json(silent=True) or {})
    if error:
        return jsonify({"error": error}), 400

    row = db.query(
        "insert into income (user_id, source, amount, received_on, start_month, months, note) "
        "values (%s, %s, %s, %s, %s, %s, %s) returning id",
        (data_owner_id(), i["source"], i["amount"], i["received_on"], month,
         i["months"], i["note"]), one=True)
    db.get_db().commit()  # make sure it's saved before telling the browser it worked
    return jsonify({"id": row["id"]}), 201


@app.route("/budgets/<month>/income/<int:income_id>", methods=["PATCH"])
@auth.login_required
def edit_income(month, income_id):
    """Change an income entry. Its start month stays the same, so editing a
    spread entry from any month it covers changes it everywhere."""
    if not is_valid_month(month):
        return bad_month()
    error, i = validate_income(request.get_json(silent=True) or {})
    if error:
        return jsonify({"error": error}), 400

    # "and user_id = %s": someone else's income id matches nothing
    row = db.query(
        "update income set source = %s, amount = %s, received_on = %s, months = %s, note = %s "
        "where id = %s and user_id = %s returning id",
        (i["source"], i["amount"], i["received_on"], i["months"], i["note"],
         income_id, data_owner_id()), one=True)
    if row is None:
        return income_not_found()
    db.get_db().commit()
    return jsonify({"id": row["id"]})


@app.route("/budgets/<month>/income/<int:income_id>", methods=["DELETE"])
@auth.login_required
def delete_income(month, income_id):
    """Delete an income entry (from every month it covers)."""
    if not is_valid_month(month):
        return bad_month()
    row = db.query(
        "delete from income where id = %s and user_id = %s returning id",
        (income_id, data_owner_id()), one=True)
    if row is None:
        return income_not_found()
    db.get_db().commit()
    return jsonify({"deleted": row["id"]})

# ---------- Monthly statement ----------

@app.template_filter("money")
def money(value):
    """Money with cents for the statement: 1550 -> "$1,550.00", -12.5 -> "-$12.50"."""
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


@app.template_filter("short_money")
def short_money(value):
    """Whole dollars when there are no cents: 600 -> "$600", 33.33 -> "$33.33"."""
    if round(value, 2) == int(value):
        return f"${value:,.0f}"
    return f"${value:,.2f}"


def short_date(day):
    """date(2026, 11, 3) -> "Nov 3"."""
    return f"{day:%b} {day.day}"


def long_date(day):
    """date(2026, 11, 30) -> "November 30, 2026"."""
    return f"{day:%B} {day.day}, {day.year}"


# How each status reads on the statements
STATUS_LABELS = {"complete": "Complete", "in_progress": "In progress", "planned": "Planned"}


def month_status(month):
    """"complete" for past months, "in_progress" for this month, "planned" for future ones."""
    this_month, _ = current_and_next_month()
    # "YYYY-MM" text sorts in date order, so < and > compare months
    if month < this_month:
        return "complete"
    if month == this_month:
        return "in_progress"
    return "planned"


def month_statement(budget):
    """Everything the statement shows for one budget, worked out in one place.

    budget is a row from find_budget(). Kept separate from the route so the
    year overview can reuse it later. Money is rounded to cents throughout,
    so tiny float leftovers never show up as "$0.00 over".
    """
    month = budget["month"]
    year, month_number = map(int, month.split("-"))
    days_in_month = calendar.monthrange(year, month_number)[1]
    first_day = date(year, month_number, 1)
    last_day = date(year, month_number, days_in_month)
    status = month_status(month)
    limit = to_float(budget["spending_limit"])

    # ----- Categories: planned vs. spent -----
    rows = category_totals(budget["id"])
    total_planned = round(sum(to_float(r["planned"]) for r in rows), 2)
    total_spent = round(sum(to_float(r["actual"]) for r in rows), 2)

    categories = []
    for i, row in enumerate(rows):
        planned = to_float(row["planned"])
        spent = to_float(row["actual"])
        categories.append({
            "name": row["category"],
            "color_index": i,                          # same color as on the dashboard
            "planned": planned,
            "spent": spent,
            "difference": round(spent - planned, 2),   # above 0 means over plan
            # Share of everything spent this month (None if nothing was spent)
            "share": spent / total_spent * 100 if total_spent else None,
        })

    # ----- Transactions, oldest first, with a running balance -----
    expense_rows = db.query(
        "select category, amount, spent_on, note from expenses "
        "where budget_id = %s order by spent_on, id",
        (budget["id"],))
    transactions = []
    balance = limit
    for row in expense_rows:
        amount = to_float(row["amount"])
        balance = round(balance - amount, 2)  # goes down like a bank balance
        transactions.append({
            "date": short_date(row["spent_on"]),
            "description": row["note"] or row["category"],
            "category": row["category"],
            "color_index": next((c["color_index"] for c in categories
                                 if c["name"] == row["category"]), 0),
            "amount": amount,
            "remaining": balance,
        })

    # ----- Saved / over / left so far -----
    remaining = round(limit - total_spent, 2)
    if remaining < 0:
        result_label, center_text = "Over by", "over budget"
    elif status == "complete":
        result_label, center_text = "Saved", "saved"
    else:
        result_label, center_text = "Left so far", "left so far"

    # ----- Highlights -----
    # Days to average over: the whole month once it's over, the days so far
    # for this month, and none for a future month
    if status == "complete":
        days_elapsed = days_in_month
    elif status == "in_progress":
        days_elapsed = date.today().day
    else:
        days_elapsed = 0

    biggest = max(transactions, key=lambda t: t["amount"]) if transactions else None
    largest = max(categories, key=lambda c: c["spent"]) if total_spent > 0 else None

    return {
        "month": month,
        "month_label": month_label_for(month),
        "month_name": f"{first_day:%B}",
        "period": f"{short_date(first_day)} – {short_date(last_day)}, {year}",
        "status": status,
        "status_label": STATUS_LABELS[status],
        "spending_limit": limit,
        "total_planned": total_planned,
        "total_spent": total_spent,
        "remaining": remaining,
        "result_label": result_label,       # "Saved", "Over by" or "Left so far"
        "result_amount": abs(remaining),
        "is_over": remaining < 0,
        "center_text": center_text,         # the small line in the middle of the chart
        "percent_used": total_spent / limit * 100,
        "categories": categories,
        "over_plan": [c for c in categories if c["difference"] > 0],
        "largest_category": largest,
        "biggest_purchase": biggest,
        "purchase_count": len(transactions),
        "average_per_day": total_spent / days_elapsed if days_elapsed else None,
        "transactions": transactions,
    }


@app.route("/month/<month>/statement")
@auth.login_required
def statement(month):
    """Printable end-of-month statement, e.g. /month/2026-11/statement.

    Rendered on the server (no fetch), so everything is on the page
    before the browser prints it.
    """
    budget = find_budget(month) if is_valid_month(month) else None
    if budget is None:
        abort(404)
    s = month_statement(budget)
    return render_template("statement.html", s=s,
                           back_url=f"/month/{month}", back_label=f"Back to {s['month_name']}",
                           generated=long_date(date.today()))



# ---------- Year overview ----------

def year_statement(year):
    """Everything the year overview shows, built from month_statement() for
    each of this user's budgets in that year. Returns None if there are none.

    Only complete months count toward "net saved", "under vs. over", the
    best and toughest month and the monthly average, because a month that
    isn't over yet would make those numbers look better than they are.
    """
    # month like '2026-%' matches every month in 2026 ("YYYY-MM" text).
    # Only this user's budgets, oldest first.
    budgets = db.query(
        "select id, month, spending_limit from budgets "
        "where user_id = %s and month like %s order by month",
        (data_owner_id(), f"{year}-%"))
    if not budgets:
        return None

    # One full monthly statement per budget (two small queries each, so at
    # most 24 queries for a full year)
    months = [month_statement(b) for b in budgets]
    complete = [m for m in months if m["status"] == "complete"]

    # ----- Categories: add up the same category name across months -----
    # In the order they first appear, which also decides their colors
    categories = {}
    for m in months:
        for c in m["categories"]:
            if c["name"] not in categories:
                categories[c["name"]] = {"name": c["name"], "color_index": len(categories),
                                         "planned": 0, "spent": 0, "months_over": 0}
            total = categories[c["name"]]
            total["planned"] += c["planned"]
            total["spent"] += c["spent"]
            if c["difference"] > 0:
                total["months_over"] += 1
    categories = list(categories.values())
    for c in categories:
        c["planned"] = round(c["planned"], 2)
        c["spent"] = round(c["spent"], 2)
        c["difference"] = round(c["spent"] - c["planned"], 2)  # above 0 means over plan

    # ----- Summary -----
    total_budgeted = round(sum(m["spending_limit"] for m in months), 2)
    total_planned = round(sum(c["planned"] for c in categories), 2)
    total_spent = round(sum(m["total_spent"] for m in months), 2)
    net_saved = round(sum(m["remaining"] for m in complete), 2)
    months_under = sum(1 for m in complete if m["remaining"] >= 0)

    # ----- Highlights -----
    most_saved = max(complete, key=lambda m: m["remaining"], default=None)
    most_over = min(complete, key=lambda m: m["remaining"], default=None)
    often_over = max(categories, key=lambda c: c["months_over"], default=None)  # first one wins a tie

    return {
        "year": year,
        # "August – December 2026", or just "August 2026" for a single month
        "months_covered": (months[0]["month_label"] if len(months) == 1 else
                           f"{months[0]['month_name']} – {months[-1]['month_label']}"),
        "months": months,
        "complete_count": len(complete),
        "has_unfinished": len(complete) < len(months),  # a month in progress or planned
        "total_budgeted": total_budgeted,
        "total_planned": total_planned,
        "total_spent": total_spent,
        "net_saved": net_saved,
        "months_under": months_under,
        "months_over": len(complete) - months_under,
        "average_spent": (round(sum(m["total_spent"] for m in complete) / len(complete), 2)
                          if complete else None),
        "best_month": most_saved if most_saved and most_saved["remaining"] >= 0 else None,
        "toughest_month": most_over if most_over and most_over["remaining"] < 0 else None,
        "often_over": often_over if often_over and often_over["months_over"] > 0 else None,
        "largest_category": max(categories, key=lambda c: c["spent"]) if total_spent > 0 else None,
        "categories": categories,
    }


@app.route("/year/<int:year>/statement")
@auth.login_required
def year_overview(year):
    """Printable overview of one year, e.g. /year/2026/statement."""
    page = {"back_url": f"/?year={year}", "back_label": f"Back to {year}",
            "generated": long_date(date.today())}
    y = year_statement(year)
    if y is None:
        # Not an error: a friendly page with a link back home
        return render_template("year_statement_empty.html", year=year, **page)
    return render_template("year_statement.html", y=y, **page)

if __name__ == "__main__":
    app.run(debug=True, port=5001)
