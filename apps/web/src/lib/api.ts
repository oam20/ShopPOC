export interface ApiErrorPayload {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message);
    this.status = status;
    this.code = payload.code;
    this.details = payload.details;
  }
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  user: UserPublic;
}

export interface CategoryPublic {
  id: string;
  parent_id: string | null;
  name: string;
  slug: string;
  description: string | null;
  sort_order: number;
}

export interface ProductSummary {
  id: string;
  name: string;
  slug: string;
  brand: string | null;
  category_name: string;
  category_slug: string;
  price_from_cents: number;
  compare_at_price_cents: number | null;
  currency: string;
  primary_image_url: string | null;
  avg_rating: string;
  review_count: number;
  in_stock: boolean;
}

export interface ProductListResponse {
  items: ProductSummary[];
  next_cursor: string | null;
}

export interface ProductImagePublic {
  id: string;
  variant_id: string | null;
  storage_key: string;
  url: string;
  alt_text: string | null;
  sort_order: number;
  is_primary: boolean;
}

export interface ProductVariantPublic {
  id: string;
  sku: string;
  name: string | null;
  options: Record<string, string>;
  price_cents: number;
  compare_at_price_cents: number | null;
  currency: string;
  available_stock: number;
  in_stock: boolean;
}

export interface ProductDetail {
  id: string;
  name: string;
  slug: string;
  brand: string | null;
  description: string | null;
  attributes: Record<string, string | number | boolean>;
  category: CategoryPublic;
  avg_rating: string;
  review_count: number;
  images: ProductImagePublic[];
  variants: ProductVariantPublic[];
}

export type SearchSortOption = "relevance" | "newest" | "price_asc" | "price_desc" | "rating";

export interface SearchResponse {
  items: ProductSummary[];
  next_cursor: string | null;
  query: string | null;
}

export interface SearchSuggestion {
  name: string;
  slug: string;
  category_name: string;
  price_from_cents: number;
  currency: string;
  primary_image_url: string | null;
}

export interface CartItemPublic {
  id: string;
  variant_id: string;
  sku: string;
  product_name: string;
  product_slug: string;
  variant_name: string | null;
  image_url: string | null;
  unit_price_cents: number;
  compare_at_price_cents: number | null;
  currency: string;
  quantity: number;
  line_total_cents: number;
  available_stock: number;
  in_stock: boolean;
}

export interface CartPublic {
  mode: "user" | "guest";
  items: CartItemPublic[];
  total_quantity: number;
  subtotal_cents: number;
  currency: string;
}

export interface ShippingAddressInput {
  full_name: string;
  phone: string;
  line1: string;
  line2?: string | null;
  city: string;
  state: string;
  postal_code: string;
  country: string;
}

export interface OrderItemPublic {
  id: string;
  variant_id: string;
  product_name: string;
  variant_name: string | null;
  sku: string;
  unit_price_cents: number;
  quantity: number;
  line_total_cents: number;
}

export interface OrderStatusHistoryPublic {
  id: number;
  from_status: string | null;
  to_status: string;
  reason: string | null;
  created_at: string;
}

export interface OrderSummary {
  id: string;
  order_number: string;
  status: string;
  currency: string;
  total_cents: number;
  placed_at: string | null;
  created_at: string;
}

export interface OrderDetail {
  id: string;
  order_number: string;
  user_id: string;
  status: string;
  currency: string;
  subtotal_cents: number;
  discount_cents: number;
  shipping_cents: number;
  tax_cents: number;
  total_cents: number;
  shipping_address: ShippingAddressInput;
  customer_email: string;
  placed_at: string | null;
  cancelled_at: string | null;
  created_at: string;
  items: OrderItemPublic[];
  history: OrderStatusHistoryPublic[];
}

export interface CheckoutResponse {
  order: OrderDetail;
  payment_intent_id: string | null;
  client_secret: string | null;
  payment_mode: string;
}

async function rawFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers);

  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  // ADR-005 CSRF protection: attach custom header on state-changing requests
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers.set("X-Requested-With", "XMLHttpRequest");
  }

  return fetch(path, {
    ...init,
    method,
    headers,
    // Always include HttpOnly auth cookies on same-origin /api/* calls
    credentials: "include",
  });
}

const NO_REFRESH_PATHS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
]);

let inflightRefresh: Promise<boolean> | null = null;

