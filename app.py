from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
import os
import shutil

app = Flask(__name__)
# required for sessions (flash, etc.)
app.secret_key = 'replace-this-with-a-random-secret'
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'instance', 'wines.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

from datetime import datetime, UTC


def backup_database(reason='manual'):
    db_path = os.path.join(basedir, 'instance', 'wines.db')
    if not os.path.exists(db_path):
        return
    backups_dir = os.path.join(basedir, 'backups')
    os.makedirs(backups_dir, exist_ok=True)
    stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')
    backup_name = f'wines.{reason}.{stamp}.db'
    backup_path = os.path.join(backups_dir, backup_name)
    shutil.copy2(db_path, backup_path)

    # retention: keep only the newest 50 backups
    backup_files = [
        os.path.join(backups_dir, name)
        for name in os.listdir(backups_dir)
        if name.startswith('wines.') and name.endswith('.db')
    ]
    backup_files.sort(key=os.path.getmtime, reverse=True)
    for old_path in backup_files[50:]:
        try:
            os.remove(old_path)
        except OSError:
            pass


def get_latest_backup_path():
    backups_dir = os.path.join(basedir, 'backups')
    if not os.path.exists(backups_dir):
        return None
    backup_files = [
        os.path.join(backups_dir, name)
        for name in os.listdir(backups_dir)
        if name.startswith('wines.') and name.endswith('.db')
    ]
    if not backup_files:
        return None
    backup_files.sort(key=os.path.getmtime, reverse=True)
    return backup_files[0]


def list_backup_filenames():
    backups_dir = os.path.join(basedir, 'backups')
    if not os.path.exists(backups_dir):
        return []
    backup_files = [
        name
        for name in os.listdir(backups_dir)
        if name.startswith('wines.') and name.endswith('.db')
    ]
    backup_files.sort(
        key=lambda name: os.path.getmtime(os.path.join(backups_dir, name)),
        reverse=True,
    )
    return backup_files


def build_backup_options():
    options = []
    for name in list_backup_filenames():
        label = name
        # expected pattern: wines.<reason>.<YYYYMMDDTHHMMSSffffffZ>.db
        parts = name.split('.')
        if len(parts) >= 4 and parts[0] == 'wines':
            reason = parts[1]
            stamp = parts[2]
            try:
                dt = datetime.strptime(stamp, '%Y%m%dT%H%M%S%fZ')
                local = dt.strftime('%Y-%m-%d %H:%M:%S')
                label = f"{local}  |  {reason}"
            except ValueError:
                label = f"{reason}  |  {name}"
        options.append({'name': name, 'label': label})
    return options



