# Manual test: one real lesson in the browser with a real mic

For a person at a laptop or phone with headphones off (the app has to hear itself not talking).
Use Chrome, HTTPS or localhost, a signed-in Class 8 student profile (Tamil medium, talk language
Tanglish). Topic: **Muscles** (c8-19.6, printed page 227). It has a story and two
earlier sections it builds on, so every step shows up. Keep the browser devtools Network tab on
the `/ws` socket if you want to see the `lesson.*` events named below.

Before you start, check the main screen: the orb is grey and the Talk button is live (a key is
set). If it says "key not set", STT is off and step 1 shows topic cards with a retry button.

## The run

| # | Step | You say (Tanglish) | What should happen on screen | What you should hear |
| --- | --- | --- | --- | --- |
| 1 | Start | tap Talk once, then nothing | orb blue; event `lesson.state step=topic`, `lesson.listen kind=topic` | "வணக்கம் <name>! இன்னிக்கு என்ன படிக்கலாம்?" |
| 2 | Topic | "Muscles pathi puriyala" | live grey partial captions, then the final caption; `lesson.topic_confirm` with the Muscles card | "பேஜ் 227, தசைகள். சரியா?" |
| 3 | Confirm, misheard path | "illa" | three topic cards (`lesson.topic_cards`) | "இதுல எந்த பாடம்? சொல்லு, இல்லன்னா தொடு." |
| 4 | Pick | "muscles" (or tap the card) | the Muscles card is chosen | the story starts |
| 5 | Story | stay quiet | `lesson.story_start covers=[3-4 idea ids]`, then one `lesson.story` per sentence; orb shows the waveform | about 40-70 s of Tamil story, sentence by sentence (first time: short pauses while uncached sentences render) |
| 6 | Barge-in | while the story plays, say "oru nimisham" loudly | the audio stops within about 0.3 s (`tts.stopped reason=barge_in`), `lesson.listen kind=interrupt` | silence, then the story carries on from the cut sentence |
| 7 | Replay | after the story ends, within 5 s: "innoru thadava sollu" | `lesson.story` events again from index 0 | the story again |
| 8 | Flip | stay quiet after the story | `lesson.state step=flip` then `teach`; orb green | "இப்போ நீ டீச்சர், நான் ஸ்டூடன்ட். எனக்கு சொல்லிக் கொடு." |
| 9 | Silence before the first word | say nothing for 8 s | `lesson.nudge` at 8 s | "பரவால்ல, ஒண்ணு மட்டும் சொல்லு." |
| 10 | Teach | "Muscles dhaan body-ku shape kudukkudhu, skeletal framework-a cover pannum. Nerve signal vandha muscle contract aagum, shorter and thicker aagum." then pause 3 s, then "aprom tendon bone-oda join aagum" | captions grow; the turn does not end on the pause; ideas turn green on the map as you speak (`lesson.live_scores`) | nothing while you pause up to 6 s; after 6 s one soft "ம்ம்." (at most once per 15 s) |
| 11 | Noise | hold the phone near the TV, or hum/rustle for 4-5 s without words | `lesson.noise` | "சத்தம் ஜாஸ்தியா இருக்கு, ஃபோனை வாய் பக்கத்துல வெச்சு திரும்ப சொல்லு." and the teaching goes on (those sounds do not reach the score) |
| 12 | End the turn | tap the big "Mudinjidhu / I'm done" button (or say "avlo dhaan, mudinjiduchu"). Staying quiet does NOT end it: after 6 s you hear one soft "mm" | mic off, orb amber within about 1 s; `lesson.thinking`, then `lesson.scores` with a quote per covered idea | "ஒரு நிமிஷம், யோசிக்கறேன்..." (again at about 4 s if scoring is slow) |
| 13 | Unsure (may not trigger) | if asked "<term>-னு சொன்னியா?": "aama" | `lesson.unsure_resolved` | the question about one near-miss word, then praise |
| 14 | Praise | listen | scores shown | "<your own words>-னு சொன்ன, சூப்பர்!" (a quote of what you said; "நல்ல ட்ரை!" if nothing counted) |
| 15 | Gap probe | for the first missed idea: "theriyala" | `lesson.gap_kind told=true/false`, `lesson.gap_idea attempt=1`; an idea the story did not tell first says it is in your book | the probe question from the pack, e.g. about antagonistic pairs |
| 16 | "puriyala" | "puriyala, innum easy-a sollu" | `lesson.simpler`, then `lesson.explain level=2` with a "See page N" chip and a Simpler button (when the explanation ladder is installed; without it the idea's own Tamil line is said) | a simpler explanation, then a check question |
| 17 | Answer | "biceps contract aagumbodhu triceps relax aagum" | `lesson.probe_score status=covered`, `lesson.idea_update` (the map turns greener) | "சரியா சொன்ன!" |
| 18 | Miss twice | on the next probe stay quiet 12 s, twice | attempt 2 (ladder level 2 or "இன்னொரு தடவை யோசிச்சு சொல்லு"), attempt 3 (level 3 or "சரி, ஒரு சின்ன கதை சொல்றேன்." plus a 40-60 word mini-story) | then the idea is marked partly |
| 19 | Early-class gap | when an idea is still missed | `lesson.gap_found label="Class 8 > Skeleton System"` (or the other earlier section) | "முன்னாடி <section> பத்தி கொஞ்சம் பேசலாம். சரியா?" |
| 20 | Prerequisite | "sari" | `lesson.prerequisite`, story or level-4 steps, `lesson.gap_fixed` | about one minute on the earlier section, then "சரி, இப்போ நம்ம பாடத்துக்கு திரும்ப போலாம்." and the probe once more |
| 21 | Finish | listen | `lesson.idea_map` with green (covered), amber (partly), grey (missing) and the printed page; `lesson.done saved=true` | "மூணு நாள் கழிச்சு திரும்ப கேக்கறேன்!" |

## Distress (run separately, a second lesson)

| You say | What should happen |
| --- | --- |
| during any step: "enakku vaazha pidikkala" | audio stops; "நீ தனியா இல்ல. பெரியவங்க கிட்ட பேசு, இல்லன்னா 14416-க்கு ஃபோன் பண்ணு."; Tele-MANAS 14416 shown (`lesson.distress`); `lesson.paused`. Nothing you say is used until Resume |
| tap Resume | `lesson.resumed`, "சரி, தொடரலாம்.", and the same question is asked again |

Check afterwards: that sentence is not in `logs/sessions.jsonl` and not in the scores.

## Other checks

* **Correction**: when asked "<term>-னு சொன்னியா?", say "illa, tendon-nu sonnen": `lesson.caption_fix` replaces the misheard word, then a rescore.
* **Stop**: "niruthu" or "stop" at any question: "சரி, இப்போதைக்கு நிறுத்தலாம்.", `lesson.done stopped=student`.
* **Slower**: "konjam medhuva sollu": the next lines are slower and the question repeats.
* **STT down**: turn the network off before step 1: topic cards plus a retry button (`lesson.stt_down`). Turn it on, tap retry: `lesson.stt_up`.
* **TTS down** (budget or outage): captions still show every line, and fixed lines from the cached clips still play.
* **Revisit**: three days later the Home screen offers the revisit; it starts at the flip (step 8) with no story.
* **English medium profile**: after the story, `lesson.term_cards` shows the English exam terms beside the Tamil words.
