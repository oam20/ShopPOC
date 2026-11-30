"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ApiError, cartApi } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { useUiStore } from "@/stores/ui-store";
import { useState } from "react";

export function CartDrawer() {
  const isOpen = useUiStore((s) => s.isCartDrawerOpen);
  const closeDrawer = useUiStore((s) => s.closeCartDrawer);
  const queryClient = useQueryClient();
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: cart, isLoading } = useQuery({
    queryKey: ["cart"],
    queryFn: cartApi.get,
  });

  const updateMutation = useMutation({
    mutationFn: ({ itemId, quantity }: { itemId: string; quantity: number }) =>
      cartApi.updateItem(itemId, quantity),
    onSuccess: (updatedCart) => {
      setActionError(null);
      queryClient.setQueryData(["cart"], updatedCart);
    },
    onError: (err) => {
      setActionError(err instanceof ApiError ? err.message : "Could not update quantity");
    },
  });

  const removeMutation = useMutation({
    mutationFn: (itemId: string) => cartApi.removeItem(itemId),
    onSuccess: (updatedCart) => {
      setActionError(null);
      queryClient.setQueryData(["cart"], updatedCart);
    },
  });

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
        onClick={closeDrawer}
        aria-hidden="true"
      />

      <aside className="relative z-10 flex h-full w-full max-w-md flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div>
            <h2 className="text-lg font-bold text-slate-900">Your Cart</h2>
            {cart && (
              <span className="text-xs text-slate-500">
                {cart.mode === "user" ? "Saved to account (Postgres)" : "Guest session (Redis)"}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={closeDrawer}
            className="rounded-md border border-slate-200 px-2.5 py-1 text-sm text-slate-600 hover:bg-slate-100"
          >
            Close
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4">
          {actionError && (
            <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {actionError}
            </div>
          )}

          {isLoading ? (
            <p className="text-sm text-slate-500">Loading cart...</p>
          ) : !cart || cart.items.length === 0 ? (
            <div className="py-16 text-center">
              <p className="text-sm text-slate-500">Your cart is empty.</p>
              <Link
                href="/products"
                onClick={closeDrawer}
                className="mt-4 inline-block rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
              >
                Browse products
              </Link>
            </div>
          ) : (
            <ul className="divide-y divide-slate-200">
              {cart.items.map((item) => (
                <li key={item.id} className="flex gap-4 py-4">
                  <div className="h-16 w-16 shrink-0 overflow-hidden rounded-lg bg-slate-100 p-1.5">
                    {item.image_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={item.image_url}
                        alt={item.product_name}
                        className="h-full w-full object-contain"
                      />
                    ) : null}
                  </div>

                  <div className="flex flex-1 flex-col">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <Link
                          href={`/products/${item.product_slug}`}
                          onClick={closeDrawer}
                          className="text-sm font-semibold text-slate-900 hover:text-indigo-700"
                        >
                          {item.product_name}
                        </Link>
                        {item.variant_name && (
                          <div className="text-xs text-slate-500">{item.variant_name}</div>
                        )}
                      </div>
                      <div className="text-sm font-semibold text-slate-900">
                        {formatPrice(item.line_total_cents, item.currency)}
                      </div>
                    </div>

                    <div className="mt-2 flex items-center justify-between">
                      <div className="inline-flex items-center rounded-md border border-slate-300">
                        <button
                          type="button"
                          onClick={() =>
                            updateMutation.mutate({
                              itemId: item.id,
                              quantity: item.quantity - 1,
                            })
                          }
                          disabled={updateMutation.isPending}
                          className="px-2.5 py-0.5 text-sm text-slate-700 hover:bg-slate-100"
                        >
                          -
                        </button>
                        <span className="px-2.5 text-xs font-medium text-slate-900">
                          {item.quantity}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            updateMutation.mutate({
                              itemId: item.id,
                              quantity: item.quantity + 1,
                            })
                          }
                          disabled={
                            updateMutation.isPending || item.quantity >= item.available_stock
                          }
                          className="px-2.5 py-0.5 text-sm text-slate-700 hover:bg-slate-100 disabled:opacity-40"
                        >
                          +
                        </button>
                      </div>

                      <button
                        type="button"
                        onClick={() => removeMutation.mutate(item.id)}
                        disabled={removeMutation.isPending}
                        className="text-xs text-rose-600 hover:underline"
                      >
                        Remove
                      </button>
                    </div>

                    {!item.in_stock && (
                      <div className="mt-1 text-xs text-rose-600">
                        Only {item.available_stock} left in stock
                      </div>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        {cart && cart.items.length > 0 && (
          <div className="border-t border-slate-200 bg-slate-50 px-5 py-4">
            <div className="flex items-center justify-between text-base font-bold text-slate-900">
              <span>Subtotal ({cart.total_quantity} items)</span>
              <span>{formatPrice(cart.subtotal_cents, cart.currency)}</span>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Prices are re-verified live from the catalog on every cart view.
            </p>
            {cart.mode === "user" ? (
              <Link
                href="/checkout"
                onClick={closeDrawer}
                className="mt-3 block w-full rounded-lg bg-slate-900 py-2.5 text-center text-sm font-semibold text-white hover:bg-slate-800"
              >
                Proceed to Checkout →
              </Link>
            ) : (
              <Link
                href="/auth?next=/checkout"
                onClick={closeDrawer}
                className="mt-3 block w-full rounded-lg bg-indigo-700 py-2.5 text-center text-sm font-semibold text-white hover:bg-indigo-800"
              >
                Sign in to Checkout →
              </Link>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
