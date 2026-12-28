import csv
import io
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Flask, abort, flash, g, redirect, render_template, request, Response, session, url_for
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get('PLANIT_DATABASE', str(ROOT / 'assignments.db')))
STATUSES = ('pending', 'in progress', 'completed')
PRIORITIES = ('low', 'medium', 'high')

# Keep the secret across restarts; never commit it to Git.
def get_secret():
    if os.environ.get('PLANIT_SECRET_KEY'):
        return os.environ['PLANIT_SECRET_KEY']
    path = ROOT / '.secret_key'
    if not path.exists():
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, 'w') as file:
                file.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    return path.read_text().strip()

app.secret_key = get_secret()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')


def connect_database():
    connection = sqlite3.connect(DATABASE, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def now():
    return datetime.now().isoformat(timespec='seconds')


# Upgrade the old database in place, without deleting assignments.
def create_database():
    connection = connect_database()
    try:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assignment TEXT NOT NULL,
                course TEXT NOT NULL,
                deadline TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT DEFAULT 'pending'
            );
        """)
        columns = {row['name'] for row in connection.execute('PRAGMA table_info(assignments)')}
        if not {'assignment', 'course', 'deadline', 'priority', 'status'}.issubset(columns):
            raise RuntimeError('This database uses an older, incompatible assignment schema. Back it up before migrating.')
        for name, definition in {
            'notes': "TEXT NOT NULL DEFAULT ''",
            'user_id': 'INTEGER REFERENCES users(id)',
            'created_at': 'TEXT',
            'completed_at': 'TEXT',
            'deleted_at': 'TEXT',
        }.items():
            if name not in columns:
                connection.execute(f'ALTER TABLE assignments ADD COLUMN {name} {definition}')
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS subtasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assignment_id INTEGER NOT NULL REFERENCES assignments(id),
                title TEXT NOT NULL,
                done INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_user ON assignments(user_id, deleted_at);
        """)
        connection.execute("UPDATE assignments SET status = lower(status), priority = lower(priority)")
        connection.commit()
    finally:
        connection.close()


