"""CareerConnect AI: local-first career guidance and transparent skills matching."""
from __future__ import annotations
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pypdf import PdfReader
from docx import Document

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("CAREERCONNECT_DB", str(ROOT / "careerconnect.db")))
SESSION_COOKIE = "careerconnect_session"
SESSION_AGE = 60 * 60 * 24 * 7
MAX_RESUME = 5 * 1024 * 1024
ROUNDS = 600_000
SKILLS = ["Python","Java","C","C++","C#","JavaScript","TypeScript","HTML","CSS","SQL","MySQL","SQLite","PostgreSQL","Git","GitHub","React","Node.js","PHP","Django","FastAPI","Flask","REST API","Spring Boot","OOP","DSA","Linux","Docker","AWS","Azure","Machine Learning","Deep Learning","Scikit-learn","Pandas","NumPy","TensorFlow","PyTorch","Excel","Data Visualization","Testing","Selenium","Figma","Kubernetes","Power BI","Tableau","Communication","Problem-solving"]
ALIASES = {"REST API":["REST API","REST APIs","RESTful API","RESTful APIs"],"DSA":["DSA","data structures and algorithms"],"OOP":["OOP","object oriented programming","object-oriented programming"],"Machine Learning":["machine learning","ML"],"Scikit-learn":["scikit-learn","sklearn"],"Node.js":["Node.js","NodeJS"],"Testing":["testing","unit tests","test automation"],"Data Visualization":["data visualization","data visualisation"],"Problem-solving":["problem-solving","problem solving"]}
STATUSES = ["Saved","Applied","Interview","Offer","Rejected"]
DEFAULT_PROFILE = {"name":"","career":"Student / Fresher","degree":"","branch":"","graduation":"","experience":"","type":"Any","location":"","mode":"Any","skills":[],"resume_name":""}

