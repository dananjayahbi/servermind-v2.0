import * as React from "react";
import { cn } from "@/lib/utils";

const fieldClass =
  "w-full rounded-xl border border-line bg-surface px-3.5 py-2.5 text-[13px] text-ink shadow-[inset_0_1px_0_rgba(255,255,255,0.7)] outline-none transition-all placeholder:text-muted-soft focus:border-coral/50 focus:ring-4 focus:ring-coral/10 disabled:cursor-not-allowed disabled:bg-surface-muted disabled:text-muted aria-invalid:border-danger/60 aria-invalid:bg-danger/[0.03] aria-invalid:focus:border-danger/60 aria-invalid:focus:ring-danger/10";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => <input ref={ref} className={cn(fieldClass, className)} {...props} />,
);
Input.displayName = "Input";

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea ref={ref} className={cn(fieldClass, "min-h-[90px] resize-y", className)} {...props} />
));
Textarea.displayName = "Textarea";

export const Select = React.forwardRef<
  HTMLSelectElement,
  React.SelectHTMLAttributes<HTMLSelectElement>
>(({ className, children, ...props }, ref) => (
  <select ref={ref} className={cn(fieldClass, "appearance-none pr-9", className)} {...props}>
    {children}
  </select>
));
Select.displayName = "Select";

export function Label({
  children,
  hint,
  required,
  className,
  htmlFor,
}: {
  children: React.ReactNode;
  hint?: string;
  required?: boolean;
  className?: string;
  htmlFor?: string;
}) {
  return (
    <label
      htmlFor={htmlFor}
      className={cn("mb-1.5 flex items-center gap-1 text-[11.5px] font-semibold text-ink-soft", className)}
    >
      {children}
      {required ? <span className="text-coral">*</span> : null}
      {hint ? <span className="ml-auto text-[10.5px] font-normal text-muted-soft">{hint}</span> : null}
    </label>
  );
}

export function Field({
  label,
  hint,
  required,
  error,
  children,
  className,
}: {
  label: React.ReactNode;
  hint?: string;
  required?: boolean;
  error?: string | null;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <Label hint={hint} required={required}>
        {label}
      </Label>
      {children}
      {error ? <p className="mt-1 text-[11px] font-medium text-danger">{error}</p> : null}
    </div>
  );
}
