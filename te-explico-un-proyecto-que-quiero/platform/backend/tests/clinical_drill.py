"""Disposable local PostgreSQL and browser drill. Never reads the application's DB settings."""
import base64
import concurrent.futures
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "--baseline" in sys.argv
HOTFIX = "--hotfix" in sys.argv
SOURCE = ROOT.parents[3] / "klinia-clinical-baseline" / ROOT.parents[1].name / "platform" / "backend" if BASELINE else ROOT
if HOTFIX:
    SOURCE = ROOT.parents[3] / "klinia-critical" / ROOT.parents[1].name / "platform" / "backend"
sys.path.insert(0, str(SOURCE))
PASSWORD = secrets.token_hex(18)
PG = os.environ.get("DRILL_PG_BIN", "/usr/lib/postgresql/18/bin/")
PORT = 58437


def wsl(*args, data=None):
    prefix = ["env", "LD_LIBRARY_PATH=" + os.environ["DRILL_LIB"]] if "DRILL_LIB" in os.environ else []
    launcher = ["wsl.exe", "--"] if os.name == "nt" else []
    return subprocess.run([*launcher, *prefix, *args], input=data, capture_output=True, check=True).stdout.decode().strip()


def drill():
    from app.main import app
    from app.db import engine, Base, SessionLocal
    from app.models import Clinic, User, Patient, UserRole, ClinicDataBlob, AuditLog
    from app.models import Practitioner, Service, Room
    from app.security import hash_password
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from fastapi.staticfiles import StaticFiles

    with engine.connect() as conn:
        print("Isolated PostgreSQL", conn.dialect.server_version_info)
    Base.metadata.create_all(engine)
    if not BASELINE:
        # Model only documented physical drift, in the newly created fixture.
        with engine.begin() as conn:
            for table, field in (("users", "force_password_change"), ("audit_logs", "result"),
                                 ("clinics", "working_days"), ("clinics", "opening_start"), ("clinics", "opening_end")):
                conn.exec_driver_sql(f"ALTER TABLE {table} ALTER COLUMN {field} DROP NOT NULL")
            conn.exec_driver_sql("DROP INDEX ix_users_google_sub")
    with SessionLocal() as db:
        if not BASELINE:
            db.add(User(name="Fixture", email=os.environ["SUPERADMIN_EMAIL"], role=UserRole.superadmin,
                        password_hash=hash_password(PASSWORD)))
        for tenant in ["a", "b"]:
            email = f"test-{tenant}@example.org"
            db.add(Clinic(id=tenant, email=email, name=f"Fixture {tenant}", subscription_status="active"))
            db.flush()
            for model in (Practitioner, Service, Room):
                db.add(model(clinic_id=tenant, id=tenant, name="Fixture"))
            db.add(User(clinic_id=tenant, name="Fixture", email=email, role=UserRole.owner, password_hash=hash_password(PASSWORD)))
            for suffix in ["1", "2"]:
                db.add(Patient(id=tenant + suffix, clinic_id=tenant, name="Fixture " + tenant + suffix, alert="test"))
        db.add(User(clinic_id="a", name="Staff", email="test-operator@example.org", role=UserRole.staff, password_hash=hash_password(PASSWORD)))
        db.add(User(clinic_id="a", name="Second", email="test-second@example.org", role=UserRole.owner, password_hash=hash_password(PASSWORD)))
        db.add(ClinicDataBlob(clinic_id="a", key="permissions", data_json='{"staff":["agenda"]}'))
        db.commit()

    def login(client, tenant):
        response = client.post("/auth/login", json={"email": f"test-{tenant}@example.org", "password": PASSWORD})
        assert response.status_code == 200, response.status_code
        client.headers.update({"Authorization": "Bearer " + response.json()["access_token"]})

    a, b = TestClient(app), TestClient(app)
    login(a, "a")
    login(b, "b")
    notes = "/clinic-data/clinical-notes"
    consents = "/clinic-data/patient-consents"
    templates = "/clinic-data/consent-templates"
    if BASELINE or HOTFIX:
        def write(path, items):
            return a.put(path, json={"data_json": json.dumps(items)}).status_code
        note = {"id":"n", "patientId":"a1","content":"first","date":"2026-01-01","author":"Fixture"}
        if HOTFIX:
            assert write(notes,[note]) == 200
            assert write(templates,[{"id":"t","name":"Fixture","body":"Fixture"}]) == 200
            for mode in ("--desktop","--mobile"):
                protected_instance(mode, PASSWORD)
                assert json.loads(a.get(notes).json()["data_json"]) == [note]
                assert json.loads(a.get(consents).json()["data_json"]) == []
            print("PASS hotfix original API, unchanged clinical notes and consents")
            return
        assert write(notes, [dict(note, attachmentData="x" * 2100000)]) == 413
        assert write(notes, [note]) == 200
        assert write(notes, [dict(note, content="second")]) == 200
        assert write(notes, [note]) == 200
        assert json.loads(a.get(notes).json()["data_json"])[0]["content"] == "first"
        assert write(templates,[{"id":"t","name":"Fixture","body":"Fixture"}]) == 200
        print("REPRODUCED baseline 413 and stale overwrite")
        app.mount("/", StaticFiles(directory=SOURCE.parents[1] / "app", html=True))
        run_browser(app, "--baseline")
        assert json.loads(a.get(consents).json()["data_json"]) == []
        print("REPRODUCED baseline consent absent from database")
        engine.dispose()
        return
    staff = TestClient(app)
    login(staff, "operator")
    assert staff.get(notes).status_code == 403
    assert staff.get(consents).status_code == 403
    assert staff.put("/clinic-data/permissions", json={"data_json": "{}"}).status_code == 403
    assert staff.get("/appointments").status_code == 200
    assert all(not x["alert"] for x in staff.get("/patients").json())
    print("PASS restricted staff, agenda and no self-grant")
    other = TestClient(app)
    login(other, "second")
    drafts = "/patients/a1/note-draft"
    initial = dict(expected_revision="new", content="synthetic", reason="fixture")
    assert staff.get(drafts).status_code == 403
    assert TestClient(app).get(drafts).status_code == 401
    assert b.put(drafts,json=initial).status_code == 404
    assert b.get(drafts).status_code == 404
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda i:a.put(drafts,json=dict(initial,content=str(i))).status_code,[1,2]))
    assert sorted(results) == [200,409]
    assert other.get(drafts).json()["content"] == ""
    assert a.get("/patients/a2/note-draft").json()["content"] == ""
    saved = a.get(drafts).json()
    assert saved["content"] in ["1","2"] and "no-store" in a.get(drafts).headers["cache-control"]
    assert a.put(drafts,json=dict(initial,content="",reason="",expected_revision=saved["revision"])).status_code == 200
    assert a.put(drafts,json=initial).status_code == 409
    print("PASS private draft concurrency, stale retry, role, clinic, user, patient, no-store")
    current = next(item for item in a.get("/patients").json() if item["id"] == "a1")
    def patch_patient(value):
        return a.patch("/patients/a1", json={"expected_updated_at":current["updated_at"],
            "metadata_json":json.dumps({"city":value, "hasLegalRepresentative": True})}).status_code
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(patch_patient, ["One", "Two"])) == [200, 409]
    assert b.patch("/patients/a1", json={"name":"Wrong"}).status_code == 404
    assert staff.patch("/patients/a1", json={"name":"Wrong"}).status_code == 403
    assert a.patch("/patients/a1", json={"name":"Stale"}).status_code == 409
    print("PASS patient concurrent edit, clinic and permission checks")
    slot = dict(patient_id="a1", practitioner_id="a", service_id="a", room_id="a",
                start="10:00", end="11:00", date="2027-01-11")
    def book(_):
        return a.post("/appointments", json=slot).status_code
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(book, range(4))) == [201,409,409,409]
    assert b.post("/appointments",json=slot).status_code == 404
    assert b.post("/appointments", json=dict(slot, patient_id="b1", practitioner_id="b",
                                             service_id="b", room_id="b")).status_code == 201
    aid = a.get("/appointments").json()[0]["id"]
    path = "/appointments/"+aid
    assert a.patch(path,json={"start":"11:00"}).status_code == 200
    reminder = dict(appointment_id=aid, patient_id="a1", reminder_key=aid+":manual", status="prepared")
    assert a.post("/reminder-statuses",json=reminder).status_code == 200
    assert staff.get("/reminder-statuses").json() == []
    assert staff.post("/reminder-statuses",json=reminder).status_code == 403
    assert staff.get("/clinic-data/reminder-actions").json()["data_json"] == "[]"
    assert b.post("/reminder-statuses",json=reminder).status_code == 404
    assert a.post("/reminder-statuses",json=dict(reminder,patient_id="a2")).status_code == 409
    assert a.post("/reminder-statuses",json=dict(reminder,metadata_json='{"patientId":"a2"}')).status_code == 409
    assert a.patch(path,json={"status":"cancelled"}).status_code == 200
    assert b.patch(path,json={"status":"confirmed"}).status_code == 404
    print("PASS concurrent schedule, independent clinic, move, reminders, cancellation")
    billing = "/manual-billing-movements"
    movement = a.post(billing,json=dict(type="charge",amount_cents=1100,date=slot["date"],concept="Fixture"))
    assert movement.status_code == 201
    bill = billing + "/" + movement.json()["id"]
    assert staff.get(billing).json() == []
    assert staff.patch(bill,json={"amount_cents":1}).status_code == 403
    assert staff.delete(bill).status_code == 403
    assert a.patch(bill,json={"amount_cents":1200}).json()["amount_cents"] == 1200
    assert b.patch(bill,json={"amount_cents":1}).status_code == 404
    assert a.delete(bill).status_code == 204
    packs = "/clinic-data/patient-packs"
    pack = dict(id="synthetic", patientId="a1", serviceId="a", sessions=2, used=0, paymentStatus="authorized")
    assert a.put(packs,json={"data_json":json.dumps([pack])}).status_code == 200
    complete = dict(status="completed", metadata_json=json.dumps({"plannedPatientPackId":"synthetic"}))
    for _ in range(2):
        assert a.patch(path,json=complete).status_code == 200
        assert json.loads(a.get(packs).json()["data_json"])[0]["used"] == 1
    assert a.patch(path,json=dict(complete,patient_id="a2")).status_code == 409
    assert a.patch(path,json={"status":"cancelled"}).status_code == 200
    assert json.loads(a.get(packs).json()["data_json"])[0]["used"] == 0
    assert a.put(packs,json={"data_json":"[]"}).status_code == 200
    print("PASS billing write isolation, pack consumption, retry and reversal")

    def read(client, path):
        response = client.get(path)
        assert response.status_code == 200
        value = response.json()
        return json.loads(value["data_json"]), value["revision"]

    def put(path, items, version, status=200):
        response = a.put(path, json={"data_json": json.dumps(items), "expected_revision": version})
        if status:
            assert response.status_code == status, (path, status, response.status_code)
        return response.status_code

    def change(path, items, status=200):
        put(path, items, read(a, path)[1], status)

    pdf = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4\n" + b" " * 1600000 + b"%%EOF").decode()
    note = dict(id=123, patientId="a1", content="one", reason="Reason", diagnosis="Historic", attachmentName="fixture.pdf", attachmentData=pdf)
    representatives = "/patients/a2/legal-representatives"
    rep = dict(first_name="Test", last_name="Guardian", can_sign_consents=True)
    assert staff.post(representatives,json=rep).status_code == 403
    rid = a.post(representatives,json=rep).json()["id"]
    rep_path = "/legal-representatives/" + rid
    assert staff.patch(rep_path,json={"first_name":"Changed"}).status_code == 403
    documents = rep_path + "/documents"
    doc = a.post(documents,json=dict(file_name="fixture.pdf",mime_type="application/pdf",data_url=pdf))
    assert doc.status_code == 201
    assert b.get(documents).status_code == 404 and staff.get(documents).status_code == 403
    assert a.delete("/patients/a2").status_code == 409
    assert a.get(documents).json()[0]["data_url"] == pdf
    print("PASS representative files, cascade protection and role isolation")
    change(notes, [dict(note, patientId="b1")], 404)
    change(notes, [dict(note, attachmentData="")], 422)
    for size, status in [(5000000, 200), (5000001, 422)]:
        data = b"%PDF-1.4\n" + b" " * (size - 14) + b"%%EOF"
        change(notes, [dict(note, attachmentData="data:application/pdf;base64," +
                            base64.b64encode(data).decode())], status)
        assert len(base64.b64decode(read(a, notes)[0][0]["attachmentData"].split(",")[1])) == 5000000
    print("PASS PDF size boundary; rejected write preserved previous bytes")
    change(notes, [note])
    assert read(b, notes)[0] == []
    change(notes, [dict(note, patientId="a2")], 409)
    change(notes, [note, note], 409)
    assert a.delete("/patients/a1").status_code == 409
    print("PASS login, 1.6MB PDF, tenant/patient guards, invalid attachment and duplicate rejection")
    version = read(a, notes)[1]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda value: put(notes, [dict(note, content=value)], version, None), ["two", "three"]))
    assert sorted(results) == [200, 409], results
    assert read(a, notes)[0][0]["attachmentData"] == pdf
    print("PASS competing updates", sorted(results))
    change(templates, [dict(id="t", name="Fixture", body="Fixture")])
    draft = dict(id="c", patientId="a1", templateId="t", templateName="Fixture", body="Draft", signed=False)
    change(consents, [draft])
    draft.update(body="Edited")
    change(consents, [draft])
    signed = dict(draft, signed=True, signatureData="data:image/png;base64,Zg==", signedAt="2026-01-01",
                  fileData="data:text/html;charset=utf-8,fixture")
    change(consents, [dict(signed,signerType="representative",representativeId=rid)],409)
    change(consents, [dict(signed,signerDocumentId=doc.json()["id"])],409)
    change(consents, [signed])
    change(consents, [], 409)
    change(consents, [dict(signed, body="Changed")], 409)
    revoked = dict(signed, revoked=True, revokedAt="2026-01-02", revokedBy="Fixture")
    change(consents, [revoked])
    change(consents, [signed], 409)
    assert read(b, consents)[0] == []
    assert "no-store" in a.get("/patients").headers["cache-control"]
    for path in ["/patients", "/appointments", "/practitioners", "/rooms", "/services", "/legal-representatives",
                 "/clinic-data/patient-packs", "/clinic-data/permissions", "/clinic-data/reminder-actions"]:
        assert a.get(path).status_code == 200, path
    print("PASS read smoke and no-store")
    change(notes, [])
    change(notes, [note])
    print("PASS draft, edit, sign, immutable, revoke, tenant isolation")
    engine.dispose()
    fresh = TestClient(app)
    login(fresh, "a")
    assert read(fresh, consents)[0] == [revoked]
    assert read(fresh, notes)[0][0]["attachmentData"] == pdf
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "revoke"))
    print("PASS fresh session and audit")
    for mode in ["--desktop", "--mobile"]:
        if mode == "--mobile":
            before = [read(fresh, key) for key in (consents, notes)]
            current = other.get(drafts).json()
            body = dict(initial, expected_revision=current["revision"], content="Synthetic restart marker")
            assert other.put(drafts, json=body).status_code == 200
            checkpoint = other.get(drafts).json()
            assert checkpoint["content"] == body["content"]
            engine.dispose()
            wsl(PG+"pg_ctl", "-D", directory, "-l", directory+"/test.log", "-m", "fast", "-w", "restart")
            assert before == [read(fresh, key) for key in (consents, notes)]
            assert fresh.get(documents).json()[0]["data_url"] == pdf
            assert other.get(drafts).json() == checkpoint
            assert fresh.get(drafts).json()["content"] != body["content"]
            assert other.put(drafts, json=body).status_code == 409
            assert other.get(drafts).json() == checkpoint
            print("PASS private draft survives restart and rejects stale replay")
            print("PASS PostgreSQL restart and exact collections")
        child = multiprocessing.get_context("spawn").Process(target=protected_instance, args=(mode, PASSWORD))
        child.start()
        child.join(145)
        if child.is_alive():
            child.terminate()
            child.join()
        assert child.exitcode == 0
        engine.dispose()
        stored, _ = read(fresh, consents)
        assert next(row for row in read(fresh, notes)[0] if row["id"] == 123)["diagnosis"] == "Historic"
        assert any(x.get("body") == "Edited consent" and x.get("attachmentData") for x in stored)
        print("PASS database after server shutdown", mode)
    engine.dispose()


