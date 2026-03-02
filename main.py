"""
FOCOSA Hub — FastAPI + SQLite Backend
======================================
Run:  pip install fastapi uvicorn[standard] passlib[bcrypt] python-jose[cryptography] --break-system-packages
      python main.py

API docs: http://localhost:8000/docs
"""

from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr
from typing import Optional, List
from datetime import datetime, timedelta
from passlib.context import CryptContext
from jose import JWTError, jwt
import sqlite3
import os

# ─────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────
SECRET_KEY  = os.getenv("SECRET_KEY", "focosa-super-secret-key-change-in-prod")
ALGORITHM   = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 1 day
DB_PATH     = "focosa.db"

# use a pure-Python hashing scheme to avoid bcrypt compatibility issues on Windows
pwd_ctx = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
oauth2  = OAuth2PasswordBearer(tokenUrl="/auth/token")

app = FastAPI(title="FOCOSA Hub API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────
# DATABASE SETUP
# ─────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    c = conn.cursor()

    c.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name    TEXT    NOT NULL,
        email        TEXT    UNIQUE NOT NULL,
        password     TEXT    NOT NULL,
        matric_number TEXT,
        department   TEXT,
        level        TEXT,
        role         TEXT    NOT NULL DEFAULT 'student',
        is_verified  INTEGER NOT NULL DEFAULT 0,
        is_active    INTEGER NOT NULL DEFAULT 1,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS departments (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        name         TEXT    UNIQUE NOT NULL,
        code         TEXT    UNIQUE NOT NULL,
        hod          TEXT,
        description  TEXT,
        student_count INTEGER DEFAULT 0,
        course_count  INTEGER DEFAULT 0,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS lecturers (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        name         TEXT    NOT NULL,
        email        TEXT,
        department   TEXT,
        position     TEXT,
        office       TEXT,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS events (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        title        TEXT    NOT NULL,
        description  TEXT,
        date         TEXT,
        location     TEXT,
        status       TEXT    NOT NULL DEFAULT 'upcoming',
        created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS announcements (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        title        TEXT    NOT NULL,
        content      TEXT    NOT NULL,
        type         TEXT    NOT NULL DEFAULT 'General',
        is_active    INTEGER NOT NULL DEFAULT 1,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS resources (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        title        TEXT    NOT NULL,
        department   TEXT,
        level        TEXT,
        url          TEXT,
        downloads    INTEGER DEFAULT 0,
        uploaded_by  INTEGER REFERENCES users(id),
        created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS listings (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        title        TEXT    NOT NULL,
        description  TEXT,
        price        REAL    NOT NULL,
        category     TEXT,
        contact      TEXT,
        seller_id    INTEGER REFERENCES users(id),
        seller_name  TEXT,
        status       TEXT    NOT NULL DEFAULT 'pending',
        created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
    );
    """)

    # Seed default admin if no users exist
    row = conn.execute("SELECT COUNT(*) as cnt FROM users").fetchone()
    if row["cnt"] == 0:
        hashed = pwd_ctx.hash("admin123")
        conn.execute("""
            INSERT INTO users (full_name, email, password, role, is_verified)
            VALUES (?, ?, ?, ?, ?)
        """, ("FOCOSA Admin", "admin@focosa.edu.ng", hashed, "admin", 1))

        # Seed departments
        depts = [
            ("Computer Science",       "CSC", "Prof. Adeyemi",  420, 38),
            ("Software Engineering",   "SEN", "Dr. Okafor",     280, 32),
            ("Cybersecurity",          "CYB", "Dr. Ibrahim",    195, 28),
            ("Information Technology", "IFT", "Prof. Uche",     352, 35),
        ]
        conn.executemany("""
            INSERT OR IGNORE INTO departments (name, code, hod, student_count, course_count)
            VALUES (?, ?, ?, ?, ?)
        """, depts)

        # Seed lecturers
        lecturers = [
            ("Dr. Nkechi Okafor",  "nkechi@focosa.edu.ng",  "Computer Science",       "Senior Lecturer",    "Block A, Room 102"),
            ("Prof. Emeka Nwosu",  "emeka@focosa.edu.ng",   "Computer Science",       "Professor",          "Block A, Room 201"),
            ("Dr. Bola Adeyemi",   "bola@focosa.edu.ng",    "Information Technology", "Lecturer I",         "Block B, Room 105"),
            ("Mr. Usman Garba",    "usman@focosa.edu.ng",   "Cybersecurity",          "Assistant Lecturer", "Block C, Room 301"),
            ("Dr. Amaka Igwe",     "amaka@focosa.edu.ng",   "Software Engineering",   "Senior Lecturer",    "Block D, Room 210"),
        ]
        conn.executemany("""
            INSERT INTO lecturers (name, email, department, position, office)
            VALUES (?, ?, ?, ?, ?)
        """, lecturers)

        # Seed announcements
        ann = [
            ("Registration for 2025/2026 Session Now Open", "Registration is now open for all students.", "Important", 1),
            ("Faculty Week Celebration Kicks Off March 1st", "Join us for Faculty Week 2026!", "Event", 1),
            ("New Academic Resources Uploaded for 300L",    "Check the resources section for new materials.", "Resources", 1),
        ]
        conn.executemany("""
            INSERT INTO announcements (title, content, type, is_active)
            VALUES (?, ?, ?, ?)
        """, ann)

        # Seed events
        events = [
            ("FOCOSA Tech Summit 2026",    "Annual tech summit for computing students.", "2026-03-15", "Faculty Auditorium", "upcoming"),
            ("Hackathon: Build for Impact","48-hour hackathon competition.",             "2026-04-05", "CS Lab Complex",     "upcoming"),
            ("Faculty Career Fair",        "Connect with top tech companies.",           "2026-04-20", "Main Hall",          "upcoming"),
        ]
        conn.executemany("""
            INSERT INTO events (title, description, date, location, status)
            VALUES (?, ?, ?, ?, ?)
        """, events)

        # Seed resources
        resources = [
            ("CSC 301 - Data Structures Past Questions", "Computer Science",       "300L", None, 245),
            ("CYB 201 - Intro to Cybersecurity Notes",   "Cybersecurity",          "200L", None, 189),
            ("SEN 401 - Software Engineering Slides",    "Software Engineering",   "400L", None, 312),
            ("IFT 101 - Information Technology Handbook","Information Technology", "100L", None, 156),
        ]
        conn.executemany("""
            INSERT INTO resources (title, department, level, url, downloads)
            VALUES (?, ?, ?, ?, ?)
        """, resources)

        # Seed listings
        listings = [
            ("Engineering Mathematics Textbook", "Stroud 8th edition, lightly used.", 3500,   "Textbooks",   "08012345678", None, None, "approved"),
            ("HP Laptop - Core i5",              "HP EliteBook, 8GB RAM, 256GB SSD.", 185000, "Electronics", "08023456789", None, None, "approved"),
            ("Python Assignment Help",           "Help with Python, Java, web dev.",  2000,   "Services",    "08034567890", None, None, "approved"),
            ("Data Structures Notes",            "300L CSC handwritten notes.",        1000,   "Notes",       "08045678901", None, None, "pending"),
        ]
        conn.executemany("""
            INSERT INTO listings (title, description, price, category, contact, seller_id, seller_name, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, listings)

    conn.commit()
    conn.close()
    print("✅  Database initialised —", DB_PATH)

# ─────────────────────────────────────────────────────────
# AUTH HELPERS
# ─────────────────────────────────────────────────────────
def hash_password(pw: str) -> str:
    return pwd_ctx.hash(pw)

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_ctx.verify(plain, hashed)

def create_access_token(data: dict, expires_delta: timedelta = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2), db: sqlite3.Connection = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: int = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if user is None:
        raise credentials_exception
    return dict(user)

def require_admin(current_user=Depends(get_current_user)):
    if current_user["role"] not in ("admin",):
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user

# ─────────────────────────────────────────────────────────
# SCHEMAS (Pydantic)
# ─────────────────────────────────────────────────────────
class RegisterSchema(BaseModel):
    full_name:     str
    email:         str
    password:      str
    matric_number: Optional[str] = None
    department:    Optional[str] = None
    level:         Optional[str] = None
    role:          Optional[str] = "student"

class UserCreateSchema(RegisterSchema):
    pass

class AnnouncementCreate(BaseModel):
    title:     str
    content:   str
    type:      Optional[str] = "General"
    is_active: Optional[bool] = True

class EventCreate(BaseModel):
    title:       str
    description: Optional[str] = None
    date:        Optional[str] = None
    location:    Optional[str] = None
    status:      Optional[str] = "upcoming"

class ResourceCreate(BaseModel):
    title:      str
    department: Optional[str] = None
    level:      Optional[str] = None
    url:        Optional[str] = None

class DepartmentCreate(BaseModel):
    name:        str
    code:        str
    hod:         Optional[str] = None
    description: Optional[str] = None

class LecturerCreate(BaseModel):
    name:       str
    email:      Optional[str] = None
    department: Optional[str] = None
    position:   Optional[str] = None
    office:     Optional[str] = None

class ListingCreate(BaseModel):
    title:       str
    description: Optional[str] = None
    price:       float
    category:    Optional[str] = None
    contact:     Optional[str] = None

class TokenResponse(BaseModel):
    access_token: str
    token_type:   str
    user:         dict

# ─────────────────────────────────────────────────────────
# ROUTES — HEALTH
# ─────────────────────────────────────────────────────────
@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}

# ─────────────────────────────────────────────────────────
# ROUTES — AUTH
# ─────────────────────────────────────────────────────────
@app.post("/auth/register", tags=["Auth"])
def register(body: RegisterSchema, db: sqlite3.Connection = Depends(get_db)):
    existing = db.execute("SELECT id FROM users WHERE email=?", (body.email,)).fetchone()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    hashed = hash_password(body.password)
    cur = db.execute("""
        INSERT INTO users (full_name, email, password, matric_number, department, level, role)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (body.full_name, body.email, hashed, body.matric_number, body.department, body.level, body.role or "student"))
    db.commit()
    return {"id": cur.lastrowid, "message": "Registration successful. Await verification."}

@app.post("/auth/token", tags=["Auth"])
def login(form: OAuth2PasswordRequestForm = Depends(), db: sqlite3.Connection = Depends(get_db)):
    user = db.execute("SELECT * FROM users WHERE email=?", (form.username,)).fetchone()
    if not user or not verify_password(form.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user["is_active"]:
        raise HTTPException(status_code=403, detail="Account deactivated")
    token = create_access_token({"sub": user["id"], "role": user["role"]})
    return {"access_token": token, "token_type": "bearer",
            "user": {k: user[k] for k in ("id","full_name","email","role","department","level")}}

@app.get("/auth/me", tags=["Auth"])
def me(current_user=Depends(get_current_user)):
    return current_user

# ─────────────────────────────────────────────────────────
# ROUTES — USERS (admin)
# ─────────────────────────────────────────────────────────
@app.get("/users", tags=["Users"])
def list_users(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT id,full_name,email,department,level,role,is_verified,created_at FROM users ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]

@app.post("/users", tags=["Users"], status_code=201)
def create_user(body: UserCreateSchema, db: sqlite3.Connection = Depends(get_db)):
    if db.execute("SELECT id FROM users WHERE email=?", (body.email,)).fetchone():
        raise HTTPException(400, "Email already registered")
    hashed = hash_password(body.password)
    cur = db.execute("""
        INSERT INTO users (full_name, email, password, matric_number, department, level, role)
        VALUES (?,?,?,?,?,?,?)
    """, (body.full_name, body.email, hashed, body.matric_number, body.department, body.level, body.role or "student"))
    db.commit()
    return {"id": cur.lastrowid, "message": "User created"}

@app.delete("/users/{user_id}", tags=["Users"])
def delete_user(user_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM users WHERE id=?", (user_id,))
    db.commit()
    return {"message": "Deleted"}

# ─────────────────────────────────────────────────────────
# ROUTES — DEPARTMENTS
# ─────────────────────────────────────────────────────────
@app.get("/departments", tags=["Departments"])
def list_departments(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM departments ORDER BY name").fetchall()
    return [dict(r) for r in rows]

@app.post("/departments", tags=["Departments"], status_code=201)
def create_department(body: DepartmentCreate, db: sqlite3.Connection = Depends(get_db)):
    try:
        cur = db.execute("""
            INSERT INTO departments (name, code, hod, description)
            VALUES (?,?,?,?)
        """, (body.name, body.code.upper(), body.hod, body.description))
        db.commit()
        return {"id": cur.lastrowid, "message": "Department created"}
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Department name or code already exists")

@app.delete("/departments/{dept_id}", tags=["Departments"])
def delete_department(dept_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM departments WHERE id=?", (dept_id,))
    db.commit()
    return {"message": "Deleted"}

# ─────────────────────────────────────────────────────────
# ROUTES — LECTURERS
# ─────────────────────────────────────────────────────────
@app.get("/lecturers", tags=["Lecturers"])
def list_lecturers(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM lecturers ORDER BY name").fetchall()
    return [dict(r) for r in rows]

@app.post("/lecturers", tags=["Lecturers"], status_code=201)
def create_lecturer(body: LecturerCreate, db: sqlite3.Connection = Depends(get_db)):
    cur = db.execute("""
        INSERT INTO lecturers (name, email, department, position, office)
        VALUES (?,?,?,?,?)
    """, (body.name, body.email, body.department, body.position, body.office))
    db.commit()
    return {"id": cur.lastrowid, "message": "Lecturer added"}

@app.delete("/lecturers/{lec_id}", tags=["Lecturers"])
def delete_lecturer(lec_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM lecturers WHERE id=?", (lec_id,))
    db.commit()
    return {"message": "Deleted"}

# ─────────────────────────────────────────────────────────
# ROUTES — EVENTS
# ─────────────────────────────────────────────────────────
@app.get("/events", tags=["Events"])
def list_events(limit: int = 100, db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM events ORDER BY date ASC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]

@app.post("/events", tags=["Events"], status_code=201)
def create_event(body: EventCreate, db: sqlite3.Connection = Depends(get_db)):
    cur = db.execute("""
        INSERT INTO events (title, description, date, location, status)
        VALUES (?,?,?,?,?)
    """, (body.title, body.description, body.date, body.location, body.status or "upcoming"))
    db.commit()
    return {"id": cur.lastrowid, "message": "Event created"}

@app.delete("/events/{event_id}", tags=["Events"])
def delete_event(event_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM events WHERE id=?", (event_id,))
    db.commit()
    return {"message": "Deleted"}

# ─────────────────────────────────────────────────────────
# ROUTES — ANNOUNCEMENTS
# ─────────────────────────────────────────────────────────
@app.get("/announcements", tags=["Announcements"])
def list_announcements(limit: int = 100, db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM announcements ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]

@app.post("/announcements", tags=["Announcements"], status_code=201)
def create_announcement(body: AnnouncementCreate, db: sqlite3.Connection = Depends(get_db)):
    cur = db.execute("""
        INSERT INTO announcements (title, content, type, is_active)
        VALUES (?,?,?,?)
    """, (body.title, body.content, body.type, 1 if body.is_active else 0))
    db.commit()
    return {"id": cur.lastrowid, "message": "Announcement published"}

@app.delete("/announcements/{ann_id}", tags=["Announcements"])
def delete_announcement(ann_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM announcements WHERE id=?", (ann_id,))
    db.commit()
    return {"message": "Deleted"}

# ─────────────────────────────────────────────────────────
# ROUTES — RESOURCES
# ─────────────────────────────────────────────────────────
@app.get("/resources", tags=["Resources"])
def list_resources(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM resources ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]

@app.post("/resources", tags=["Resources"], status_code=201)
def create_resource(body: ResourceCreate, db: sqlite3.Connection = Depends(get_db)):
    cur = db.execute("""
        INSERT INTO resources (title, department, level, url)
        VALUES (?,?,?,?)
    """, (body.title, body.department, body.level, body.url))
    db.commit()
    return {"id": cur.lastrowid, "message": "Resource uploaded"}

@app.patch("/resources/{res_id}/download", tags=["Resources"])
def increment_download(res_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("UPDATE resources SET downloads = downloads + 1 WHERE id=?", (res_id,))
    db.commit()
    return {"message": "Download counted"}

@app.delete("/resources/{res_id}", tags=["Resources"])
def delete_resource(res_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM resources WHERE id=?", (res_id,))
    db.commit()
    return {"message": "Deleted"}

# ─────────────────────────────────────────────────────────
# ROUTES — MARKETPLACE LISTINGS
# ─────────────────────────────────────────────────────────
@app.get("/listings", tags=["Marketplace"])
def list_listings(status: Optional[str] = None, db: sqlite3.Connection = Depends(get_db)):
    if status:
        rows = db.execute("SELECT * FROM listings WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
    else:
        rows = db.execute("SELECT * FROM listings ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]

@app.post("/listings", tags=["Marketplace"], status_code=201)
def create_listing(body: ListingCreate, db: sqlite3.Connection = Depends(get_db)):
    cur = db.execute("""
        INSERT INTO listings (title, description, price, category, contact, status)
        VALUES (?,?,?,?,?,?)
    """, (body.title, body.description, body.price, body.category, body.contact, "pending"))
    db.commit()
    return {"id": cur.lastrowid, "message": "Listing submitted for review"}

@app.patch("/listings/{listing_id}/approve", tags=["Marketplace"])
def approve_listing(listing_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("UPDATE listings SET status='approved' WHERE id=?", (listing_id,))
    db.commit()
    return {"message": "Listing approved"}

@app.patch("/listings/{listing_id}/reject", tags=["Marketplace"])
def reject_listing(listing_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("UPDATE listings SET status='rejected' WHERE id=?", (listing_id,))
    db.commit()
    return {"message": "Listing rejected"}

@app.delete("/listings/{listing_id}", tags=["Marketplace"])
def delete_listing(listing_id: int, db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM listings WHERE id=?", (listing_id,))
    db.commit()
    return {"message": "Deleted"}

# ─────────────────────────────────────────────────────────
# ROUTES — ADMIN STATS
# ─────────────────────────────────────────────────────────
@app.get("/admin/stats", tags=["Admin"])
def admin_stats(db: sqlite3.Connection = Depends(get_db)):
    def count(table, where=""):
        sql = f"SELECT COUNT(*) as cnt FROM {table}"
        if where: sql += f" WHERE {where}"
        return db.execute(sql).fetchone()["cnt"]
    return {
        "users":         count("users"),
        "departments":   count("departments"),
        "lecturers":     count("lecturers"),
        "events":        count("events"),
        "announcements": count("announcements"),
        "resources":     count("resources"),
        "listings":      count("listings"),
        "pending_listings": count("listings", "status='pending'"),
    }

# ─────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    init_db()
    print("🚀  FOCOSA Hub API starting on http://localhost:8000")
    print("📚  Swagger docs:  http://localhost:8000/docs")
    print("🔑  Default admin: admin@focosa.edu.ng / admin123")
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
