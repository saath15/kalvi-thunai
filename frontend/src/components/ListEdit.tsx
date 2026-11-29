// Editing the student's lists: one form for a to-do or a test date, and delete with Undo.
import { useState, type FormEvent } from "react";
import { Save, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { describeError } from "@/lib/api";
import { dataChanged } from "@/lib/dataBus";
import { pagesApi, type Note, type Todo } from "@/lib/pages";

export const SUBJECT_NAMES: Record<string, string> = { science: "Science", maths: "Maths", social: "Social Science", english: "English", tamil: "Tamil" };
const field = "h-11 min-w-0 rounded-full border-[1.5px] border-outline bg-white px-3 outline-none focus:border-primary";

export function SubjectSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <select className={field} aria-label="Subject" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">No subject</option>
      {Object.entries(SUBJECT_NAMES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  );
}

export function TodoEditor({ todo, onDone }: { todo: Todo; onDone: () => void }) {
  const [title, setTitle] = useState(todo.title);
  const [due, setDue] = useState(todo.due ?? "");
  const [subject, setSubject] = useState(todo.subject ?? "");
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    try {
      await pagesApi.updateTodo(todo.id, { title: title.trim(), subject, ...(due ? { due } : {}) });
      dataChanged();
      onDone();
    } catch (err) {
      toast.error(describeError(err).en);
    }
  };
  return (
    <li className="rounded-[16px] border-[1.5px] border-primary bg-white p-2">
      <form onSubmit={save} aria-label="Edit to-do" className="flex flex-wrap gap-2">
        <input className={`${field} flex-1 basis-48`} aria-label="Title" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} autoFocus />
        <SubjectSelect value={subject} onChange={setSubject} />
        <input type="date" className={field} aria-label="Due date" value={due} required={todo.kind === "exam"} onChange={(e) => setDue(e.target.value)} />
        <Button type="submit" disabled={!title.trim()}><Save />Save</Button>
        <Button type="button" variant="ghost" onClick={onDone}><X />Cancel</Button>
      </form>
    </li>
  );
}

/** Delete now, with an Undo that puts it back. */
export async function removeWithUndo(label: string, remove: () => Promise<unknown>, restore: () => Promise<unknown>) {
  const after = (work: Promise<unknown>) => work.then(dataChanged).catch((err) => toast.error(describeError(err).en));
  try {
    await remove();
  } catch (err) {
    return void toast.error(describeError(err).en);
  }
  dataChanged();
  toast(label, { duration: 8000, action: { label: "Undo", onClick: () => void after(restore()) } });
}

export const removeTodo = (t: Todo) =>
  removeWithUndo(`Removed "${t.title}"`, () => pagesApi.deleteTodo(t.id), async () => {
    const back = await pagesApi.addTodo({ kind: t.kind, title: t.title, due: t.due, time: t.time, topic_id: t.topic_id, subject: t.subject || null });
    if (t.done) await pagesApi.updateTodo(back.id, { done: true });
  });

export const removeNote = (n: Note) =>
  removeWithUndo(`Removed "${n.title}"`, () => pagesApi.deleteNote(n.id), () =>
    pagesApi.addNote({ title: n.title, card: n.card ?? null, text: n.text ?? null, topic_id: n.topic_id, page: n.page, source: n.source ?? "own" }));

export function NoteEditor({ note, onDone }: { note: Note; onDone: () => void }) {
  const [title, setTitle] = useState(note.title);
  const [text, setText] = useState(note.text ?? "");
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim() || (!text.trim() && !note.card)) return;
    try {
      await pagesApi.updateNote(note.id, { title: title.trim(), ...(text.trim() || note.card ? { text: text.trim() } : {}) });
      dataChanged();
      onDone();
    } catch (err) {
      toast.error(describeError(err).en);
    }
  };
  return (
    <form onSubmit={save} aria-label="Edit note" className="flex flex-col gap-2 rounded-[20px] border-[1.5px] border-primary bg-white p-3">
      <input className={field} aria-label="Title" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} autoFocus />
      <textarea className="ta min-h-24 rounded-2xl border-[1.5px] border-outline bg-white px-3 py-2 outline-none focus:border-primary" aria-label="Note text" maxLength={2000} placeholder={note.card ? "Your own words on this answer" : "The note"} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex gap-2">
        <Button type="submit" disabled={!title.trim() || (!text.trim() && !note.card)}><Save />Save</Button>
        <Button type="button" variant="ghost" onClick={onDone}><X />Cancel</Button>
      </div>
    </form>
  );
}
