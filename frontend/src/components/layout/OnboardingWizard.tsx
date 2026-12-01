"use client";

import Link from "next/link";
import { ArrowRight, BookOpen, CheckCircle2, Rocket, Server, Waypoints, Bot } from "lucide-react";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";

const STEPS = [
  {
    title: "Create a server profile",
    detail: "Add the host, username, and credential. Profiles are never exposed to agents until published.",
    href: "/servers?new=1",
    icon: Server,
    action: "Add a server",
  },
  {
    title: "Publish what agents may use",
    detail: "Publishing creates an exclusive lease boundary. Agents request access; they never publish.",
    href: "/servers",
    icon: Rocket,
    action: "Open servers",
  },
  {
    title: "Create an agent key",
    detail: "Choose a least-privilege profile, then copy the key once. Tool allowlists and quotas narrow it further.",
    href: "/agents?new=1",
    icon: Bot,
    action: "Create agent",
  },
  {
    title: "Connect your MCP client",
    detail: "Use the Streamable HTTP endpoint or the stdio bridge. Test with get_capabilities.",
    href: "/connect",
    icon: Waypoints,
    action: "MCP setup",
  },
];

export function OnboardingWizard() {
  const onboardingDone = useAppStore((state) => state.onboardingDone);
  const complete = useAppStore((state) => state.completeOnboarding);

  return (
    <Modal
      open={!onboardingDone}
      onOpenChange={(open) => {
        if (!open) complete();
      }}
      title="Welcome to ServerMind"
      description="Four calm steps from a local profile to an agent that can work safely."
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={complete}>Skip for now</Button>
          <Button onClick={complete}>Start exploring</Button>
        </>
      }
    >
      <div className="space-y-3">
        {STEPS.map((step, index) => {
          const Icon = step.icon;
          return (
            <div key={step.title} className="flex items-start gap-3 rounded-2xl border border-line bg-surface-muted/40 p-3.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-coral-50 text-coral">
                <Icon size={17} />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Step {index + 1}</span>
                  <p className="text-[12px] font-bold text-ink">{step.title}</p>
                </div>
                <p className="mt-0.5 text-[11px] leading-relaxed text-muted">{step.detail}</p>
                <Link
                  href={step.href}
                  className="mt-1.5 inline-flex rounded-lg px-2 py-1 text-[11px] font-semibold text-coral transition-colors hover:bg-coral-50"
                >
                  {step.action} →
                </Link>
              </div>
              <CheckCircle2 size={16} className="mt-1 text-line-strong" aria-hidden />
            </div>
          );
        })}
        <Link
          href="/help"
          onClick={complete}
          className="flex items-center gap-2.5 rounded-2xl border border-coral/20 bg-coral-50/70 p-3.5 transition-colors hover:bg-coral-50"
        >
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-surface text-coral">
            <BookOpen size={16} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-[11.5px] font-bold text-coral-700">Prefer a guided tour?</span>
            <span className="block text-[10.5px] leading-relaxed text-muted">
              Open the learning path for page-by-page lessons and step-by-step playbooks.
            </span>
          </span>
          <ArrowRight size={14} className="shrink-0 text-coral" />
        </Link>
      </div>
    </Modal>
  );
}
