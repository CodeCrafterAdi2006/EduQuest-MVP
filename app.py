# app.py
from flask import Flask, render_template, redirect, url_for, request, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config
# app.py (near the top)
import os
# ... other imports ...

# Create the Flask app
app = Flask(__name__)

# Load configuration - Use environment variables for production, else use the Config class
# Load configuration - Use environment variables for production, else use the Config class
if os.environ.get("SECRET_KEY"):
    # This will be used on Render
    app.config['SECRET_KEY'] = os.environ.get("SECRET_KEY")

    # Safely handle DATABASE_URL - use SQLite if not provided
    database_url = os.environ.get('DATABASE_URL')
    if database_url:
        # If DATABASE_URL is provided (for PostgreSQL), use it
        if database_url.startswith('postgres://'):
            database_url = database_url.replace('postgres://', 'postgresql://', 1)
        app.config['SQLALCHEMY_DATABASE_URI'] = database_url
    else:
        # Fall back to SQLite if no DATABASE_URL is provided
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///app.db'
else:
    # This is for local development
    app.config.from_object(Config)
# ... rest of the code (db = SQLAlchemy(), etc.) ...

# Initialize Flask extensions
# These are separate objects we need to configure with our app later
db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = 'login' # This tells Flask-Login which view handles logins

# Create the Flask app
app = Flask(__name__)
app.config.from_object(Config)

# Configure our extensions with the app
db.init_app(app)
login_manager.init_app(app)

# --- Define Database Models ---
# These are Python classes that represent tables in our database.
# They inherit from 'db.Model' and 'UserMixin' (which provides default methods for Flask-Login)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(128))
    role = db.Column(db.String(20), default='student') # 'student' or 'teacher'
    growth_points = db.Column(db.Integer, default=0)
    achievement_points = db.Column(db.Integer, default=0)
    reputation_points = db.Column(db.Integer, default=10)

    def set_password(self, password):
        # We never store passwords in plain text! We store a "hash" of the password.
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        # This checks if the provided password matches the stored hash.
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'

# app.py (add this after the User class)

# --- New Database Model for Transactions ---
class PointTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=db.func.current_timestamp()) # Auto-sets to current time
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    point_type = db.Column(db.String(2), nullable=False) # 'GP', 'AP', 'RP'
    amount = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(200)) # e.g., "For great work on Assignment #5"

    # These create a link to the User objects for easy access
    student = db.relationship('User', foreign_keys=[student_id], backref='transactions_received')
    teacher = db.relationship('User', foreign_keys=[teacher_id], backref='transactions_given')

    def __repr__(self):
        return f'<Transaction {self.point_type}{self.amount} to {self.student_id} by {self.teacher_id}>'

# app.py (add this after the PointTransaction class)

# --- New Database Model for Rewards ---
class Reward(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(300))
    cost = db.Column(db.Integer, nullable=False)  # How many points it costs
    point_type = db.Column(db.String(2), nullable=False) # Which currency: 'GP', 'AP'
    stock = db.Column(db.Integer, default=-1) # -1 means unlimited stock. 0 = out of stock.

    def __repr__(self):
        return f'<Reward {self.name}>'

# app.py (add this after the Reward class)

# --- New Database Model for Purchases ---
class Purchase(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=db.func.current_timestamp())
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    reward_id = db.Column(db.Integer, db.ForeignKey('reward.id'), nullable=False)

    # Relationships for easy access
    student = db.relationship('User', backref='purchases')
    reward = db.relationship('Reward', backref='purchases')

    def __repr__(self):
        return f'<Purchase {self.student.name} bought {self.reward.name}>'

# This is a callback function for Flask-Login. It reloads the user object from the user ID stored in the session.
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Define Routes ---

@app.route('/')
def index():
    return render_template('index.html', title='Home')

@app.route('/dashboard')
@login_required  # This decorator means you must be logged in to see this page.
def dashboard():
    # 'current_user' is provided by Flask-Login and contains the logged-in user's object.
    return render_template('dashboard.html', title='Dashboard', user=current_user)

# app.py (add these new routes)

