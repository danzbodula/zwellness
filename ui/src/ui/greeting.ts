// Greetings as Z Studio writes them: picked from the part of the day's lines, and kept for that part of the day so it
// doesn't change under her. "Named" lines always take ", Kathy" after them (never a bare "Evening"); the others stand
// alone and carry the touch of the practice. About 7 in 10 greetings use the name; with no name in the settings, only
// the standalone lines show.

const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

type Part = "morning" | "day" | "evening" | "late";
const GREETINGS: Record<Part, { named: string[]; plain: string[] }> = {
  morning: { named: ["Good morning", "Morning", "Happy {day}", "Rise and shine"],
             plain: ["Tea first, then the day", "Fresh pages, fresh start"] },
  day: { named: ["Happy {day}", "Good afternoon", "Welcome back", "Hello"],
         plain: ["Roots, leaves and good questions", "Your library is ready"] },
  evening: { named: ["Good evening", "Evening", "Happy {day}", "Welcome back"],
             plain: ["The kettle's still warm", "A quiet hour for reading"] },
  late: { named: ["Working late", "Burning the midnight oil", "Still at it"],
          plain: ["A good night for a long read", "Rest is medicine too"] },
};
// The chat's afternoon asks what she's looking into, as Z Studio's chat asks what you're making.
const CHAT_DAY_PLAIN = ["What are we looking into today?", "Ready when you are"];

/** "Good morning, Kathy", "Happy Tuesday, Kathy", "Tea first, then the day". */
export function greeting(name: string | undefined, now = new Date(), chat = false): string {
  const h = now.getHours();
  const part: Part = h >= 5 && h < 11 ? "morning" : h >= 11 && h < 17 ? "day" : h >= 17 && h < 22 ? "evening" : "late";
  const pool = chat && part === "day" ? { ...GREETINGS.day, plain: CHAT_DAY_PLAIN } : GREETINGS[part];
  const who = name?.trim();
  // one stable number for today's part of the day
  let seed = 0;
  for (const c of `${now.toDateString()} ${part}`) seed = (seed * 31 + c.charCodeAt(0)) >>> 0;
  const plain = seed % 10 < 3; // 3 in 10 go without the name
  const list = who && !plain ? pool.named : pool.plain;
  const pick = list[(seed >>> 4) % list.length];
  const line = pick.replace("{day}", DAYS[now.getDay()]);
  return who && pool.named.includes(pick) ? `${line}, ${who}` : line;
}
