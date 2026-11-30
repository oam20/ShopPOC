"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { ApiError, ordersApi } from "@/lib/api";
import { formatPrice } from "@/lib/format";

export default function OrderDetailPage() {
  const params = useParams<{ id: string }>();
  const orderId = params.id;
  const queryClient = useQueryClient();
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const { data: order, isLoading, error } = useQuery({
    queryKey: ["orders", orderId],
    queryFn: () => ordersApi.get(orderId),
    refetchInterval: (query) =>
      query.state.data?.status === "pending_payment" ? 2500 : false,
  });

  const payMutation = useMutation({
    mutationFn: (outcome: "succeed" | "fail") => ordersApi.simulateMockPayment(orderId, outcome),
    onSuccess: (res) => {
      setActionMsg(`Signed webhook processed: ${res.event_type}`);
      queryClient.invalidateQueries({ queryKey: ["orders", orderId] });
      queryClient.invalidateQueries({ queryKey: ["orders"] });
    },
    onError: (err) => {
      setActionMsg(err instanceof ApiError ? err.message : "Webhook simulation failed");
    },
  });

  const cancelMutation = useMutation({
    mutationFn: () => ordersApi.cancel(orderId),
    onSuccess: (updated) => {
      setActionMsg("Order cancelled and reserved stock released.");
      queryClient.setQueryData(["orders", orderId], updated);
      queryClient.invalidateQueries({ queryKey: ["orders"] });
    },
    onError: (err) => {
      setActionMsg(err instanceof ApiError ? err.message : "Could not cancel order");
    },
  });

  if (isLoading) {
    return <div className="p-6 text-sm text-slate-500">Loading order details...</div>;
  }

  if (error || !order) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-rose-600">
        {error instanceof ApiError ? error.message : "Could not load order."}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link href="/orders" className="text-xs font-medium text-indigo-700 hover:underline">
            ← Back to My Orders
          </Link>
          <h1 className="mt-1 text-2xl font-bold text-slate-900">{order.order_number}</h1>
          <p className="text-xs text-slate-500">Order ID: {order.id}</p>
        </div>

        <span
          className={`rounded-full px-3.5 py-1.5 text-xs font-bold uppercase ${
            order.status === "paid"
              ? "bg-emerald-100 text-emerald-800"
              : order.status === "pending_payment"
                ? "bg-amber-100 text-amber-800"
                : "bg-rose-100 text-rose-800"
          }`}
        >
          {order.status.replaceAll("_", " ")}
        </span>
      </div>

      {order.status === "pending_payment" && (
        <section className="rounded-xl border border-amber-200 bg-amber-50 p-5">
          <h2 className="text-base font-bold text-amber-950">
            Awaiting Payment Confirmation (15-min Stock Hold Active)
          </h2>
          <p className="mt-1 text-sm text-amber-900">
            Per <strong>ADR-004</strong>, only a signature-verified webhook can move this order to{" "}
            <code>PAID</code> and commit reserved stock. Use the local test buttons below to send a
            real HMAC-signed webhook through <code>/api/v1/webhooks/stripe</code>:
          </p>

          <div className="mt-4 flex flex-wrap gap-3">
            <button
              type="button"
              disabled={payMutation.isPending}
              onClick={() => payMutation.mutate("succeed")}
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              Simulate Card Payment Succeeded
            </button>
            <button
              type="button"
              disabled={payMutation.isPending}
              onClick={() => payMutation.mutate("fail")}
              className="rounded-lg bg-rose-700 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
            >
              Simulate Card Declined
            </button>
            <button
              type="button"
              disabled={cancelMutation.isPending}
              onClick={() => cancelMutation.mutate()}
              className="rounded-lg border border-slate-400 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              Cancel Order
            </button>
          </div>
        </section>
      )}

      {actionMsg && (
        <div className="rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-sm text-indigo-900">
          {actionMsg}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-bold text-slate-900">Items Purchased (Price Snapshot)</h2>
            <ul className="mt-4 divide-y divide-slate-200 text-sm">
              {order.items.map((item) => (
                <li key={item.id} className="flex justify-between gap-4 py-3">
                  <div>
                    <div className="font-semibold text-slate-900">{item.product_name}</div>
                    <div className="text-xs text-slate-500">
                      {item.variant_name} · SKU: {item.sku} · Qty: {item.quantity} ×{" "}
                      {formatPrice(item.unit_price_cents, order.currency)}
                    </div>
                  </div>
                  <div className="font-semibold text-slate-900">
                    {formatPrice(item.line_total_cents, order.currency)}
                  </div>
                </li>
              ))}
            </ul>

            <div className="mt-4 space-y-1.5 border-t border-slate-200 pt-4 text-sm">
              <div className="flex justify-between text-slate-600">
                <span>Subtotal</span>
                <span>{formatPrice(order.subtotal_cents, order.currency)}</span>
              </div>
              <div className="flex justify-between text-slate-600">
                <span>Shipping</span>
                <span>
                  {order.shipping_cents === 0
                    ? "Free"
                    : formatPrice(order.shipping_cents, order.currency)}
                </span>
              </div>
              <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-bold text-slate-900">
                <span>Total</span>
                <span>{formatPrice(order.total_cents, order.currency)}</span>
              </div>
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-bold text-slate-900">Order Status Timeline (Append-Only)</h2>
            <ol className="mt-4 space-y-3 text-sm">
              {order.history.map((entry) => (
                <li key={entry.id} className="flex items-start justify-between gap-4 border-l-2 border-slate-300 pl-3">
                  <div>
                    <div className="font-semibold text-slate-900">
                      {entry.from_status ? `${entry.from_status} → ` : ""}
                      {entry.to_status}
                    </div>
                    {entry.reason && <div className="text-xs text-slate-500">{entry.reason}</div>}
                  </div>
                  <span className="text-xs text-slate-400">
                    {new Date(entry.created_at).toLocaleString()}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        </div>

        <aside className="h-fit rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-bold text-slate-900">Shipping Address Snapshot</h2>
          <div className="mt-3 space-y-1 text-sm text-slate-600">
            <div className="font-medium text-slate-900">{order.shipping_address.full_name}</div>
            <div>{order.shipping_address.line1}</div>
            {order.shipping_address.line2 && <div>{order.shipping_address.line2}</div>}
            <div>
              {order.shipping_address.city}, {order.shipping_address.state}{" "}
              {order.shipping_address.postal_code}
            </div>
            <div>{order.shipping_address.country}</div>
            <div className="pt-1 text-xs text-slate-500">Phone: {order.shipping_address.phone}</div>
            <div className="text-xs text-slate-500">Email: {order.customer_email}</div>
          </div>
        </aside>
      </div>
    </div>
  );
}
