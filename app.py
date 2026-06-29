# app.py (corrected)
from datetime import date, timedelta
from decimal import Decimal
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

# ----------------- App-wide constants ---------------
FINE_PER_DAY = Decimal("2")   # ₹2/day
DUE_SOON_DAYS = 3             # show reminder if due in <= 3 days
MAX_ACTIVE_LOANS_PER_MEMBER = 3

# ----------------- Flask + DB setup -----------------
app = Flask(__name__)
app.config["SECRET_KEY"] = "CHANGE-ME-TO-SOMETHING-SECRET"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///library.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

# ----------------- Models -----------------

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # 'librarian' or 'member'
    member_id = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=True)

    member = db.relationship("Member", back_populates="user", uselist=False)

    # Method to set password securely
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    # Method to check password
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Member(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), nullable=True)

    user = db.relationship("User", back_populates="member", uselist=False)
    loans = db.relationship("Loan", back_populates="member", cascade="all, delete-orphan")


class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(120), nullable=True)
    price = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    available = db.Column(db.Boolean, nullable=False, default=True)  # True if free to issue

    loans = db.relationship("Loan", back_populates="book", cascade="all, delete-orphan")


class BookRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey("book.id"), nullable=False)
    request_date = db.Column(db.Date, default=date.today)
    status = db.Column(db.String(20), default="pending")  # pending/approved/rejected

    member = db.relationship("Member", backref="book_requests")
    book = db.relationship("Book", backref="book_requests")


class Loan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey("book.id"), nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    return_date = db.Column(db.Date, nullable=True)
    fine = db.Column(db.Numeric(10, 2), nullable=False, default=0)

    member = db.relationship("Member", back_populates="loans")
    book = db.relationship("Book", back_populates="loans")

    @property
    def is_active(self):
        return self.return_date is None

    @property
    def days_until_due(self):
        if not self.is_active:
            return None
        return (self.due_date - date.today()).days

    @property
    def is_overdue(self):
        return self.is_active and date.today() > self.due_date

    @property
    def overdue_days(self):
        if not self.is_overdue:
            return 0
        return (date.today() - self.due_date).days

    @property
    def current_fine(self):
        """
        While a book is still out: show a running fine (₹2/day) if overdue.
        After return: use the stored `fine`.
        """
        if self.is_overdue:
            return FINE_PER_DAY * self.overdue_days
        return self.fine

