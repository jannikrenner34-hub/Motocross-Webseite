from flask import Flask, render_template, request, jsonify, g
import sqlite3
import os
import datetime
from flask import redirect, url_for

app = Flask(__name__)
DATABASE = 'motocross.db'

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        cursor = db.cursor()

        # Fahrer-Tabelle
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS drivers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                number TEXT NOT NULL,
                group_name TEXT NOT NULL
            )
        ''')

        # Rennen-Tabelle
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS races (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                duration_minutes INTEGER NOT NULL,
                start_time TIMESTAMP,
                end_time TIMESTAMP,
                status TEXT DEFAULT 'setup' -- setup, running, finished
            )
        ''')

        # Runden-Tabelle
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS laps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                race_id INTEGER NOT NULL,
                driver_id INTEGER NOT NULL,
                lap_time TIMESTAMP NOT NULL,
                lap_number INTEGER NOT NULL,
                FOREIGN KEY(race_id) REFERENCES races(id),
                FOREIGN KEY(driver_id) REFERENCES drivers(id)
            )
        ''')
        db.commit()

@app.route('/')
def index():
    db = get_db()
    cursor = db.cursor()
    cursor.execute("SELECT * FROM drivers ORDER BY group_name, number")
    drivers = cursor.fetchall()

    cursor.execute("SELECT DISTINCT group_name FROM drivers")
    groups = [row['group_name'] for row in cursor.fetchall()]

    return render_template('setup.html', drivers=drivers, groups=groups)

@app.route('/add_driver', methods=['POST'])
def add_driver():
    name = request.form.get('name')
    number = request.form.get('number')
    group_name = request.form.get('group_name')

    if name and number and group_name:
        db = get_db()
        cursor = db.cursor()
        cursor.execute("INSERT INTO drivers (name, number, group_name) VALUES (?, ?, ?)",
                       (name, number, group_name))
        db.commit()
    return redirect(url_for('index'))

@app.route('/delete_driver/<int:driver_id>', methods=['POST'])
def delete_driver(driver_id):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("DELETE FROM drivers WHERE id = ?", (driver_id,))
    db.commit()
    return redirect(url_for('index'))

@app.route('/setup_race', methods=['POST'])
def setup_race():
    group_name = request.form.get('group_name')
    duration = request.form.get('duration_minutes')

    if group_name and duration:
        db = get_db()
        cursor = db.cursor()
        # Beende alle alten Setup-Rennen
        cursor.execute("UPDATE races SET status = 'finished' WHERE status != 'finished'")

        # Erstelle neues Rennen
        cursor.execute("INSERT INTO races (group_name, duration_minutes, status) VALUES (?, ?, 'setup')",
                       (group_name, int(duration)))
        db.commit()
        return redirect(url_for('race'))
    return redirect(url_for('index'))

@app.route('/race')
def race():
    db = get_db()
    cursor = db.cursor()
    # Hole aktuelles Rennen
    cursor.execute("SELECT * FROM races ORDER BY id DESC LIMIT 1")
    current_race = cursor.fetchone()

    if not current_race:
        return redirect(url_for('index'))

    # Hole Fahrer und ihre bisherigen Runden im aktuellen Rennen
    cursor.execute('''
        SELECT d.*,
               COUNT(l.id) as lap_count,
               MAX(l.lap_time) as last_lap_time
        FROM drivers d
        LEFT JOIN laps l ON d.id = l.driver_id AND l.race_id = ?
        WHERE d.group_name = ?
        GROUP BY d.id
        ORDER BY lap_count DESC, last_lap_time ASC, d.number ASC
    ''', (current_race['id'], current_race['group_name']))

    drivers = [dict(row) for row in cursor.fetchall()]

    # Konvertiere Zeitstempel für die Frontend-Sortierung
    for d in drivers:
        if d['last_lap_time']:
            dt = datetime.datetime.fromisoformat(d['last_lap_time'])
            d['last_lap_timestamp'] = dt.timestamp() * 1000
        else:
            d['last_lap_timestamp'] = 0

    return render_template('race.html', race=current_race, drivers=drivers)

@app.route('/start_race/<int:race_id>', methods=['POST'])
def start_race(race_id):
    db = get_db()
    cursor = db.cursor()
    now = datetime.datetime.now().isoformat()
    cursor.execute("UPDATE races SET status = 'running', start_time = ? WHERE id = ?", (now, race_id))
    db.commit()
    return redirect(url_for('race'))

@app.route('/stop_race/<int:race_id>', methods=['POST'])
def stop_race(race_id):
    db = get_db()
    cursor = db.cursor()
    now = datetime.datetime.now().isoformat()
    cursor.execute("UPDATE races SET status = 'finished', end_time = ? WHERE id = ?", (now, race_id))
    db.commit()
    return redirect(url_for('race'))

@app.route('/log_lap/<int:race_id>/<int:driver_id>', methods=['POST'])
def log_lap(race_id, driver_id):
    db = get_db()
    cursor = db.cursor()
    now = datetime.datetime.now().isoformat()

    # Rundenanzahl ermitteln
    cursor.execute("SELECT COUNT(*) as count FROM laps WHERE race_id = ? AND driver_id = ?", (race_id, driver_id))
    lap_count = cursor.fetchone()['count'] + 1

    cursor.execute("INSERT INTO laps (race_id, driver_id, lap_time, lap_number) VALUES (?, ?, ?, ?)",
                   (race_id, driver_id, now, lap_count))
    db.commit()

    return jsonify({"success": True, "lap_number": lap_count})

@app.route('/liveticker')
def liveticker():
    return render_template('liveticker.html')

@app.route('/camera')
def camera():
    return render_template('camera.html')

@app.route('/api/ticker_data')
def ticker_data():
    db = get_db()
    cursor = db.cursor()

    cursor.execute("SELECT * FROM races ORDER BY id DESC LIMIT 1")
    current_race = cursor.fetchone()

    if not current_race:
        return jsonify({"race": None, "drivers": []})

    cursor.execute('''
        SELECT d.id, d.name, d.number,
               COUNT(l.id) as lap_count,
               MAX(l.lap_time) as last_lap_time
        FROM drivers d
        LEFT JOIN laps l ON d.id = l.driver_id AND l.race_id = ?
        WHERE d.group_name = ?
        GROUP BY d.id
        ORDER BY lap_count DESC, last_lap_time ASC, d.number ASC
    ''', (current_race['id'], current_race['group_name']))

    drivers = [dict(row) for row in cursor.fetchall()]
    return jsonify({
        "race": dict(current_race),
        "drivers": drivers
    })

if __name__ == '__main__':
    if not os.path.exists(DATABASE):
        init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)
