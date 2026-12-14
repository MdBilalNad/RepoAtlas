from .database import save_record

def create_user(name, email):
    user = {"name": name, "email": email}
    save_record(user)
    return user

def find_user(email):
    return {"email": email, "active": True}
