// Run the actual render gate with a synthetic DOM and no backend.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const app = fs.readFileSync(path.join(__dirname, "../../../app/app.js"), "utf8");
const gate = app.slice(app.indexOf("function verifiedDetailPatient()"), app.indexOf("function renderPatientContents("));
const same = app.slice(app.indexOf("function samePatient(id)"), app.indexOf("\n}",app.indexOf("function samePatient(id)"))+2);
for (const mode of ["valid","homonym","duplicate","missing","wrong clinic","wrong note","duplicate consent","wrong header","wrong form","render failure"]) {
  const patient = {id:"1",name:"Synthetic",clinicKey:"one"};
  const header = {textContent:"old"}, form = {dataset:{}};
  let hidden = false, rendered = false;
  const detail = {classList:{add(){hidden=true},remove(){hidden=false}}};
  const context = {
    patients:[patient], selectedPatientId:"1", patientProfileOpen:true, activeClinicKey:"one",
    isAuthenticated:true,clinicalNotes:[{id:"n"}],patientConsents:[{id:"c"}],
    byId:(items,id)=>items.find(item=>item.id===id),
    $:key=>({"#patient-detail":detail,"#patient-detail-name":header,"#clinical-note-form":form}[key]),
    renderPatientContents(p){
      rendered=true;
      header.textContent=mode==="wrong header"?"other":p.name;
      form.dataset.patient=mode==="wrong form"?"2":p.id;
      if(mode==="render failure") throw Error();
    },
    closePatientProfile(){context.patientProfileOpen=false},showToast(){}
  };
  header.replaceChildren=()=>header.textContent="";
  if(mode==="homonym") context.patients.push({...patient,id:"2"});
  if(mode==="duplicate") context.patients.push({...patient,id:1});
  if(mode==="missing") context.patients=[];
  if(mode==="wrong clinic") patient.clinicKey="two";
  if(mode==="wrong note") context.clinicalNotes[0].clinicKey="two";
  if(mode==="duplicate consent") context.patientConsents.push({id:"c"});
  const pass=["valid","homonym"].includes(mode);
  assert.equal(vm.runInNewContext(same+"\n"+gate+"\nrenderPatientDetail()",context),pass,mode);
  assert.equal(hidden,!pass);
  assert.equal(context.patientProfileOpen,pass);
  if(!pass) assert.equal(header.textContent,"");
  if(!pass&&!["wrong header","wrong form","render failure"].includes(mode)) assert(!rendered);
}
console.log("PASS 10 synthetic chart binding cases");
