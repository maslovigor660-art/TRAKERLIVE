import os
import sqlite3
from flask import Flask, render_template, redirect, url_for, request, flash, g
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('SESSION_SECRET', 'dev-secret-change-me')

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Войди, чтобы открыть дашборд.'

DATABASE = 'users.db'

# ── Database ──────────────────────────────────────────────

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
        ''')
        db.commit()

# ── User model ────────────────────────────────────────────

class User(UserMixin):
    def __init__(self, row):
        self.id       = row['id']
        self.username = row['username']
        self.email    = row['email']

@login_manager.user_loader
def load_user(user_id):
    row = get_db().execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    return User(row) if row else None

# ── Routes ────────────────────────────────────────────────

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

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
        if not username or not email or not password:
            error = 'Заполни все поля.'
        elif len(username) < 3:
            error = 'Имя пользователя — минимум 3 символа.'
        elif len(password) < 6:
            error = 'Пароль — минимум 6 символов.'
        elif password != confirm:
            error = 'Пароли не совпадают.'
        else:
            db = get_db()
            if db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone():
                error = 'Это имя уже занято.'
            elif db.execute('SELECT id FROM users WHERE email = ?', (email,)).fetchone():
                error = 'Этот email уже зарегистрирован.'

        if error:
            flash(error, 'error')
        else:
            pw_hash = generate_password_hash(password)
            db = get_db()
            db.execute('INSERT INTO users (username, email, password) VALUES (?, ?, ?)',
                       (username, email, pw_hash))
            db.commit()
            row = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
            login_user(User(row))
            flash(f'Добро пожаловать, {username}! 🎉', 'success')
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

        db  = get_db()
        row = db.execute(
            'SELECT * FROM users WHERE username = ? OR email = ?',
            (login_id, login_id.lower())
        ).fetchone()

        if row and check_password_hash(row['password'], password):
            login_user(User(row), remember=remember)
            next_page = request.args.get('next') or url_for('dashboard')
            return redirect(next_page)
        else:
            flash('Неверный логин или пароль.', 'error')

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', user=current_user)

# ── Run ───────────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=8080, debug=False)
