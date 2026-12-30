// config.js — single source of truth for API URL
// Change this one line if the backend port ever changes.
export const API_BASE = "https://abd1231231-roomfit-backend.hf.space";

export const ROUTES = {
  products:         `${API_BASE}/api/products`,
  productCategories:`${API_BASE}/api/products/categories`,
  productById:  (id) => `${API_BASE}/api/products/${id}`,
  orders:           `${API_BASE}/api/orders`,
  ordersTrack: (orderId, phone) =>
    `${API_BASE}/api/orders/track?order_id=${encodeURIComponent(orderId)}&phone=${encodeURIComponent(phone)}`,
  discountsActive:  `${API_BASE}/api/discounts/active`,
  discountQuote:    `${API_BASE}/api/discounts/quote`,
  ordersReceipt: (orderId) => `${API_BASE}/api/orders/${encodeURIComponent(orderId)}/receipt`,
  adminLogin:       `${API_BASE}/api/admin/login`,
  adminStats:       `${API_BASE}/api/admin/stats`,
  adminOrders:      `${API_BASE}/api/admin/orders`,
  adminOrder:   (id) => `${API_BASE}/api/admin/orders/${id}`,
  adminProducts:    `${API_BASE}/api/admin/products`,
  adminProduct: (id) => `${API_BASE}/api/admin/products/${id}`,
  adminAnalytics:   `${API_BASE}/api/admin/analytics`,
  adminDiscounts:   `${API_BASE}/api/admin/discounts`,
  adminDiscount: (id) => `${API_BASE}/api/admin/discounts/${id}`,
  adminOrderPayment: (id) => `${API_BASE}/api/admin/orders/${id}/payment`,
  paymentInfo:      `${API_BASE}/api/orders/payment-info`,
  // Safepay: the backend creates the payment and returns Safepay's checkout link.
  safepayStart:  (orderId) => `${API_BASE}/api/payment/safepay/${encodeURIComponent(orderId)}/start`,
  safepayStatus: (orderId) => `${API_BASE}/api/payment/safepay/${encodeURIComponent(orderId)}/status`,
  // Our checkout page, opened to pay an order already placed (from /pages).
  safepayPayPage: (orderId) => `./checkout.html?pay=${encodeURIComponent(orderId)}`,
  adminReviews:     `${API_BASE}/api/admin/reviews`,
  adminReview:  (id) => `${API_BASE}/api/admin/reviews/${id}`,
  featuredReviews:  `${API_BASE}/api/reviews/featured`,
  productReviews: (id) => `${API_BASE}/api/products/${id}/reviews`,
  upload:           `${API_BASE}/api/upload`,
  uploadProgress:   (id) => `${API_BASE}/api/upload/progress/${encodeURIComponent(id)}`,
  occlusion:        `${API_BASE}/api/occlusion`,
  room3dSuggest: (id) => `${API_BASE}/api/room3d/suggest/${encodeURIComponent(id)}`,
  room3d:           `${API_BASE}/api/room3d`,
  layoutAuto:       `${API_BASE}/api/layout/auto`,
  layoutRecommend:  `${API_BASE}/api/layout/recommend`,
  layoutSaved:  (id) => `${API_BASE}/api/layout/${encodeURIComponent(id)}`,
  uploads:      (name) => `${API_BASE}/uploads/${name}`,
  processed:    (name) => `${API_BASE}/processed/${name}`,
};
