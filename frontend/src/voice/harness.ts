// Test page logic for voice-harness.html: drives VoiceClient with plain DOM, no React.
// Query options: ?ws=ws://host:port/ws  ?vad=auto|silero|rms  ?assets=/vendor/vad/
import { VoiceClient } from "./index";

const q = new URLSearchParams(location.search);
const client = new VoiceClient({
  url: q.get("ws") || undefined,
  vad: (q.get("vad") as "auto" | "silero" | "rms") || "auto",
  assetPath: q.get("assets") || undefined,
});

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const log = (line: string) => {
  const el = $("log");
  el.textContent = `${new Date().toISOString().slice(11, 23)}  ${line}\n` + el.textContent;
};

let prev = client.getSnapshot();
client.subscribe(() => {
  const s = client.getSnapshot();
  $("state").textContent = s.state;
  $("state").dataset.state = s.state;
  $("partial").textContent = s.partial;
  $("final").textContent = s.final;
  $("app").textContent = s.appCaption;
  ($("level") as HTMLElement).style.width = `${Math.round(s.level * 100)}%`;
  $("snap").textContent = JSON.stringify({ ...s, partial: undefined, final: undefined, appCaption: undefined }, null, 2);
  if (s.state !== prev.state) log(`state ${prev.state} -> ${s.state}`);
  if (s.vadMode !== prev.vadMode) log(`vad ${s.vadMode}`);
  if (s.lastBargeIn !== prev.lastBargeIn && s.lastBargeIn) log(`barge-in (${s.lastBargeIn.trigger}) stop ${s.lastBargeIn.stopMs} ms`);
  if (s.latency.ttsFirstAudioMs !== prev.latency.ttsFirstAudioMs && s.latency.ttsFirstAudioMs !== null) log(`tts first audio ${s.latency.ttsFirstAudioMs} ms (say -> first chunk)`);
  if (s.latency.partialMs !== prev.latency.partialMs && s.latency.partialMs !== null) log(`stt partial ${s.latency.partialMs} ms (speech start -> first partial)`);
  if (s.error !== prev.error && s.error) log(`error: ${s.error}`);
  if (s.keyNotSet && !prev.keyNotSet) log("key not set: voice needs its speech key");
  prev = s;
});

$("connect").onclick = () => client.connect().then(() => log("connected")).catch((e) => log(`connect failed: ${e}`));
$("start").onclick = () => {
  const keyterms = ($("keyterms") as HTMLInputElement).value.split(",").map((t) => t.trim()).filter(Boolean);
  const mode = ($("teach") as HTMLInputElement).checked ? "teach" : "answer";
  void client.start({ display_name: ($("name") as HTMLInputElement).value || undefined, talk_language: "tanglish" }, { keyterms, mode });
};
$("stop").onclick = () => void client.stop();
$("interrupt").onclick = () => log(`interrupt: ${client.interrupt()} ms`);
$("say").onclick = () => client.say(($("phrase") as HTMLSelectElement).value);
$("teach").onchange = (e) => client.setMode((e.target as HTMLInputElement).checked ? "teach" : "answer");

(window as unknown as { voiceClient: VoiceClient }).voiceClient = client; // for automated checks
log("harness ready");
