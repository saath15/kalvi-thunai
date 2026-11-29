// Bottom sheet on Radix Dialog (focus trap, Esc, aria) with a motion slide-up.
import type { ReactNode } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { motion, AnimatePresence, useReducedMotion } from "motion/react";
import { X } from "lucide-react";

export function BottomSheet({ open, onOpenChange, title, description, children }: { open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: string; children: ReactNode }) {
  const reduce = useReducedMotion();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal forceMount>
            <Dialog.Overlay asChild forceMount>
              <motion.div className="fixed inset-0 z-50 bg-[rgba(24,29,23,.36)]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }} />
            </Dialog.Overlay>
            <Dialog.Content asChild forceMount>
              <motion.div
                className="fixed inset-x-0 bottom-0 z-50 mx-auto flex max-h-[88dvh] w-full max-w-[640px] flex-col rounded-t-[28px] bg-white shadow-lift outline-none"
                initial={reduce ? { opacity: 0 } : { y: "100%" }}
                animate={reduce ? { opacity: 1 } : { y: 0 }}
                exit={reduce ? { opacity: 0 } : { y: "100%" }}
                transition={{ duration: 0.32, ease: [0.2, 0, 0, 1] }}
              >
                <div className="mx-auto mt-3 h-1.5 w-10 shrink-0 rounded-full bg-outline-variant md:hidden" aria-hidden />
                <div className="gutter flex shrink-0 items-start gap-3 pt-3 pb-2">
                  <div className="min-w-0 flex-1">
                    <Dialog.Title className="m-0 text-xl font-bold">{title}</Dialog.Title>
                    {description ? <Dialog.Description className="m-0 mt-1 text-sm text-ink-2">{description}</Dialog.Description> : <Dialog.Description className="sr-only">{title}</Dialog.Description>}
                  </div>
                  <Dialog.Close className="grid size-12 shrink-0 place-items-center rounded-full hover:bg-surface-mid" aria-label="Close">
                    <X className="size-6" />
                  </Dialog.Close>
                </div>
                <div className="gutter min-h-0 flex-1 overflow-y-auto overscroll-contain pb-[max(20px,env(safe-area-inset-bottom))]">{children}</div>
              </motion.div>
            </Dialog.Content>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  );
}
