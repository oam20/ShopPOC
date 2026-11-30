"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ApiError, ordersApi } from "@/lib/api";
import { formatPrice } from "@/lib/format";

const STATUS_BADGE: Record<string, string> = {
  paid: "bg-emerald-50 text-emerald-700",
  processing: "bg-indigo-50 text-indigo-700",
  shipped: "bg-blue-50 text-blue-700",
  delivered: "bg-emerald-100 text-emerald-800",
  pending_payment: "bg-amber-50 text-amber-800",
  cancelled: "bg-rose-50 text-rose-700",
  expired: "bg-slate-100 text-slate-600",
  refunded: "bg-purple-50 text-purple-700",
};

export default function OrdersPage() {
  const { data: orders, isLoading, error } = useQuery({
    queryKey: ["orders"],
    queryFn: ordersApi.list,
  });

  if (isLoading) {
    return <div className="p-6 text-sm text-slate-500">Loading your orders...</div>;
  }

  if (error instanceof ApiError && error.status === 401) {
    return (
      <div className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Sign in to view orders</h1>
        <Link
          href="/auth?next=/orders"
          className="mt-4 inline-block rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white"
        >
          Sign in →
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">My Orders</h1>
          <p className="mt-1 text-sm text-slate-600">
            Track order status, stock holds, and payment confirmations.
          </p>
        </div>
        <Link
          href="/products"
          className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Continue Shopping
        </Link>
      </div>

      {!orders || orders.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-slate-500">
          You haven&apos;t placed any orders yet.
        </div>
      ) : (
        <div className="space-y-3">
          {orders.map((order) => (
            <Link
              key={order.id}
              href={`/orders/${order.id}`}
              className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-slate-300"
            >
              <div>
                <div className="font-semibold text-slate-900">{order.order_number}</div>
                <div className="text-xs text-slate-500">
                  Placed {new Date(order.created_at).toLocaleString()}
                </div>
              </div>

              <div className="flex items-center gap-4">
                <span
                  className={`rounded-full px-3 py-1 text-xs font-semibold uppercase ${
                    STATUS_BADGE[order.status] || "bg-slate-100 text-slate-700"
                  }`}
                >
                  {order.status.replaceAll("_", " ")}
                </span>
                <span className="text-base font-bold text-slate-900">
                  {formatPrice(order.total_cents, order.currency)}
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
