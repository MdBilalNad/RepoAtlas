from .database import save_record

def get_product(product_id):
    return {"id": product_id, "price": 25.0, "available": True}

def reserve_product(product_id):
    product = get_product(product_id)
    if product["available"]:
        save_record({"reserved": product_id})
        return True
    return False
