// Voice-commands help: what a student can say. (Doubt: DoubtPage.tsx, Revise: Revise.tsx,
// Reports: Reports.tsx, Progress: ProgressPage.tsx.)
import { Mic } from "lucide-react";
import { useT } from "@/i18n";

function Head({ title, sub }: { title: string; sub: string }) {
  return (
    <div className="shrink-0">
      <h1 className="text-2xl font-bold">{title}</h1>
      <p className="m-0 mt-0.5 text-sm text-ink-2">{sub}</p>
    </div>
  );
}

const COMMANDS: [string, string, string][] = [
  ["Photosynthesis puriyala", "ஒரு பாடத்தைத் தொடங்க", "Start a topic"],
  ["Innoru thadava sollu", "மறுபடி சொல்ல", "Hear it again"],
  ["Mudinjiduchu / avlo dhaan", "சொல்லி முடிக்க", "Finish teaching"],
  ["Progress kaattu", "முன்னேற்றம் பார்க்க", "Open progress"],
  ["Report kaattu", "அறிக்கை பார்க்க", "Open reports"],
  ["Illa, chlorophyll-nu sonnen", "திருத்த", "Correct a caption"],
];

export function VoiceHelp() {
  const { d } = useT();
  return (
    <>
      <Head title="Voice commands" sub="Things you can say. Tamil, English or a mix all work." />
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {COMMANDS.map(([say, ta, en]) => (
          <li key={say} className="flex shrink-0 items-center gap-3 rounded-[20px] border border-outline-variant bg-white p-3">
            <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-tertiary-container text-on-tertiary-container">
              <Mic className="size-5" />
            </span>
            <span className="min-w-0">
              <b className="block">“{say}”</b>
              {d === "ta" && <span className="ta block text-[15px] text-ink-2" lang="ta">{ta}</span>}
              <span className="block text-sm text-ink-2">{en}</span>
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}
