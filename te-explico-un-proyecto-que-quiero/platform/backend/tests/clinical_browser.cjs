const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const origin = "http://127.0.0.1:18273";
async function exercise(browser, mobile) {
  const context = await browser.newContext({viewport: mobile ? {width:390,height:844}:{width:1400,height:940}, isMobile:mobile, hasTouch:mobile});
  const page = await context.newPage();
  const errors = [];
  let phase = "entry";
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    if (url.hostname === "api.kliniasolutions.com") errors.push("production attempt");
    return route.abort();
  });
  page.on("pageerror", e => errors.push(e.name + ":" + e.message.slice(0,90)));
  page.on("response", r => { if (r.status()>=400 && r.url().startsWith(origin)) errors.push([phase,r.status(),new URL(r.url()).pathname]) });
  await page.addInitScript(base => window.KLINIA_API_BASE_URL=base,origin);
  page.setDefaultTimeout(7500);
  const click = selector => page.locator(selector).first().click();
  const fill = (selector, text) => page.locator(selector).fill(text);
  const login = async () => {
    if (!await page.locator("#login-clinic-select").isVisible()) await click('[data-public-view-target="login"]');
    await fill("#login-clinic-select","test-a@example.org");
    await fill('#login-form [name=password]',process.env.DRILL_PASSWORD);
    await click("#login-form .login-submit");
    if (process.argv.includes("--baseline")) await page.waitForFunction(()=>isAuthenticated && consentTemplates.length && clinicalNotes.length);
    else await page.waitForFunction(()=>isAuthenticated && recordVersions.size === 3);
    if (await page.locator("#mobile-menu-toggle[aria-expanded=false]").isVisible()) await click("#mobile-menu-toggle");
    await click("[data-section=pacientes]");
  };
  const open = async (id,tab) => {
    await click('[data-patient-id="'+id+'"]');
    await click('[data-patient-tab="'+tab+'"]');
  };
  try {
    await page.goto(origin);
    const pdf = await page.pdf({pageRanges:"1"});
    phase="login";
    await login();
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
    phase="note edit";
    await click("[data-edit-note]");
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
    await page.waitForFunction(()=>Boolean(navigator.serviceWorker.controller));
    assert.equal(await page.evaluate(async()=> {
      for (const name of await caches.keys()) {
        const cache=await caches.open(name);
        if ((await cache.keys()).some(r=>/clinic-data|patients|auth/.test(r.url))) return true;
      }
      return false;
    }),false);
    assert.equal(errors.length,0);
    console.log("PASS",mobile?"mobile":"desktop","patient edit, representative, rapid switch, fail-closed, draft PDF, signing, reload, login, SW");
  } catch(e) {
    console.log(await page.evaluate(()=>[document.querySelector("#patient-consent-error").textContent,
      [...document.querySelectorAll("#patient-consent-form :invalid")].map(el=>el.name),
      document.querySelector("#toast")?.textContent]));
    console.error("FAIL",phase,errors,e.name,e.stack.split("\n").filter(x=>x.includes("clinical_browser.cjs")).slice(0,2));
    process.exitCode=1;
  } finally {await context.close()}
}
(async()=>{
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try {await exercise(browser,process.argv.includes("--mobile"))}
  finally {await browser.close()}
})().catch(e=>{console.error(e.name,e.message.slice(0,90));process.exitCode=1})
