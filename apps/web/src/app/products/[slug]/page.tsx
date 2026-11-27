import { notFound } from "next/navigation";
import type { ProductDetail } from "@/lib/api";
import { ProductDetailView } from "@/components/product-detail-view";

export const dynamic = "force-dynamic";

async function loadProduct(slug: string): Promise<ProductDetail | null> {
  const internalApiUrl = process.env.INTERNAL_API_URL || "http://api:8000";
  try {
    const res = await fetch(`${internalApiUrl}/api/v1/products/${slug}`, {
      cache: "no-store",
    });
    if (!res.ok) {
      return null;
    }
    return (await res.json()) as ProductDetail;
  } catch {
    return null;
  }
}

export default async function ProductDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const product = await loadProduct(slug);
  if (!product) {
    notFound();
  }

  return <ProductDetailView product={product} />;
}
