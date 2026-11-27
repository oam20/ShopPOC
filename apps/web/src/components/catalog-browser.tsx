"use client";

import { useState } from "react";
import { catalogApi, type CategoryPublic, type ProductSummary } from "@/lib/api";
import { ProductCard } from "@/components/product-card";

interface CatalogBrowserProps {
  categories: CategoryPublic[];
  initialItems: ProductSummary[];
  initialCursor: string | null;
  initialCategory: string | null;
}

export function CatalogBrowser({
  categories,
  initialItems,
  initialCursor,
  initialCategory,
}: CatalogBrowserProps) {
  const [selectedCategory, setSelectedCategory] = useState<string | null>(initialCategory);
  const [items, setItems] = useState<ProductSummary[]>(initialItems);
  const [nextCursor, setNextCursor] = useState<string | null>(initialCursor);
  const [loading, setLoading] = useState(false);

  async function selectCategory(slug: string | null) {
    setSelectedCategory(slug);
    setLoading(true);
    try {
      const data = await catalogApi.listProducts({ category: slug, limit: 6 });
      setItems(data.items);
      setNextCursor(data.next_cursor);
    } finally {
      setLoading(false);
    }
  }

  async function loadMore() {
    if (!nextCursor || loading) return;
    setLoading(true);
    try {
      const data = await catalogApi.listProducts({
        category: selectedCategory,
        cursor: nextCursor,
        limit: 6,
      });
      setItems((prev) => [...prev, ...data.items]);
      setNextCursor(data.next_cursor);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => selectCategory(null)}
          className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition ${
            selectedCategory === null
              ? "bg-slate-900 text-white"
              : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
          }`}
        >
          All products
        </button>
        {categories.map((cat) => (
          <button
            key={cat.id}
            type="button"
            onClick={() => selectCategory(cat.slug)}
            className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition ${
              selectedCategory === cat.slug
                ? "bg-slate-900 text-white"
                : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            {cat.parent_id ? `↳ ${cat.name}` : cat.name}
          </button>
        ))}
      </div>

      {items.length === 0 && !loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-slate-500">
          No products found in this category.
        </div>
      ) : (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((product) => (
            <ProductCard key={product.id} product={product} />
          ))}
        </div>
      )}

      {nextCursor && (
        <div className="flex justify-center pt-2">
          <button
            type="button"
            onClick={loadMore}
            disabled={loading}
            className="rounded-lg border border-slate-300 bg-white px-5 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
          >
            {loading ? "Loading..." : "Load more products"}
          </button>
        </div>
      )}
    </div>
  );
}
