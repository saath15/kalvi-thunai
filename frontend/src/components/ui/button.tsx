// From shadcn/ui (MIT), restyled for Kalvi Thunai. See ATTRIBUTIONS.md.
import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "./utils";

// Every button is at least 48 px tall; icon plus label is the norm.
const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-full font-semibold transition-[background,box-shadow,transform] duration-200 ease-m3 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg:not([class*='size-'])]:size-5 shrink-0 [&_svg]:shrink-0 outline-none",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground shadow-[0_8px_20px_rgba(46,125,50,.28)] hover:bg-[#276b2b]",
        tonal: "bg-secondary text-secondary-foreground hover:bg-[#c8ddc1]",
        outline: "border-[1.5px] border-outline-variant bg-white text-ink hover:bg-surface-mid",
        ghost: "text-primary hover:bg-surface-mid",
        destructive: "bg-error text-white hover:bg-[#9c1414]",
        link: "text-primary underline-offset-4 hover:underline",
      },
      size: {
        default: "min-h-12 px-5 text-[15px]",
        lg: "min-h-14 px-6 text-[17px] rounded-[18px]",
        icon: "size-12",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return <Comp data-slot="button" className={cn(buttonVariants({ variant, size, className }))} {...props} />;
}

export { Button, buttonVariants };
