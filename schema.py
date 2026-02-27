import sqlite3, os

# use working directory rather than __file__ so script works when executed
basedir = os.getcwd()
dbfile = os.path.join(basedir, 'instance', 'wines.db')
conn = sqlite3.connect(dbfile)
cur = conn.cursor()

# show table definitions
print("schema:")
for row in cur.execute("SELECT sql FROM sqlite_master WHERE type='table'"):
    print(row[0])

# dump current rows
print("\nrows:")
for row in cur.execute("SELECT * FROM wine"):
    print(row)

conn.close()
