"use strict";
const {createGate}=require("./gate.cjs");
const references=require("./public-catalog.json");
module.exports={ createPublicGate: ({cues=[],...policy}={}) => createGate({...policy,cues,references}) };
