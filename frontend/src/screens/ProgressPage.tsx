// Progress: ideas explained per week over six weeks (GET /api/progress/charts `weekly`), the
// strong / getting there / needs practice donut, and the real mastery per topic from
// GET /api/progress/me as a plant of leaves. The empty state shows only when nothing was tried.
import { Leaf, Sprout, TrendingUp } from "lucide-react";
import { EmptyState, G } from "@/components/bits";
import { GrowthLine, MasteryDonut } from "@/components/charts";
import { GlassCard, Soon } from "@/components/glass";
import { cn } from "@/components/ui/utils";
import { IdeaPlant } from "@/components/visuals";
import { chartsApi, langOf } from "@/lib/charts";
import { useLoad } from "@/lib/hooks";
import { plural, titleIn } from "@/lib/text";
import { reportsApi, type ProgressIdea } from "@/lib/progress";
import { useT } from "@/i18n";
import { useSession } from "@/state/session";
import { friendlyError } from "@/lib/errors";
import { useTalkAbout } from "@/lib/talkAbout";

const BAND: Record<string, { en: string; cls: string; leaf: "covered" | "partly" | "missing" }> = {
  strong: { en: "Strong", cls: "bg-primary-container text-on-primary-container", leaf: "covered" },
  growing: { en: "Getting there", cls: "bg-amber-container text-on-amber-container", leaf: "partly" },
  needs_practice: { en: "Needs practice", cls: "bg-[#fde3df] text-[#7a1d12]", leaf: "missing" },
  not_tried: { en: "Not tried", cls: "bg-surface-mid text-ink-2", leaf: "missing" },
};
const bandOf = (i: ProgressIdea) => BAND[i.band ?? ""] ?? BAND.not_tried;

export function Progress() {
  const { me } = useSession();
  const talkAbout = useTalkAbout();
  const lang = langOf(me?.talk_language);
  const { d } = useT();
  const tamilBook = me?.medium === "tamil";
  const charts = useLoad(() => chartsApi.get(), [me?.id]);
  const progress = useLoad(() => reportsApi.progress(), [me?.id]);
  const topics = progress.state === "ok" ? progress.data.topics.filter((t) => t.ideas.length > 0) : [];
  const open = (topicId: string) => {
    talkAbout({ topic_id: topicId });
  };

  return (
    <>
      <div className="shrink-0">
        <h1 className="text-2xl font-bold">Progress</h1>
        <p className="m-0 mt-0.5 text-sm text-ink-2">Ideas you have explained, as green leaves</p>
      </div>

      <div className="grid min-w-0 grid-cols-1 items-start gap-3 lg:grid-cols-[3fr_2fr]">
        <GlassCard title="Growth" icon={TrendingUp}>
          {charts.state === "loading" && <div className="h-36 animate-pulse rounded-2xl bg-surface-mid" />}
          {charts.state === "ok" && <GrowthLine weekly={charts.data.weekly} lang={lang} />}
          {charts.state === "missing" && <Soon>{friendlyError("generic")}</Soon>}
          {charts.state === "error" && <Soon>{charts.message}</Soon>}
        </GlassCard>
        <GlassCard title="How well I know them" icon={Leaf}>
          {charts.state === "loading" && <div className="h-36 animate-pulse rounded-2xl bg-surface-mid" />}
          {charts.state === "ok" && <MasteryDonut m={charts.data.mastery} lang={lang} />}
          {charts.state !== "ok" && charts.state !== "loading" && <Soon>{friendlyError("generic")}</Soon>}
        </GlassCard>
      </div>

      {progress.state === "loading" ? (
        <div className="h-40 animate-pulse rounded-[24px] bg-surface-mid" />
      ) : progress.state !== "ok" ? (
        <Soon>{progress.state === "error" ? progress.message : friendlyError("generic")}</Soon>
      ) : topics.length === 0 ? (
        <EmptyState icon={Leaf} gradient={G.g1} title="Your leaves grow here" titleTa="உன் இலைகள் இங்கே வளரும்">
          Learn a topic in Talk, then teach it to me. Every idea you explain turns a leaf green here.
        </EmptyState>
      ) : (
        <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 md:grid-cols-2 2xl:grid-cols-3">
          {topics.map((t) => (
            <li key={t.topic_id} data-mastery-topic={t.topic_id} className="min-w-0">
              <GlassCard>
                <div className="flex items-start gap-3">
                  <IdeaPlant statuses={t.ideas.map((i) => bandOf(i).leaf)} size={84} />
                  <div className="min-w-0 flex-1">
                    {(() => {
                      const tt = titleIn(t, me?.medium, d === "en");
                      return (
                        <>
                          <b className={cn("block text-[16px] leading-snug", tt.mainTamil && "ta")} lang={tt.mainTamil ? "ta" : undefined}>{tt.main || t.topic_id}</b>
                          {tt.sub && <span className={cn("block truncate text-[13px] text-ink-2", tt.subTamil && "ta")} lang={tt.subTamil ? "ta" : undefined} data-bilingual-term={tt.subTamil ? "" : undefined}>{tt.sub}</span>}
                        </>
                      );
                    })()}
                    <span className="mt-1 block text-[13px] font-semibold text-primary">{t.strong} of {plural(t.total, "idea")} strong{t.page ? ` · page ${t.page}` : ""}</span>
                  </div>
                </div>
                <ul className="m-0 flex list-none flex-col gap-1 p-0">
                  {t.ideas.map((i) => (
                    <li key={i.idea_id} className="flex items-start gap-2 text-[13px]">
                      {tamilBook && d !== "en" && i.idea_ta ? (
                        <span className="ta line-clamp-2 min-w-0 flex-1" lang="ta" title={i.idea_ta}>{i.idea_ta}</span>
                      ) : (
                        <span className="line-clamp-2 min-w-0 flex-1" title={i.idea_en || i.idea_id}>{i.idea_en || i.idea_id}</span>
                      )}
                      <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold", bandOf(i).cls)}>{bandOf(i).en}</span>
                    </li>
                  ))}
                </ul>
                <button type="button" onClick={() => open(t.topic_id)} className="inline-flex min-h-10 items-center gap-1.5 self-start rounded-full bg-primary px-3.5 text-[13px] font-semibold text-white">
                  <Sprout className="size-4" aria-hidden />
                  Practise this topic
                </button>
              </GlassCard>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