# ----------------- Login manager -----------------
login_manager = LoginManager(app)
login_manager.login_view = "login"

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ----------------- Role guard -----------------
def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if current_user.role not in roles:
                flash("You do not have permission to access that page.", "warning")
                return redirect(url_for("index"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator

# ----------------- Routes: Auth -----------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        # Look up user by username
        user = User.query.filter_by(username=username).first()

        # Verify password
        if user and user.check_password(password):
            login_user(user)
            flash("Login successful!", "success")
            # Redirect based on role
            if user.role == "librarian":
                return redirect(url_for("librarian_dashboard"))
            else:
                return redirect(url_for("member_dashboard"))
        else:
            flash("Invalid username or password", "danger")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out.", "info")
    return redirect(url_for("login"))


# ----------------- Welcome Page -----------------
@app.route("/")
def index():
    # Always show welcome page, no matter if logged in or not
    return render_template("welcome.html")


# ----------------- Dashboards -----------------
@app.route("/librarian")
@login_required
@roles_required("librarian")
def librarian_dashboard():
    books_count = Book.query.count()
    members_count = Member.query.count()
    active_loans = Loan.query.filter(Loan.return_date.is_(None)).count()
    return render_template("librarian_dashboard.html",
                           books_count=books_count,
                           members_count=members_count,
                           active_loans=active_loans)

#----------------------home page ------------------
from datetime import datetime

@app.route("/")
def home():
    return render_template("index.html", current_year=datetime.now().year)

# ----------------- Member Routes -----------------

@app.route("/member")
@login_required
@roles_required("member")
def member_home():
    return redirect(url_for("member_dashboard"))


@app.route("/member/dashboard")
@login_required
@roles_required("member")
def member_dashboard():
    # member object linked to current_user
    m = current_user.member
    if not m:
        flash("Profile not found for this account.", "warning")
        return redirect(url_for("logout"))

    # Active loans (not returned)
    active_loans = (Loan.query
                    .filter_by(member_id=m.id, return_date=None)
                    .order_by(Loan.issue_date.desc())
                    .all())

    # History (returned loans)
    history = (Loan.query
               .filter(Loan.member_id == m.id, Loan.return_date.isnot(None))
               .order_by(Loan.return_date.desc())
               .all())

    # Reminders & running fine
    due_soon = [l for l in active_loans if (l.days_until_due is not None and 0 <= l.days_until_due <= DUE_SOON_DAYS)]
    overdue = [l for l in active_loans if l.is_overdue]
    total_running_fine = sum((l.current_fine for l in active_loans), start=Decimal("0"))

    # Pass current_date so templates can compare safely
    return render_template(
        "member_dashboard.html",
        profile=m,
        active_loans=active_loans,
        history=history,
        due_soon=due_soon,
        overdue=overdue,
        total_running_fine=total_running_fine,
        fine_per_day=FINE_PER_DAY,
        due_soon_days=DUE_SOON_DAYS,
        current_date=date.today(),
        # also include `loans` alias (some templates expect it)
        loans=active_loans
    )

# ----------------- Books (Member: view & request) -----------------
@app.route("/member/books")
@login_required
@roles_required("member")
def member_books():
    books = Book.query.order_by(Book.title.asc()).all()
    return render_template("member_books.html", books=books)

# ----------------- Books (Librarian) -----------------
@app.route("/books")
@login_required
@roles_required("librarian")
def books_list():
    books = Book.query.order_by(Book.id.asc()).all()
    return render_template("books_list.html", books=books)


@app.route("/books/add", methods=["GET", "POST"])
@login_required
@roles_required("librarian")
def books_add():
    if request.method == "POST":
        title = request.form.get("title")
        author = request.form.get("author")
        price = request.form.get("price") or "0"
        b = Book(title=title, author=author, price=Decimal(price), available=True)
        db.session.add(b)
        db.session.commit()
        flash("Book added.", "success")
        return redirect(url_for("books_list"))
    return render_template("books_form.html", mode="add", book=None)


@app.route("/books/<int:book_id>/edit", methods=["GET", "POST"])
@login_required
@roles_required("librarian")
def books_edit(book_id):
    book = Book.query.get_or_404(book_id)
    if request.method == "POST":
        book.title = request.form.get("title")
        book.author = request.form.get("author")
        price = request.form.get("price") or "0"
        book.price = Decimal(price)
        db.session.commit()
        flash("Book updated.", "success")
        return redirect(url_for("books_list"))
    return render_template("books_form.html", mode="edit", book=book)


@app.route("/books/<int:book_id>/delete", methods=["POST"])
@login_required
@roles_required("librarian")
def books_delete(book_id):
    book = Book.query.get_or_404(book_id)
    if not book.available:
        flash("Cannot delete a book that is currently issued.", "warning")
        return redirect(url_for("books_list"))
    db.session.delete(book)
    db.session.commit()
    flash("Book deleted.", "success")
    return redirect(url_for("books_list"))

# ----------------- Members (Librarian: add creates login) -----------------
@app.route("/members")
@login_required
@roles_required("librarian")
def members_list():
    members = Member.query.order_by(Member.id.asc()).all()
    return render_template("members_list.html", members=members)


@app.route("/members/add", methods=["GET", "POST"])
@login_required
@roles_required("librarian")
def members_add():
    if request.method == "POST":
        member_name = request.form.get("name")
        email = request.form.get("email")
        username = request.form.get("username")
        password = request.form.get("password")

        if not username or not password:
            flash("Username and password are required.", "danger")
            return redirect(url_for("members_add"))

        # Create Member and linked User (role=member)
        m = Member(name=member_name, email=email)
        db.session.add(m)
        db.session.flush()  # get m.id

        u = User(
            username=username.strip(),
            password_hash=generate_password_hash(password),
            role="member",
            member_id=m.id
        )
        db.session.add(u)
        db.session.commit()

        flash("Member created and login set up.", "success")
        return redirect(url_for("members_list"))
    return render_template("members_form_add_login.html")


# ----------------- Member Profile -----------------
@app.route("/member/profile", methods=["GET", "POST"])
@login_required
@roles_required("member")
def member_profile():
    m = current_user.member
    if not m:
        flash("Profile not found for this account.", "warning")
        return redirect(url_for("logout"))

    if request.method == "POST":
        # Update basic profile fields
        m.name = request.form.get("name", m.name)
        m.email = request.form.get("email", m.email)

        # Optional password change
        current_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_password") or ""

        if new_pw:
            if not current_user.check_password(current_pw):
                flash("Current password is incorrect.", "danger")
                return redirect(url_for("member_profile"))
            if new_pw != confirm_pw:
                flash("New passwords do not match.", "danger")
                return redirect(url_for("member_profile"))
            current_user.password_hash = generate_password_hash(new_pw)

        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("member_profile"))

    return render_template("member_profile.html", profile=m)


# ----------------- Loans (Librarian) -----------------
@app.route("/loans")
@login_required
@roles_required("librarian")
def loans_list():
    loans = Loan.query.order_by(Loan.id.desc()).all()
    return render_template("loans_list.html", loans=loans)


@app.route("/loans/issue", methods=["GET", "POST"])
@login_required
@roles_required("librarian")
def loans_issue():
    if request.method == "POST":
        try:
            member_id = int(request.form.get("member_id"))
            book_id = int(request.form.get("book_id"))
        except (TypeError, ValueError):
            flash("Invalid form data.", "danger")
            return redirect(url_for("loans_issue"))

        today = date.today()
        due = today + timedelta(days=10)

        m = Member.query.get(member_id)
        b = Book.query.get(book_id)
        if not m or not b:
            flash("Member or Book not found.", "danger")
            return redirect(url_for("loans_issue"))

        if not b.available:
            flash("Book is already issued.", "warning")
            return redirect(url_for("loans_issue"))

        # ✅ Limit: max N active loans
        active_loans = Loan.query.filter_by(member_id=m.id, return_date=None).count()
        if active_loans >= MAX_ACTIVE_LOANS_PER_MEMBER:
            flash(f"Member already has {MAX_ACTIVE_LOANS_PER_MEMBER} active loans. Cannot issue more.", "warning")
            return redirect(url_for("loans_issue"))

        loan = Loan(
            member_id=m.id,
            book_id=b.id,
            issue_date=today,
            due_date=due,
            return_date=None,
            fine=Decimal("0")
        )
        # Mark book unavailable (single-copy model)
        b.available = False
        db.session.add(loan)
        db.session.commit()

        flash(f"Issued. Due on {due.isoformat()}.", "success")
        return redirect(url_for("loans_list"))

    members = Member.query.order_by(Member.name.asc()).all()
    books = Book.query.filter_by(available=True).order_by(Book.title.asc()).all()
    return render_template("loans_issue.html", members=members, books=books)


@app.route("/loans/<int:loan_id>/return", methods=["POST"])
@login_required
@roles_required("librarian")
def loans_return(loan_id):
    loan = Loan.query.get_or_404(loan_id)
    if loan.return_date:
        flash("This loan is already closed.", "info")
        return redirect(url_for("loans_list"))
    today = date.today()
    due = loan.due_date
    days_overdue = (today - due).days
    fine = Decimal("0")
    if days_overdue > 0:
        fine = FINE_PER_DAY * days_overdue   # ₹2/day
    loan.return_date = today
    loan.fine = fine
    # mark book available again
    if loan.book:
        loan.book.available = True
    db.session.commit()
    flash(f"Returned. Fine: ₹{fine}", "success")
    return redirect(url_for("loans_list"))


# ----------------- First-time setup helper -----------------
@app.route("/seed")
def seed():
    """
    Run once: creates tables and sample users.
    - Librarian: admin / admin123
    - Member: user1 / user123  (Member: 'Asha Sharma')
    """
    db.create_all()

    # Create sample librarian
    if not User.query.filter_by(username="admin").first():
        admin = User(
            username="admin",
            password_hash=generate_password_hash("admin123"),
            role="librarian"
        )
        db.session.add(admin)

    # Create sample member + user
    if not User.query.filter_by(username="user1").first():
        m = Member(name="Asha Sharma", email="asha@example.com")
        db.session.add(m)
        db.session.flush()

        u = User(
            username="user1",
            password_hash=generate_password_hash("user123"),
            role="member",
            member_id=m.id
        )
        db.session.add(u)

    db.session.commit()
    return "Seed complete. Users: admin/admin123 (librarian), user1/user123 (member)."


# ----------------- Errors -----------------
@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


# ----------------- Run -----------------
if __name__ == "__main__":
    app.run(debug=True)
