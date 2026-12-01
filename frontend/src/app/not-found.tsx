import Link from "next/link";
import { Compass } from "lucide-react";

export default function NotFound() {
  return (
    <div className="page-bg flex min-h-full items-center justify-center p-6">
      <div className="card max-w-md p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-coral-50 text-coral">
          <Compass size={22} />
        </div>
        <p className="mt-4 text-[11px] font-bold uppercase tracking-[0.18em] text-coral-600">404</p>
        <h1 className="mt-1 text-xl font-bold text-ink">That screen does not exist</h1>
        <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
          The route may have moved. Return to the control room or open the command palette with
          Ctrl/Cmd+K.
        </p>
        <Link
          href="/dashboard"
          className="mt-5 inline-flex h-10 items-center justify-center rounded-xl bg-coral px-4 text-[13px] font-semibold text-white"
        >
          Back to overview
        </Link>
      </div>
    </div>
  );
}
