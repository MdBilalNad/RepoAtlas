from .config import PAYMENT_CURRENCY
from .database import save_record

def charge_customer(user_id, amount):
    payment = {
        "user_id": user_id,
        "amount": amount,
        "currency": PAYMENT_CURRENCY
    }
    save_record(payment)
    return {"status": "paid", "payment": payment}
