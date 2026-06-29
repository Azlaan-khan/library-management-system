import sqlite3

conn = sqlite3.connect('library.db')
cursor = conn.cursor()

cursor.execute('''CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL
)''')

# Insert a demo user (username: admin, password: admin123)
cursor.execute('INSERT OR IGNORE INTO users (username, password) VALUES (?, ?)',
               ('admin', 'admin123'))

conn.commit()
conn.close()

print("Database and user created successfully.")
