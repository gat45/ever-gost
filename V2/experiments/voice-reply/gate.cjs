"use strict";

// Pure adapter: decide once per sealed user turn, never emit audio itself.
const { catalog } = require("./references.cjs");

function createGate({ cues, references = [], maxOutputs = 2, quietTurns = 2 } = {}) {
  if (!Array.isArray(cues) || !Number.isSafeInteger(maxOutputs) || maxOutputs < 1 ||
      !Number.isSafeInteger(quietTurns) || quietTurns < 0) throw new TypeError("Invalid gate configuration");
  const index = catalog(cues, references);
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
      const text = e.text.trim();
      if (e.asrCertain !== true || e.mode !== "banter" || !text ||
          /[?¿"«»“”]/u.test(e.text)) return decision("normal", "ordinary_or_uncertain");
      const exact=index.exact(text);
      if(exact.length>1)return decision("normal","ambiguous_reference");
      const hit=exact[0];
      if(e.alternatives!==undefined) {
        if(!Array.isArray(e.alternatives)||e.alternatives.some(x=>typeof x!=="string"))
          return decision("normal","invalid_asr_alternatives");
        if(hit && e.alternatives.some(x=>{
          const matches=index.exact(x);
          return matches.length!==1||matches[0].id!==hit.id;
        }))return decision("normal","conflicting_asr_alternatives");
      }
      if (hit && cooldown === 0 && count < maxOutputs && hit.id !== previousCue) {
        count++; previousCue = hit.id; cooldown = quietTurns + 1;
        return decision("direct", "exact_cue", { text: hit.reply, interruptible: true, preamble: false });
      }
      if (hit || cooldown || count >= maxOutputs) return decision("normal", "avoid_repetition");
      count++; cooldown = quietTurns + 1;
      return decision("improvise", "new_banter", { maxSentences: 1, interruptible: true, preamble: false, references: index.identify(text), suggestions: index.suggest(text) });
    }
  };
}
module.exports = { createGate };
