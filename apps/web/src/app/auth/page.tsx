"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import { ApiError, authApi, cartApi } from "@/lib/api";

function AuthForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next") || "/";
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async () => {
      const auth =
        mode === "register"
          ? await authApi.register({ email, password, full_name: fullName })
          : await authApi.login({ email, password });

      // Automatically merge any guest Redis cart into the user's persistent DB cart
      try {
        const mergedCart = await cartApi.merge();
        queryClient.setQueryData(["cart"], mergedCart);
      } catch {
        queryClient.invalidateQueries({ queryKey: ["cart"] });
      }
      return auth;
    },
    onSuccess: (data) => {
      setErrorMessage(null);
      queryClient.setQueryData(["auth", "me"], data.user);
      router.push(nextPath.startsWith("/") ? nextPath : "/");
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setErrorMessage(`${err.code}: ${err.message}`);
      } else {
        setErrorMessage("Something went wrong. Please try again.");
      }
    },
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMessage(null);
    mutation.mutate();
  }

  return (
    <div className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex gap-2 rounded-lg bg-slate-100 p-1 text-sm font-medium">
        <button
          type="button"
          onClick={() => {
            setMode("register");
            setErrorMessage(null);
          }}
          className={`flex-1 rounded-md py-1.5 ${
            mode === "register" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
          }`}
        >
          Register
        </button>
        <button
          type="button"
          onClick={() => {
            setMode("login");
            setErrorMessage(null);
          }}
          className={`flex-1 rounded-md py-1.5 ${
            mode === "login" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
          }`}
        >
          Sign in
        </button>
      </div>

      <h1 className="mt-5 text-xl font-bold text-slate-900">
        {mode === "register" ? "Create an account" : "Welcome back"}
      </h1>
      <p className="mt-1 text-xs text-slate-500">
        Tokens are stored in HttpOnly cookies via the same-origin <code>/api/v1/auth/*</code>{" "}
        proxy.
      </p>

      <form onSubmit={handleSubmit} className="mt-5 space-y-4">
        {mode === "register" && (
          <div>
            <label htmlFor="fullName" className="block text-sm font-medium text-slate-700">
              Full name
            </label>
            <input
              id="fullName"
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Om Mistry"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
          </div>
        )}

        <div>
          <label htmlFor="email" className="block text-sm font-medium text-slate-700">
            Email
          </label>
          <input
            id="email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="password" className="block text-sm font-medium text-slate-700">
            Password {mode === "register" && <span className="text-slate-400">(min 8 chars)</span>}
          </label>
          <input
            id="password"
            type="password"
            required
            minLength={mode === "register" ? 8 : 1}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        {errorMessage && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
            {errorMessage}
          </div>
        )}

        <button
          type="submit"
          disabled={mutation.isPending}
          className="w-full rounded-lg bg-slate-900 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {mutation.isPending
            ? "Submitting..."
            : mode === "register"
              ? "Create account"
              : "Sign in"}
        </button>
      </form>
    </div>
  );
}

export default function AuthPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-md p-6 text-sm text-slate-500">Loading...</div>}>
      <AuthForm />
    </Suspense>
  );
}
