import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { CartDrawer } from "@/components/cart-drawer";
import { Navbar } from "@/components/navbar";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "ShopPOC — E-Commerce Platform",
  description: "Full-stack modular monolith e-commerce proof of concept",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>
          <div className="flex min-h-screen flex-col">
            <Suspense fallback={<div className="h-16 border-b border-slate-200 bg-white" />}>
              <Navbar />
            </Suspense>
            <CartDrawer />
            <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">{children}</main>
            <footer className="border-t border-slate-200 bg-white py-4 text-center text-xs text-slate-500">
              E-Commerce Platform POC · Phase 2 Search &amp; Cart
            </footer>
          </div>
        </Providers>
      </body>
    </html>
  );
}
