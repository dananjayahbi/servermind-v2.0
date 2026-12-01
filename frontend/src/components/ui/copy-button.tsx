"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export function CopyButton({
  value,
  label = "Copy",
  className,
  variant = "secondary",
  size = "sm",
}: {
  value: string;
  label?: string;
  className?: string;
  variant?: "secondary" | "ghost" | "soft" | "dark";
  size?: "sm" | "md" | "icon";
}) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      toast.success("Copied to clipboard");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Could not access the clipboard");
    }
  }
  return (
    <Button
      variant={variant}
      size={size}
      className={cn(className)}
      onClick={copy}
      aria-label={label}
    >
      {copied ? <Check size={13} className="text-mint" /> : <Copy size={13} />}
      {size !== "icon" ? <span>{copied ? "Copied" : label}</span> : null}
    </Button>
  );
}
