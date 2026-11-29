# Practice API: book exercises and "Quiz me"

All need a signed-in student (401 otherwise) and only ever show the student's own class or a
lower one (403 `class_not_allowed` for a higher class). Only `POST /api/exercises/check` calls a
language model.

## GET /api/exercises

The end-of-unit exercises as printed in the textbook (parsed offline into `data/exercises/`, which
is built locally and never committed). Query: `class` (optional, own or lower), `medium`
(`en`|`ta`, default from the profile), `unit`, `part` (number or kind), `q`.

When `data/exercises` is absent every call answers `200 {"available": false, "reason": "..."}`.

**No unit**: the units that have exercises.

```json
{"available": true, "class": 8, "medium": "en",
 "units": [{"unit_no": 1, "parts": 9, "questions": 41, "pages": [9, 10]}],
 "practised_today": [{"topic_id": "c8-1.2", "idea_id": "c8-1.2-i1", "text": "...", "status": "missing"}]}
```

`practised_today`: the ideas this student met in exercises today (Indian time), newest first,
with the last status (`covered`, `partly`, `missing`).

**`?unit=1`**: that unit's parts.

```json
{"available": true, "class": 8, "medium": "en", "unit_no": 1,
 "parts": [{"part_no": 1, "title": "Choose the best answer.", "kind": "mcq", "questions": 6}]}
```

`kind`: `mcq`, `fill`, `true_false`, `match`, `assertion`, `answer`.

**`?unit=1&part=1`**: one part's questions.

```json
{"available": true, "class": 8, "medium": "en", "unit_no": 1, "part_no": 1,
 "title": "Choose the best answer.", "kind": "mcq", "options": [],
 "questions": [{"q_no": 1, "question": "Which one the following systems of unit is the British System of unit?",
                "options": ["CGS", "MKS", "FPS", "SI"], "page": 9}]}
```

`options` on the part is shared by every question (assertion parts); a question's own `options`
is empty when it has none. A unit or part that does not exist answers `404 no_exercise`.

**`?unit=1&part=1&q=2`** (or any subset with `q`, or `page`): one question, through
`find_exercise`.

```json
{"available": true, "found": true,
 "match": {"book_id": "c08-sci-en", "class": 8, "term": null, "unit_no": 1, "part_no": 1,
           "part_title": "Choose the best answer.", "kind": "mcq", "q_no": 2,
           "question": "...", "options": ["...", "...", "...", "..."], "page": 9},
 "grounding": [{"topic_id": "c8-1.2", "title_en": "...", "page": 2,
                "ideas": [{"en": "...", "evidence": "...", "page": 2}]}],
 "teach_back_offer_s": 10}
```

Several fit: `{"available": true, "found": false, "ambiguous": true, "clarify": "Which lesson (unit)? ...",
"candidates": [match, ...]}`. None fits: `{"available": true, "found": false, "reason": "...",
"nearest": [match, ...]}`.

The books print no answer key for their exercises, so this API never says which option is right.

## POST /api/exercises/check

Practice with a friend, not an exam. Body:

```json
{"unit_no": 1, "part_no": 1, "q_no": 1, "answer": "b", "try_no": 1, "asked_help": false}
```

`answer`: an option letter (`a`-`d`, `(b)`, or the Tamil letters அ-ஈ), the option's own words, or
free text (fill-in, short and long answers), at most 500 characters; empty when the student only
asked for help. `try_no` 1 or 2 (the page keeps the count). `asked_help`: the student has asked
for help on this question.

