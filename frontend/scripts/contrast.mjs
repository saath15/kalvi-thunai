// WCAG 2.1 contrast check of the main text/background pairs in src/index.css.
// AA: 4.5:1 for body text, 3:1 for large text (>= 24 px, or >= 18.66 px bold) and UI graphics.
const hex = (h) => h.replace("#", "").match(/../g).map((x) => parseInt(x, 16) / 255);
const lin = (c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const lum = (h) => {
  const [r, g, b] = hex(h).map(lin);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

// [what, foreground, background, minimum]
const PAIRS = [
  ["body text on surface", "#181d17", "#f7fbf2", 4.5],
  ["body text on white card", "#181d17", "#ffffff", 4.5],
  ["secondary text on surface", "#424940", "#f7fbf2", 4.5],
  ["secondary text on white", "#424940", "#ffffff", 4.5],
  ["secondary text on surface-mid (tabs)", "#424940", "#ebefe6", 4.5],
  ["primary green text on surface", "#2e7d32", "#f7fbf2", 4.5],
  ["primary green text on white", "#2e7d32", "#ffffff", 4.5],
  ["white on primary button", "#ffffff", "#2e7d32", 4.5],
  ["on-primary-container on primary-container", "#002106", "#b9f0b4", 4.5],
  ["on-secondary-container on secondary-container (active nav)", "#101f10", "#d5e8cf", 4.5],
  ["primary on primary-container (active bottom bar)", "#2e7d32", "#b9f0b4", 3.0],
  ["hint chip text on tertiary-container", "#002022", "#bcebef", 4.5],
  ["amber banner text on amber-container", "#4a2800", "#ffe2c2", 4.5],
  ["error text on white", "#ba1a1a", "#ffffff", 4.5],
  ["error text on surface", "#ba1a1a", "#f7fbf2", 4.5],
  ["on-error-container on error-container", "#410002", "#ffdad6", 4.5],
  ["white on destructive button", "#ffffff", "#ba1a1a", 4.5],
  ["snackbar text", "#eff2e9", "#2d322c", 4.5],
  ["outline (text field borders) on white, UI graphic", "#72796f", "#ffffff", 3.0],
  ["white icon on darkest avatar gradient stop", "#ffffff", "#1f6b2b", 3.0],
  ["white icon on lightest avatar gradient stop (sun)", "#ffffff", "#9a6200", 3.0],
];

// the dark theme (src/theme-dark.css)
PAIRS.push(
  ["dark: body text on surface", "#e2e7dc", "#0f140e", 4.5],
  ["dark: body text on card", "#e2e7dc", "#19201a", 4.5],
  ["dark: secondary text on surface", "#c2cabd", "#0f140e", 4.5],
  ["dark: secondary text on card", "#c2cabd", "#19201a", 4.5],
  ["dark: secondary text on surface-mid", "#c2cabd", "#222a20", 4.5],
  ["dark: green text on card", "#93db8d", "#19201a", 4.5],
  ["dark: white on primary button", "#ffffff", "#2e7d32", 4.5],
  ["dark: on-primary-container", "#c3f5bd", "#1d5122", 4.5],
  ["dark: on-secondary-container", "#d8ebd2", "#354a33", 4.5],
  ["dark: on-tertiary-container", "#c6f1f5", "#1d4a4e", 4.5],
  ["dark: amber banner", "#ffdfbb", "#573800", 4.5],
  ["dark: error text on card", "#ffb4ab", "#19201a", 4.5],
  ["dark: on-error-container", "#ffdad6", "#7a1210", 4.5],
  ["dark: white on destructive button", "#ffffff", "#b3261e", 4.5],
  ["dark: field borders on card, UI graphic", "#8d9589", "#19201a", 3.0],
  ["dark: chart labels on card", "#b3bcae", "#19201a", 4.5],
);

let fail = 0;
for (const [what, fg, bg, min] of PAIRS) {
  const r = ratio(fg, bg);
  const pass = r >= min;
  if (!pass) fail++;
  console.log(`${pass ? "PASS" : "FAIL"}  ${r.toFixed(2).padStart(5)}:1  (needs ${min}:1)  ${what}  ${fg} on ${bg}`);
}
console.log(fail ? `${fail} pair(s) below AA` : `all ${PAIRS.length} pairs meet WCAG AA`);
process.exit(fail ? 1 : 0);
