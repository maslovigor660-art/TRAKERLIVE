import os
import sqlite3
import datetime
from flask import Flask, render_template, redirect, url_for, request, flash, g, jsonify
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('SESSION_SECRET', 'dev-secret-change-me')

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = ''

DATABASE = 'users.db'

# ── DB helpers ────────────────────────────────────────────

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_db(exc):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT    NOT NULL UNIQUE,
                email    TEXT    NOT NULL UNIQUE,
                password TEXT    NOT NULL,
                created  DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS income (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount  REAL    NOT NULL,
                source  TEXT    NOT NULL DEFAULT 'Основной',
                month   INTEGER NOT NULL,
                year    INTEGER NOT NULL,
                created DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
        ''')
        db.commit()

# ── User ──────────────────────────────────────────────────

class User(UserMixin):
    def __init__(self, row):
        self.id       = row['id']
        self.username = row['username']
        self.email    = row['email']

@login_manager.user_loader
def load_user(user_id):
    row = get_db().execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    return User(row) if row else None

# ── Auth routes ───────────────────────────────────────────

@app.route('/')
def index():
    return redirect(url_for('dashboard') if current_user.is_authenticated else url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm', '')
        error = None
        if not all([username, email, password]):
            error = 'Заполни все поля.'
        elif len(username) < 3:
            error = 'Имя — минимум 3 символа.'
        elif len(password) < 6:
            error = 'Пароль — минимум 6 символов.'
        elif password != confirm:
            error = 'Пароли не совпадают.'
        else:
            db = get_db()
            if db.execute('SELECT id FROM users WHERE username=?', (username,)).fetchone():
                error = 'Имя уже занято.'
            elif db.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone():
                error = 'Email уже зарегистрирован.'
        if error:
            flash(error, 'error')
        else:
            db = get_db()
            db.execute('INSERT INTO users (username, email, password) VALUES (?,?,?)',
                       (username, email, generate_password_hash(password)))
            db.commit()
            row = db.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
            login_user(User(row))
            return redirect(url_for('dashboard'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        login_id = request.form.get('login', '').strip()
        password = request.form.get('password', '')
        remember = bool(request.form.get('remember'))
        row = get_db().execute(
            'SELECT * FROM users WHERE username=? OR email=?',
            (login_id, login_id.lower())
        ).fetchone()
        if row and check_password_hash(row['password'], password):
            login_user(User(row), remember=remember)
            return redirect(request.args.get('next') or url_for('dashboard'))
        flash('Неверный логин или пароль.', 'error')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# ── Dashboard ─────────────────────────────────────────────

@app.route('/dashboard')
@login_required
def dashboard():
    now = datetime.date.today()
    db  = get_db()
    # Income records for current month
    income_rows = db.execute(
        'SELECT * FROM income WHERE user_id=? AND month=? AND year=? ORDER BY created DESC',
        (current_user.id, now.month, now.year)
    ).fetchall()
    total_income = sum(r['amount'] for r in income_rows)
    # All-time income list (last 3 months)
    all_income = db.execute(
        '''SELECT * FROM income WHERE user_id=?
           ORDER BY year DESC, month DESC, created DESC LIMIT 50''',
        (current_user.id,)
    ).fetchall()
    return render_template('dashboard.html',
                           user=current_user,
                           income_rows=income_rows,
                           total_income=total_income,
                           all_income=all_income,
                           now=now)

# ── Income API ────────────────────────────────────────────

@app.route('/income/add', methods=['POST'])
@login_required
def add_income():
    data   = request.get_json()
    amount = float(data.get('amount', 0))
    source = data.get('source', 'Основной').strip() or 'Основной'
    month  = int(data.get('month', datetime.date.today().month))
    year   = int(data.get('year',  datetime.date.today().year))
    if amount <= 0:
        return jsonify(success=False, error='Сумма должна быть больше 0'), 400
    db = get_db()
    db.execute('INSERT INTO income (user_id, amount, source, month, year) VALUES (?,?,?,?,?)',
               (current_user.id, amount, source, month, year))
    db.commit()
    # Return updated total
    rows = db.execute(
        'SELECT * FROM income WHERE user_id=? AND month=? AND year=? ORDER BY created DESC',
        (current_user.id, month, year)
    ).fetchall()
    total = sum(r['amount'] for r in rows)
    entries = [{'id': r['id'], 'amount': r['amount'], 'source': r['source']} for r in rows]
    return jsonify(success=True, total=total, entries=entries)

@app.route('/income/delete/<int:income_id>', methods=['DELETE'])
@login_required
def delete_income(income_id):
    db  = get_db()
    row = db.execute('SELECT * FROM income WHERE id=? AND user_id=?',
                     (income_id, current_user.id)).fetchone()
    if not row:
        return jsonify(success=False), 404
    db.execute('DELETE FROM income WHERE id=?', (income_id,))
    db.commit()
    now  = datetime.date.today()
    rows = db.execute(
        'SELECT * FROM income WHERE user_id=? AND month=? AND year=? ORDER BY created DESC',
        (current_user.id, now.month, now.year)
    ).fetchall()
    total   = sum(r['amount'] for r in rows)
    entries = [{'id': r['id'], 'amount': r['amount'], 'source': r['source']} for r in rows]
    return jsonify(success=True, total=total, entries=entries)

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=False)