Same-origin, signed in, own class (the question is looked up in the student's own book), and the
`ai_guard` limits of the other paid routes (20 a minute, the shared daily cap: 429 `rate_limited`
or `daily_limit`). An unknown question answers `404 no_exercise`.

How it is judged: the books have no answer key, so the language model judges the MEANING of the
answer (never grammar or language mix) against the book's own text only: the packs' key ideas
for this exercise with their evidence quotes, and the unit text of the sections that teach it.
The student's words go in a DATA fence; the reply is one JSON object, validated field by field.
A verdict is kept only when the model quotes a phrase that is really in those sources (and, for
an MCQ, agrees with itself about which option is right); otherwise the verdict is `unsure` and
the student gets the explanation without one. Every shown line is cleaned and passes the leak
guard. Nothing is cached.

```json
{"verdict": "wrong", "kind": "judged", "celebrate_line": "", "kind_line": "Paravaillai, kitta vandhutta! ...",
 "why": "", "hint": "British kadaila length-a edhula alappaanga-nu yosi.", "explanation": "",
 "retry": true, "teach_back_prompt": "", "figure": [], "page": 2, "language": "tanglish",
 "idea": {"topic_id": "c8-1.2", "idea_id": "c8-1.2-i1", "text": "..."},
 "recorded": {"status": "missing", "mastery": 0.1},
 "practised_today": [{"topic_id": "c8-1.2", "idea_id": "c8-1.2-i1", "text": "...", "status": "missing"}]}
```

| case | lines | `retry` | recorded |
| --- | --- | --- | --- |
| right, first try | `celebrate_line` ("Semma!"), `why` (one line, from the book, with `page`) | false | `covered` |
| right after help (`asked_help`) | the same plus `explanation` and `teach_back_prompt` | false | `partly` |
| right on try 2 | `celebrate_line`, `why` | false | `partly` |
| wrong, try 1 | `kind_line`, `hint` from the book page (never the answer) | true | `missing` |
| wrong, try 2 (or after help) | `kind_line`, `why`, `explanation` (with an everyday example), `teach_back_prompt` | false | `missing` |
| help, no answer, try 1 | `kind` `help`, `kind_line`, `hint` | true | nothing |
| help, no answer, try 2 | `kind` `help`, `explanation`, `teach_back_prompt` | false | `missing` |
| the book gives no basis | `verdict` `unsure`, `kind_line` ("I can't be sure from the book; here is how I would think"), `explanation` | false | nothing |

A hint that names the right option, its letter or the answer's key words is replaced by a
pointer to the book page ("Read the part about ... on page 2 again"). `figure` lists the book's
own figures for that page (`[{url, page}]`, from `GET /api/figures/...`) when they are built on
this server and an explanation is shown. Lines are in the student's talk language: Tanglish in
Latin letters by default, Tamil script only when they chose Tamil, or English.

Progress: each judged try is stored as an idea result in an `exercise` session for that topic
(reused for 30 minutes), so wrong tries lower the idea's mastery (it then shows under "needs
practice" in `GET /api/progress/charts`) and a miss schedules the topic's 3/7/21-day revisits,
which Revise (`GET /api/quiz`) picks up.

A doubt about an exercise needs no route of its own: the page sends `POST /api/explain` with
`"exercise": {"unit_no", "part_no", "q_no"}`, and the card is built from that exercise's own row
and book text, never from a search on its stem (docs/api-explain.md).

The page (frontend/src/screens/Exercises.tsx) works fully by hand: a tap only highlights an option
card, "Check answer" sends it; Hint, Try again, Explain, Next, Skip and "Ask Thunai about this" are
buttons. Saying "b", "second one" or an option's words selects it and still waits for "check".
Quiet mode (remembered per student on the device) keeps Thunai's voice off on this page. While a
question is shown the page reports it with `setScreenDetail` (frontend/src/state/screen.tsx), so
the voice can talk about that very question.

## GET /api/quiz?count=5

`count` 1 to 10 (default 5). Questions come from the student's weakest ideas, then topics with a
due revisit, then recently studied topics, then the first topics of their class. Every question
is built from pack content only, so the right answer is right by construction:

| type | asks | right answer | other options |
| --- | --- | --- | --- |
| `term_idea` | which statement is about the term T? | the key idea whose own `terms` list T | key ideas of the same chapter that do not mention T |
| `topic_idea` | which statement is from the lesson L? | a key idea of L | key ideas of other lessons of the same chapter |
| `term_tamil` | what is the English term T in Tamil? | the pack's Tamil word for T | Tamil words of other terms of the same chapter |

Exercise MCQs are never used: the books do not mark their answers, and the app never guesses one.

```json
{"count": 5, "source": "weak",
 "questions": [{"id": "ti.c8-1.2.c8-1.2-i1.0.k3h2", "type": "term_idea",
                "topic_id": "c8-1.2", "topic_title_en": "International System of Units",
                "topic_title_ta": "...", "page": 2,
                "prompt_en": "Which of these is about \"Base Quantities\"?",
                "prompt_ta": "\"Base Quantities\" பத்தி எது சொல்லுது?",
                "options": [{"id": "a", "text_en": "...", "text_ta": "..."},
                            {"id": "b", "text_en": "...", "text_ta": "..."}]}]}
```

`source`: `weak`, `revisit`, `recent` or `first` (where the first question came from). There may
be fewer questions than asked when the packs do not have enough distinct options. The `id` is
opaque; send it back as it is. Options hold 3 or 4 entries, in a shuffled order.

## POST /api/quiz/answer

Body: `{"question_id": "<id from GET /api/quiz>", "choice": "a"}`.

```json
{"correct": false, "correct_option": "c", "idea_id": "c8-1.2-i1", "topic_id": "c8-1.2",
 "explanation_en": "<the key idea in English>", "explanation_ta": "<the key idea in Tamil>",
 "page": 2, "mastery": 0.1, "revisit_scheduled": true}
```

The server rebuilds the question from the id and the packs (nothing is trusted from the browser
but the choice). Progress: the idea is recorded as `covered` when right and `missing` when wrong
(the gentle mastery rules apply), in a `revision` session for that topic (reused for 30 minutes).
A wrong answer schedules the 3/7/21-day revisits for the topic when none is pending; a right
answer on a topic with a due revisit completes it. A bad id answers `400 bad_question`, a choice
that is not one of the options `400 bad_choice`.
