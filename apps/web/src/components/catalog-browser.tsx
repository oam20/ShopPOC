"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import {
  searchApi,
  type CategoryPublic,
  type ProductSummary,
  type SearchSortOption,
} from "@/lib/api";
import { ProductCard } from "@/components/product-card";

interface CatalogBrowserProps {
  categories: CategoryPublic[];
  initialItems: ProductSummary[];
  initialCursor: string | null;
  initialCategory: string | null;
  initialQuery: string;
  initialMinPrice: string;
  initialMaxPrice: string;
  initialMinRating: string;
  initialSort: SearchSortOption;
}

export function CatalogBrowser({
  categories,
  initialItems,
  initialCursor,
  initialCategory,
  initialQuery,
  initialMinPrice,
  initialMaxPrice,
  initialMinRating,
  initialSort,
}: CatalogBrowserProps) {
  const router = useRouter();
  const [query, setQuery] = useState(initialQuery);
  const [selectedCategory, setSelectedCategory] = useState<string | null>(initialCategory);
  const [minPriceRupees, setMinPriceRupees] = useState(initialMinPrice);
  const [maxPriceRupees, setMaxPriceRupees] = useState(initialMaxPrice);
  const [minRating, setMinRating] = useState(initialMinRating);
  const [sort, setSort] = useState<SearchSortOption>(initialSort);
  const [items, setItems] = useState<ProductSummary[]>(initialItems);
  const [nextCursor, setNextCursor] = useState<string | null>(initialCursor);
  const [loading, setLoading] = useState(false);

  // Sync state whenever URL searchParams change (e.g. Navbar search or browser Back/Forward)
  useEffect(() => {
    setQuery(initialQuery);
    setSelectedCategory(initialCategory);
    setMinPriceRupees(initialMinPrice);
    setMaxPriceRupees(initialMaxPrice);
    setMinRating(initialMinRating);
    setSort(initialSort);
    setItems(initialItems);
    setNextCursor(initialCursor);
  }, [
    initialQuery,
    initialCategory,
    initialMinPrice,
    initialMaxPrice,
    initialMinRating,
    initialSort,
    initialItems,
    initialCursor,
  ]);

  function buildProductsUrl(state: {
    q: string;
    category: string | null;
    minR: string;
    maxR: string;
    rating: string;
    sort: SearchSortOption;
  }): string {
    const params = new URLSearchParams();
    if (state.q.trim()) params.set("q", state.q.trim());
    if (state.category) params.set("category", state.category);
    if (state.minR.trim()) params.set("min_price", state.minR.trim());
    if (state.maxR.trim()) params.set("max_price", state.maxR.trim());
    if (state.rating) params.set("min_rating", state.rating);
    if (state.sort !== "relevance") params.set("sort", state.sort);
    const qs = params.toString();
    return qs ? `/products?${qs}` : "/products";
  }

  async function applyFilters(overrides?: {
    q?: string;
    category?: string | null;
    minR?: string;
    maxR?: string;
    rating?: string;
    sort?: SearchSortOption;
  }) {
    const nextState = {
      q: overrides?.q !== undefined ? overrides.q : query,
      category: overrides?.category !== undefined ? overrides.category : selectedCategory,
      minR: overrides?.minR !== undefined ? overrides.minR : minPriceRupees,
      maxR: overrides?.maxR !== undefined ? overrides.maxR : maxPriceRupees,
      rating: overrides?.rating !== undefined ? overrides.rating : minRating,
      sort: overrides?.sort !== undefined ? overrides.sort : sort,
    };

    // Persist filters in the URL so browser refresh keeps everything unchanged
    router.replace(buildProductsUrl(nextState), { scroll: false });

    const minCents = nextState.minR.trim() ? Math.round(Number(nextState.minR) * 100) : null;
    const maxCents = nextState.maxR.trim() ? Math.round(Number(nextState.maxR) * 100) : null;
    const ratingNum = nextState.rating ? Number(nextState.rating) : null;

    setLoading(true);
    try {
      const data = await searchApi.search({
        q: nextState.q.trim() || null,
        category: nextState.category,
        min_price: minCents,
        max_price: maxCents,
        min_rating: ratingNum,
        sort: nextState.sort,
        limit: 6,
      });
      setItems(data.items);
      setNextCursor(data.next_cursor);
    } finally {
      setLoading(false);
    }
  }

  function handleFilterSubmit(e: FormEvent) {
    e.preventDefault();
    applyFilters();
  }

  function clearAll() {
    setQuery("");
    setSelectedCategory(null);
    setMinPriceRupees("");
    setMaxPriceRupees("");
    setMinRating("");
    setSort("relevance");
    applyFilters({
      q: "",
      category: null,
      minR: "",
      maxR: "",
      rating: "",
      sort: "relevance",
    });
  }

  async function loadMore() {
    if (!nextCursor || loading) return;
    setLoading(true);
    try {
      const data = await searchApi.search({
        q: query.trim() || null,
        category: selectedCategory,
        min_price: minPriceRupees.trim() ? Math.round(Number(minPriceRupees) * 100) : null,
        max_price: maxPriceRupees.trim() ? Math.round(Number(maxPriceRupees) * 100) : null,
        min_rating: minRating ? Number(minRating) : null,
        sort,
        cursor: nextCursor,
        limit: 6,
      });
      setItems((prev) => [...prev, ...data.items]);
      setNextCursor(data.next_cursor);
    } finally {
      setLoading(false);
    }
  }

  const hasAnyFilter = Boolean(
    query.trim() ||
      selectedCategory ||
      minPriceRupees.trim() ||
      maxPriceRupees.trim() ||
      minRating ||
      sort !== "relevance",
  );

  return (
    <div className="space-y-5">
      <form
        onSubmit={handleFilterSubmit}
        className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="flex items-center gap-2">
          <input
            type="number"
            min={0}
            value={minPriceRupees}
            onChange={(e) => setMinPriceRupees(e.target.value)}
            placeholder="Min ₹"
            className="w-24 rounded-lg border border-slate-300 px-2.5 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
          <span className="text-slate-400">–</span>
          <input
            type="number"
            min={0}
            value={maxPriceRupees}
            onChange={(e) => setMaxPriceRupees(e.target.value)}
            placeholder="Max ₹"
            className="w-24 rounded-lg border border-slate-300 px-2.5 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        <select
          value={minRating}
          onChange={(e) => {
            setMinRating(e.target.value);
            applyFilters({ rating: e.target.value });
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
        >
          <option value="">Any rating</option>
          <option value="4.5">4.5★ &amp; up</option>
          <option value="4.0">4.0★ &amp; up</option>
        </select>

        <select
          value={sort}
          onChange={(e) => {
            const nextSort = e.target.value as SearchSortOption;
            setSort(nextSort);
            applyFilters({ sort: nextSort });
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
        >
          <option value="relevance">Sort: Relevance</option>
          <option value="newest">Sort: Newest</option>
          <option value="price_asc">Price: Low to High</option>
          <option value="price_desc">Price: High to Low</option>
          <option value="rating">Top Rated</option>
        </select>

        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Apply Price
        </button>

        {hasAnyFilter && (
          <button
            type="button"
            onClick={clearAll}
            className="ml-auto text-sm font-medium text-slate-600 hover:text-slate-900 hover:underline"
          >
            Clear all filters
          </button>
        )}
      </form>

      {query.trim() && (
        <div className="flex items-center gap-2 text-sm text-slate-600">
          <span>Active search:</span>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-3 py-1 font-medium text-indigo-800">
            “{query.trim()}”
            <button
              type="button"
              onClick={() => {
                setQuery("");
                applyFilters({ q: "" });
              }}
              aria-label="Clear search"
              className="text-indigo-600 hover:text-indigo-900"
            >
              ×
            </button>
          </span>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => {
            setSelectedCategory(null);
            applyFilters({ category: null });
          }}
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
            onClick={() => {
              setSelectedCategory(cat.slug);
              applyFilters({ category: cat.slug });
            }}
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
          No matching products found.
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
