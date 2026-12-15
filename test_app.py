"""Automated smoke tests; use an isolated temporary SQLite database."""
import io
import os
import tempfile
import unittest
from pathlib import Path

_tmp=tempfile.TemporaryDirectory()
os.environ["CAREERCONNECT_DB"]=str(Path(_tmp.name)/"test.db")
from fastapi.testclient import TestClient
from docx import Document
from app import app, extract_skills, read_resume, hash_password, verify_password

class CareerConnectTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.client.post("/api/demo").raise_for_status()

    def test_password(self):
        saved=hash_password("example-password")
        self.assertNotIn("example-password",saved)
        self.assertTrue(verify_password("example-password",saved))
        self.assertFalse(verify_password("wrong-password",saved))

    def test_auth_and_account_isolation(self):
        a=TestClient(app)
        self.assertEqual(a.get("/api/me").status_code,401)
        self.assertEqual(a.post("/api/register",json={"email":"a@example.com","password":"very-long-password"}).status_code,200)
        self.assertEqual(a.get("/api/me").json()["email"],"a@example.com")
        a.post("/api/logout").raise_for_status()
        self.assertEqual(a.post("/api/login",json={"email":"a@example.com","password":"wrong"}).status_code,401)
        self.assertEqual(a.post("/api/login",json={"email":"a@example.com","password":"very-long-password"}).status_code,200)
        a.delete("/api/me").raise_for_status()
        self.assertEqual(a.get("/api/me").status_code,401)

    def test_resume_keywords(self):
        self.assertEqual(set(extract_skills("JavaScript C++ SQL Python")),{"JavaScript","C++","SQL","Python"})
        r=self.client.post("/api/resume",files={"file":("resume.txt",b"Python, Java, SQL, Git","text/plain")})
        self.assertEqual(r.status_code,200)
        self.assertEqual(set(r.json()["skills"]),{"Python","Java","SQL","Git"})
        doc=Document();doc.add_paragraph("Python, SQL")
        raw=io.BytesIO();doc.save(raw)
        r=self.client.post("/api/resume",files={"file":("resume.docx",raw.getvalue())})
        self.assertEqual(set(r.json()["skills"]),{"Python","SQL"})
        self.assertEqual(self.client.post("/api/resume",files={"file":("resume.exe",b"abc")}).status_code,400)

    def test_dynamic_score_and_persistence(self):
        profile=self.client.get("/api/me").json()["profile"]
        profile["skills"]=["Python","SQL"]
        self.client.put("/api/profile",json=profile).raise_for_status()
        job=next(j for j in self.client.get("/api/jobs").json() if j["id"]=="demo-python")
        self.assertEqual(job["score"],40)
        profile["skills"]+=["Git","REST API","Django"]
        self.client.put("/api/profile",json=profile).raise_for_status()
        job=next(j for j in self.client.get("/api/jobs").json() if j["id"]=="demo-python")
        self.assertEqual(job["score"],100)
        self.assertEqual(len(self.client.get("/api/me").json()["profile"]["skills"]),5)

    def test_compare_and_tracker(self):
        r=self.client.post("/api/compare",json={"title":"Test developer","company":"Example","description":"Python SQL Docker","url":"https://example.com/job"})
        self.assertEqual(r.status_code,200)
        job=r.json()
        self.assertEqual(job["score"],67)
        self.assertEqual(set(job["missing"]),{"Docker"})
        body={"job_key":job["id"],"title":job["title"],"company":job["company"],"url":job["url"],"demo":False}
        self.client.post("/api/applications",json=body).raise_for_status()
        self.client.post("/api/applications",json=body).raise_for_status()
        apps=self.client.get("/api/applications").json()
        self.assertEqual(len(apps),1)
        aid=apps[0]["id"]
        self.client.put(f"/api/applications/{aid}",json={"status":"Interview","notes":"Tomorrow"}).raise_for_status()
        self.assertEqual(self.client.get("/api/applications").json()[0]["status"],"Interview")
        other=TestClient(app);other.post("/api/demo").raise_for_status()
        self.assertEqual(other.get("/api/applications").json(),[])
        self.assertEqual(other.delete(f"/api/applications/{aid}").status_code,404)
        self.client.delete(f"/api/applications/{aid}").raise_for_status()
        self.assertEqual(self.client.get("/api/applications").json(),[])

    def test_bad_url_and_origin(self):
        self.assertEqual(self.client.post("/api/compare",json={"title":"Job","description":"Python and SQL","url":"javascript:alert(1)"}).status_code,400)
        self.assertEqual(self.client.post("/api/logout",headers={"origin":"https://example.com"}).status_code,403)

if __name__=="__main__": unittest.main()
