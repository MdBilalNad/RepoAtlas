# RepoAtlas Validation Ground Truth

Expected direct calls:

1. main.checkout -> authentication.authenticate
2. main.checkout -> orders.create_order
3. main.main -> main.checkout
4. authentication.authenticate -> users.find_user
5. users.create_user -> database.save_record
6. products.reserve_product -> products.get_product
7. products.reserve_product -> database.save_record
8. payments.charge_customer -> database.save_record
9. orders.create_order -> products.reserve_product
10. orders.create_order -> payments.charge_customer
11. orders.create_order -> notifications.send_order_confirmation
12. database.save_record -> database.connect

Expected imports:

- main imports authentication and orders
- authentication imports users
- users imports database
- products imports database
- payments imports config and database
- orders imports payments, products and notifications
- database imports config

Expected inheritance: none.

utils.py is intentionally disconnected from the checkout workflow.
