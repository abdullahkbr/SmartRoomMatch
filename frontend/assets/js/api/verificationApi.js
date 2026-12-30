import { ROUTES } from "../../../config.js?v=3";
import { apiFetch } from "./apiClient.js?v=2";

// Same server as the orders, next to it: /api/orders -> /api/verification
const BASE = ROUTES.orders.replace(/\/orders$/, "/verification");

const post = (path, body) =>
  apiFetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

/** {required, available, code_length}: whether checkout asks for a verified phone, and whether a text can be sent. */
export const fetchVerificationStatus = () => apiFetch(`${BASE}/status`);

/** Text a code to the phone. -> {expires_in, resend_in} */
export const sendPhoneCode = (phone) => post("/phone/send", { phone });

/** Check the code. -> {token, expires_in}; the token goes with the order. */
export const verifyPhoneCode = (phone, code) => post("/phone/verify", { phone, code });