class Wine(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    # wine name (stored lowercase for uniqueness)
    name = db.Column(db.String(150), nullable=False, unique=True)
    # optional type/category (e.g. red, rosé, white)
    wine_type = db.Column(db.String(50))
    bottle_price = db.Column(db.Float, default=0.0)
    sell_price_125 = db.Column(db.Float, default=0.0)
    sell_price_175 = db.Column(db.Float, default=0.0)
    sell_price_250 = db.Column(db.Float, default=0.0)
    sell_price_750 = db.Column(db.Float, default=0.0)
    # Inventory stored in milliliters
    total_ml = db.Column(db.Integer, default=0)


class Sale(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    wine_id = db.Column(db.Integer, db.ForeignKey('wine.id'), nullable=False)
    amount_ml = db.Column(db.Integer, nullable=False)
    quantity = db.Column(db.Integer, default=1)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    wine = db.relationship('Wine', backref='sales')


def ensure_optional_columns():
    # lightweight schema backfill for existing SQLite DBs without migrations
    with db.engine.connect() as conn:
        cols = conn.exec_driver_sql("PRAGMA table_info(wine)").fetchall()
        names = {row[1] for row in cols}
        if 'bottle_price' not in names:
            conn.exec_driver_sql("ALTER TABLE wine ADD COLUMN bottle_price FLOAT DEFAULT 0.0")
            conn.commit()
        if 'sell_price_125' not in names:
            conn.exec_driver_sql("ALTER TABLE wine ADD COLUMN sell_price_125 FLOAT DEFAULT 0.0")
            conn.commit()
        if 'sell_price_175' not in names:
            conn.exec_driver_sql("ALTER TABLE wine ADD COLUMN sell_price_175 FLOAT DEFAULT 0.0")
            conn.commit()
        if 'sell_price_250' not in names:
            conn.exec_driver_sql("ALTER TABLE wine ADD COLUMN sell_price_250 FLOAT DEFAULT 0.0")
            conn.commit()
        if 'sell_price_750' not in names:
            conn.exec_driver_sql("ALTER TABLE wine ADD COLUMN sell_price_750 FLOAT DEFAULT 0.0")
            conn.commit()


with app.app_context():
    ensure_optional_columns()

@app.route('/')
def index():
    all_wines = Wine.query.all()
    backups = build_backup_options()
    return render_template('index.html', wines=all_wines, backups=backups)

@app.route('/add', methods=['POST'])
def add_wine():
    raw_name = request.form.get('name', '').strip()
    bottle_count = int(request.form.get('quantity', 1))
    added_ml = bottle_count * 750

    name = raw_name.lower()

    # try exact match first
    existing = Wine.query.filter(Wine.name == name).first()
    if not existing:
        # fallback: perhaps user typed only the first word or a prefix
        # look for any wine whose stored name starts with the input or vice versa
        existing = (
            Wine.query
                .filter(Wine.name.like(f"{name}%"))
                .first()
        )
        if not existing:
            # also try if input is a prefix of a longer name
            existing = (
                Wine.query
                    .filter(Wine.name.ilike(f"%{name}%"))
                    .first()
            )
    if existing:
        existing.total_ml += added_ml
    else:
        existing = Wine(name=name, total_ml=added_ml)
        db.session.add(existing)

    try:
        db.session.commit()
        backup_database('add')
    except Exception:
        db.session.rollback()
        raise

    return redirect(url_for('index'))


@app.route('/create', methods=['POST'])
def create_wine():
    # add a new wine record with zero stock if it doesn't already exist
    raw_name = request.form.get('name', '').strip()
    raw_type = request.form.get('type', '').strip()
    if not raw_name:
        return redirect(url_for('index'))

    name = raw_name.lower()
    existing = Wine.query.filter(Wine.name == name).first()
    if not existing:
        wine = Wine(name=name,
                    wine_type=raw_type.lower() if raw_type else None,
                    total_ml=0)
        db.session.add(wine)
        db.session.commit()
        backup_database('create')

    return redirect(url_for('index'))

# selling is now handled via POST so we can submit a quantity too
@app.route('/sell', methods=['POST'])
def sell_measure():
    # form fields: id, amount, quantity
    wine_id = request.form.get('id', type=int)
    amount = request.form.get('amount', type=int)
    qty = request.form.get('quantity', type=int, default=1)
    wine = Wine.query.get_or_404(wine_id)
    total_deduct = amount * qty
    if wine.total_ml >= total_deduct:
        wine.total_ml -= total_deduct
        # record the sale
        sale = Sale(wine_id=wine.id, amount_ml=amount, quantity=qty)
        db.session.add(sale)
        db.session.commit()
        backup_database('sell')
    return redirect(url_for('index'))

@app.route('/history')
def history():
    entries = Sale.query.order_by(Sale.timestamp.desc()).all()
    return render_template('history.html', sales=entries)


@app.route('/restore-selected', methods=['POST'])
def restore_selected_backup():
    selected_name = request.form.get('backup_name', '').strip()
    available = set(list_backup_filenames())
    if not selected_name:
        flash('Please select a backup to restore.', 'warning')
        return redirect(url_for('index'))
    if selected_name not in available:
        flash('Invalid backup selection.', 'danger')
        return redirect(url_for('index'))

    db_path = os.path.join(basedir, 'instance', 'wines.db')
    backup_path = os.path.join(basedir, 'backups', selected_name)

    try:
        backup_database('pre_restore')
        db.session.remove()
        db.engine.dispose()
        shutil.copy2(backup_path, db_path)
        flash(f'Restored backup: {selected_name}', 'success')
    except Exception as exc:
        flash(f'Restore failed: {exc}', 'danger')

    return redirect(url_for('index'))


@app.route('/import', methods=['POST'])
def import_wines():
    # expects a text file, one wine name per line
    uploaded = request.files.get('file')
    if not uploaded:
        flash('No file selected', 'warning')
        return redirect(url_for('index'))
    text = uploaded.read().decode('utf-8', errors='ignore')
    names = [line.strip() for line in text.splitlines() if line.strip()]
    added = []
    for raw in names:
        # title-case each word and store lowercase for uniqueness
        pretty = " ".join(word.capitalize() for word in raw.split())
        name = pretty.lower()
        if not Wine.query.filter(Wine.name == name).first():
            w = Wine(name=name, bottle_price=0.0, total_ml=0)
            db.session.add(w)
            added.append(pretty)
    if added:
        db.session.commit()
        backup_database('import')
        flash(f"Imported {len(added)} wines: {', '.join(added)}", 'success')
    else:
        flash('No new wines were added (all existed already)', 'info')
    return redirect(url_for('index'))


@app.route('/update', methods=['POST'])
def update_wine():
    wine_id = request.form.get('id', type=int)
    wine = Wine.query.get_or_404(wine_id)
    # allow renaming and adjusting total bottles
    new_name = request.form.get('name', '').strip().lower()
    new_bottles = request.form.get('bottles', type=int)
    new_price = request.form.get('bottle_price', type=float)
    new_sell_125 = request.form.get('sell_price_125', type=float)
    new_sell_175 = request.form.get('sell_price_175', type=float)
    new_sell_250 = request.form.get('sell_price_250', type=float)
    new_sell_750 = request.form.get('sell_price_750', type=float)
    if new_name:
        # ensure name uniqueness: if another wine has this name, skip or handle
        existing = Wine.query.filter(Wine.name == new_name, Wine.id != wine_id).first()
        if existing:
            # conflict, ignore rename for now
            pass
        else:
            wine.name = new_name
    if new_bottles is not None:
        wine.total_ml = new_bottles * 750
    if new_price is not None:
        wine.bottle_price = max(new_price, 0.0)
    if new_sell_125 is not None:
        wine.sell_price_125 = max(new_sell_125, 0.0)
    if new_sell_175 is not None:
        wine.sell_price_175 = max(new_sell_175, 0.0)
    if new_sell_250 is not None:
        wine.sell_price_250 = max(new_sell_250, 0.0)
    if new_sell_750 is not None:
        wine.sell_price_750 = max(new_sell_750, 0.0)
    db.session.commit()
    backup_database('update')
    # if this was an XMLHttpRequest, just return OK without redirect
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return ('', 204)
    return redirect(url_for('index') + f"#wine-{wine_id}")


@app.route('/delete/<int:id>')
def delete_wine(id):
    wine = Wine.query.get_or_404(id)
    # remove related sales first to avoid integrity errors
    Sale.query.filter(Sale.wine_id == wine.id).delete()
    db.session.delete(wine)
    db.session.commit()
    backup_database('delete')
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)
