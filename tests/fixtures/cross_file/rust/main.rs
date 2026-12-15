mod auth;

fn checkout() -> bool {
    auth::authenticate()
}