@contextmanager
def database():
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db():
    with database() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,profile TEXT NOT NULL,demo INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,job_key TEXT NOT NULL,title TEXT NOT NULL,company TEXT NOT NULL,url TEXT NOT NULL,status TEXT NOT NULL,notes TEXT NOT NULL,demo INTEGER NOT NULL,updated INTEGER NOT NULL,UNIQUE(user_id,job_key));
        """)
        c.execute("DELETE FROM sessions WHERE expires < ?",(int(time.time()),))
        c.execute("DELETE FROM users WHERE demo=1 AND id NOT IN (SELECT user_id FROM sessions)")

init_db()
app=FastAPI(title="CareerConnect AI",version="2.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.middleware("http")
async def protect(request: Request, call_next):
    # Same-site cookies plus origin verification for browser mutations; no CORS enabled.
    if request.method in {"POST","PUT","PATCH","DELETE"}:
        origin=request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return Response("Origin not allowed",status_code=403)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"]="no-store"
    return response

def hash_password(password: str) -> str:
    salt=secrets.token_hex(16)
    digest=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),ROUNDS).hex()
    return salt+":"+digest

def verify_password(password: str, stored: str) -> bool:
    if ":" not in stored: return False
    salt,digest=stored.split(":",1)
    return hmac.compare_digest(digest,hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),ROUNDS).hex())

def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()

def session(response: Response, user_id: int, request: Request):
    token=secrets.token_urlsafe(32)
    with database() as c:
        previous=request.cookies.get(SESSION_COOKIE)
        if previous: c.execute("DELETE FROM sessions WHERE token_hash=?",(token_hash(previous),))
        c.execute("INSERT INTO sessions VALUES(?,?,?)",(token_hash(token),user_id,int(time.time())+SESSION_AGE))
    response.set_cookie(SESSION_COOKIE,token,httponly=True,samesite="strict",secure=os.environ.get("CAREERCONNECT_HTTPS")=="1",max_age=SESSION_AGE,path="/")

def current_user(request: Request):
    token=request.cookies.get(SESSION_COOKIE)
    if not token: raise HTTPException(401,"Please sign in.")
    with database() as c:
        row=c.execute("SELECT users.* FROM users JOIN sessions ON users.id=sessions.user_id WHERE token_hash=? AND expires>?",(token_hash(token),int(time.time()))).fetchone()
    if not row: raise HTTPException(401,"Your session expired. Please sign in.")
    return row

def user_json(row):
    return {"email":"" if row["demo"] else row["email"],"demo":bool(row["demo"]),"profile":json.loads(row["profile"])}

class Credentials(BaseModel):
    email: str=Field(min_length=3,max_length=254)
    password: str=Field(min_length=1,max_length=128)

class Profile(BaseModel):
    name:str=Field(default="",max_length=100)
    career:str=Field(default="Student / Fresher",max_length=40)
    degree:str=Field(default="",max_length=100)
    branch:str=Field(default="",max_length=100)
    graduation:str=Field(default="",max_length=20)
    experience:str=Field(default="",max_length=30)
    type:str=Field(default="Any",max_length=30)
    location:str=Field(default="",max_length=100)
    mode:str=Field(default="Any",max_length=30)
    skills:list[str]=Field(default_factory=list,max_length=100)
    resume_name:str=Field(default="",max_length=255)

@app.get("/")
def home(): return FileResponse(ROOT/"static"/"index.html")

@app.post("/api/register")
def register(data: Credentials,request: Request,response: Response):
    email=data.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): raise HTTPException(400,"Enter a valid email address.")
    if len(data.password)<10: raise HTTPException(400,"Use at least 10 characters for your password.")
    with database() as c:
        try:
            uid=c.execute("INSERT INTO users(email,password,profile) VALUES(?,?,?)",(email,hash_password(data.password),json.dumps(DEFAULT_PROFILE))).lastrowid
        except sqlite3.IntegrityError: raise HTTPException(409,"An account already exists for this email.")
    session(response,uid,request)
    return {"ok":True}

# Local demo rate limiter; production deployments need a shared limiter.
from collections import defaultdict
from threading import Lock
_attempts=defaultdict(list)
_lock=Lock()
@app.post("/api/login")
def login(data: Credentials,request: Request,response: Response):
    key=request.client.host if request.client else "local"
    now=time.monotonic()
    with _lock:
        _attempts[key]=[t for t in _attempts[key] if now-t<60]
        if len(_attempts[key])>=8: raise HTTPException(429,"Too many attempts. Try again in a minute.")
        _attempts[key].append(now)
    with database() as c:
        row=c.execute("SELECT * FROM users WHERE email=? AND demo=0",(data.email.strip().lower(),)).fetchone()
    if not row or not verify_password(data.password,row["password"]): raise HTTPException(401,"Incorrect email or password.")
    session(response,row["id"],request)
    return {"ok":True}

@app.post("/api/demo")
def demo_login(request: Request,response: Response):
    profile={**DEFAULT_PROFILE,"name":"Demo student","degree":"B.Sc.","branch":"Computer Science","skills":["Python","HTML","CSS","JavaScript","SQL","Git"],"type":"Internship"}
    with database() as c:
        uid=c.execute("INSERT INTO users(email,password,profile,demo) VALUES(?,?,?,1)",(secrets.token_hex(16)+"@demo.invalid","",json.dumps(profile))).lastrowid
    session(response,uid,request)
    return {"ok":True}

@app.post("/api/logout")
def logout(request: Request,response: Response):
    token=request.cookies.get(SESSION_COOKIE)
    if token:
        with database() as c:
            row=c.execute("SELECT user_id FROM sessions WHERE token_hash=?",(token_hash(token),)).fetchone()
            c.execute("DELETE FROM sessions WHERE token_hash=?",(token_hash(token),))
            if row: c.execute("DELETE FROM users WHERE id=? AND demo=1",(row["user_id"],))
    response.delete_cookie(SESSION_COOKIE,path="/")
    return {"ok":True}

@app.get("/api/me")
def me(request: Request): return user_json(current_user(request))

@app.delete("/api/me")
def delete_account(request: Request,response: Response):
    row=current_user(request)
    with database() as c: c.execute("DELETE FROM users WHERE id=?",(row["id"],))
    response.delete_cookie(SESSION_COOKIE,path="/")
    return {"ok":True}

@app.put("/api/profile")
def save_profile(data:Profile,request:Request):
    row=current_user(request)
    profile=data.model_dump()
    profile["skills"]=list(dict.fromkeys(s.strip()[:80] for s in profile["skills"] if s.strip()))
    if profile["career"] not in ["Student / Fresher","Working Professional","Career Change"]: raise HTTPException(400,"Invalid career category.")
    if profile["type"] not in ["Any","Internship","Full-time"]: raise HTTPException(400,"Invalid job type.")
    with database() as c: c.execute("UPDATE users SET profile=? WHERE id=?",(json.dumps(profile),row["id"]))
    return profile

def extract_skills(text):
    found=[]
    for skill in SKILLS:
        for alias in ALIASES.get(skill,[skill]):
            # Prevent C from matching C++, C#, or arbitrary words; avoid Java in JavaScript.
            tail=r"(?![\w+#])" if skill=="C" else r"(?![\w])"
            if re.search(r"(?<![\w])"+re.escape(alias)+tail,text,re.I):
                found.append(skill);break
    return found

def read_resume(filename, raw):
    ext=Path(filename).suffix.lower()
    if ext==".txt": return raw.decode("utf-8-sig",errors="replace")
    if ext==".pdf":
        reader=PdfReader(io.BytesIO(raw))
        if reader.is_encrypted: raise ValueError("Encrypted PDFs are not supported.")
        if len(reader.pages)>30: raise ValueError("PDF must have 30 pages or fewer.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if ext==".docx":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(x.file_size for x in z.infolist())>25*1024*1024: raise ValueError("DOCX expands beyond the allowed size.")
        doc=Document(io.BytesIO(raw))
        parts=[p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.extend(cell.text for cell in row.cells)
        return "\n".join(parts)
    raise ValueError("Upload a PDF, DOCX or TXT file.")

@app.post("/api/resume")
async def resume(request:Request,file:UploadFile=File(...)):
    current_user(request)
    raw=await file.read(MAX_RESUME+1)
    await file.close()
    if len(raw)>MAX_RESUME: raise HTTPException(413,"Maximum resume size is 5 MB.")
    try:
        content=read_resume(file.filename or "",raw)
    except ValueError as e: raise HTTPException(400,str(e))
    except Exception: raise HTTPException(400,"Could not read this file. Try a valid PDF, DOCX or TXT resume.")
    if not content.strip(): raise HTTPException(422,"No text found. Scanned PDFs require OCR; use a text-based PDF or DOCX.")
    return {"skills":extract_skills(content[:200000]),"filename":Path(file.filename or "Resume").name,"characters":len(content),"note":"Review detected keywords before saving. Resume text is not stored."}

def safe_url(url):
    if not url: return ""
    parsed=urlparse(url)
    if parsed.scheme not in ["http","https"] or not parsed.netloc or parsed.username or parsed.password: raise HTTPException(400,"Enter a valid HTTP or HTTPS job URL.")
    return url

def jobs_catalog():
    return json.loads((ROOT/"jobs.json").read_text(encoding="utf-8"))

def normalize(skill): return skill.strip().casefold()

def match_job(job,profile):
    have={normalize(s) for s in profile["skills"]}
    required=list(dict.fromkeys(job["skills"]))
    matched=[s for s in required if normalize(s) in have]
    missing=[s for s in required if normalize(s) not in have]
    score=round(100*len(matched)/len(required)) if required else None
    return {**job,"matched":matched,"missing":missing,"score":score}

@app.get("/api/jobs")
def get_jobs(request:Request):
    profile=json.loads(current_user(request)["profile"])
    matched=[match_job(j,profile) for j in jobs_catalog()]
    return sorted(matched,key=lambda j:j["score"] if j["score"] is not None else -1,reverse=True)

class CompareJob(BaseModel):
    title:str=Field(min_length=1,max_length=150)
    company:str=Field(default="",max_length=150)
    description:str=Field(min_length=10,max_length=20000)
    url:str=Field(default="",max_length=2000)
    skills:list[str]=Field(default_factory=list,max_length=100)

@app.post("/api/compare")
def compare(data:CompareJob,request:Request):
    profile=json.loads(current_user(request)["profile"])
    required=list(dict.fromkeys(s.strip()[:80] for s in data.skills if s.strip())) or extract_skills(data.description)
    url=safe_url(data.url)
    job={"id":"custom-"+hashlib.sha256((data.title+"|"+data.company+"|"+url+"|"+data.description).encode()).hexdigest()[:24],"title":data.title,"company":data.company or "User-provided posting","location":"Not specified","type":"Custom","mode":"Not specified","level":"Not specified","description":data.description,"url":url,"skills":required,"demo":False}
    return match_job(job,profile)

class Application(BaseModel):
    job_key:str=Field(min_length=1,max_length=100)
    title:str=Field(min_length=1,max_length=150)
    company:str=Field(default="",max_length=150)
    url:str=Field(default="",max_length=2000)
    demo:bool=False

@app.get("/api/applications")
def applications(request:Request):
    uid=current_user(request)["id"]
    with database() as c: return [dict(r) for r in c.execute("SELECT id,job_key,title,company,url,status,notes,demo,updated FROM applications WHERE user_id=? ORDER BY updated DESC",(uid,))]

@app.post("/api/applications")
def add_application(data:Application,request:Request):
    uid=current_user(request)["id"]
    url=safe_url(data.url)
    with database() as c:
        c.execute("INSERT OR IGNORE INTO applications(user_id,job_key,title,company,url,status,notes,demo,updated) VALUES(?,?,?,?,?,?,?,?,?)",(uid,data.job_key,data.title,data.company,url,"Saved","",int(data.demo),int(time.time())))
    return {"ok":True}

class UpdateApplication(BaseModel):
    status:str
    notes:str=Field(default="",max_length=1000)

@app.put("/api/applications/{id}")
def update_application(id:int,data:UpdateApplication,request:Request):
    uid=current_user(request)["id"]
    if data.status not in STATUSES: raise HTTPException(400,"Invalid application status.")
    with database() as c:
        cur=c.execute("UPDATE applications SET status=?,notes=?,updated=? WHERE id=? AND user_id=?",(data.status,data.notes,int(time.time()),id,uid))
        if not cur.rowcount: raise HTTPException(404,"Application not found.")
    return {"ok":True}

@app.delete("/api/applications/{id}")
def delete_application(id:int,request:Request):
    uid=current_user(request)["id"]
    with database() as c:
        cur=c.execute("DELETE FROM applications WHERE id=? AND user_id=?",(id,uid))
        if not cur.rowcount: raise HTTPException(404,"Application not found.")
    return {"ok":True}

@app.get("/api/skills")
def skills(request:Request):
    current_user(request)
    return SKILLS
