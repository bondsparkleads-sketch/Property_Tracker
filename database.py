import sqlite3
from datetime import datetime
import pandas as pd

DB_NAME = "pretoria_properties.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS properties (
            listing_id TEXT PRIMARY KEY,
            title TEXT,
            suburb TEXT,
            url TEXT,
            initial_price REAL,
            current_price REAL,
            market_value REAL,
            est_rent REAL,
            rates REAL,
            levies REAL,
            price_dropped INTEGER DEFAULT 0,
            drop_amount REAL DEFAULT 0,
            last_updated TEXT
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            listing_id TEXT,
            price REAL,
            recorded_date TEXT
        )
    ''')
    conn.commit()
    conn.close()

def upsert_property(data: dict):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    c.execute("SELECT initial_price, current_price FROM properties WHERE listing_id = ?", (data['listing_id'],))
    row = c.fetchone()
    
    if row is None:
        c.execute('''
            INSERT INTO properties (
                listing_id, title, suburb, url, initial_price, current_price,
                market_value, est_rent, rates, levies, price_dropped, drop_amount, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
        ''', (
            data['listing_id'], data['title'], data['suburb'], data['url'],
            data['current_price'], data['current_price'], data['market_value'],
            data['est_rent'], data['rates'], data['levies'], now
        ))
        c.execute("INSERT INTO price_history (listing_id, price, recorded_date) VALUES (?, ?, ?)",
                  (data['listing_id'], data['current_price'], now))
    else:
        initial_price, old_price = row
        new_price = data['current_price']
        dropped = 1 if new_price < initial_price else 0
        drop_amt = max(0.0, initial_price - new_price)
        
        c.execute('''
            UPDATE properties SET
                title = ?, suburb = ?, url = ?, current_price = ?,
                market_value = ?, est_rent = ?, rates = ?, levies = ?,
                price_dropped = ?, drop_amount = ?, last_updated = ?
            WHERE listing_id = ?
        ''', (
            data['title'], data['suburb'], data['url'], new_price,
            data['market_value'], data['est_rent'], data['rates'], data['levies'],
            dropped, drop_amt, now, data['listing_id']
        ))
        
        if new_price != old_price:
            c.execute("INSERT INTO price_history (listing_id, price, recorded_date) VALUES (?, ?, ?)",
                      (data['listing_id'], new_price, now))
            
    conn.commit()
    conn.close()

def load_all_properties() -> pd.DataFrame:
    conn = sqlite3.connect(DB_NAME)
    df = pd.read_sql_query("SELECT * FROM properties", conn)
    conn.close()
    return df
