import { Bird, Cat, Dog, Fish, Flower2, Leaf, Rabbit, Rocket, Squirrel, Star, Sun, Turtle, type LucideIcon } from "lucide-react";

export interface AvatarDef {
  id: string;
  icon: LucideIcon;
  label: string;
  gradient: string;
}

// Greens and teals only, dark enough for white icons (AA for large graphics).
export const AVATARS: AvatarDef[] = [
  { id: "leaf", icon: Leaf, label: "Leaf", gradient: "linear-gradient(140deg,#56b356,#1f6b2b)" },
  { id: "parrot", icon: Bird, label: "Parrot", gradient: "linear-gradient(140deg,#6fc7b3,#2e7d6b)" },
  { id: "cat", icon: Cat, label: "Cat", gradient: "linear-gradient(140deg,#9bd37a,#3f8a2a)" },
  { id: "dog", icon: Dog, label: "Dog", gradient: "linear-gradient(140deg,#7cc4a0,#386569)" },
  { id: "fish", icon: Fish, label: "Fish", gradient: "linear-gradient(140deg,#5fb8c4,#1f6670)" },
  { id: "rabbit", icon: Rabbit, label: "Rabbit", gradient: "linear-gradient(140deg,#8bd18a,#2e7d32)" },
  { id: "squirrel", icon: Squirrel, label: "Squirrel", gradient: "linear-gradient(140deg,#b3d36a,#5b7f1c)" },
  { id: "turtle", icon: Turtle, label: "Turtle", gradient: "linear-gradient(140deg,#62c08f,#1e6b45)" },
  { id: "flower", icon: Flower2, label: "Flower", gradient: "linear-gradient(140deg,#7fd27b,#2a7a3a)" },
  { id: "sun", icon: Sun, label: "Sun", gradient: "linear-gradient(140deg,#e2b34a,#9a6200)" },
  { id: "star", icon: Star, label: "Star", gradient: "linear-gradient(140deg,#6cb7a0,#2b6b5a)" },
  { id: "rocket", icon: Rocket, label: "Rocket", gradient: "linear-gradient(140deg,#5aa9a0,#24585a)" },
];

export const AVATAR_IDS = AVATARS.map((a) => a.id);

export const avatarById = (id: string | null | undefined): AvatarDef | null => AVATARS.find((a) => a.id === id) ?? null;
