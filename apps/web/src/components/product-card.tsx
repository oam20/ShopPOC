import Link from "next/link";
import type { ProductSummary } from "@/lib/api";
import { formatPrice } from "@/lib/format";

export function ProductCard({ product }: { product: ProductSummary }) {
  const hasDiscount =
    product.compare_at_price_cents !== null &&
    product.compare_at_price_cents > product.price_from_cents;

  return (
    <Link
      href={`/products/${product.slug}`}
      className="group flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md"
    >
      <div className="relative aspect-square w-full overflow-hidden bg-slate-100 p-6">
        {product.primary_image_url ? (
          // Local SVG assets load cleanly without external domain setup
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={product.primary_image_url}
            alt={product.name}
            className="h-full w-full object-contain transition duration-200 group-hover:scale-105"
          />
        ) : (
          <div className="flex h-full items-center justify-center text-sm text-slate-400">
            No image
          </div>
        )}
        {!product.in_stock && (
          <span className="absolute right-3 top-3 rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-semibold text-rose-700">
            Out of stock
          </span>
        )}
      </div>

      <div className="flex flex-1 flex-col p-4">
        <div className="flex items-center justify-between text-xs text-slate-500">
          <span>{product.brand || product.category_name}</span>
          <span>
            ★ {Number(product.avg_rating).toFixed(1)} ({product.review_count})
          </span>
        </div>

        <h3 className="mt-1 line-clamp-2 text-base font-semibold text-slate-900 group-hover:text-indigo-700">
          {product.name}
        </h3>

        <div className="mt-auto flex items-baseline gap-2 pt-3">
          <span className="text-lg font-bold text-slate-900">
            {formatPrice(product.price_from_cents, product.currency)}
          </span>
          {hasDiscount && product.compare_at_price_cents !== null && (
            <span className="text-sm text-slate-400 line-through">
              {formatPrice(product.compare_at_price_cents, product.currency)}
            </span>
          )}
        </div>
      </div>
    </Link>
  );
}