# NEW: Student Marketplace - View and buy rewards
@app.route('/marketplace')
@login_required
def marketplace():
    # Get all available rewards (where stock is not 0)
    # .filter(Reward.stock != 0) would also work, but != -1 is more complex logic.
    # We'll handle "out of stock" in the template.
    all_rewards = Reward.query.all()
    return render_template('marketplace.html', title='Marketplace', rewards=all_rewards)

# NEW: Process a purchase
@app.route('/buy_reward/<int:reward_id>', methods=['POST'])
@login_required
def buy_reward(reward_id):
    # Find the reward the student wants to buy
    reward = Reward.query.get_or_404(reward_id)
    student = current_user

    # 1. CHECK IF STUDENT CAN BUY THE REWARD
    # Check if reward is in stock (stock is -1 for unlimited, or > 0)
    if reward.stock == 0:
        flash('Sorry, this item is out of stock!')
        return redirect(url_for('marketplace'))

    # Check if student has enough points
    if reward.point_type == 'GP' and student.growth_points < reward.cost:
        flash(f'You need {reward.cost} GP to buy this. You only have {student.growth_points} GP.')
        return redirect(url_for('marketplace'))
    elif reward.point_type == 'AP' and student.achievement_points < reward.cost:
        flash(f'You need {reward.cost} AP to buy this. You only have {student.achievement_points} AP.')
        return redirect(url_for('marketplace'))

    # 2. PROCESS THE PURCHASE
    # Deduct the cost from the student's balance
    if reward.point_type == 'GP':
        student.growth_points -= reward.cost
    elif reward.point_type == 'AP':
        student.achievement_points -= reward.cost

    # Reduce the stock if it's not unlimited (-1)
    if reward.stock > 0:
        reward.stock -= 1

    # Create a purchase record
    new_purchase = Purchase(student_id=student.id, reward_id=reward.id)
    db.session.add(new_purchase)

    # Create a transaction record for the spending (optional but good for history)
    spending_transaction = PointTransaction(
        student_id=student.id,
        teacher_id=1, # You could create a system user ID, or use a default. For now, we'll use 1.
        point_type=reward.point_type,
        amount=-reward.cost, # Negative amount for spending
        reason=f"Purchased: {reward.name}"
    )
    db.session.add(spending_transaction)

    db.session.commit()

    flash(f'Successfully purchased "{reward.name}" for {reward.cost} {reward.point_type}!')
    return redirect(url_for('marketplace'))

# NEW: Teacher's Reward Management Page
@app.route('/manage_rewards')
@login_required
def manage_rewards():
    if current_user.role != 'teacher':
        flash('Access denied. Teacher role required.')
        return redirect(url_for('dashboard'))

    all_rewards = Reward.query.all()
    return render_template('manage_rewards.html', title='Manage Rewards', rewards=all_rewards)

# NEW: Add a new reward (simple version without a form class)
@app.route('/add_reward', methods=['POST'])
@login_required
def add_reward():
    if current_user.role != 'teacher':
        flash('Access denied.')
        return redirect(url_for('dashboard'))

    # Get data from the form
    name = request.form.get('name')
    description = request.form.get('description')
    cost = int(request.form.get('cost'))
    point_type = request.form.get('point_type')
    stock = request.form.get('stock', type=int) # Get as integer, defaults to None if empty

    # If stock is not provided (None), set it to unlimited (-1)
    if stock is None:
        stock = -1

    # Create and save the new reward
    new_reward = Reward(
        name=name,
        description=description,
        cost=cost,
        point_type=point_type,
        stock=stock
    )
    db.session.add(new_reward)
    db.session.commit()

    flash(f'Reward "{name}" added successfully!')
    return redirect(url_for('manage_rewards'))

# NEW: Login Route
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        # If user is already logged in, send them to their dashboard
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        # This runs when the user submits the login form
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()

        # Check if user exists and password is correct
        if user is None or not user.check_password(password):
            flash('Invalid username or password.') # Flash a message
            return redirect(url_for('login'))

        # If everything is correct, log the user in
        login_user(user)
        return redirect(url_for('dashboard'))

    # This runs for a GET request (just showing the page)
    return render_template('login.html', title='Login')

