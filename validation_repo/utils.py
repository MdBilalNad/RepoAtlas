def normalize_email(email):
    return email.strip().lower()

def format_currency(amount):
    return f"${amount:.2f}"
