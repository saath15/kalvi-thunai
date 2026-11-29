// Signed-out screens (sign-up, log in): one column on a phone or tablet; on a laptop (1280 px and
// up) the brand panel fills the left half and the form sits centred on the right.
import type { ReactNode } from "react";
import { Brand } from "@/components/bits";
import { Orb } from "@/components/Orb";

export function AuthSplit({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="min-h-dvh bg-surface xl:grid xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <aside className="sticky top-0 hidden h-dvh flex-col items-center justify-center gap-8 overflow-y-auto bg-gradient-to-b from-white to-[#e4f5dd] px-12 py-10 text-center xl:flex">
        <Brand className="text-[22px]" />
        <Orb state="idle" size={aside ? 160 : 220} />
        {aside ?? (
          <div className="flex flex-col gap-2">
            <p className="ta m-0 text-[26px] font-semibold text-primary" lang="ta">
              நீ சொல்லிக் கொடு, நான் கேட்கிறேன்
            </p>
            <p className="m-0 max-w-[36ch] text-lg text-ink-2">Listen to the lesson as a story, then teach it back in your own words.</p>
          </div>
        )}
      </aside>
      <div className="flex min-w-0 flex-col xl:justify-center">{children}</div>
    </div>
  );
}
