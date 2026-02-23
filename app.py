from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
import os

app = Flask(__name__)
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'instance', 'wines.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

class Wine(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    variety = db.Column(db.String(50))
    # Inventory stored in milliliters
    total_ml = db.Column(db.Integer, default=0) 

@app.route('/')
def index():
    all_wines = Wine.query.all()
    return render_template('index.html', wines=all_wines)

@app.route('/add', methods=['POST'])
def add_wine():
    bottle_count = int(request.form.get('quantity', 1))
    new_wine = Wine(
        name=request.form.get('name'),
        variety=request.form.get('variety'),
        # Convert bottles to ml immediately
        total_ml=bottle_count * 750 
    )
    db.session.add(new_wine)
    db.session.commit()
    return redirect(url_for('index'))

@app.route('/sell/<int:id>/<int:amount>')
def sell_measure(id, amount):
    wine = Wine.query.get_or_404(id)
    if wine.total_ml >= amount:
        wine.total_ml -= amount
        # If the bottle/stock is completely empty, you could delete it
        # but for now, we just keep it at 0.
        db.session.commit()
    return redirect(url_for('index'))

@app.route('/delete/<int:id>')
def delete_wine(id):
    wine = Wine.query.get_or_404(id)
    db.session.delete(wine)
    db.session.commit()
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)
