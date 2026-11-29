// From shadcn/ui (MIT), restyled for Kalvi Thunai. See ATTRIBUTIONS.md.
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
