# -*- coding: utf-8 -*-
"""
WSGI entry point for production deployment (gunicorn).
Usage: gunicorn wsgi:app
"""
import sys
import os

# Add backend directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backend'))

from app import app, init_db, train_model

# Initialize database and model on import
init_db()
train_model()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
