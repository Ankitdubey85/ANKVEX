import os, sqlite3, secrets
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_wtf.csrf import CSRFProtect

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(APP_DIR, "ankvex.db"))
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", os.path.join(APP_DIR, "uploads"))
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-before-deploying")
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
app.config["UPLOAD_FOLDER"] = UPLOAD_DIR
CSRFProtect(app)

ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "doc", "docx", "ppt", "pptx"}
COMMISSION_RATE = 0.10

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL, role TEXT NOT NULL,
            college TEXT DEFAULT '', skills TEXT DEFAULT '',
            verified INTEGER DEFAULT 0, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS services (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, description TEXT NOT NULL,
            category TEXT NOT NULL, active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL, freelancer_id INTEGER,
            service_id INTEGER NOT NULL, details TEXT NOT NULL,
            amount REAL NOT NULL, delivery_fee REAL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Placed',
            payment_status TEXT NOT NULL DEFAULT 'Unpaid',
            upload_name TEXT DEFAULT '', submitted_file TEXT DEFAULT '',
            admin_note TEXT DEFAULT '', created_at TEXT NOT NULL,
            FOREIGN KEY(customer_id) REFERENCES users(id),
            FOREIGN KEY(freelancer_id) REFERENCES users(id),
            FOREIGN KEY(service_id) REFERENCES services(id)
        );
        CREATE TABLE IF NOT EXISTS payouts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL, freelancer_id INTEGER NOT NULL,
            gross REAL NOT NULL, commission REAL NOT NULL, net REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL
        );
        """)
        count = con.execute("SELECT COUNT(*) FROM services").fetchone()[0]
        if count == 0:
            con.executemany("INSERT INTO services(name,description,category) VALUES(?,?,?)", [
                ("PPT Design", "Presentation design and formatting support.", "Digital"),
                ("Notes Formatting", "Organise and format student-created notes.", "Digital"),
                ("Practical File Formatting", "Formatting and presentation of student-prepared practical content.", "Digital"),
                ("Resume Making", "Student resume layout and proofreading.", "Digital"),
                ("Handwritten Fair Copy", "Neat transcription of customer-provided material.", "Physical"),
                ("Printing & Binding", "Printing, photocopy and spiral-binding coordination.", "Physical")
            ])
        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if admin_email and admin_password:
            existing = con.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
            if not existing:
                con.execute("""INSERT INTO users(name,email,password,role,verified,created_at)
                    VALUES(?,?,?,?,?,?)""",
                    ("ANKVEX Admin", admin_email, generate_password_hash(admin_password), "admin", 1, datetime.utcnow().isoformat()))

@app.context_processor
def inject_globals():
    return {"current_user": get_current_user(), "commission_rate": int(COMMISSION_RATE*100)}

def get_current_user():
    uid = session.get("user_id")
    if not uid: return None
    with db() as con:
        return con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not get_current_user():
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user: return redirect(url_for("login"))
            if user["role"] not in roles: abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/")
def index():
    with db() as con:
        services = con.execute("SELECT * FROM services WHERE active=1 ORDER BY category,name").fetchall()
    return render_template("index.html", services=services)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name","").strip()
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        role = request.form.get("role","customer")
        college = request.form.get("college","").strip()
        skills = request.form.get("skills","").strip()
        if role not in ("customer","freelancer"): abort(400)
        if not name or not email or len(password) < 8:
            flash("Name/email required. Password must be at least 8 characters.", "danger")
            return render_template("register.html")
        try:
            with db() as con:
                con.execute("""INSERT INTO users(name,email,password,role,college,skills,verified,created_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                    (name,email,generate_password_hash(password),role,college,skills,1 if role=="customer" else 0,datetime.utcnow().isoformat()))
            flash("Account created. Freelancer accounts need admin verification before receiving jobs.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("This email is already registered.", "danger")
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            flash("Welcome back!", "success")
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You are logged out.", "info")
    return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    user = get_current_user()
    with db() as con:
        if user["role"] == "customer":
            orders = con.execute("""SELECT o.*,s.name service_name,u.name freelancer_name
                FROM orders o JOIN services s ON s.id=o.service_id
                LEFT JOIN users u ON u.id=o.freelancer_id
                WHERE o.customer_id=? ORDER BY o.id DESC""",(user["id"],)).fetchall()
            return render_template("customer_dashboard.html", orders=orders)
        if user["role"] == "freelancer":
            orders = con.execute("""SELECT o.*,s.name service_name,u.name customer_name
                FROM orders o JOIN services s ON s.id=o.service_id
                JOIN users u ON u.id=o.customer_id
                WHERE o.freelancer_id=? OR (o.freelancer_id IS NULL AND o.status='Placed')
                ORDER BY o.id DESC""",(user["id"],)).fetchall()
            payouts = con.execute("SELECT * FROM payouts WHERE freelancer_id=? ORDER BY id DESC",(user["id"],)).fetchall()
            return render_template("freelancer_dashboard.html", orders=orders, payouts=payouts)
        orders = con.execute("""SELECT o.*,s.name service_name,c.name customer_name,f.name freelancer_name
            FROM orders o JOIN services s ON s.id=o.service_id
            JOIN users c ON c.id=o.customer_id LEFT JOIN users f ON f.id=o.freelancer_id
            ORDER BY o.id DESC""").fetchall()
        freelancers = con.execute("SELECT * FROM users WHERE role='freelancer' ORDER BY verified,name").fetchall()
        return render_template("admin_dashboard.html", orders=orders, freelancers=freelancers)

@app.route("/order/new/<int:service_id>", methods=["GET","POST"])
@login_required
@role_required("customer")
def new_order(service_id):
    with db() as con:
        service = con.execute("SELECT * FROM services WHERE id=? AND active=1",(service_id,)).fetchone()
    if not service: abort(404)
    if request.method == "POST":
        details = request.form.get("details","").strip()
        try:
            amount = float(request.form.get("amount","0"))
            delivery_fee = float(request.form.get("delivery_fee","0"))
        except ValueError:
            amount, delivery_fee = 0, -1
        if not details or amount <= 0 or delivery_fee < 0:
            flash("Please enter task details and valid amounts.", "danger")
            return render_template("new_order.html", service=service)
        saved = ""
        f = request.files.get("reference_file")
        if f and f.filename:
            if not allowed_file(f.filename):
                flash("Allowed files: PDF, images, DOC/DOCX and PPT/PPTX.", "danger")
                return render_template("new_order.html", service=service)
            saved = secrets.token_hex(12) + "_" + secure_filename(f.filename)
            f.save(os.path.join(UPLOAD_DIR, saved))
        with db() as con:
            con.execute("""INSERT INTO orders(customer_id,service_id,details,amount,delivery_fee,upload_name,status,payment_status,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (get_current_user()["id"],service_id,details,amount,delivery_fee,saved,"Placed","Unpaid",datetime.utcnow().isoformat()))
        flash("Order request created. Payment integration is not enabled yet; admin will contact you to confirm the order.", "success")
        return redirect(url_for("dashboard"))
    return render_template("new_order.html", service=service)

@app.route("/admin/order/<int:order_id>/assign", methods=["POST"])
@login_required
@role_required("admin")
def assign_order(order_id):
    fid = request.form.get("freelancer_id", type=int)
    with db() as con:
        freelancer = con.execute("SELECT * FROM users WHERE id=? AND role='freelancer' AND verified=1",(fid,)).fetchone()
        order = con.execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
        if not freelancer or not order: abort(400)
        con.execute("UPDATE orders SET freelancer_id=?,status='Assigned' WHERE id=?",(fid,order_id))
    flash("Freelancer assigned.", "success")
    return redirect(url_for("dashboard"))

@app.route("/admin/freelancer/<int:user_id>/verify", methods=["POST"])
@login_required
@role_required("admin")
def verify_freelancer(user_id):
    with db() as con:
        con.execute("UPDATE users SET verified=1 WHERE id=? AND role='freelancer'",(user_id,))
    flash("Freelancer verification updated.", "success")
    return redirect(url_for("dashboard"))

@app.route("/freelancer/order/<int:order_id>/accept", methods=["POST"])
@login_required
@role_required("freelancer")
def accept_order(order_id):
    user = get_current_user()
    with db() as con:
        order = con.execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
        if not user["verified"]:
            flash("Your account is waiting for admin verification.", "warning")
        elif order and order["freelancer_id"] is None and order["status"]=="Placed":
            con.execute("UPDATE orders SET freelancer_id=?,status='Accepted' WHERE id=?",(user["id"],order_id))
            flash("Task accepted.", "success")
        else:
            flash("This task is no longer available.", "warning")
    return redirect(url_for("dashboard"))

@app.route("/freelancer/order/<int:order_id>/submit", methods=["POST"])
@login_required
@role_required("freelancer")
def submit_order(order_id):
    user = get_current_user()
    f = request.files.get("completed_file")
    if not f or not f.filename or not allowed_file(f.filename):
        flash("Upload a valid completed file.", "danger")
        return redirect(url_for("dashboard"))
    with db() as con:
        order = con.execute("SELECT * FROM orders WHERE id=? AND freelancer_id=?",(order_id,user["id"])).fetchone()
        if not order: abort(404)
        saved = secrets.token_hex(12) + "_" + secure_filename(f.filename)
        f.save(os.path.join(UPLOAD_DIR,saved))
        con.execute("UPDATE orders SET submitted_file=?,status='Submitted' WHERE id=?",(saved,order_id))
    flash("Work submitted for admin quality review.", "success")
    return redirect(url_for("dashboard"))

@app.route("/admin/order/<int:order_id>/approve", methods=["POST"])
@login_required
@role_required("admin")
def approve_order(order_id):
    with db() as con:
        order = con.execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone()
        if not order or order["status"] != "Submitted" or not order["freelancer_id"]:
            abort(400)
        exists = con.execute("SELECT id FROM payouts WHERE order_id=?",(order_id,)).fetchone()
        if not exists:
            service_amount = float(order["amount"])
            commission = round(service_amount * COMMISSION_RATE, 2)
            net = round(service_amount - commission, 2)
            con.execute("INSERT INTO payouts(order_id,freelancer_id,gross,commission,net,status,created_at) VALUES(?,?,?,?,?,?,?)",
                (order_id,order["freelancer_id"],service_amount,commission,net,"Pending",""))
        con.execute("UPDATE orders SET status='Approved' WHERE id=?",(order_id,))
    flash("Work approved. Freelancer payout recorded as pending; transfer it through your approved payout provider.", "success")
    return redirect(url_for("dashboard"))

@app.route("/admin/payout/<int:payout_id>/mark-paid", methods=["POST"])
@login_required
@role_required("admin")
def mark_paid(payout_id):
    with db() as con:
        con.execute("UPDATE payouts SET status='Marked paid' WHERE id=?",(payout_id,))
    flash("Payout marked as paid. Ensure the actual bank/UPI transfer is completed and recorded.", "success")
    return redirect(url_for("dashboard"))

@app.route("/files/<path:filename>")
@login_required
def private_file(filename):
    user = get_current_user()
    # Only admin can access all files; others should access only their own order attachments.
    with db() as con:
        if user["role"] == "admin":
            ok = True
        else:
            ok = con.execute("""SELECT 1 FROM orders WHERE (customer_id=? OR freelancer_id=?)
                AND (upload_name=? OR submitted_file=?)""",(user["id"],user["id"],filename,filename)).fetchone() is not None
    if not ok: abort(403)
    return send_from_directory(UPLOAD_DIR, filename, as_attachment=True)

@app.errorhandler(403)
def forbidden(e): return render_template("message.html", title="Access denied", message="You do not have permission to view this page."), 403

@app.errorhandler(404)
def not_found(e): return render_template("message.html", title="Not found", message="The requested page could not be found."), 404

with app.app_context():
    init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
