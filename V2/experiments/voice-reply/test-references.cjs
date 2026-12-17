"use strict";
const {createGate}=require("./gate.cjs");
const {catalog}=require("./references.cjs");
const {createPublicGate}=require("./public-preset.cjs");
const source="https://example.org/fiction/fake";
const cues=[{id:"a",source,input:"Le robot repeint la lune",aliases:["Le robot repeint l'alune"],reply:"Deux couches alors."},{id:"b",source,input:"Le pilote freine la fusée",aliases:["Le pilote freine la fusee"],reply:"Tu m'en diras tant."}];
const gate=()=>createGate({cues});
const e=(t,o={})=>({seq:0,text:t,final:true,endConfirmed:true,mode:"banter",asrCertain:true,...o});
const alias=cues[0].aliases[0], exact=cues[0].input;
function eq(x,y){if(x!==y)throw Error(JSON.stringify({x,y}));}
const tests=[
["alias validé",()=>eq(gate().decide(e(alias)).kind,"direct")],
["alias douteux",()=>eq(gate().decide(e(alias,{asrCertain:false})).kind,"normal")],
["source exigée pour un alias",()=>{let yes=false;try{catalog([{...cues[0],source:undefined}]);}catch{yes=true;}eq(yes,true);}],
["source non HTTPS rejetée",()=>{let yes=false;try{catalog([{...cues[0],source:"http://example.org/x"}]);}catch{yes=true;}eq(yes,true);}],
["collision entre références",()=>eq(createGate({cues:[cues[0],{...cues[1],aliases:[alias]}]}).decide(e(alias)).reason,"ambiguous_reference")],
["ASR alternatives concordantes",()=>eq(gate().decide(e(exact,{alternatives:[alias]})).kind,"direct")],
["ASR alternatives contradictoires",()=>eq(gate().decide(e(exact,{alternatives:[cues[1].input]})).reason,"conflicting_asr_alternatives")],
["ASR alternative inconnue",()=>eq(gate().decide(e(exact,{alternatives:["Le robot répare la luge"]})).kind,"normal")],
["ASR invalides",()=>eq(gate().decide(e(exact,{alternatives:["ok",null]})).reason,"invalid_asr_alternatives")],
["faute non cataloguée en suggestion seulement",()=>{const d=gate().decide(e("Le robott repeint la lune"));eq(d.kind,"improvise");eq(d.suggestions[0].id,"a");eq(d.text,undefined);}],
["phrase trop courte sans suggestion",()=>eq(catalog(cues).suggest("la lune").length,0)],
["citation en question hors humour",()=>eq(gate().decide(e("Le robot repeint la lune ?",{mode:"normal"})).kind,"normal")],
["mode normal même pour un alias",()=>eq(gate().decide(e(alias,{mode:"normal"})).kind,"normal")],
["titre public identifié sans réponse imposée",()=>{const d=createPublicGate().decide(e("Morning Live"));eq(d.kind,"improvise");eq(d.references[0].id,"morning");eq(d.text,undefined);}],
["titre public en question normale",()=>eq(createPublicGate().decide(e("Morning Live ?")).kind,"normal")],
["nom incomplet reste suggestion",()=>{const d=createPublicGate().decide(e("Brice de Nisse"));eq(d.kind,"improvise");eq(d.references.length,0);eq(d.suggestions[0].id,"brice");}]
];
for(const [name,fn] of tests){fn();console.log("PASS",name);}
console.log(tests.length+"/"+tests.length);
