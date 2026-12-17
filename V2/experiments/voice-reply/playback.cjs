"use strict";

// Playback tickets for an adapter. Invalidating a ticket is not itself a speaker API.
function createPlaybackGuard() {
  let seq=-1, pending=null;
  return {
    prepare(turn,decision) {
      if(!Number.isSafeInteger(turn)||turn<0||turn<=seq)return null;
      seq=turn; pending=null;
      if(decision?.kind!=="direct" || decision.interruptible!==true)return null;
      pending=Object.freeze({turn,text:decision.text});
      return pending;
    },
    interrupt() { pending=null; },
    consume(ticket) {
      if(!pending || pending!==ticket)return null;
      pending=null;
      return ticket.text;
    }
  };
}
module.exports={createPlaybackGuard};
