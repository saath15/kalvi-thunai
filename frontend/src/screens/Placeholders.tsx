// Doubt, Revise, Reports and Voice-commands help. Real routes with honest "coming soon" states
// until the brain phase fills them. No fake numbers, charts or lessons. Progress: ProgressPage.tsx.
import { BarChart3, CircleHelp, Mic, Zap } from "lucide-react";
import { EmptyState, G } from "@/components/bits";
import { ParentGate } from "@/components/ParentGate";
import { useSession } from "@/state/session";

function Head({ title, sub }: { title: string; sub: string }) {
  return (
    <div className="shrink-0">
      <h1 className="text-2xl font-bold">{title}</h1>
      <p className="m-0 mt-0.5 text-sm text-ink-2">{sub}</p>
    </div>
  );
}

export function Doubt() {
  const { me } = useSession();
  return (
    <>
      <Head title="Ask a doubt" sub={`Answers come from ${me ? `your Class ${me.class} book` : "your book"}, with the page`} />
      <EmptyState icon={CircleHelp} gradient={G.g2} title="Doubts are coming soon" titleTa="சந்தேகம் கேட்கலாம், விரைவில்">
        Soon you can ask any doubt out loud and hear an answer from your own textbook, with the page number.
      </EmptyState>
    </>
  );
}

export function Revise() {
  return (
    <>
      <Head title="Revise" sub="Quick revision, weakest ideas first" />
      <EmptyState icon={Zap} gradient={G.g3} title="Nothing to revise yet" titleTa="இன்னும் திருப்பிப் பார்க்க எதுவும் இல்லை">
        After you teach a topic back, Kalvi Thunai asks again on day 3, 7 and 21. Those revisits show up here.
      </EmptyState>
    </>
  );
}


export function Reports() {
  const { me } = useSession();
  return (
    <>
      <Head title={me ? `${me.display_name.split(" ")[0]}'s reports` : "Reports"} sub="For parents: what was practised and what to work on" />
      <ParentGate what="reports">
        <EmptyState icon={BarChart3} gradient={G.g4} title="No reports yet" titleTa="இன்னும் அறிக்கை இல்லை">
          Reports are built from real study sessions. Once {me ? me.display_name.split(" ")[0] : "your child"} finishes a lesson, the first report appears here.
        </EmptyState>
      </ParentGate>
    </>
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
              <span className="ta block text-[15px] text-ink-2" lang="ta">{ta}</span>
              <span className="block text-sm text-ink-2">{en}</span>
            </span>
          </li>
        ))}
      </ul>
      <p className="m-0 text-sm text-ink-2">The voice engine is still being connected; these work once it is live.</p>
    </>
  );
}
