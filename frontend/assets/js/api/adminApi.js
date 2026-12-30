/** Admin API client. */

import { ROUTES } from "../../../config.js?v=2";
import { apiFetch, ApiError } from "./apiClient.js?v=2";

const TOKEN_KEY = "srm_admin_token";

export function getToken() {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function clearToken() {
  try {
    sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* nothing to clear */
  }
}

function authHeaders() {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** Every authenticated call goes through here so one expired token is handled in one place. */
async function authed(url, options = {}) {
  try {
    return await apiFetch(url, {
      ...options,
      headers: { ...authHeaders(), ...(options.headers || {}) },
    });
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      clearToken();
      document.dispatchEvent(new CustomEvent("admin:signed-out"));
    }
    throw err;
  }
}

export async function login(password) {
  const result = await apiFetch(ROUTES.adminLogin, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
  try {
    sessionStorage.setItem(TOKEN_KEY, result.token);
  } catch {
    /* private mode */
  }
  return result;
}

export const fetchStats = () => authed(ROUTES.adminStats);
export const fetchOrders = (status) =>
  authed(
    status
      ? `${ROUTES.adminOrders}?status=${encodeURIComponent(status)}`
      : ROUTES.adminOrders,
  );
export const fetchAdminProducts = (q) =>
  authed(
    q
      ? `${ROUTES.adminProducts}?q=${encodeURIComponent(q)}`
      : ROUTES.adminProducts,
  );

/** Create a product. `form` is a FormData so an image file can ride along. */
export const createProduct = (form) =>
  authed(ROUTES.adminProducts, { method: "POST", body: form });

export const patchProduct = (id, patch) =>
  authed(ROUTES.adminProduct(id), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });

export const deleteProduct = (id) =>
  authed(ROUTES.adminProduct(id), { method: "DELETE" });

export const fetchAnalytics = (days = 30) =>
  authed(`${ROUTES.adminAnalytics}?days=${days}`);

export const updateOrderStatus = (id, status) =>
  authed(ROUTES.adminOrder(id), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });

export const fetchAdminReviews = () => authed(ROUTES.adminReviews);

export const setReviewHidden = (id, isHidden) =>
  authed(ROUTES.adminReview(id), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ is_hidden: isHidden }),
  });

export const deleteReview = (id) =>
  authed(ROUTES.adminReview(id), { method: "DELETE" });

export const updatePayment = (id, paymentStatus) =>
  authed(ROUTES.adminOrderPayment(id), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ payment_status: paymentStatus }),
  });

export const fetchDiscounts = () => authed(ROUTES.adminDiscounts);

export const createDiscount = (body) =>
  authed(ROUTES.adminDiscounts, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const patchDiscount = (id, patch) =>
  authed(ROUTES.adminDiscount(id), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });

export const deleteDiscount = (id) =>
  authed(ROUTES.adminDiscount(id), { method: "DELETE" });