async function refreshSessionOnce(): Promise<boolean> {
  // Share one refresh request across concurrent 401s so token rotation never triggers reuse detection.
  if (!inflightRefresh) {
    inflightRefresh = rawFetch("/api/v1/auth/refresh", { method: "POST" })
      .then((res) => res.ok)
      .catch(() => false)
      .finally(() => {
        inflightRefresh = null;
      });
  }
  return inflightRefresh;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res = await rawFetch(path, init);

  // If access token expired (401), try silent refresh once (including for /auth/me)
  if (res.status === 401 && !NO_REFRESH_PATHS.has(path)) {
    const refreshed = await refreshSessionOnce();
    if (refreshed) {
      res = await rawFetch(path, init);
    }
  }

  if (!res.ok) {
    let payload: ApiErrorPayload = {
      code: "REQUEST_FAILED",
      message: `Request failed with status ${res.status}`,
      details: {},
    };
    try {
      const body = (await res.json()) as { error?: ApiErrorPayload };
      if (body?.error) {
        payload = body.error;
      }
    } catch {
      // Non-JSON error response; keep fallback payload
    }
    throw new ApiError(res.status, payload);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return (await res.json()) as T;
}

export const authApi = {
  me: () => apiFetch<UserPublic>("/api/v1/auth/me"),
  register: (input: { email: string; password: string; full_name: string }) =>
    apiFetch<AuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  login: (input: { email: string; password: string }) =>
    apiFetch<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  logout: () =>
    apiFetch<void>("/api/v1/auth/logout", {
      method: "POST",
    }),
};

export const catalogApi = {
  listCategories: () => apiFetch<CategoryPublic[]>("/api/v1/categories"),
  listProducts: (params?: { category?: string | null; cursor?: string | null; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.category) query.set("category", params.category);
    if (params?.cursor) query.set("cursor", params.cursor);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return apiFetch<ProductListResponse>(`/api/v1/products${qs ? `?${qs}` : ""}`);
  },
  getProduct: (slug: string) => apiFetch<ProductDetail>(`/api/v1/products/${slug}`),
};

export const searchApi = {
  search: (params?: {
    q?: string | null;
    category?: string | null;
    min_price?: number | null;
    max_price?: number | null;
    min_rating?: number | null;
    sort?: SearchSortOption;
    cursor?: string | null;
    limit?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.q) query.set("q", params.q);
    if (params?.category) query.set("category", params.category);
    if (params?.min_price !== undefined && params?.min_price !== null) {
      query.set("min_price", String(params.min_price));
    }
    if (params?.max_price !== undefined && params?.max_price !== null) {
      query.set("max_price", String(params.max_price));
    }
    if (params?.min_rating !== undefined && params?.min_rating !== null) {
      query.set("min_rating", String(params.min_rating));
    }
    if (params?.sort) query.set("sort", params.sort);
    if (params?.cursor) query.set("cursor", params.cursor);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return apiFetch<SearchResponse>(`/api/v1/search${qs ? `?${qs}` : ""}`);
  },
  suggest: (q: string) =>
    apiFetch<SearchSuggestion[]>(`/api/v1/search/suggest?q=${encodeURIComponent(q)}`),
};

export const cartApi = {
  get: () => apiFetch<CartPublic>("/api/v1/cart"),
  addItem: (variantId: string, quantity = 1) =>
    apiFetch<CartPublic>("/api/v1/cart/items", {
      method: "POST",
      body: JSON.stringify({ variant_id: variantId, quantity }),
    }),
  updateItem: (itemId: string, quantity: number) =>
    apiFetch<CartPublic>(`/api/v1/cart/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),
  removeItem: (itemId: string) =>
    apiFetch<CartPublic>(`/api/v1/cart/items/${itemId}`, {
      method: "DELETE",
    }),
  merge: () =>
    apiFetch<CartPublic>("/api/v1/cart/merge", {
      method: "POST",
    }),
};

export const ordersApi = {
  checkout: (shippingAddress: ShippingAddressInput, idempotencyKey: string) =>
    apiFetch<CheckoutResponse>("/api/v1/checkout", {
      method: "POST",
      headers: {
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify({ shipping_address: shippingAddress }),
    }),
  list: () => apiFetch<OrderSummary[]>("/api/v1/orders"),
  get: (orderId: string) => apiFetch<OrderDetail>(`/api/v1/orders/${orderId}`),
  cancel: (orderId: string) =>
    apiFetch<OrderDetail>(`/api/v1/orders/${orderId}/cancel`, {
      method: "POST",
    }),
  simulateMockPayment: (orderId: string, outcome: "succeed" | "fail") =>
    apiFetch<{ received: boolean; duplicate: boolean; event_type?: string }>(
      "/api/v1/payments/mock-complete",
      {
        method: "POST",
        body: JSON.stringify({ order_id: orderId, outcome }),
      },
    ),
};
