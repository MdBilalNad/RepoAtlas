def send_order_confirmation(email, order_id):
    return {"sent_to": email, "order_id": order_id}

def send_payment_receipt(email, payment_id):
    return {"sent_to": email, "payment_id": payment_id}
