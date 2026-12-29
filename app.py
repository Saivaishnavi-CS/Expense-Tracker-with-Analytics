from flask import Flask, request, jsonify, render_template
import sqlite3
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / 'expenses.db'

app = Flask(__name__, template_folder=str(BASE_DIR), static_folder=str(BASE_DIR))


def get_db_connection():
    conn = sqlite3.connect(str(DATABASE))
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db():
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                category TEXT NOT NULL,
                date TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS app_settings (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                salary REAL NOT NULL DEFAULT 0
            )
        ''')

        cursor.execute('SELECT id FROM users ORDER BY id LIMIT 1')
        user = cursor.fetchone()
        if user is None:
            cursor.execute(
                'INSERT INTO users (username, email) VALUES (?, ?)',
                ('shiri', 'shiri@example.com')
            )

        cursor.execute('SELECT id FROM app_settings WHERE id = 1')
        if cursor.fetchone() is None:
            cursor.execute(
                'INSERT INTO app_settings (id, salary) VALUES (1, 0)'
            )

        conn.commit()
    finally:
        conn.close()


def get_default_user_id(conn):
    row = conn.execute('SELECT id FROM users ORDER BY id LIMIT 1').fetchone()
    return int(row['id']) if row else None


def valid_date(value):
    try:
        datetime.strptime(value, '%Y-%m-%d')
        return True
    except (TypeError, ValueError):
        return False


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok', 'database': str(DATABASE.name)})


@app.route('/api/settings', methods=['GET', 'PUT'])
def settings():
    conn = get_db_connection()
    try:
        if request.method == 'GET':
            row = conn.execute(
                'SELECT salary FROM app_settings WHERE id = 1'
            ).fetchone()
            return jsonify({'salary': float(row['salary']) if row else 0})

        data = request.get_json(silent=True) or {}
        try:
            salary = float(data.get('salary', 0))
        except (TypeError, ValueError):
            return jsonify({'error': 'Salary must be a valid number.'}), 400

        if salary < 0:
            return jsonify({'error': 'Salary cannot be negative.'}), 400

        conn.execute(
            'INSERT INTO app_settings (id, salary) VALUES (1, ?) '
            'ON CONFLICT(id) DO UPDATE SET salary = excluded.salary',
            (salary,)
        )
        conn.commit()
        return jsonify({'status': 'success', 'salary': salary})
    finally:
        conn.close()


@app.route('/api/expenses', methods=['GET', 'POST'])
def handle_expenses():
    conn = get_db_connection()
    try:
        user_id = get_default_user_id(conn)
        if user_id is None:
            return jsonify({'error': 'No application user is configured.'}), 500

        if request.method == 'POST':
            data = request.get_json(silent=True) or {}

            title = str(data.get('title', '')).strip()
            category = str(data.get('category', '')).strip()
            date = str(data.get('date', '')).strip()

            try:
                amount = float(data.get('amount'))
            except (TypeError, ValueError):
                return jsonify({'error': 'Amount must be a valid number.'}), 400

            if not title:
                return jsonify({'error': 'Title is required.'}), 400
            if amount <= 0:
                return jsonify({'error': 'Amount must be greater than zero.'}), 400
            if not category:
                return jsonify({'error': 'Category is required.'}), 400
            if not date:
                date = datetime.today().strftime('%Y-%m-%d')
            if not valid_date(date):
                return jsonify({'error': 'Date must use YYYY-MM-DD format.'}), 400

            cursor = conn.execute(
                '''INSERT INTO expenses
                   (user_id, title, amount, category, date)
                   VALUES (?, ?, ?, ?, ?)''',
                (user_id, title, amount, category, date)
            )
            conn.commit()

            row = conn.execute(
                'SELECT * FROM expenses WHERE id = ?',
                (cursor.lastrowid,)
            ).fetchone()

            return jsonify(dict(row)), 201

        rows = conn.execute(
            'SELECT * FROM expenses WHERE user_id = ? ORDER BY date DESC, id DESC',
            (user_id,)
        ).fetchall()

        return jsonify([dict(row) for row in rows])
    finally:
        conn.close()


@app.route('/api/expenses/<int:expense_id>', methods=['DELETE'])
def delete_expense(expense_id):
    conn = get_db_connection()
    try:
        user_id = get_default_user_id(conn)
        if user_id is None:
            return jsonify({'error': 'No application user is configured.'}), 500

        cursor = conn.execute(
            'DELETE FROM expenses WHERE id = ? AND user_id = ?',
            (expense_id, user_id)
        )
        conn.commit()

        if cursor.rowcount == 0:
            return jsonify({'error': 'Transaction not found.'}), 404

        return jsonify({'status': 'success'})
    finally:
        conn.close()


@app.route('/api/analytics', methods=['GET'])
def get_analytics():
    conn = get_db_connection()
    try:
        rows = conn.execute('''
            SELECT category, SUM(amount) AS total
            FROM expenses
            GROUP BY category
            ORDER BY total DESC
        ''').fetchall()

        return jsonify({row['category']: float(row['total']) for row in rows})
    finally:
        conn.close()


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'API endpoint not found.'}), 404
    return error


@app.errorhandler(500)
def internal_error(error):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Internal server error.'}), 500
    return error


if __name__ == '__main__':
    init_db()
    print('Database synced successfully.')
    print('Open http://127.0.0.1:5000 in your browser.')
    app.run(host='127.0.0.1', port=5000, debug=False)
