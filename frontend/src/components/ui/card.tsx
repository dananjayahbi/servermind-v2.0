import * as React from "react";
import { cn } from "@/lib/utils";

export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("card", className)} {...props} />;
}

export function CardHeader({
  className,
  title,
  subtitle,
  icon,
  action,
  children,
}: {
  className?: string;
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  icon?: React.ReactNode;
  action?: React.ReactNode;
  children?: React.ReactNode;
}) {
  if (children) {
    return <div className={cn("flex items-start justify-between gap-4 p-5 pb-0", className)}>{children}</div>;
  }
  return (
    <div className={cn("flex items-start justify-between gap-4 p-5 pb-0", className)}>
      <div className="flex min-w-0 items-start gap-3">
        {icon ? (
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-coral-50 text-coral">
            {icon}
          </div>
        ) : null}
        <div className="min-w-0">
          <h3 className="text-[14px] font-bold text-ink">{title}</h3>
          {subtitle ? <p className="mt-0.5 text-[11.5px] text-muted">{subtitle}</p> : null}
        </div>
      </div>
      {action}
    </div>
  );
}

export function CardBody({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("p-5", className)} {...props} />;
}

export function CardFooter({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("border-t border-line px-5 py-3.5", className)} {...props} />;
}

export function SectionTitle({
  eyebrow,
  title,
  description,
  action,
  className,
}: {
  eyebrow?: string;
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-4", className)}>
      <div>
        {eyebrow ? (
          <p className="mb-1 text-2xs font-semibold uppercase tracking-[0.18em] text-coral-600">
            {eyebrow}
          </p>
        ) : null}
        <h2 className="text-xl font-bold text-ink">{title}</h2>
        {description ? <p className="mt-1 max-w-2xl text-[12.5px] text-muted">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}
