"""Create the judges' test account with sample lists.  Safe to run more than once.

    python seed.py
"""
from app import app, db, User, TodoList, Item
from werkzeug.security import generate_password_hash

LOGIN = "judge@example.com"
PASSWORD = "TryTodo2026!"

SAMPLE = {
    "Groceries": [("Rice", True), ("Tomatoes", True), ("Cooking oil", False), ("Bread", False)],
    "Work this week": [("Send weekly report", True), ("Reply to client emails", False),
                       ("Prepare Monday demo", False)],
    "Reading": [("Finish Python chapter 5", False), ("Review notes", True)],
}

with app.app_context():
    user = User.query.filter_by(login=LOGIN).first()
    if user:
        print("Test account already exists:", LOGIN)
    else:
        user = User(login=LOGIN, password_hash=generate_password_hash(PASSWORD))
        db.session.add(user)
        db.session.flush()
        for name, items in SAMPLE.items():
            lst = TodoList(user_id=user.id, name=name)
            db.session.add(lst)
            db.session.flush()
            for text, done in items:
                db.session.add(Item(list_id=lst.id, text=text, done=done))
        db.session.commit()
        print("Created test account:", LOGIN, "/", PASSWORD)
