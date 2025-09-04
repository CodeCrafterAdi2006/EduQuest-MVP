# config.py
import os

# Creates a absolute path to the base directory of our project
basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    # A secret key is needed for Flask to handle sessions securely. We'll change this later.
    SECRET_KEY = 'your-secret-key-here-change-in-production'
    # This is where our SQLite database file will be saved (we'll add this in Part 2)
    SQLALCHEMY_DATABASE_URI = 'sqlite:///' + os.path.join(basedir, 'app.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False #This just stops a warning message