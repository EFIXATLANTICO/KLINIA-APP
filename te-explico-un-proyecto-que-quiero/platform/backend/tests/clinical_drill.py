"""Disposable local PostgreSQL and browser drill. Never reads the application's DB settings."""
import base64
import concurrent.futures
import json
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
SOURCE = ROOT.parents[3] / "klinia-clinical-baseline" / ROOT.parents[1].name / "platform" / "backend" if BASELINE else ROOT
sys.path.insert(0, str(SOURCE))
PASSWORD = secrets.token_hex(18)
PG = os.environ.get("DRILL_PG_BIN", "/usr/lib/postgresql/18/bin/")
PORT = 58437


def wsl(*args, data=None):
    prefix = ["env", "LD_LIBRARY_PATH=" + os.environ["DRILL_LIB"]] if "DRILL_LIB" in os.environ else []
    return subprocess.run(["wsl.exe", "--", *prefix, *args], input=data, capture_output=True, check=True).stdout.decode().strip()


def drill():
    from app.main import app
    from app.db import engine, Base, SessionLocal
    from app.models import Clinic, User, Patient, UserRole, ClinicDataBlob, AuditLog
    from app.security import hash_password
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from fastapi.staticfiles import StaticFiles

    with engine.connect() as conn:
        print("Isolated PostgreSQL", conn.dialect.server_version_info)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        for tenant in ["a", "b"]:
            email = f"test-{tenant}@example.org"
            db.add(Clinic(id=tenant, email=email, name=f"Fixture {tenant}", subscription_status="active"))
            db.flush()
            db.add(User(clinic_id=tenant, name="Fixture", email=email, role=UserRole.owner, password_hash=hash_password(PASSWORD)))
            for suffix in ["1", "2"]:
                db.add(Patient(id=tenant + suffix, clinic_id=tenant, name="Fixture " + tenant + suffix, alert="test"))
        db.add(User(clinic_id="a", name="Staff", email="test-operator@example.org", role=UserRole.staff, password_hash=hash_password(PASSWORD)))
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
    if BASELINE:
        def write(path, items):
            return a.put(path, json={"data_json": json.dumps(items)}).status_code
        note = {"id":"n", "patientId":"a1","content":"first","date":"2026-01-01","author":"Fixture"}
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
    note = dict(id="n", patientId="a1", content="one", attachmentName="fixture.pdf", attachmentData=pdf)
    change(notes, [dict(note, patientId="b1")], 404)
    change(notes, [dict(note, attachmentData="")], 422)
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
    app.mount("/", StaticFiles(directory=ROOT.parents[1] / "app", html=True))
    for mode in ["--desktop", "--mobile"]:
        run_browser(app, mode)
        engine.dispose()
        stored, _ = read(fresh, consents)
        assert any(x.get("body") == "Edited consent" and x.get("attachmentData") for x in stored)
        print("PASS database after server shutdown", mode)
    engine.dispose()


def run_browser(app, mode):
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18273, log_level="critical", access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(120):
            if server.started:
                break
            time.sleep(.1)
        assert server.started
        env = dict(os.environ, DRILL_PASSWORD=PASSWORD)
        env.pop("DATABASE_URL", None)
        subprocess.run(["node", str(ROOT / "tests" / "clinical_browser.cjs"), mode], env=env, check=True, timeout=110)
    finally:
        server.should_exit = True
        thread.join(6)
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
            drill()
        except Exception as error:
            import traceback
            print(type(error).__name__, [(Path(t.filename).name, t.lineno) for t in traceback.extract_tb(error.__traceback__)[-6:]])
            if isinstance(error, AssertionError):
                print("check", str(error)[:80])
            if isinstance(error, subprocess.CalledProcessError) and error.stderr:
                print("local setup", error.stderr.decode(errors="ignore")[:180])
            sys.exit(1)
        finally:
            os.chdir(original_dir)
            if directory and directory.startswith("/tmp/klinia-test-"):
                if started:
                    wsl(PG+"pg_ctl", "-D", directory, "-m", "fast", "-w", "stop")
                wsl("python3", "-c", "import shutil,sys;shutil.rmtree(sys.argv[1])", directory)
