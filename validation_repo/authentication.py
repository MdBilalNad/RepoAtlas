from .users import find_user

def authenticate(email):
    user = find_user(email)
    if user and user["active"]:
        return {"authenticated": True, "user": user}
    return {"authenticated": False}
