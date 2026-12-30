/**
 * The backend's paths, as the website uses them (frontend/config.js ROUTES), so
 * the app and the site stay on one set of conventions. All are relative to the
 * API base URL. Nothing here is called yet except `health`; the rest are
 * listed so later features do not invent paths.
 */
const enc = encodeURIComponent;

export const routes = {
  health: '/health',

  // Catalogue (public)
  products: '/api/products',
  productCategories: '/api/products/categories',
  productById: (id: number | string) => `/api/products/${enc(String(id))}`,
  discountsActive: '/api/discounts/active',
  discountQuote: '/api/discounts/quote',

  // Guest checkout and order look-up (public; the phone proves ownership)
  orders: '/api/orders',
  paymentInfo: '/api/orders/payment-info',
  ordersTrack: '/api/orders/track',
  ordersReceipt: (orderId: number | string) => `/api/orders/${enc(String(orderId))}/receipt`,
  safepayStart: (orderId: number | string) => `/api/payment/safepay/${enc(String(orderId))}/start`,
  safepayStatus: (orderId: number | string) => `/api/payment/safepay/${enc(String(orderId))}/status`,

  // Phone verification (Task 1)
  verificationStatus: '/api/verification/status',
  verificationSend: '/api/verification/phone/send',
  verificationVerify: '/api/verification/phone/verify',

  // Room scan and 3D room. The upload is multipart with the photo in the "file" field.
  upload: '/api/upload',
  uploadProgress: (id: string) => `/api/upload/progress/${enc(id)}`,
  occlusion: '/api/occlusion',
  room3d: '/api/room3d',
  room3dSuggest: (id: string) => `/api/room3d/suggest/${enc(id)}`,
  layoutAuto: '/api/layout/auto',
  layoutRecommend: '/api/layout/recommend',
  layoutSaved: (uploadId: string) => `/api/layout/${enc(uploadId)}`,

  // Customer accounts (Task 3). Protected except register and login. Not used yet.
  account: {
    register: '/api/account/register',
    login: '/api/account/login',
    logout: '/api/account/logout',
    me: '/api/account/me',
    password: '/api/account/password',
    favorites: '/api/account/favorites',
    favorite: (productId: number | string) => `/api/account/favorites/${enc(String(productId))}`,
    designs: '/api/account/designs',
    design: (id: number | string) => `/api/account/designs/${enc(String(id))}`,
  },
} as const;
