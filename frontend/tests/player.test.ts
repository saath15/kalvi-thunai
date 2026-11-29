import { beforeEach, describe, expect, it, vi } from "vitest";
import { PcmPlayer } from "../src/voice/player";

/** A stand-in AudioContext that only records which sources were started and stopped. */
class FakeSource {
  started: number | null = null;
  stopped = false;
  onended: (() => void) | null = null;
  buffer: unknown = null;
  connect() {}
  start(at: number) {
    this.started = at;
  }
  stop() {
    this.stopped = true;
  }
}
const sources: FakeSource[] = [];
class FakeContext {
  state = "running";
  currentTime = 10;
  baseLatency = 0;
  destination = {};
  createBuffer(_channels: number, length: number, rate: number) {
    return { duration: length / rate, getChannelData: () => new Float32Array(length) };
  }
  createBufferSource() {
    const s = new FakeSource();
    sources.push(s);
    return s;
  }
  resume() {
    return Promise.resolve();
  }
  close() {
    return Promise.resolve();
  }
}
const second = () => new Int16Array(24000).buffer;
const sounding = () => sources.filter((s) => !s.stopped);

describe("one audio line at a time", () => {
  beforeEach(() => {
    sources.length = 0;
    vi.stubGlobal("AudioContext", FakeContext);
  });

  it("two replies back to back play only the latest", () => {
    const player = new PcmPlayer();
    player.begin("s1", 24000);
    player.push(second());
    player.push(second());
    player.finish(); // fully received, still being heard
    player.begin("s2", 24000);
    player.push(second());
    expect(sources.slice(0, 2).every((s) => s.stopped)).toBe(true);
    expect(sounding()).toHaveLength(1);
    expect(sounding()[0].started).toBeCloseTo(10.03); // now, not queued behind the old line
  });

  it("sentences of the same line still queue one after another", () => {
    const player = new PcmPlayer();
    player.begin("s1", 24000);
    player.push(second());
    player.begin("s1", 24000); // next sentence of the same line
    player.push(second());
    expect(sounding()).toHaveLength(2);
    expect(sources[1].started! - sources[0].started!).toBeCloseTo(1);
  });

  it("drops late audio of a line that was interrupted", () => {
    const player = new PcmPlayer();
    player.begin("s1", 24000);
    player.push(second());
    player.stop();
    player.push(second());
    player.begin("s1", 24000);
    player.push(second());
    expect(sounding()).toHaveLength(0);
    player.begin("s2", 24000);
    player.push(second());
    expect(sounding()).toHaveLength(1);
  });

  it("plays the first line of a new connection even though ids start again", async () => {
    const player = new PcmPlayer();
    player.begin("s1", 24000);
    player.push(second());
    await player.close(); // the student left
    player.begin("s1", 24000); // the next connection's first line has the same id
    player.push(second());
    expect(sounding()).toHaveLength(1);
  });

  it("reports the new line as started", () => {
    const started: (string | null)[] = [];
    const player = new PcmPlayer((id) => started.push(id));
    player.begin("s1", 24000);
    player.push(second());
    player.begin("s2", 24000);
    player.push(second());
    expect(started).toEqual(["s1", "s2"]);
  });
});
