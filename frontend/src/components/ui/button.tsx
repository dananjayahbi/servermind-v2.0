import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl text-[13px] font-semibold transition-all duration-200 disabled:pointer-events-none disabled:opacity-45 active:translate-y-px",
  {
    variants: {
      variant: {
        primary:
          "bg-coral text-white shadow-[0_8px_20px_rgba(242,107,58,0.22)] hover:bg-coral-600 hover:shadow-[0_10px_26px_rgba(242,107,58,0.3)]",
        dark: "bg-teal text-white shadow-[0_8px_20px_rgba(14,75,87,0.18)] hover:bg-teal-700",
        secondary:
          "border border-line bg-surface text-ink-soft shadow-sm hover:border-line-strong hover:bg-surface-muted",
        ghost: "text-muted hover:bg-[#F1EEE7] hover:text-ink",
        soft: "bg-coral-50 text-coral-700 hover:bg-coral-100",
        danger: "bg-danger text-white hover:bg-[#C93A3F]",
        outlineDanger: "border border-danger/25 text-danger hover:bg-danger/5",
      },
      size: {
        sm: "h-8 px-3 text-[12px]",
        md: "h-10 px-4",
        lg: "h-11 px-5 text-sm",
        icon: "h-9 w-9",
        iconSm: "h-7 w-7 rounded-lg",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  loading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, loading, children, disabled, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={disabled || loading}
      {...props}
    >
      {loading ? <Loader2 size={15} className="animate-spin" /> : null}
      {children}
    </button>
  ),
);
Button.displayName = "Button";
