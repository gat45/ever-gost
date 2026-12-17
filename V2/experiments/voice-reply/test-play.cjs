"use strict";
const {createGate}=require("./gate.cjs");
const {createPlaybackGuard}=require("./playback.cjs");
const source="https://example.org/fiction/fake";
const cues=[{id:"a",source,input:"Le métronome est en grève",reply:"Il a posé ses temps."},
{id:"b",source,input:"Le grille-pain démissionne",reply:"Il part sans préchauffer."},
{id:"c",source,input:"Ça roule au musée",interrogative:true,reply:"Sur roulettes homologuées."}];
const ev=(i=0,n=i,more={})=>({seq:n,text:cues[i].input,mode:"play",final:true,endConfirmed:true,asrCertain:true,...more});
const mk=(opts={})=>createGate({cues,...opts});
function eq(x,y){if(x!==y)throw Error(JSON.stringify({x,y}));}
const tests=[
["trois perches distinctes à la suite",()=>{const g=mk();eq([0,1,2].map(i=>g.decide(ev(i)).kind).join(","),"direct,direct,direct");}],
["ancien mode calme inchangé",()=>{const g=mk();eq([0,1,2].map(i=>g.decide(ev(i,i,{mode:"banter"})).kind).join(","),"direct,normal,normal");}],
["ancien plafond même sans délai",()=>{const g=mk({quietTurns:0});eq([0,1,2].map(i=>g.decide(ev(i,i,{mode:"banter"})).kind).join(","),"direct,direct,normal");}],
["perche interrogative approuvée",()=>eq(mk().decide(ev(2,0,{text:cues[2].input+" ?"})).kind,"direct")],
["interrogation non approuvée",()=>eq(mk().decide(ev(1,0,{text:cues[1].input+" ?"})).kind,"normal")],
["interrogation ne masque pas une collision",()=>{const g=mk({cues:[...cues,{id:"d",input:cues[2].input,reply:"Autre œuvre."}]});eq(g.decide(ev(2,0,{text:cues[2].input+" ?"})).reason,"ambiguous_reference");}],
["interrogation hors jeu",()=>eq(mk().decide(ev(2,0,{mode:"normal",text:cues[2].input+" ?"})).kind,"normal")],
["citation dans une vraie question",()=>eq(mk().decide(ev(2,0,{text:"Qui dit « Ça roule au musée » ?"})).kind,"normal")],
["ASR contradictoire malgré le jeu",()=>eq(mk().decide(ev(2,0,{text:cues[2].input+" ?",alternatives:[cues[0].input]})).kind,"normal")],
["ASR concordante avec ponctuation différente",()=>eq(mk().decide(ev(2,0,{text:cues[2].input+" ?",alternatives:[cues[2].input]})).kind,"direct")],
["tour incomplet",()=>eq(mk().decide(ev(0,0,{endConfirmed:false})).kind,"wait")],
["événement rejoué",()=>{const g=mk();g.decide(ev());eq(g.decide(ev()).kind,"drop");}],
["jeu explicite ne répète pas la même perche",()=>{const g=mk();g.decide(ev());eq(g.decide(ev(0,1)).kind,"normal");}],
["pas de réplique inventée pour référence inconnue",()=>eq(mk().decide(ev(0,0,{text:"Volcan au bureau"})).kind,"normal")],
["vraie question après jeu",()=>{const g=mk();g.decide(ev());eq(g.decide(ev(1,1,{text:"Peux-tu ouvrir le dossier ?",mode:"normal"})).kind,"normal");}],
["ancien sujet ignoré, aucun préambule",()=>{const r=mk().decide(ev(0,0,{priorTask:"Audit d’un serveur de démonstration"}));eq(r.text,cues[0].reply);eq(r.preamble,false);}],
["audio obsolète refusé, tour suivant intact",()=>{const a=createPlaybackGuard(),g=mk(),t=a.prepare(0,g.decide(ev()));a.interrupt();eq(a.consume(t),null);const t2=a.prepare(1,g.decide(ev(1)));eq(a.consume(t2),cues[1].reply);eq(a.consume(t2),null);}],
["tour plus récent invalide l’audio en attente",()=>{const a=createPlaybackGuard(),g=mk(),t=a.prepare(0,g.decide(ev()));a.prepare(1,{kind:"normal"});eq(a.consume(t),null);eq(a.prepare(0,g.decide(ev())),null);}]
];
for(const [name,fn] of tests){fn();console.log("PASS",name);}
console.log(tests.length+"/"+tests.length);
