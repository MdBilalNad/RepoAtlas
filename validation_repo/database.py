from .config import DATABASE_NAME

def connect():
    return {"database": DATABASE_NAME, "connected": True}

def save_record(record):
    connection = connect()
    return {"saved": bool(record), "database": connection["database"]}
