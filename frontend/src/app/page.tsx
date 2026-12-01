"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Waypoints } from "lucide-react";

export default function HomePage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/dashboard");
  }, [router]);
  return (
    <div className="page-bg flex h-full items-center justify-center">
      <div className="flex flex-col items-center gap-4">
        <div className="flex h-14 w-14 animate-float items-center justify-center rounded-2xl bg-coral text-white shadow-[0_18px_50px_rgba(242,107,58,0.35)]">
          <Waypoints size={26} />
        </div>
        <p className="font-display text-sm font-bold tracking-tight text-ink">ServerMind</p>
        <div className="h-1 w-24 overflow-hidden rounded-full bg-[#E9E5DC]">
          <div className="h-full w-1/2 animate-marquee rounded-full bg-coral" />
        </div>
      </div>
    </div>
  );
}
