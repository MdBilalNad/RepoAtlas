from .payments import charge_customer
from .products import reserve_product
from .notifications import send_order_confirmation

def create_order(user_id, email, product_id, amount):
    reserved = reserve_product(product_id)

    if not reserved:
        return {"status": "unavailable"}

    payment = charge_customer(user_id, amount)
    send_order_confirmation(email, product_id)

    return {"status": "created", "payment": payment}
