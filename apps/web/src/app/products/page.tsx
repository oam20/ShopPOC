import type { CategoryPublic, SearchResponse, SearchSortOption } from "@/lib/api";
import { CatalogBrowser } from "@/components/catalog-browser";

export const dynamic = "force-dynamic";

async function loadInitialCatalog(params: {
  q: string;
  category: string | null;
  minPriceRupees: string;
  maxPriceRupees: string;
  minRating: string;
  sort: SearchSortOption;
}): Promise<{
  categories: CategoryPublic[];
  search: SearchResponse;
}> {
  const internalApiUrl = process.env.INTERNAL_API_URL || "http://api:8000";
  const searchUrl = new URL(`${internalApiUrl}/api/v1/search`);
  searchUrl.searchParams.set("limit", "6");
  searchUrl.searchParams.set("sort", params.sort);
  if (params.q) searchUrl.searchParams.set("q", params.q);
  if (params.category) searchUrl.searchParams.set("category", params.category);

  const minNum = Number(params.minPriceRupees);
  if (params.minPriceRupees && Number.isFinite(minNum) && minNum >= 0) {
    searchUrl.searchParams.set("min_price", String(Math.round(minNum * 100)));
  }
  const maxNum = Number(params.maxPriceRupees);
  if (params.maxPriceRupees && Number.isFinite(maxNum) && maxNum >= 0) {
    searchUrl.searchParams.set("max_price", String(Math.round(maxNum * 100)));
  }
  const ratingNum = Number(params.minRating);
  if (params.minRating && Number.isFinite(ratingNum) && ratingNum >= 0) {
    searchUrl.searchParams.set("min_rating", String(ratingNum));
  }

  try {
    const [catRes, searchRes] = await Promise.all([
      fetch(`${internalApiUrl}/api/v1/categories`, { cache: "no-store" }),
      fetch(searchUrl.toString(), { cache: "no-store" }),
    ]);
    const categories = catRes.ok ? ((await catRes.json()) as CategoryPublic[]) : [];
    const search = searchRes.ok
      ? ((await searchRes.json()) as SearchResponse)
      : { items: [], next_cursor: null, query: null };
    return { categories, search };
  } catch {
    return { categories: [], search: { items: [], next_cursor: null, query: null } };
  }
}

export default async function ProductsPage({
  searchParams,
}: {
  searchParams: Promise<{
    q?: string;
    category?: string;
    min_price?: string;
    max_price?: string;
    min_rating?: string;
    sort?: SearchSortOption;
  }>;
}) {
  const resolved = await searchParams;
  const initialQuery = resolved.q || "";
  const initialCategory = resolved.category || null;
  const initialMinPrice = resolved.min_price || "";
  const initialMaxPrice = resolved.max_price || "";
  const initialMinRating = resolved.min_rating || "";
  const initialSort: SearchSortOption = resolved.sort || "relevance";

  const { categories, search } = await loadInitialCatalog({
    q: initialQuery,
    category: initialCategory,
    minPriceRupees: initialMinPrice,
    maxPriceRupees: initialMaxPrice,
    minRating: initialMinRating,
    sort: initialSort,
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          {initialQuery ? `Search results for "${initialQuery}"` : "Store Catalog"}
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Powered by PostgreSQL Full-Text Search, typo tolerance, price/rating filters, and cursor
          pagination.
        </p>
      </div>

      <CatalogBrowser
        categories={categories}
        initialItems={search.items}
        initialCursor={search.next_cursor}
        initialCategory={initialCategory}
        initialQuery={initialQuery}
        initialMinPrice={initialMinPrice}
        initialMaxPrice={initialMaxPrice}
        initialMinRating={initialMinRating}
        initialSort={initialSort}
      />
    </div>
  );
}
