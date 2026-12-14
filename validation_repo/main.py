from .authentication import authenticate
from .orders import create_order

def checkout(email, user_id, product_id, amount):
    auth = authenticate(email)

    if not auth["authenticated"]:
        return {"status": "unauthorized"}

    return create_order(user_id, email, product_id, amount)

def main():
    return checkout("bilal@example.com", 7, 101, 25.0)

if __name__ == "__main__":
    main()
