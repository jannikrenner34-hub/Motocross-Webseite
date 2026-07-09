import pytest
from app import app, init_db, get_db
import sqlite3
import os

@pytest.fixture
def client():
    app.config['TESTING'] = True
    app.config['DATABASE'] = 'test_motocross.db'

    # Overwrite the DATABASE constant in the app
    import app as my_app
    my_app.DATABASE = 'test_motocross.db'

    with app.test_client() as client:
        with app.app_context():
            init_db()
        yield client

    os.remove('test_motocross.db')

def test_index_page(client):
    rv = client.get('/')
    assert b'Fahrer hinzuf' in rv.data

def test_add_driver(client):
    rv = client.post('/add_driver', data=dict(
        name='Test Driver',
        number='99',
        group_name='TestGroup'
    ), follow_redirects=True)
    assert b'Test Driver' in rv.data
    assert b'99' in rv.data

def test_setup_race(client):
    # First add a driver
    client.post('/add_driver', data=dict(name='D1', number='1', group_name='G1'))

    # Then setup a race
    rv = client.post('/setup_race', data=dict(
        group_name='G1',
        duration_minutes=20
    ), follow_redirects=True)

    assert b'Rennen: G1 (20 Minuten)' in rv.data
    assert b'Rennen Starten' in rv.data
