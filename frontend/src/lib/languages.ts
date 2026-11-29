// Talk and display languages (PATCH /api/me talk_language): the app and Thunai both use the one
// chosen. The books stay in their English or Tamil medium (talkOnly marks the ones with no book).
import type { TalkLanguage } from "./api";

export interface TalkOption { id: TalkLanguage; name: string; native?: string; nativeTamil?: boolean; sub: string; talkOnly?: boolean }

export const TALK_LANGUAGES: TalkOption[] = [
  { id: "tanglish", name: "Tanglish", sub: "Tamil and English mixed, in English letters (default)" },
  { id: "tamil", name: "Tamil", native: "தமிழ்", nativeTamil: true, sub: "Tamil only, in Tamil letters" },
  { id: "english", name: "English", sub: "Simple English" },
  { id: "hindi", name: "Hindi", native: "हिन्दी", sub: "App and talk in this language; books stay English or Tamil", talkOnly: true },
  { id: "telugu", name: "Telugu", native: "తెలుగు", sub: "App and talk in this language; books stay English or Tamil", talkOnly: true },
  { id: "malayalam", name: "Malayalam", native: "മലയാളം", sub: "App and talk in this language; books stay English or Tamil", talkOnly: true },
  { id: "kannada", name: "Kannada", native: "ಕನ್ನಡ", sub: "App and talk in this language; books stay English or Tamil", talkOnly: true },
];

export const isTalkLanguage = (v: unknown): v is TalkLanguage => TALK_LANGUAGES.some((l) => l.id === v);
