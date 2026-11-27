"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ApiError, cartApi, type ProductDetail, type ProductVariantPublic } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { useUiStore } from "@/stores/ui-store";

export function ProductDetailView({ product }: { product: ProductDetail }) {
  const queryClient = useQueryClient();
  const openCartDrawer = useUiStore((s) => s.openCartDrawer);
  const initialVariant =
    product.variants.find((v) => v.in_stock) ?? product.variants[0] ?? null;
  const [selectedVariant, setSelectedVariant] = useState<ProductVariantPublic | null>(
    initialVariant,
  );
  const [cartError, setCartError] = useState<string | null>(null);

  const addToCartMutation = useMutation({
    mutationFn: (variantId: string) => cartApi.addItem(variantId, 1),
    onSuccess: (updatedCart) => {
      setCartError(null);
      queryClient.setQueryData(["cart"], updatedCart);
      openCartDrawer();
    },
    onError: (err) => {
      setCartError(err instanceof ApiError ? err.message : "Could not add item to cart");
    },
  });

  const primaryImage =
    product.images.find((img) => img.is_primary) ?? product.images[0] ?? null;

  const hasDiscount =
    selectedVariant !== null &&
    selectedVariant.compare_at_price_cents !== null &&
    selectedVariant.compare_at_price_cents > selectedVariant.price_cents;

  return (
    <div className="space-y-8">
      <nav className="flex items-center gap-2 text-sm text-slate-500">
        <Link href="/products" className="hover:text-slate-900">
          Products
        </Link>
        <span>/</span>
        <Link
          href={`/products?category=${product.category.slug}`}
          className="hover:text-slate-900"
        >
          {product.category.name}
        </Link>
        <span>/</span>
        <span className="text-slate-900">{product.name}</span>
      </nav>

      <div className="grid gap-8 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm md:grid-cols-2">
        <div className="flex aspect-square items-center justify-center rounded-xl bg-slate-100 p-8">
          {primaryImage ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={primaryImage.url}
              alt={primaryImage.alt_text || product.name}
              className="h-full w-full object-contain"
            />
          ) : (
            <span className="text-sm text-slate-400">No image available</span>
          )}
        </div>

        <div className="flex flex-col space-y-5">
          <div>
            <div className="flex items-center justify-between text-sm text-slate-500">
              <span className="font-medium uppercase tracking-wide">
                {product.brand || product.category.name}
              </span>
              <span>
                ★ {Number(product.avg_rating).toFixed(1)} ({product.review_count} reviews)
              </span>
            </div>
            <h1 className="mt-1 text-2xl font-bold text-slate-900 sm:text-3xl">
              {product.name}
            </h1>
          </div>

          {selectedVariant && (
            <div className="space-y-1">
              <div className="flex items-baseline gap-3">
                <span className="text-2xl font-bold text-slate-900">
                  {formatPrice(selectedVariant.price_cents, selectedVariant.currency)}
                </span>
                {hasDiscount && selectedVariant.compare_at_price_cents !== null && (
                  <span className="text-base text-slate-400 line-through">
                    {formatPrice(
                      selectedVariant.compare_at_price_cents,
                      selectedVariant.currency,
                    )}
                  </span>
                )}
              </div>
              <div className="text-xs text-slate-500">SKU: {selectedVariant.sku}</div>
            </div>
          )}

          {product.description && (
            <p className="text-sm leading-relaxed text-slate-600">{product.description}</p>
          )}

          {product.variants.length > 0 && (
            <div className="space-y-2">
              <div className="text-sm font-medium text-slate-800">Select variant</div>
              <div className="flex flex-wrap gap-2">
                {product.variants.map((variant) => {
                  const isSelected = selectedVariant?.id === variant.id;
                  return (
                    <button
                      key={variant.id}
                      type="button"
                      onClick={() => setSelectedVariant(variant)}
                      className={`rounded-lg border px-3.5 py-2 text-sm font-medium transition ${
                        isSelected
                          ? "border-slate-900 bg-slate-900 text-white"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                      } ${!variant.in_stock ? "opacity-60" : ""}`}
                    >
                      {variant.name || variant.sku}
                      {!variant.in_stock && " (Sold out)"}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {selectedVariant && (
            <div className="pt-1">
              {selectedVariant.available_stock === 0 ? (
                <span className="inline-block rounded-full bg-rose-50 px-3 py-1 text-xs font-semibold text-rose-700">
                  Out of stock
                </span>
              ) : selectedVariant.available_stock <= 3 ? (
                <span className="inline-block rounded-full bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-800">
                  Only {selectedVariant.available_stock} left in stock
                </span>
              ) : (
                <span className="inline-block rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
                  In stock ({selectedVariant.available_stock} available)
                </span>
              )}
            </div>
          )}

          <div className="space-y-2 pt-2">
            {cartError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {cartError}
              </div>
            )}
            <button
              type="button"
              disabled={!selectedVariant?.in_stock || addToCartMutation.isPending}
              onClick={() => selectedVariant && addToCartMutation.mutate(selectedVariant.id)}
              className="w-full rounded-lg bg-slate-900 px-5 py-3 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
            >
              {addToCartMutation.isPending
                ? "Adding to cart..."
                : selectedVariant?.in_stock
                  ? "Add to Cart"
                  : "Currently Out of Stock"}
            </button>
          </div>

          {Object.keys(product.attributes).length > 0 && (
            <div className="border-t border-slate-200 pt-4">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Specifications
              </h2>
              <dl className="mt-2 grid grid-cols-2 gap-2 text-sm">
                {Object.entries(product.attributes).map(([key, value]) => (
                  <div key={key} className="rounded-md bg-slate-50 px-3 py-2">
                    <dt className="text-xs capitalize text-slate-500">
                      {key.replaceAll("_", " ")}
                    </dt>
                    <dd className="font-medium text-slate-900">{String(value)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
