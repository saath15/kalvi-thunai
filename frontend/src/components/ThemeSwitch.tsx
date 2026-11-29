// Light | Dark | System. Before sign-in it stays on this device; signed in it is saved on the profile.
import { Monitor, Moon, Sun } from "lucide-react";
import { cn } from "@/components/ui/utils";
import { api } from "@/lib/api";
import { setTheme, THEMES, useTheme, type Theme } from "@/lib/theme";
import { useT, type StringKey } from "@/i18n";
import { useOptionalSession } from "@/state/session";

const ICON = { light: Sun, dark: Moon, system: Monitor };
const NAME: Record<Theme, StringKey> = { light: "theme.light", dark: "theme.dark", system: "theme.system" };

export function ThemeSwitch({ labels = false }: { labels?: boolean }) {
  const theme = useTheme();
  const { t } = useT();
  const session = useOptionalSession();
  const pick = (next: Theme) => {
    setTheme(next);
    if (session?.me) void api.updateMe({ theme: next }).then(session.setMe).catch(() => undefined);
  };
  return (
    <div role="radiogroup" aria-label={t("theme.label")} className="inline-flex gap-1 rounded-full bg-surface-mid p-1">
      {THEMES.map((id) => {
        const Icon = ICON[id];
        return (
          <button key={id} type="button" role="radio" aria-checked={theme === id} aria-label={t(NAME[id])} title={t(NAME[id])} onClick={() => pick(id)} className={cn("inline-flex h-9 min-w-9 items-center justify-center gap-1.5 rounded-full px-2.5 text-[13px] font-semibold", theme === id ? "bg-white text-primary shadow-sm" : "text-ink-2")}>
            <Icon className="size-4" aria-hidden />
            {labels && <span>{t(NAME[id])}</span>}
          </button>
        );
      })}
    </div>
  );
}