@app.before_request
def prepare_request():
    g.db = connect_database()
    g.user = None
    if session.get('user_id'):
        g.user = g.db.execute('SELECT id, username FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    if request.method == 'POST':
        if not secrets.compare_digest(session['csrf_token'], request.form.get('csrf_token', '')):
            abort(400, 'Invalid form token. Refresh and try again.')
    if request.endpoint not in ('login', 'register', 'static') and g.user is None:
        return redirect(url_for('login'))


@app.teardown_appcontext
def close_database(error):
    if 'db' in g:
        g.db.close()


@app.context_processor
def template_context():
    return {'csrf_token': session.get('csrf_token', '')}


def record(message):
    g.db.execute('INSERT INTO activity (user_id, message, created_at) VALUES (?, ?, ?)',
                 (g.user['id'], message, now()))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if g.user:
        return redirect('/')
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not 3 <= len(username) <= 40 or not 8 <= len(password) <= 128:
            flash('Use a 3–40 character username and an 8–128 character password.')
        else:
            try:
                g.db.execute('BEGIN IMMEDIATE')
                first_user = g.db.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0
                # Use PBKDF2 because some macOS Python builds do not provide scrypt.
                password_hash = generate_password_hash(
                    password, method='pbkdf2:sha256:1000000'
                )
                result = g.db.execute(
                    'INSERT INTO users (username, password_hash) VALUES (?, ?)',
                    (username, password_hash)
                )
                user_id = result.lastrowid
                # On the first local account only, keep the existing assignments.
                if first_user:
                    g.db.execute('UPDATE assignments SET user_id = ? WHERE user_id IS NULL', (user_id,))
                g.db.commit()
                session.clear()
                session['user_id'] = user_id
                return redirect('/')
            except sqlite3.IntegrityError:
                g.db.rollback()
                flash('That username is already taken.')
    return render_template('auth.html', register=True)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if g.user:
        return redirect('/')
    if request.method == 'POST':
        user = g.db.execute('SELECT * FROM users WHERE username = ?',
                            (request.form.get('username', '').strip(),)).fetchone()
        if user and check_password_hash(user['password_hash'], request.form.get('password', '')):
            session.clear()
            session['user_id'] = user['id']
            return redirect('/')
        flash('Incorrect username or password.')
    return render_template('auth.html', register=False)


@app.post('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


def owned_task(task_id, deleted=False):
    task = g.db.execute('SELECT * FROM assignments WHERE id = ? AND user_id = ?',
                        (task_id, g.user['id'])).fetchone()
    if task is None or bool(task['deleted_at']) != deleted:
        abort(404)
    return task


def form_data():
    title = request.form.get('assignmentInput', '').strip()
    course = request.form.get('courseInput', '').strip()
    deadline = request.form.get('dueDateInput', '')
    priority = request.form.get('priorityInput', '')
    notes = request.form.get('notes', '').strip()
    if not title or len(title) > 150 or not course or len(course) > 100 or len(notes) > 3000:
        abort(400, 'Check the title, course and notes.')
    if priority not in PRIORITIES:
        abort(400, 'Invalid priority.')
    try:
        date.fromisoformat(deadline)
    except ValueError:
        abort(400, 'Invalid date.')
    return title, course, deadline, priority, notes


@app.get('/')
def home():
    uid = g.user['id']
    tasks = [dict(row) for row in g.db.execute(
        'SELECT * FROM assignments WHERE user_id = ? AND deleted_at IS NULL ORDER BY deadline, id', (uid,))]
    subtasks = g.db.execute("""
        SELECT s.* FROM subtasks s JOIN assignments a ON s.assignment_id = a.id
        WHERE a.user_id = ? AND a.deleted_at IS NULL ORDER BY s.id
    """, (uid,)).fetchall()
    by_task = {}
    for item in subtasks:
        by_task.setdefault(item['assignment_id'], []).append(dict(item))
    today = date.today()
    counts = {status: 0 for status in STATUSES}
    priorities = {priority: 0 for priority in PRIORITIES}
    courses = {}
    upcoming = []
    overdue = 0
    for task in tasks:
        task['subtasks'] = by_task.get(task['id'], [])
        task['done_subtasks'] = sum(s['done'] for s in task['subtasks'])
        counts[task['status']] = counts.get(task['status'], 0) + 1
        priorities[task['priority']] = priorities.get(task['priority'], 0) + 1
        courses[task['course']] = courses.get(task['course'], 0) + 1
        task['alert'] = ''
        try:
            days = (date.fromisoformat(task['deadline']) - today).days
        except ValueError:
            continue
        if task['status'] != 'completed':
            if days < 0:
                overdue += 1
                task['alert'] = 'Overdue'
            elif days <= 7:
                task['alert'] = 'Due today' if days == 0 else 'Due tomorrow' if days == 1 else f'Due in {days} days'
                upcoming.append(task)
    # Weekly chart counts tasks currently completed, using their last completion date.
    week = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        count = sum(t['status'] == 'completed' and (t['completed_at'] or '')[:10] == day.isoformat() for t in tasks)
        week.append({'label': day.strftime('%a'), 'count': count, 'date': day.isoformat()})
    trash = g.db.execute('SELECT * FROM assignments WHERE user_id = ? AND deleted_at IS NOT NULL ORDER BY deleted_at DESC', (uid,)).fetchall()
    activity = g.db.execute('SELECT * FROM activity WHERE user_id = ? ORDER BY id DESC LIMIT 30', (uid,)).fetchall()
    edit_id = request.args.get('edit', type=int)
    edit_task = next((task for task in tasks if task['id'] == edit_id), None)
    if edit_id is not None and edit_task is None:
        abort(404)
    return render_template('index.html', tasks=tasks, counts=counts, priorities=priorities,
                           courses=courses, upcoming=upcoming, overdue=overdue, trash=trash,
                           activity=activity, edit_task=edit_task, week=week,
                           progress=round(counts['completed'] * 100 / len(tasks)) if tasks else 0)


@app.post('/add')
def add_assignment():
    title, course, deadline, priority, notes = form_data()
    g.db.execute("""
        INSERT INTO assignments (assignment, course, deadline, priority, notes, user_id, created_at, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
    """, (title, course, deadline, priority, notes, g.user['id'], now()))
    record(f'Added {title}')
    g.db.commit()
    return redirect('/#assignments')


@app.post('/edit/<int:id>')
def edit_assignment(id):
    task = owned_task(id)
    title, course, deadline, priority, notes = form_data()
    g.db.execute('UPDATE assignments SET assignment=?, course=?, deadline=?, priority=?, notes=? WHERE id=?',
                 (title, course, deadline, priority, notes, id))
    record(f'Edited {task["assignment"]}')
    g.db.commit()
    return redirect('/#assignments')


@app.post('/status/<int:id>')
def update_status(id):
    task = owned_task(id)
    status = request.form.get('status')
    if status not in STATUSES:
        abort(400)
    if status != task['status']:
        g.db.execute('UPDATE assignments SET status=?, completed_at=? WHERE id=?',
                     (status, now() if status == 'completed' else None, id))
        record(f'Moved {task["assignment"]} to {status}')
        g.db.commit()
    if request.headers.get('X-Planit-Board') == '1':
        return '', 204
    return redirect('/#assignments')


@app.post('/delete/<int:id>')
def delete_assignment(id):
    task = owned_task(id)
    g.db.execute('UPDATE assignments SET deleted_at=? WHERE id=?', (now(), id))
    record(f'Moved {task["assignment"]} to trash')
    g.db.commit()
    return redirect('/#trash')


@app.post('/restore/<int:id>')
def restore_assignment(id):
    task = owned_task(id, deleted=True)
    g.db.execute('UPDATE assignments SET deleted_at=NULL WHERE id=?', (id,))
    record(f'Restored {task["assignment"]}')
    g.db.commit()
    return redirect('/#assignments')


@app.post('/subtask/<int:id>/add')
def add_subtask(id):
    task = owned_task(id)
    title = request.form.get('title', '').strip()
    if not title or len(title) > 150:
        abort(400)
    g.db.execute('INSERT INTO subtasks (assignment_id, title) VALUES (?, ?)', (id, title))
    record(f'Added a subtask to {task["assignment"]}')
    g.db.commit()
    return redirect(f'/#task-{id}')


@app.post('/subtask/<int:id>/toggle')
def toggle_subtask(id):
    item = g.db.execute('SELECT * FROM subtasks WHERE id=?', (id,)).fetchone()
    if not item:
        abort(404)
    task = owned_task(item['assignment_id'])
    g.db.execute('UPDATE subtasks SET done=? WHERE id=?', (1 - item['done'], id))
    record(f'Updated a subtask in {task["assignment"]}')
    g.db.commit()
    return redirect(f'/#task-{task["id"]}')


@app.post('/subtask/<int:id>/delete')
def delete_subtask(id):
    item = g.db.execute('SELECT * FROM subtasks WHERE id=?', (id,)).fetchone()
    if not item:
        abort(404)
    task = owned_task(item['assignment_id'])
    g.db.execute('DELETE FROM subtasks WHERE id=?', (id,))
    record(f'Removed a subtask from {task["assignment"]}')
    g.db.commit()
    return redirect(f'/#task-{task["id"]}')


@app.get('/export')
def export_assignments():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Assignment', 'Course', 'Deadline', 'Priority', 'Status', 'Notes'])
    for task in g.db.execute('SELECT * FROM assignments WHERE user_id=? AND deleted_at IS NULL ORDER BY deadline', (g.user['id'],)):
        values = []
        for key in ('assignment', 'course', 'deadline', 'priority', 'status', 'notes'):
            value = str(task[key] or '')
            if value.lstrip().startswith(('=', '+', '-', '@')):
                value = "'" + value
            values.append(value)
        writer.writerow(values)
    return Response(output.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=assignments.csv'})


if __name__ == '__main__':
    create_database()
    app.run(debug=True, port=5001)
