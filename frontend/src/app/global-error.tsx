"use client";

import { useEffect } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <html lang="en">
      <body className="flex min-h-screen items-center justify-center bg-[#F7F6F2] p-6 font-sans text-[#101720]">
        <div className="w-full max-w-md rounded-3xl border border-[#E9E5DC] bg-white p-8 text-center shadow-[0_24px_70px_rgba(16,23,32,0.12)]">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#FEF1EB] text-[#F26B3A]">
            <AlertTriangle size={22} />
          </div>
          <h1 className="mt-4 text-lg font-bold">The console hit an unexpected error</h1>
          <p className="mt-2 text-sm text-[#6D7783]">
            {error.message || "Reload the console. Your backend data is untouched."}
          </p>
          <button
            onClick={reset}
            className="mt-5 inline-flex h-10 items-center gap-2 rounded-xl bg-[#F26B3A] px-4 text-sm font-semibold text-white"
          >
            <RefreshCw size={14} /> Try again
          </button>
        </div>
      </body>
    </html>
  );
}
