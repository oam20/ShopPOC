"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, authApi, cartApi, searchApi, type SearchSuggestion } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { useUiStore } from "@/stores/ui-store";

export function Navbar() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();
  const openCartDrawer = useUiStore((s) => s.openCartDrawer);

  const urlQuery = pathname === "/products" ? searchParams.get("q") || "" : "";
  const [searchText, setSearchText] = useState(urlQuery);
  const [suggestions, setSuggestions] = useState<SearchSuggestion[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);

  // Keep navbar input synced with the URL ?q= parameter across refreshes and clears
  useEffect(() => {
    setSearchText(urlQuery);
  }, [urlQuery]);

  const { data: user, isLoading } = useQuery({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      try {
        return await authApi.me();
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          return null;
        }
        throw err;
      }
    },
  });

  const { data: cart } = useQuery({
    queryKey: ["cart"],
    queryFn: cartApi.get,
  });

  const logoutMutation = useMutation({
    mutationFn: authApi.logout,
    onSuccess: () => {
      queryClient.setQueryData(["auth", "me"], null);
      queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
      queryClient.invalidateQueries({ queryKey: ["cart"] });
    },
  });

  useEffect(() => {
    const trimmed = searchText.trim();
    if (!trimmed) {
      setSuggestions([]);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await searchApi.suggest(trimmed);
        setSuggestions(res);
      } catch {
        setSuggestions([]);
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [searchText]);

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    setShowSuggestions(false);
    const trimmed = searchText.trim();

    // Preserve active filters when already on /products
    const nextParams =
      pathname === "/products" ? new URLSearchParams(searchParams.toString()) : new URLSearchParams();
    if (trimmed) {
      nextParams.set("q", trimmed);
    } else {
      nextParams.delete("q");
    }
    const qs = nextParams.toString();
    router.push(qs ? `/products?${qs}` : "/products");
  }

  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3.5">
        <div className="flex items-center gap-5">
          <Link href="/" className="text-lg font-bold tracking-tight text-slate-900">
            ShopPOC
          </Link>
          <Link href="/products" className="text-sm text-slate-600 hover:text-slate-900">
            Shop
          </Link>
        </div>

        <div className="relative order-3 w-full sm:order-2 sm:max-w-xs md:max-w-sm">
          <form onSubmit={handleSearchSubmit} className="flex">
            <input
              type="search"
              value={searchText}
              onFocus={() => setShowSuggestions(true)}
              onBlur={() => setTimeout(() => setShowSuggestions(false), 150)}
              onChange={(e) => {
                setSearchText(e.target.value);
                setShowSuggestions(true);
              }}
              placeholder="Search products (try 'hodie')..."
              className="w-full rounded-l-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-slate-900 focus:outline-none"
            />
            <button
              type="submit"
              className="rounded-r-lg border border-l-0 border-slate-300 bg-slate-100 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-200"
            >
              Search
            </button>
          </form>

          {showSuggestions && suggestions.length > 0 && (
            <ul className="absolute left-0 right-0 top-full z-40 mt-1 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-lg">
              {suggestions.map((item) => (
                <li key={item.slug}>
                  <Link
                    href={`/products/${item.slug}`}
                    onClick={() => setShowSuggestions(false)}
                    className="flex items-center justify-between px-3 py-2 text-sm hover:bg-slate-50"
                  >
                    <div>
                      <div className="font-medium text-slate-900">{item.name}</div>
                      <div className="text-xs text-slate-500">{item.category_name}</div>
                    </div>
                    <span className="text-xs font-semibold text-slate-700">
                      {formatPrice(item.price_from_cents, item.currency)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>

        <nav className="order-2 flex items-center gap-3 text-sm sm:order-3">
          <button
            type="button"
            onClick={openCartDrawer}
            className="rounded-md border border-slate-300 px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-100"
          >
            Cart ({cart?.total_quantity ?? 0})
          </button>

          {isLoading ? (
            <span className="text-slate-400">...</span>
          ) : user ? (
            <div className="flex items-center gap-2">
              <Link
                href="/orders"
                className="rounded-md px-2.5 py-1.5 font-medium text-slate-700 hover:bg-slate-100"
              >
                Orders
              </Link>
              <span className="hidden rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 md:inline">
                {user.full_name}
              </span>
              <button
                type="button"
                onClick={() => logoutMutation.mutate()}
                disabled={logoutMutation.isPending}
                className="rounded-md border border-slate-300 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
              >
                {logoutMutation.isPending ? "..." : "Sign out"}
              </button>
            </div>
          ) : (
            <Link
              href="/auth"
              className="rounded-md bg-slate-900 px-3.5 py-1.5 font-medium text-white hover:bg-slate-800"
            >
              Sign in
            </Link>
          )}
        </nav>
      </div>
    </header>
  );
}
