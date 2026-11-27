import type { CategoryPublic, ProductListResponse } from "@/lib/api";
import { CatalogBrowser } from "@/components/catalog-browser";

export const dynamic = "force-dynamic";

async function loadInitialCatalog(category: string | null): Promise<{
  categories: CategoryPublic[];
  products: ProductListResponse;
}> {
  const internalApiUrl = process.env.INTERNAL_API_URL || "http://api:8000";
  const productUrl = new URL(`${internalApiUrl}/api/v1/products`);
  productUrl.searchParams.set("limit", "6");
  if (category) {
    productUrl.searchParams.set("category", category);
  }

  try {
    const [catRes, prodRes] = await Promise.all([
      fetch(`${internalApiUrl}/api/v1/categories`, { cache: "no-store" }),
      fetch(productUrl.toString(), { cache: "no-store" }),
    ]);
    const categories = catRes.ok ? ((await catRes.json()) as CategoryPublic[]) : [];
    const products = prodRes.ok
      ? ((await prodRes.json()) as ProductListResponse)
      : { items: [], next_cursor: null };
    return { categories, products };
  } catch {
    return { categories: [], products: { items: [], next_cursor: null } };
  }
}

export default async function ProductsPage({
  searchParams,
}: {
  searchParams: Promise<{ category?: string }>;
}) {
  const resolvedParams = await searchParams;
  const initialCategory = resolvedParams.category || null;
  const { categories, products } = await loadInitialCatalog(initialCategory);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Store Catalog</h1>
        <p className="mt-1 text-sm text-slate-600">
          Browse products with live stock availability and cursor pagination.
        </p>
      </div>

      <CatalogBrowser
        categories={categories}
        initialItems={products.items}
        initialCursor={products.next_cursor}
        initialCategory={initialCategory}
      />
    </div>
  );
}
