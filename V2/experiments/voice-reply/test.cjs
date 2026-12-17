"use strict";
const { createGate } = require("./gate.cjs");
const cues = [{ id:"moon", input:"Parade sur la lune", reply:"En chaussettes, règlement oblige." },
              { id:"toast", input:"Le grille-pain démissionne", reply:"Il part sans préchauffer." }];
const fresh = (o={}) => createGate({cues,...o});
const event = (o={}) => ({seq:0,text:"Parade sur la lune !",mode:"banter",
                         final:true,endConfirmed:true,asrCertain:true,...o});
function eq(x,y) { if (x!==y) throw Error(JSON.stringify({actual:x,expected:y})); }
const tests = [
["exact","direct",()=>fresh().decide(event()).kind],
["no filler",false,()=>fresh().decide(event()).preamble],
["partial","wait",()=>fresh().decide(event({final:false})).kind],
["not end","wait",()=>fresh().decide(event({endConfirmed:false})).kind],
["final after partial","direct",()=>{const g=fresh();g.decide(event({final:false}));return g.decide(event()).kind;}],
["question","normal",()=>fresh().decide(event({text:"Parade sur la lune ?"})).kind],
["quoted cue","normal",()=>fresh().decide(event({text:"« Parade sur la lune »"})).kind],
["uncertain text","normal",()=>fresh().decide(event({asrCertain:false})).kind],
["serious mode","normal",()=>fresh().decide(event({mode:"normal"})).kind],
["unknown mode","normal",()=>fresh().decide(event({mode:"unknown"})).kind],
["duplicate","drop",()=>{const g=fresh();g.decide(event());return g.decide(event()).kind;}],
["late old event","drop",()=>{const g=fresh();g.decide(event({seq:2}));return g.decide(event({seq:1})).kind;}],
["interruption closes gate","drop",()=>{const g=fresh();g.stop();return g.decide(event()).kind;}],
["wrong seq","drop",()=>fresh().decide(event({seq:-1})).kind],
["novel banter","improvise",()=>fresh().decide(event({text:"La Lune est en grève"})).kind],
["one sentence",1,()=>fresh().decide(event({text:"La Lune est en grève"})).maxSentences],
["no repeat","normal",()=>{const g=fresh({quietTurns:0});g.decide(event());return g.decide(event({seq:1})).kind;}],
["cooldown","normal",()=>{const g=fresh();g.decide(event());return g.decide(event({seq:1,text:cues[1].input})).kind;}],
["cap","normal",()=>{const g=fresh({maxOutputs:1,quietTurns:0});g.decide(event());return g.decide(event({seq:1,text:cues[1].input})).kind;}],
["no substring","improvise",()=>fresh().decide(event({text:"Parade sur la lune est un titre"})).kind],
["normal turn stays normal","normal",()=>fresh().decide(event({text:"Parade sur la lune est un titre",mode:"normal"})).kind],
["none after confirmation missing","normal",()=>fresh().decide(event({asrCertain:null})).kind],
["new session independent","direct",()=>{const g=fresh();g.stop();return fresh().decide(event()).kind;}]
];
for(const [title,expected,fn] of tests){eq(fn(),expected);console.log("PASS",title);}
console.log(tests.length + "/" + tests.length);
