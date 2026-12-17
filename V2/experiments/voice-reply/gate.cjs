"use strict";

// Pure adapter: decide once per sealed user turn, never emit audio itself.
const fold = (s) => s.normalize("NFC").toLocaleLowerCase("fr")
  .trim().replace(/[.!…]+$/u, "").trim().replace(/\s+/gu, " ");

function createGate({ cues, maxOutputs = 2, quietTurns = 2 } = {}) {
  if (!Array.isArray(cues) || !Number.isSafeInteger(maxOutputs) || maxOutputs < 1 ||
      !Number.isSafeInteger(quietTurns) || quietTurns < 0) throw new TypeError("Invalid gate configuration");
  const map = new Map();
  for (const { id, input, reply } of cues) {
    if (typeof id !== "string" || !id || typeof input !== "string" || !fold(input) ||
        typeof reply !== "string" || !reply.trim() || map.has(fold(input))) throw new TypeError("Invalid cue");
    map.set(fold(input), {id, reply: reply.trim()});
  }
  let stopped = false, last = -1, count = 0, cooldown = 0;
  let previousCue = null;
  const decision = (kind, reason, extra = {}) => ({kind, reason, ...extra});
  return {
    stop() { stopped = true; },
    decide(e) {
      if (stopped) return decision("drop", "session_closed");
      if (!e || !Number.isSafeInteger(e.seq) || e.seq < 0 || typeof e.text !== "string" ||
          !["banter", "normal", "unknown"].includes(e.mode)) return decision("drop", "invalid_event");
      if (e.seq <= last) return decision("drop", "already_sealed");
      if (e.final !== true || e.endConfirmed !== true) return decision("wait", "turn_open");
      last = e.seq;
      if (cooldown > 0) cooldown--;
      const text = fold(e.text);
      if (e.asrCertain !== true || e.mode !== "banter" || !text ||
          /[?¿"«»“”]/u.test(e.text)) return decision("normal", "ordinary_or_uncertain");
      const hit = map.get(text);
      if (hit && cooldown === 0 && count < maxOutputs && hit.id !== previousCue) {
        count++; previousCue = hit.id; cooldown = quietTurns + 1;
        return decision("direct", "exact_cue", { text: hit.reply, interruptible: true, preamble: false });
      }
      if (hit || cooldown || count >= maxOutputs) return decision("normal", "avoid_repetition");
      count++; cooldown = quietTurns + 1;
      return decision("improvise", "new_banter", { maxSentences: 1, interruptible: true, preamble: false });
    }
  };
}
module.exports = { createGate };
