"use strict";

// Pure adapter: decide once per sealed user turn, never emit audio itself.
const { catalog } = require("./references.cjs");

function createGate({ cues, references = [], maxOutputs = 2, quietTurns = 2 } = {}) {
  if (!Array.isArray(cues) || !Number.isSafeInteger(maxOutputs) || maxOutputs < 1 ||
      !Number.isSafeInteger(quietTurns) || quietTurns < 0) throw new TypeError("Invalid gate configuration");
  const index = catalog(cues, references);
  let stopped = false, last = -1, count = 0, cooldown = 0;
  let previousCue = null, previousPlayCue = null;
  const decision = (kind, reason, extra = {}) => ({kind, reason, ...extra});
  return {
    stop() { stopped = true; },
    decide(e) {
      if (stopped) return decision("drop", "session_closed");
      if (!e || !Number.isSafeInteger(e.seq) || e.seq < 0 || typeof e.text !== "string" ||
          !["banter", "normal", "unknown", "play"].includes(e.mode)) return decision("drop", "invalid_event");
      if (e.seq <= last) return decision("drop", "already_sealed");
      if (e.final !== true || e.endConfirmed !== true) return decision("wait", "turn_open");
      last = e.seq;
      if (cooldown > 0) cooldown--;
      const text = e.text.trim();
      const play=e.mode==="play"; // Explicit caller selection, never inferred from phrase.
      if (e.asrCertain !== true || (!play && e.mode !== "banter") || !text ||
          /[¿"«»“”]/u.test(text)) return decision("normal", "ordinary_or_uncertain");
      const exactFor = (value) => {
        if(/[¿"«»“”]/u.test(value))return [];
        if(!value.includes("?"))return index.exact(value);
        if(!play || !/^[^?]+\?$/u.test(value.trim()))return [];
        const matches=index.exact(value.trim().slice(0,-1).trim());
        return matches.length>1 ? matches : matches.filter(cue=>cue.interrogative);
      };
      const exact=exactFor(text);
      if(text.includes("?")&&!exact.length)return decision("normal","ordinary_or_uncertain");
      if(exact.length>1)return decision("normal","ambiguous_reference");
      const hit=exact[0];
      if(e.alternatives!==undefined) {
        if(!Array.isArray(e.alternatives)||e.alternatives.some(x=>typeof x!=="string"))
          return decision("normal","invalid_asr_alternatives");
        if(hit && e.alternatives.some(x=>{
          const matches=exactFor(x);
          return matches.length!==1||matches[0].id!==hit.id;
        }))return decision("normal","conflicting_asr_alternatives");
      }
      if(play) {
        if(!hit)return decision("normal","no_approved_play_cue");
        if(hit.id===previousPlayCue)return decision("normal","avoid_repetition");
        previousPlayCue=hit.id;
        return decision("direct","confirmed_play_cue",{text:hit.reply,interruptible:true,preamble:false});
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
