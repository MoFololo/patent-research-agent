import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../../lib";
// Locally owned shadcn/ui-style primitive: Radix Slot + CVA + Tailwind.
const variants = cva(
  "inline-flex shrink-0 whitespace-nowrap items-center justify-center gap-2 rounded-sm text-sm font-semibold transition-colors disabled:pointer-events-none disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#c41230]",
  {
    variants: {
      variant: {
        default: "bg-[#c41230] text-white hover:bg-[#9e1028]",
        outline:
          "border border-neutral-300 bg-white text-neutral-900 hover:bg-neutral-100",
        ghost: "text-neutral-700 hover:bg-neutral-100",
      },
      size: { default: "min-h-10 px-4 py-2", sm: "min-h-9 px-3 py-1.5" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);
export function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof variants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp className={cn(variants({ variant, size, className }))} {...props} />
  );
}
