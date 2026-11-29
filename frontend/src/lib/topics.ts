import type { api, Topic } from "./api";

export interface TopicLoad {
  topics: Topic[];
  /** Set when the student's own medium has no book yet and another medium's book is shown. */
  otherMedium: boolean;
}

/** Class + medium first; if a Tamil-medium student has no Tamil book yet, show the class's
 *  English-medium book and say so. */
export async function loadTopics(load: typeof api.topics, cls?: number, medium?: "tamil" | "english"): Promise<TopicLoad> {
  const first = await load(cls, medium);
  const own = cls ? first.topics.filter((t) => t.class === cls) : first.topics;
  if (own.length || !medium || !cls) return { topics: own, otherMedium: false };
  const any = await load(cls);
  const rest = any.topics.filter((t) => t.class === cls);
  return { topics: rest, otherMedium: rest.length > 0 };
}
