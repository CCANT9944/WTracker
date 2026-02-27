import os
from app import app, db

# make sure the instance folder exists so SQLite can create the file
basedir = os.path.abspath(os.path.dirname(__file__))
inst_dir = os.path.join(basedir, 'instance')
os.makedirs(inst_dir, exist_ok=True)

with app.app_context():
    db.create_all()

print("Database created successfully!")

