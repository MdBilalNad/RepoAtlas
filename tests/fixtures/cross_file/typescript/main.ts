import { authenticate } from "./auth";

export function checkout(): boolean {
    return authenticate();
}