# NEW: Logout Route
@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('index'))

# app.py (add these new routes)

# NEW: Teacher Dashboard - List all students and a form to award points
@app.route('/teacher_dashboard')
@login_required
def teacher_dashboard():
    # This page is only for teachers. If a student tries to access it, send them away.
    if current_user.role != 'teacher':
        flash('Access denied. Teacher role required.')
        return redirect(url_for('dashboard'))

    # Get all students from the database
    all_students = User.query.filter_by(role='student').all()
    return render_template('teacher_dashboard.html', title='Teacher Dashboard', students=all_students)

# NEW: Process the form to award points to a student
@app.route('/award_points', methods=['POST'])
@login_required
def award_points():
    # Again, check if the current user is a teacher
    if current_user.role != 'teacher':
        flash('Access denied. Teacher role required.')
        return redirect(url_for('dashboard'))

    # Get data from the form submission
    student_id = request.form.get('student_id')
    point_type = request.form.get('point_type')
    amount = int(request.form.get('amount'))
    reason = request.form.get('reason', 'No reason provided.') # Default reason if empty

    # Input validation
    if not student_id or not point_type or not amount:
        flash('Error: Missing required fields.')
        return redirect(url_for('teacher_dashboard'))

    if amount <= 0:
        flash('Error: Amount must be positive.')
        return redirect(url_for('teacher_dashboard'))

    # Find the student in the database
    student = User.query.get(student_id)
    if student is None or student.role != 'student':
        flash('Error: Student not found.')
        return redirect(url_for('teacher_dashboard'))

    # 1. UPDATE THE STUDENT'S POINTS
    if point_type == 'GP':
        student.growth_points += amount
    elif point_type == 'AP':
        student.achievement_points += amount
    elif point_type == 'RP':
        student.reputation_points += amount
    else:
        flash('Error: Invalid point type.')
        return redirect(url_for('teacher_dashboard'))

    # 2. CREATE A TRANSACTION RECORD
    new_transaction = PointTransaction(
        student_id=student.id,
        teacher_id=current_user.id,
        point_type=point_type,
        amount=amount,
        reason=reason
    )
    db.session.add(new_transaction)

    # Save both changes (student points and new transaction) to the database
    db.session.commit()

    flash(f'Successfully awarded {amount} {point_type} to {student.name}! Reason: {reason}')
    return redirect(url_for('teacher_dashboard'))

# --- Initialize the Database ---
# This function will create the database tables based on our models.
# It must be run within an "application context".
with app.app_context():
    db.create_all() # This creates the tables (User) in our SQLite database.

    # Let's create a default teacher and student if they don't exist.
    # This is just for initial setup.
    if not User.query.filter_by(username='alice123').first():
        alice = User(username='alice123', name='Alice Wonder', role='student')
        alice.set_password('student_password') # Set a password
        db.session.add(alice)

    if not User.query.filter_by(username='bob_teacher').first():
        bob = User(username='bob_teacher', name='Bob Builder', role='teacher')
        bob.set_password('teacher_password') # Set a password
        db.session.add(bob)

        # ... inside with app.app_context(): ...

        # Create default rewards if none exist
        if not Reward.query.first():
            reward1 = Reward(name="Homework Pass", description="Skip one homework assignment!", cost=100,
                             point_type='GP', stock=5)
            reward2 = Reward(name="Choose Your Seat", description="Pick your seat for a week!", cost=75,
                             point_type='GP', stock=-1)
            reward3 = Reward(name="Lunch with the Principal", description="A special lunch for you and a friend.",
                             cost=500, point_type='AP', stock=2)
            reward4 = Reward(name="EduQuest Sticker", description="Show off your achievement with a cool sticker.",
                             cost=25, point_type='GP', stock=20)

            db.session.add_all([reward1, reward2, reward3, reward4])
            db.session.commit()
            print("Sample rewards added to the database.")

    db.session.commit() # Save the changes to the database

# Run the app
if __name__ == '__main__':
    app.run(debug=True)