def protected_instance(mode, password):
    global PASSWORD
    PASSWORD = password
    from app.main import app
    from app.db import engine
    from fastapi.staticfiles import StaticFiles
    from sqlalchemy import event
    assert engine.url.host == "127.0.0.1" and engine.url.port == PORT
    seen = []
    def trace(conn, cursor, statement, *args):
        seen.append(statement.strip().split()[0].upper())
    event.listen(engine, "before_cursor_execute", trace)
    from fastapi.responses import PlainTextResponse

    @app.get("/fixture-previous.js")
    def previous_worker():
        return PlainTextResponse("self.addEventListener('install',()=>self.skipWaiting());",
                                 media_type="application/javascript")

    def check():
        event.remove(engine, "before_cursor_execute", trace)
        assert seen[:2] == ["SET", "SET"] and set(seen) == {"SET", "SELECT"}
        assert app.state.backend_setup_status == "ready"
        print("PASS new protected process: SET/SELECT only", flush=True)
    if not any(getattr(route, "path", None) == "" for route in app.routes):
        app.mount("/", StaticFiles(directory=SOURCE.parents[1] / "app", html=True))
    run_browser(app, mode, check)


def run_browser(app, mode, check=None):
    import asyncio
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18273, log_level="critical", access_log=False))
    def serve():
        # Windows Proactor can leave a reset Chrome socket registered at shutdown.
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(server.serve())
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        for _ in range(120):
            if server.started:
                break
            time.sleep(.1)
        assert server.started
        if check:
            check()
        env = dict(os.environ, DRILL_PASSWORD=PASSWORD)
        env.pop("DATABASE_URL", None)
        subprocess.run(["node", str(ROOT / "tests" / "clinical_browser.cjs"), mode] + (["--hotfix"] if HOTFIX else []),
                       env=env, check=True, timeout=110)
    finally:
        server.should_exit = True
        thread.join(20)
        assert not thread.is_alive()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        original_dir = os.getcwd()
        os.chdir(temp)
        started = False
        for key in list(os.environ):
            if key.upper().startswith(("STRIPE", "BREVO", "GOOGLE", "SUPERADMIN", "PG", "DATABASE")):
                del os.environ[key]
        os.environ.update(APP_ENV="local", VERIFY_ONLY_STARTUP="false", JWT_SECRET=secrets.token_hex(32))
        directory = None
        try:
            password = secrets.token_hex(24)
            directory = wsl("mktemp", "-d", "/tmp/klinia-test-XXXXXXXX")
            assert directory.startswith("/tmp/klinia-test-")
            wsl("python3", "-c", """import os,sys
fd = os.memfd_create('test', 0)
os.write(fd, sys.stdin.buffer.read())
os.lseek(fd,0,0)
os.execv(sys.argv[1], sys.argv[1:]+['--pwfile=/proc/self/fd/'+str(fd)])""",
                PG+"initdb", "-D", directory, "-U", "fixture", "-A", "scram-sha-256", data=(password+"\n").encode())
            wsl(PG+"pg_ctl", "-D", directory, "-l", directory+"/test.log", "-o",
                f"-p {PORT} -h 127.0.0.1 -k {directory}", "-w", "start")
            started = True
            os.environ["DATABASE_URL"] = f"postgresql+psycopg://fixture:{password}@127.0.0.1:{PORT}/postgres"
            if not BASELINE:
                os.environ.update(APP_ENV="production", VERIFY_ONLY_STARTUP="true",
                                  SUPERADMIN_EMAIL="fixture-admin@example.org", SUPERADMIN_PASSWORD=secrets.token_hex(18))
            drill()
        except Exception as error:
            import traceback
            print(type(error).__name__, [(Path(t.filename).name, t.lineno) for t in traceback.extract_tb(error.__traceback__)[-6:]])
            if isinstance(error, AssertionError):
                print("check", str(error)[:80])
            sys.exit(1)
        finally:
            os.chdir(original_dir)
            if directory and directory.startswith("/tmp/klinia-test-"):
                if started:
                    wsl(PG+"pg_ctl", "-D", directory, "-m", "fast", "-w", "stop")
                wsl("python3", "-c", "import shutil,sys;shutil.rmtree(sys.argv[1])", directory)
