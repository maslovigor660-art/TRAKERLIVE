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

# ── DB ───────────────────────────────────────────────────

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
            CREATE TABLE IF NOT EXISTS tasks (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id  INTEGER NOT NULL,
                title    TEXT    NOT NULL,
                priority TEXT    NOT NULL DEFAULT 'medium',
                status   TEXT    NOT NULL DEFAULT 'todo',
                created  DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS habits (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name    TEXT    NOT NULL,
                created DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS habit_logs (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                habit_id INTEGER NOT NULL,
                date     TEXT    NOT NULL,
                done     INTEGER NOT NULL DEFAULT 0,
                UNIQUE(habit_id, date),
                FOREIGN KEY(habit_id) REFERENCES habits(id)
            );
            CREATE TABLE IF NOT EXISTS goals (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id  INTEGER NOT NULL,
                name     TEXT    NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                deadline TEXT,
                created  DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS mood_logs (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                mood    TEXT    NOT NULL,
                energy  INTEGER NOT NULL DEFAULT 50,
                note    TEXT,
                date    TEXT    NOT NULL,
                created DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS time_entries (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id  INTEGER NOT NULL,
                category TEXT    NOT NULL,
                hours    REAL    NOT NULL,
                date     TEXT    NOT NULL,
                created  DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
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

# ── User ─────────────────────────────────────────────────

class User(UserMixin):
    def __init__(self, row):
        self.id       = row['id']
        self.username = row['username']
        self.email    = row['email']

@login_manager.user_loader
def load_user(user_id):
    row = get_db().execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    return User(row) if row else None

# ── Auth ─────────────────────────────────────────────────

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
    uid = current_user.id
    today = now.isoformat()
    week_start = (now - datetime.timedelta(days=now.weekday())).isoformat()

    tasks  = db.execute('SELECT * FROM tasks WHERE user_id=? ORDER BY created DESC', (uid,)).fetchall()
    habits = db.execute('SELECT * FROM habits WHERE user_id=? ORDER BY created', (uid,)).fetchall()
    goals  = db.execute('SELECT * FROM goals WHERE user_id=? ORDER BY created DESC', (uid,)).fetchall()
    moods  = db.execute('SELECT * FROM mood_logs WHERE user_id=? ORDER BY date DESC LIMIT 7', (uid,)).fetchall()
    time_entries = db.execute(
        'SELECT category, SUM(hours) as hours FROM time_entries WHERE user_id=? AND date=? GROUP BY category',
        (uid, today)
    ).fetchall()

    # habit logs for this week
    habit_logs = {}
    for h in habits:
        logs = db.execute(
            'SELECT date, done FROM habit_logs WHERE habit_id=? AND date>=?',
            (h['id'], week_start)
        ).fetchall()
        habit_logs[h['id']] = {r['date']: r['done'] for r in logs}

    income_rows = db.execute(
        'SELECT * FROM income WHERE user_id=? AND month=? AND year=? ORDER BY created DESC',
        (uid, now.month, now.year)
    ).fetchall()
    total_income = sum(r['amount'] for r in income_rows)

    week_days = [(now - datetime.timedelta(days=now.weekday() - i)).isoformat() for i in range(7)]

    return render_template('dashboard.html',
        user=current_user, now=now, today=today,
        tasks=tasks, habits=habits, habit_logs=habit_logs,
        goals=goals, moods=moods, time_entries=time_entries,
        income_rows=income_rows, total_income=total_income,
        week_days=week_days)

# ── Tasks API ─────────────────────────────────────────────

@app.route('/tasks/add', methods=['POST'])
@login_required
def add_task():
    d = request.get_json()
    title    = d.get('title', '').strip()
    priority = d.get('priority', 'medium')
    if not title:
        return jsonify(success=False, error='Название обязательно'), 400
    db = get_db()
    db.execute('INSERT INTO tasks (user_id, title, priority) VALUES (?,?,?)',
               (current_user.id, title, priority))
    db.commit()
    row = db.execute('SELECT * FROM tasks WHERE user_id=? ORDER BY id DESC LIMIT 1', (current_user.id,)).fetchone()
    return jsonify(success=True, task={'id': row['id'], 'title': row['title'], 'priority': row['priority'], 'status': row['status']})

@app.route('/tasks/status/<int:task_id>', methods=['PATCH'])
@login_required
def update_task_status(task_id):
    d      = request.get_json()
    status = d.get('status', 'todo')
    db     = get_db()
    db.execute('UPDATE tasks SET status=? WHERE id=? AND user_id=?', (status, task_id, current_user.id))
    db.commit()
    return jsonify(success=True)

@app.route('/tasks/delete/<int:task_id>', methods=['DELETE'])
@login_required
def delete_task(task_id):
    db = get_db()
    db.execute('DELETE FROM tasks WHERE id=? AND user_id=?', (task_id, current_user.id))
    db.commit()
    return jsonify(success=True)

# ── Habits API ────────────────────────────────────────────

@app.route('/habits/add', methods=['POST'])
@login_required
def add_habit():
    d    = request.get_json()
    name = d.get('name', '').strip()
    if not name:
        return jsonify(success=False), 400
    db = get_db()
    db.execute('INSERT INTO habits (user_id, name) VALUES (?,?)', (current_user.id, name))
    db.commit()
    row = db.execute('SELECT * FROM habits WHERE user_id=? ORDER BY id DESC LIMIT 1', (current_user.id,)).fetchone()
    return jsonify(success=True, habit={'id': row['id'], 'name': row['name']})

@app.route('/habits/delete/<int:habit_id>', methods=['DELETE'])
@login_required
def delete_habit(habit_id):
    db = get_db()
    db.execute('DELETE FROM habit_logs WHERE habit_id=?', (habit_id,))
    db.execute('DELETE FROM habits WHERE id=? AND user_id=?', (habit_id, current_user.id))
    db.commit()
    return jsonify(success=True)

@app.route('/habits/toggle', methods=['POST'])
@login_required
def toggle_habit():
    d        = request.get_json()
    habit_id = d.get('habit_id')
    date     = d.get('date')
    db       = get_db()
    # check ownership
    if not db.execute('SELECT id FROM habits WHERE id=? AND user_id=?', (habit_id, current_user.id)).fetchone():
        return jsonify(success=False), 403
    existing = db.execute('SELECT done FROM habit_logs WHERE habit_id=? AND date=?', (habit_id, date)).fetchone()
    if existing:
        new_done = 0 if existing['done'] else 1
        db.execute('UPDATE habit_logs SET done=? WHERE habit_id=? AND date=?', (new_done, habit_id, date))
    else:
        new_done = 1
        db.execute('INSERT INTO habit_logs (habit_id, date, done) VALUES (?,?,1)', (habit_id, date))
    db.commit()
    return jsonify(success=True, done=new_done)

# ── Goals API ─────────────────────────────────────────────

@app.route('/goals/add', methods=['POST'])
@login_required
def add_goal():
    d        = request.get_json()
    name     = d.get('name', '').strip()
    deadline = d.get('deadline', '').strip() or None
    if not name:
        return jsonify(success=False), 400
    db = get_db()
    db.execute('INSERT INTO goals (user_id, name, deadline) VALUES (?,?,?)', (current_user.id, name, deadline))
    db.commit()
    row = db.execute('SELECT * FROM goals WHERE user_id=? ORDER BY id DESC LIMIT 1', (current_user.id,)).fetchone()
    return jsonify(success=True, goal={'id': row['id'], 'name': row['name'], 'progress': 0, 'deadline': row['deadline']})

@app.route('/goals/progress/<int:goal_id>', methods=['PATCH'])
@login_required
def update_goal_progress(goal_id):
    d        = request.get_json()
    progress = max(0, min(100, int(d.get('progress', 0))))
    db       = get_db()
    db.execute('UPDATE goals SET progress=? WHERE id=? AND user_id=?', (progress, goal_id, current_user.id))
    db.commit()
    return jsonify(success=True, progress=progress)

@app.route('/goals/delete/<int:goal_id>', methods=['DELETE'])
@login_required
def delete_goal(goal_id):
    db = get_db()
    db.execute('DELETE FROM goals WHERE id=? AND user_id=?', (goal_id, current_user.id))
    db.commit()
    return jsonify(success=True)

# ── Mood API ──────────────────────────────────────────────

@app.route('/mood/add', methods=['POST'])
@login_required
def add_mood():
    d      = request.get_json()
    mood   = d.get('mood', '😊')
    energy = max(0, min(100, int(d.get('energy', 50))))
    note   = d.get('note', '').strip()
    date   = d.get('date', datetime.date.today().isoformat())
    db     = get_db()
    db.execute('INSERT INTO mood_logs (user_id, mood, energy, note, date) VALUES (?,?,?,?,?)',
               (current_user.id, mood, energy, note, date))
    db.commit()
    row = db.execute('SELECT * FROM mood_logs WHERE user_id=? ORDER BY id DESC LIMIT 1', (current_user.id,)).fetchone()
    return jsonify(success=True, entry={'id': row['id'], 'mood': row['mood'], 'energy': row['energy'], 'note': row['note'], 'date': row['date']})

@app.route('/mood/delete/<int:entry_id>', methods=['DELETE'])
@login_required
def delete_mood(entry_id):
    db = get_db()
    db.execute('DELETE FROM mood_logs WHERE id=? AND user_id=?', (entry_id, current_user.id))
    db.commit()
    return jsonify(success=True)

# ── Time API ──────────────────────────────────────────────

@app.route('/time/add', methods=['POST'])
@login_required
def add_time():
    d        = request.get_json()
    category = d.get('category', '').strip()
    hours    = float(d.get('hours', 0))
    date     = d.get('date', datetime.date.today().isoformat())
    if not category or hours <= 0:
        return jsonify(success=False), 400
    db = get_db()
    db.execute('INSERT INTO time_entries (user_id, category, hours, date) VALUES (?,?,?,?)',
               (current_user.id, category, hours, date))
    db.commit()
    row = db.execute('SELECT * FROM time_entries WHERE user_id=? ORDER BY id DESC LIMIT 1', (current_user.id,)).fetchone()
    return jsonify(success=True, entry={'id': row['id'], 'category': row['category'], 'hours': row['hours']})

@app.route('/time/delete/<int:entry_id>', methods=['DELETE'])
@login_required
def delete_time(entry_id):
    db = get_db()
    db.execute('DELETE FROM time_entries WHERE id=? AND user_id=?', (entry_id, current_user.id))
    db.commit()
    return jsonify(success=True)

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
    rows  = db.execute('SELECT * FROM income WHERE user_id=? AND month=? AND year=? ORDER BY created DESC',
                       (current_user.id, month, year)).fetchall()
    total   = sum(r['amount'] for r in rows)
    entries = [{'id': r['id'], 'amount': r['amount'], 'source': r['source']} for r in rows]
    return jsonify(success=True, total=total, entries=entries)

@app.route('/income/delete/<int:income_id>', methods=['DELETE'])
@login_required
def delete_income(income_id):
    db  = get_db()
    row = db.execute('SELECT * FROM income WHERE id=? AND user_id=?', (income_id, current_user.id)).fetchone()
    if not row:
        return jsonify(success=False), 404
    db.execute('DELETE FROM income WHERE id=?', (income_id,))
    db.commit()
    now   = datetime.date.today()
    rows  = db.execute('SELECT * FROM income WHERE user_id=? AND month=? AND year=? ORDER BY created DESC',
                       (current_user.id, now.month, now.year)).fetchall()
    total   = sum(r['amount'] for r in rows)
    entries = [{'id': r['id'], 'amount': r['amount'], 'source': r['source']} for r in rows]
    return jsonify(success=True, total=total, entries=entries)

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=False)
