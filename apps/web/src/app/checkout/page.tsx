"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ApiError, authApi, cartApi, ordersApi, type ShippingAddressInput } from "@/lib/api";
import { formatPrice } from "@/lib/format";

export default function CheckoutPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [idempotencyKey] = useState(() =>
    typeof crypto !== "undefined" ? crypto.randomUUID() : `idem-${Date.now()}`,
  );

  const [address, setAddress] = useState<ShippingAddressInput>({
    full_name: "",
    phone: "",
    line1: "",
    line2: "",
    city: "",
    state: "",
    postal_code: "",
    country: "IN",
  });
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: user, isLoading: authLoading } = useQuery({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      try {
        return await authApi.me();
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
  });

  const { data: cart, isLoading: cartLoading } = useQuery({
    queryKey: ["cart"],
    queryFn: cartApi.get,
  });

  const checkoutMutation = useMutation({
    mutationFn: () => ordersApi.checkout(address, idempotencyKey),
    onSuccess: (data) => {
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ["cart"] });
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      router.push(`/orders/${data.order.id}`);
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setErrorMsg(`${err.code}: ${err.message}`);
      } else {
        setErrorMsg("Checkout failed. Please try again.");
      }
    },
  });

  if (authLoading || cartLoading) {
    return <div className="p-6 text-sm text-slate-500">Loading checkout...</div>;
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Sign in to complete checkout</h1>
        <p className="mt-2 text-sm text-slate-600">
          Your guest cart items will automatically merge into your account when you sign in.
        </p>
        <Link
          href="/auth?next=/checkout"
          className="mt-4 inline-block rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
        >
          Sign in / Register →
        </Link>
      </div>
    );
  }

  if (!cart || cart.items.length === 0) {
    return (
      <div className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Your cart is empty</h1>
        <p className="mt-2 text-sm text-slate-600">Add items before heading to checkout.</p>
        <Link
          href="/products"
          className="mt-4 inline-block rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
        >
          Browse Catalog →
        </Link>
      </div>
    );
  }

  const shippingCents = cart.subtotal_cents >= 199900 ? 0 : 9900;
  const totalCents = cart.subtotal_cents + shippingCents;

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    checkoutMutation.mutate();
  }

  return (
    <div className="grid gap-8 lg:grid-cols-3">
      <form
        onSubmit={handleSubmit}
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-2"
      >
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Checkout</h1>
          <p className="mt-1 text-xs text-slate-500">
            Idempotency-Key: <code className="rounded bg-slate-100 px-1.5 py-0.5">{idempotencyKey}</code>
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="fullName" className="block text-sm font-medium text-slate-700">
              Full name
            </label>
            <input
              id="fullName"
              required
              value={address.full_name}
              onChange={(e) => setAddress({ ...address, full_name: e.target.value })}
              placeholder="Om Mistry"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="phone" className="block text-sm font-medium text-slate-700">
              Phone
            </label>
            <input
              id="phone"
              required
              minLength={6}
              value={address.phone}
              onChange={(e) => setAddress({ ...address, phone: e.target.value })}
              placeholder="9876543210"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label htmlFor="line1" className="block text-sm font-medium text-slate-700">
            Address line 1
          </label>
          <input
            id="line1"
            required
            value={address.line1}
            onChange={(e) => setAddress({ ...address, line1: e.target.value })}
            placeholder="42 Residency Road"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="line2" className="block text-sm font-medium text-slate-700">
            Address line 2 (optional)
          </label>
          <input
            id="line2"
            value={address.line2 || ""}
            onChange={(e) => setAddress({ ...address, line2: e.target.value })}
            placeholder="Apartment / Landmark"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor="city" className="block text-sm font-medium text-slate-700">
              City
            </label>
            <input
              id="city"
              required
              value={address.city}
              onChange={(e) => setAddress({ ...address, city: e.target.value })}
              placeholder="Bengaluru"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="state" className="block text-sm font-medium text-slate-700">
              State
            </label>
            <input
              id="state"
              required
              value={address.state}
              onChange={(e) => setAddress({ ...address, state: e.target.value })}
              placeholder="Karnataka"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="postalCode" className="block text-sm font-medium text-slate-700">
              Postal code
            </label>
            <input
              id="postalCode"
              required
              minLength={3}
              value={address.postal_code}
              onChange={(e) => setAddress({ ...address, postal_code: e.target.value })}
              placeholder="560025"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
          </div>
        </div>

        {errorMsg && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
            {errorMsg}
          </div>
        )}

        <button
          type="submit"
          disabled={checkoutMutation.isPending}
          className="w-full rounded-lg bg-slate-900 py-3 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {checkoutMutation.isPending
            ? "Reserving Stock & Creating Order..."
            : `Place Order & Pay ${formatPrice(totalCents, cart.currency)}`}
        </button>
      </form>

      <aside className="h-fit rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-bold text-slate-900">Order Summary</h2>
        <ul className="mt-4 divide-y divide-slate-200 text-sm">
          {cart.items.map((item) => (
            <li key={item.id} className="flex justify-between gap-2 py-2.5">
              <div>
                <div className="font-medium text-slate-900">{item.product_name}</div>
                <div className="text-xs text-slate-500">
                  {item.variant_name} × {item.quantity}
                </div>
              </div>
              <span className="font-medium text-slate-900">
                {formatPrice(item.line_total_cents, item.currency)}
              </span>
            </li>
          ))}
        </ul>

        <div className="mt-4 space-y-2 border-t border-slate-200 pt-4 text-sm">
          <div className="flex justify-between text-slate-600">
            <span>Subtotal</span>
            <span>{formatPrice(cart.subtotal_cents, cart.currency)}</span>
          </div>
          <div className="flex justify-between text-slate-600">
            <span>Shipping (free ≥ ₹1,999)</span>
            <span>{shippingCents === 0 ? "Free" : formatPrice(shippingCents, cart.currency)}</span>
          </div>
          <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-bold text-slate-900">
            <span>Total</span>
            <span>{formatPrice(totalCents, cart.currency)}</span>
          </div>
        </div>
      </aside>
    </div>
  );
}
