const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const origin = "http://127.0.0.1:18273";
async function exercise(browser, mobile) {
  const context = await browser.newContext({viewport: mobile ? {width:390,height:844}:{width:1400,height:940}, isMobile:mobile, hasTouch:mobile});
  let page = await context.newPage();
  const errors = [];
  let phase = "entry";
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    if (url.hostname === "api.kliniasolutions.com") errors.push("production attempt");
    return route.abort();
  });
  const attach = async () => {
    page.on("pageerror", e => errors.push(e.name));
    page.on("response", r => { if (r.status()>=400 && r.url().startsWith(origin)) errors.push([phase,r.status(),new URL(r.url()).pathname]) });
    await page.addInitScript(base => window.KLINIA_API_BASE_URL=base,origin);
    page.setDefaultTimeout(7500);
  };
  await attach();
  const click = selector => page.locator(selector).first().click();
  const fill = (selector, text) => page.locator(selector).fill(text);
  const login = async () => {
    if (!await page.locator("#login-clinic-select").isVisible()) await click('[data-public-view-target="login"]');
    await fill("#login-clinic-select","test-a@example.org");
    await fill('#login-form [name=password]',process.env.DRILL_PASSWORD);
    await click("#login-form .login-submit");
    if (process.argv.includes("--baseline") || process.argv.includes("--hotfix")) await page.waitForFunction(()=>isAuthenticated && consentTemplates.length && clinicalNotes.length);
    else await page.waitForFunction(()=>isAuthenticated && recordVersions.size === 3);
    if (await page.locator("#mobile-menu-toggle[aria-expanded=false]").isVisible()) await click("#mobile-menu-toggle");
    await click("[data-section=pacientes]");
  };
  const open = async (id,tab) => {
    await click('[data-patient-id="'+id+'"]');
    await click('[data-patient-tab="'+tab+'"]');
  };
  try {
    if (!process.argv.includes("--baseline")) {
      await page.goto(origin+"/health");
      await page.evaluate(async () => {
        await navigator.serviceWorker.register("/fixture-previous.js");
        await navigator.serviceWorker.ready;
        const old = await caches.open("klinia-legacy-fixture");
        await old.put("/index.html",new Response("old shell"));
        localStorage.setItem("klinia:clinic:backend-a:clinical-notes",'[{"id":"local"}]');
      });
    }
    await page.goto(origin);
    const pdf = await page.pdf({pageRanges:"1"});
    phase="login";
    await login();
    if (process.argv.includes("--hotfix")) {
      phase="critical isolation";
      await page.waitForLoadState("networkidle");
      assert.ok(await page.evaluate(async () => {
        const previous = patients;
        const form = document.querySelector("#appointment-form");
        try {
          patients = previous.map(p=>({...p,name:"Homonym"}));
          form.elements.patientSearch.value="Homonym";
          let blocked=false;
          try { await resolveAppointmentFormPatient(form) } catch {blocked=true}
          return blocked && resolvePatientSuggestion(patientSuggestionLabel(patients[1]))[0]?.id===patients[1].id;
        } finally { patients=previous; form.elements.patientSearch.value="" }
      }));
      await open("a1","history");
      await fill("#clinical-note-form textarea","unsaved A");
      await click("#close-patient-detail");
      await page.evaluate(()=>{byId(patients,"a2").hasLegalRepresentative = true});
      await open("a2","history");
      await page.waitForLoadState("networkidle");
      assert.equal(await page.inputValue("#clinical-note-form textarea"),"");
      assert.ok(await page.evaluate(()=>matchesChart("a2") && !clinicalNoteById("n")
        && !document.querySelector("#clinical-notes .clinical-note-card")));
      await page.evaluate(async()=>{
        for(let i=0;i<20;i++) openPatientProfile(i%2?"a2":"a1");
        openPatientProfile("a1");
        const form=document.querySelector("#clinical-note-form");
        form.elements.content.value="delayed A";
        const transfer=new DataTransfer();
        transfer.items.add(new File(["fixture"],"test.pdf"));
        form.elements.attachment.files=transfer.files;
        form.requestSubmit();
        openPatientProfile("a2");
      });
      await page.waitForLoadState("networkidle");
      assert.ok(await page.evaluate(()=>{
        if(!matchesChart("a2") || clinicalNotes.length!==1) return false;
        openPatientProfile("a1");
        const render=renderLegalRepresentativeSection;
        renderLegalRepresentativeSection=()=>{throw Error("synthetic")};
        openPatientProfile("a2");
        renderLegalRepresentativeSection=render;
        const closed=()=>!chart && !patientProfileOpen && !document.querySelector("#patient-detail-name").textContent
          && !document.querySelector("#clinical-notes .clinical-note-card");
        if(!closed()) return false;
        openPatientProfile("a1");
        document.querySelector("#patient-detail-name").textContent="Wrong";
        document.querySelector("#clinical-note-form textarea").value="mismatch";
        document.querySelector("#clinical-note-form").requestSubmit();
        if(!closed()) return false;
        patients.push({...patients[0]});
        openPatientProfile(patients[0].id);
        patients.pop();
        return closed();
      }));
      await page.reload();
      await page.waitForFunction(()=>isAuthenticated && clinicalNotes.length===1);
      for (const section of ["agenda","facturacion","rendimiento","configuracion","permisos","pacientes"]) {
        if (await page.locator("#mobile-menu-toggle[aria-expanded=false]").isVisible()) await click("#mobile-menu-toggle");
        await click("[data-section="+section+"]");
        assert.equal(await page.evaluate(()=>activeSection),section);
      }
      assert.ok(await page.evaluate(async()=>localStorage.getItem("klinia:clinic:backend-a:clinical-notes")==='[{"id":"local"}]'
        && await caches.has("klinia-legacy-fixture")));
      assert.deepEqual(errors,[]);
      console.log("PASS hotfix",mobile?"mobile":"desktop","rapid switches, delayed attachment, wrong header, duplicate ID, failure, legacy preservation");
      return;
    }
    if (process.argv.includes("--baseline")) {
      await open("a1","history");
      await fill("#clinical-note-form textarea","draft A");
      await click("#close-patient-detail");
      await open("a2","history");
      assert.equal(await page.inputValue("#clinical-note-form textarea"),"draft A");
      console.log("REPRODUCED baseline draft displayed on wrong patient");
      await click("[data-patient-tab=consents]");
      await click("#add-patient-consent");
      const signature = page.locator("#patient-consent-signature-canvas");
      await signature.click();
      await click("#save-patient-consent");
      await page.waitForSelector("#patient-consent-dialog",{state:"hidden"});
      assert.equal(await page.locator(".consent-card").count(),1);
      await click("#close-patient-detail");
      await open("a1","history");
      await page.waitForLoadState("networkidle");
      await click("#close-patient-detail");
      await page.evaluate(()=>{byId(patients,"a2").hasLegalRepresentative = true});
      await open("a2","history");
      assert.equal(await page.locator("#patient-detail-name").textContent(),"Fixture a2");
      assert.equal(await page.locator("#clinical-notes [data-edit-note=n]").isVisible(),true);
      assert.ok(errors.some(x=>String(x).includes("forEach")));
      console.log("REPRODUCED: patient B heading and persisted patient A note visible after representative render error");
      return;
    }
    phase="homonyms and export scope";
    await page.waitForLoadState("networkidle");
    const writes = [];
    const watch = req => { if (!["GET","OPTIONS","HEAD"].includes(req.method())) writes.push(req.method()) };
    context.on("request", watch);
    assert.ok(await page.evaluate(async () => {
      manualBillingMovements = [{id:"legacy"}];
      patientPacks = [{id:"legacy"}];
      return await runBackendHydration() && !manualBillingMovements.length && !patientPacks.length;
    }));
    await page.waitForLoadState("networkidle");
    context.off("request", watch);
    assert.deepEqual(writes, []);
    console.log("PASS stale billing and packs: hydration with zero writes");
    assert.ok(await page.evaluate(async () => {
      const previous = patients;
      try {
        patients = previous.map(item => ({...item,name:"Homonym"}));
        const form = document.querySelector("#appointment-form");
        form.elements.patientSearch.value = "Homonym";
        let rejected = false;
        try { await resolveAppointmentFormPatient(form); } catch { rejected = true }
        if (!rejected || resolvePatientSuggestion(patientSuggestionLabel(patients[1]))[0]?.id !== patients[1].id) return false;
        localStorage.setItem("klinia:clinic:other:patients","[]");
        return Object.keys(kliniaLocalStorageSnapshot().data).every(key=>key.startsWith("klinia:"+clinicStateKey("")));
      } finally { patients=previous }
    }));
    phase="patient switch";
    await open("a1","info");
    phase="patient metadata";
    await click("#edit-patient-from-detail");
    if (mobile) {
      assert.equal(await page.inputValue("#patient-form [name=lastName]"), "Fixture");
      assert.equal(await page.inputValue("#patient-form [name=birthDate]"), "1999-02-01");
      assert.ok(await page.evaluate(()=>byId(patients,"a1").hasLegalRepresentative));
    }
    await fill("#patient-form [name=firstName]","Test");
    await fill("#patient-form [name=lastName]","Fixture");
    await fill("#patient-form [name=birthDate]","1999-02-01");
    await click("#patient-form [type=submit]");
    await page.waitForSelector("#patient-dialog",{state:"hidden"});
    await click("#close-patient-detail");
    phase="patient switch";
    await open("a1","history");
    await fill("#clinical-note-form textarea","draft A");
    await click("#close-patient-detail");
    await open("a2","history");
    assert.equal(await page.inputValue("#clinical-note-form textarea"),"");
    assert.equal(await page.locator("#clinical-notes .clinical-note-card").count(),0);
    await click("#close-patient-detail");
    await open("a1","history");
    assert.equal(await page.inputValue("#clinical-note-form textarea"),"draft A");
    phase="offline save";
    const endpoint = origin + "/clinic-data/clinical-notes";
    await page.waitForFunction(()=>!noteDrafts.get("a1")?.dirty && noteDrafts.get("a1")?.revision);
    await page.route(endpoint, route => route.request().method()==="PUT" ? route.abort() : route.continue());
    const failed = page.waitForEvent("requestfailed", r=>r.url()===endpoint && r.method()==="PUT");
    await page.evaluate(()=>document.querySelector("#clinical-note-form").requestSubmit());
    await failed;
    await page.waitForFunction(()=>!recordSaving);
    assert.equal(await page.inputValue("#clinical-note-form textarea"),"draft A");
    await page.unroute(endpoint);
    phase="slow write while switching";
    let resume;
    const hold = new Promise(resolve=>{resume=resolve});
    await page.route(endpoint,async route=>{
      if (route.request().method()==="PUT") await hold;
      await route.continue();
    });
    const pending = page.waitForRequest(req=>req.url()===endpoint && req.method()==="PUT");
    await page.evaluate(()=>document.querySelector("#clinical-note-form").requestSubmit());
    await pending;
    await page.evaluate(()=>openPatientProfile("a2"));
    resume();
    await page.waitForFunction(()=>!recordSaving);
    assert.ok(await page.evaluate(()=>samePatient("a2") && !document.querySelector("#clinical-notes .clinical-note-card")
      && clinicalNotes.some(n=>n.content==="draft A" && n.patientId==="a1")));
    await page.unroute(endpoint);
    await page.evaluate(()=>openPatientProfile("a1"));
    await click('[data-patient-tab="history"]');
    console.log("PASS aborted and delayed save during switch");
    phase="note edit";
    await click('[data-edit-note="123"]');
    await fill("#clinical-note-dialog-form textarea",mobile?"mobile edit":"desktop edit");
    await click('#clinical-note-dialog-form [type=submit]');
    await page.waitForSelector("#clinical-note-dialog",{state:"hidden"});
    phase="draft PDF";
    await click("[data-patient-tab=consents]");
    await click("#add-patient-consent");
    await fill("#patient-consent-form textarea","Draft");
    await page.setInputFiles('#patient-consent-form [name=pdf]',{name:"test.pdf",mimeType:"application/pdf",buffer:pdf});
    await click("#save-consent-draft");
    await page.waitForSelector("#patient-consent-dialog",{state:"hidden"});
    phase="draft edit and sign";
    await click(".consent-card:has([data-download-consent-pdf]):has([data-delete-patient-consent]:enabled) [data-review-patient-consent]");
    await fill("#patient-consent-form textarea","Edited consent");
    const canvas=page.locator("#patient-consent-signature-canvas");
    await canvas.scrollIntoViewIfNeeded();
    const box=await canvas.boundingBox();
    await page.mouse.move(box.x+10,box.y+10);
    await page.mouse.down();
    await page.mouse.move(box.x+50,box.y+35,{steps:5});
    await page.mouse.up();
    await click("#save-patient-consent");
    await page.waitForSelector("#patient-consent-dialog",{state:"hidden"});
    phase="reload and session";
    await page.evaluate(()=>localStorage.setItem("klinia:"+clinicStateKey("patient-consents"), JSON.stringify([{id:"old",patientId:"a1",body:"legacy fixture"}])));
    await page.reload();
    await page.waitForFunction(()=>isAuthenticated && recordVersions.size===3);
    assert.ok(await page.evaluate(()=>patientConsents.some(x=>x.signed && x.attachmentData && x.body==="Edited consent")));
    assert.ok(await page.evaluate(()=>clinicalNotes.some(x=>x.content.endsWith("edit"))));
    phase="logout and login";
    if (!await page.locator("#logout-button").isVisible()) await click("#mobile-menu-toggle");
    await click("#logout-button");
    await login();
    await open("a1","consents");
    await page.waitForSelector("[data-download-consent-pdf]");
    await page.waitForSelector("#patient-consents [role=status]");
    assert.ok(await page.evaluate(()=>!patientConsents.some(x=>x.id==="old") && localStorage.getItem("klinia:"+clinicStateKey("patient-consents")).includes("legacy fixture")));
    const recovered = await page.evaluate(()=>patientConsents.filter(x=>x.attachmentData).at(-1).attachmentData);
    assert.ok(Buffer.from(recovered.split(",")[1],"base64").equals(pdf));
    assert.equal(await page.locator("[data-delete-patient-consent]:enabled").count(),0);
    phase="rapid patient switch and navigation";
    await page.evaluate(()=>{byId(patients,"a2").hasLegalRepresentative=true});
    await page.evaluate(()=>{
      for (let i=0;i<8;i++) openPatientProfile(i%2 ? "a2" : "a1");
    });
    await page.waitForLoadState("networkidle");
    assert.equal(await page.locator("#clinical-notes .clinical-note-card, #patient-consents .consent-card").count(),0);
    assert.equal(await page.locator("#patient-detail-name").textContent(),"Fixture a2");
    assert.ok(await page.evaluate(()=>{
      const original = renderLegalRepresentativeSection;
      try {
        openPatientProfile("a1");
        renderLegalRepresentativeSection = () => { throw new Error("synthetic render failure") };
        openPatientProfile("a2");
        return document.querySelector("#patient-detail").classList.contains("hidden") &&
          !document.querySelector("#clinical-notes .clinical-note-card, #patient-consents .consent-card");
      } finally { renderLegalRepresentativeSection = original }
    }));
    await open("a2","history");
    await click("#close-patient-detail");
    for (const section of ["agenda","facturacion","rendimiento","configuracion","permisos","pacientes"]) {
      if (await page.locator("#mobile-menu-toggle[aria-expanded=false]").isVisible()) await click("#mobile-menu-toggle");
      await click("[data-section="+section+"]");
      assert.equal(await page.evaluate(()=>activeSection),section);
    }
    phase="service worker";
    await page.waitForFunction(()=>navigator.serviceWorker.controller?.scriptURL.endsWith("/sw.js"));
    assert.ok(await page.evaluate(async()=> {
      const old = await caches.open("klinia-legacy-fixture");
      return (await old.match("/index.html"))?.text().then(value=>value==="old shell" &&
        localStorage.getItem("klinia:clinic:backend-a:clinical-notes")==='[{"id":"local"}]');
    }));
    assert.equal(await page.evaluate(async()=> {
      for (const name of await caches.keys()) {
        const cache=await caches.open(name);
        if ((await cache.keys()).some(r=>/clinic-data|patients|auth/.test(r.url))) return true;
      }
      return false;
    }),false);
    assert.deepEqual(errors,[]);
    phase="renderer crash";
    await page.evaluate(()=>openPatientProfile("a1"));
    await click('[data-patient-tab="history"]');
    await page.waitForFunction(()=>noteDrafts.get("a1")?.revision);
    const draftUrl = origin + "/patients/a1/note-draft";
    await page.route(draftUrl, route=>route.request().method()==="PUT" ? route.abort() : route.continue());
    await fill("#clinical-note-form textarea","unsaved fixture");
    await page.waitForSelector("#retry-draft:visible");
    await page.unroute(draftUrl);
    phase="lost acknowledgement";
    await page.route(draftUrl,async route=>{
      const saved=await route.fetch();
      assert.equal(saved.status(),200);
      await route.abort();
    },{times:1});
    const lost=page.waitForEvent("requestfailed",req=>req.url()===draftUrl);
    await click("#retry-draft");
    await lost;
    await page.waitForSelector("#retry-draft:visible");
    await click("#retry-draft");
    await page.waitForFunction(()=>document.querySelector("#draft-status").textContent.startsWith("Texto guardado"));
    assert.deepEqual(errors,[[phase,409,"/patients/a1/note-draft"]]);
    errors.length=0;
    console.log("PASS lost acknowledgement: verified identical server draft without overwrite");
    phase="renderer crash";
    assert.ok(await page.evaluate(()=>!Object.values(localStorage).some(x=>x.includes("unsaved fixture"))));
    const crashed = page.waitForEvent("crash");
    const session = await context.newCDPSession(page);
    session.send("Page.crash").catch(()=>{});
    await crashed;
    page = await context.newPage();
    await attach();
    await page.goto(origin);
    await page.waitForFunction(()=>isAuthenticated && recordVersions.size===3);
    assert.ok(await page.evaluate(()=>clinicalNotes.some(x=>x.content.endsWith("edit"))
      && !clinicalNotes.some(x=>x.content==="unsaved fixture") && noteDrafts.size===0
      && patientConsents.some(x=>x.signed && x.attachmentData)));
    await page.evaluate(()=>openPatientProfile("a1"));
    await page.waitForFunction(()=>document.querySelector("#clinical-note-form textarea").value==="unsaved fixture");
    assert.ok(await page.evaluate(async()=>{
      const path="/patients/a1/note-draft";
      const current=await backendRequest(path);
      await backendRequest(path,{method:"PUT",body:JSON.stringify({expected_revision:current.revision,reason:"",content:""})});
      return true;
    }));
    await click('[data-patient-tab="history"]');
    await fill("#clinical-note-form textarea","conflicting edit");
    await page.waitForFunction(()=>noteDrafts.get("a1")?.conflict);
    assert.equal(await page.inputValue("#clinical-note-form textarea"),"conflicting edit");
    assert.deepEqual(errors,[[phase,409,"/patients/a1/note-draft"]]);
    errors.length=0;
    console.log("PASS SW, offline retry, crash recovery, no local content, visible conflict");
    phase="expired session";
    await page.route(endpoint,route=>route.fulfill({status:401,json:{detail:"Expired"}}));
    await page.evaluate(()=>refreshRecords(recordEpoch));
    assert.ok(await page.evaluate(()=>!isAuthenticated && !clinicalNotes.length && !patientConsents.length &&
      !patients.length && !recordVersions.size && !noteDrafts.size));
    assert.deepEqual(errors,[[phase,401,"/clinic-data/clinical-notes"]]);
    await page.waitForLoadState("networkidle");
    const newTab = await context.newPage();
    await newTab.addInitScript(base => window.KLINIA_API_BASE_URL=base,origin);
    await newTab.goto(origin);
    assert.ok(await newTab.evaluate(()=>!isAuthenticated && !clinicalNotes.length && !patientConsents.length));
    await newTab.close();
    console.log("PASS 401 cleared clinical view and new tab");
    console.log("PASS",mobile?"mobile":"desktop","patient edit, representative, rapid switch, fail-closed, draft PDF, signing, reload, login, SW");
  } catch(e) {
    console.error("FAIL",phase,errors,e.name,e.stack.split("\n").filter(x=>x.includes("clinical_browser.cjs")).slice(0,2));
    process.exitCode=1;
  } finally {await context.close()}
}
(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try {await exercise(browser,process.argv.includes("--mobile"))}
  finally {await browser.close()}
})().catch(e=>{console.error(e.name,e.message.slice(0,90));process.exitCode=1})
