"use strict";

const fold = (s) => s.normalize("NFC").toLocaleLowerCase("fr")
  .trim().replace(/[.!…]+$/u, "").trim().replace(/\s+/gu, " ");
const signal = (s) => fold(s).normalize("NFD").replace(/\p{M}/gu,"").replace(/[^a-z0-9]+/gu," ").trim();
const grams = (s) => new Set(Array.from({length:Math.max(s.length-2,0)},(_,i)=>s.slice(i,i+3)));
function similarity(a,b) {
  const x=grams(a),y=grams(b);
  if (!x.size || !y.size) return 0;
  let n=0; for (const g of x) if(y.has(g))n++;
  return 2*n/(x.size+y.size);
}
function catalog(cues, references = []) {
  if(!Array.isArray(cues)||!Array.isArray(references))throw new TypeError("Invalid catalog");
  const map=new Map(), docs=[], ids=new Set(), known=new Map(), metadata=new Map();
  for(const cue of cues) {
    const {id,input,reply,aliases=[],source,interrogative=false}=cue;
    if(typeof id!=="string"||!id||ids.has(id)||typeof input!=="string"||
       typeof reply!=="string"||!reply.trim()||!Array.isArray(aliases)||
       (source!==undefined&&(typeof source!=="string"||!/^https:\/\/[^/\s]+\//u.test(source)))||
       typeof interrogative!=="boolean"||((aliases.length||interrogative)&&source===undefined))throw new TypeError("Invalid cue");
    ids.add(id);
    const entry={id,reply:reply.trim(),source,interrogative};
    for(const text of new Set([input,...aliases])) {
      if(typeof text!=="string"||!fold(text)||/[?¿"«»“”]/u.test(text))throw new TypeError("Invalid cue text");
      const key=fold(text);
      if(!map.has(key))map.set(key,new Map());
      map.get(key).set(id,entry);
      docs.push({id,key:signal(text)});
    }
  }
  for(const item of references) {
    const {id,title,terms,source}=item;
    if(typeof id!=="string"||!id||metadata.has(id)||typeof title!=="string"||!title.trim()||
       typeof source!=="string"||!/^https:\/\/[^/\s]+\//u.test(source)||
       !Array.isArray(terms)||!terms.length)throw new TypeError("Invalid cultural index");
    metadata.set(id,{title,source});
    for(const term of terms) {
      if(typeof term!=="string"||!fold(term))throw new TypeError("Invalid cultural term");
      const key=signal(term);
      if(!known.has(key))known.set(key,new Set());
      known.get(key).add(id); docs.push({id,key});
    }
  }
  return {
    identify(s) {
      return [...(known.get(signal(s))??[])].map(id=>({id,...metadata.get(id)}));
    },
    exact(s) { return [...(map.get(fold(s))?.values()??[])]; },
    suggest(s) {
      const key=signal(s);
      // A short/common phrase must not silently become a cultural reference.
      if(key.length<12 || key.split(" ").length<3)return [];
      const best=new Map();
      for(const row of docs)best.set(row.id,Math.max(best.get(row.id)??0,similarity(key,row.key)));
      return [...best].filter(([,score])=>score>=0.58)
        .sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],"fr")).slice(0,3)
        .map(([id,score])=>({id,score,...metadata.get(id)}));
    }
  };
}
module.exports={catalog};
