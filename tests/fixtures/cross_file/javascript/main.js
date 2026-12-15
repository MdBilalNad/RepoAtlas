import { authenticate } from "./auth.js";

export function checkout() {
    return authenticate();
}
