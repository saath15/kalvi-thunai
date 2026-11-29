// From shadcn/ui (MIT), restyled for Kalvi Thunai. See ATTRIBUTIONS.md.
import * as React from "react";
import * as SwitchPrimitive from "@radix-ui/react-switch";

import { cn } from "./utils";

function Switch({
  className,
  ...props
}: React.ComponentProps<typeof SwitchPrimitive.Root>) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      className={cn(
        "peer data-[state=checked]:bg-primary data-[state=unchecked]:bg-surface-high data-[state=unchecked]:border-outline focus-visible:border-ring focus-visible:ring-ring/50 inline-flex h-8 w-[52px] shrink-0 border-2 px-[2px] items-center rounded-full border border-transparent transition-all outline-none focus-visible:ring-[3px] disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className={cn(
          "bg-card pointer-events-none block size-6 rounded-full shadow ring-0 transition-transform data-[state=checked]:translate-x-[20px] data-[state=unchecked]:bg-outline data-[state=checked]:bg-white data-[state=unchecked]:translate-x-0",
        )}
      />
    </SwitchPrimitive.Root>
  );
}

export { Switch };
