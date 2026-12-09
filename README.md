# DeskFlow ITSM — Automated DevOps CI/CD Pipeline on AWS EC2

**Author:** Omkar Raju Joshi  
**Domain:** DevOps / Cloud Infrastructure & CI/CD Automation  
**Date:** December 2026  

---

## 1. Executive Summary
**DeskFlow ITSM** is a lightweight, full-stack IT Service Management (ITSM) web application built with Python FastAPI, SQLAlchemy, and Vanilla JavaScript, combining Jira-style Kanban workflows with ServiceNow-style incident management.

This project implements an automated **DevOps CI/CD pipeline** on **AWS EC2**. Every code push to the `main` branch on GitHub automatically triggers a **containerized Jenkins server** via a **GitHub Webhook**, which pulls the latest code, builds a fresh Docker image, replaces the running container, and prunes unused images.

---

## 2. Problem Statement & Objectives

### Problem Statement
Manual deployments over SSH are slow, error-prone, and difficult to reproduce across environments. Running `git pull`, reinstalling dependencies, and restarting services by hand increases downtime and operational risk.

### Objectives
- **Containerize** the DeskFlow ITSM application so it runs identically on local machines and cloud servers.
- **Automate** the build and deployment lifecycle using **Pipeline-as-Code (`Jenkinsfile`)** rather than manual UI-based Freestyle jobs.
- **Trigger deployments automatically** on every `git push` using GitHub Webhooks.
- **Isolate CI/CD tooling** by running Jenkins inside a Docker container with persistent storage and host Docker socket access.
- **Validate** the end-to-end pipeline by shipping a live UI feature (**Dark Mode**) without manual server intervention.

---

## 3. System Architecture & CI/CD Workflow

```text
Developer (Local VS Code)
      │
      │  1. git push origin main
      ▼
GitHub Repository (Source Code + Dockerfile + Jenkinsfile)
      │
      │  2. HTTP POST (GitHub Webhook)
      ▼
AWS EC2 Instance (Ubuntu 24.04 LTS, t3.small)
  ┌──────────────────────────────────────────────────────────┐
  │  Jenkins Container (Port 8080)                           │
  │   ├─ Stage 1: Checkout Code (SCM)                        │
  │   ├─ Stage 2: Build Docker Image (deskflow-itsm:latest)  │
  │   ├─ Stage 3: Stop/Remove Old Container & Run New        │
  │   └─ Post:    docker image prune -f                      │
  │                         │ (via /var/run/docker.sock)     │
  │                         ▼                                │
  │  DeskFlow ITSM Container (Port 8000, --restart always)   │
  └──────────────────────────────────────────────────────────┘
      │
      │  3. Live Application Served
      ▼
End Users (Browser -> http://<EC2_PUBLIC_IP>:8000)
```

---

## 4. Technology Stack & Infrastructure

| Layer | Tool / Technology | Purpose |
| :--- | :--- | :--- |
| **Cloud Compute** | AWS EC2 (`t3.small`, 2 vCPU, 2 GiB RAM) | Hosts Docker Engine, Jenkins, and the live application |
| **Operating System** | Ubuntu 24.04 LTS | Linux server environment |
| **Application Backend** | Python 3.13, FastAPI, Uvicorn, SQLAlchemy, SQLite | REST API, RBAC, priority matrix, and ticket storage |
| **Application Frontend** | HTML5, CSS3, Vanilla JavaScript | Dashboard, Kanban board, Ticket Queue, Dark Mode UI |
| **Containerization** | Docker (`Dockerfile`, `.dockerignore`) | Packaging the app and Jenkins server |
| **CI/CD Engine** | Jenkins LTS (Containerized) | Automated build and deployment orchestration |
| **Pipeline Definition** | Declarative `Jenkinsfile` (Groovy) | Version-controlled Pipeline-as-Code |
| **Version Control** | Git & GitHub (with Webhooks) | Source control and event-driven build triggers |

---

## 5. Repository & Server Folder Structure

### GitHub Repository (`deskflow-itsm`)
```text
deskflow-itsm/
├── app.py              # FastAPI backend, API routes, RBAC, and SQLite models
├── index.html          # Frontend UI (Dashboard, Kanban, Queue, Dark Mode)
├── requirements.txt    # Python package dependencies
├── Dockerfile          # Container build instructions for DeskFlow ITSM
├── .dockerignore       # Excludes .git, virtual envs, and local DB from image
├── .gitignore          # Excludes local DB, cache, and env files from Git
├── Jenkinsfile         # Declarative CI/CD pipeline
├── screenshots/        # Pipeline and live application screenshots
└── README.md           # Project documentation
```

### AWS EC2 Server Directory Layout
```text
/home/ubuntu/projects/
├── deskflow-itsm./     # Application files (managed via Git/Docker)
└── jenkins-docker/     # Separate folder for custom Jenkins Dockerfile
    └── Dockerfile
```
> **Design Note:** Keeping `jenkins-docker/` separate from the application repository prevents overwriting the application's `Dockerfile` and keeps server-level CI/CD tooling cleanly isolated from application source code.

---

## 6. Complete Source Code & Configuration Files

### 6.1 `requirements.txt`
```text
fastapi
uvicorn
sqlalchemy
```

### 6.2 `.gitignore`
```text
deskflow.db
__pycache__/
*.pyc
.venv/
.env
```

### 6.3 `.dockerignore`
```text
.git
env/
deskflow.db
__pycache__/
*.pyc
```

### 6.4 Application `Dockerfile`
```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py index.html ./
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
```

### 6.5 Custom Jenkins `Dockerfile` (`~/projects/jenkins-docker/Dockerfile`)
```dockerfile
FROM jenkins/jenkins:lts
USER root
RUN apt-get update && apt-get install -y docker.io && rm -rf /var/lib/apt/lists/*
USER jenkins
```

### 6.6 Declarative `Jenkinsfile`
```groovy
pipeline {
    agent any

    stages {
        stage('Checkout Code') {
            steps {
                checkout scm
            }
        }

        stage('Build Docker Image') {
            steps {
                sh 'docker build -t deskflow-itsm:latest .'
            }
        }

        stage('Deploy Container') {
            steps {
                sh '''
                docker stop deskflow-app || true
                docker rm deskflow-app || true
                docker run -d --name deskflow-app -p 8000:8000 --restart always deskflow-itsm:latest
                '''
            }
        }
    }

    post {
        always {
            sh 'docker image prune -f'
        }
    }
}
```

### 6.7 Backend Application (`app.py`)
<details>
<summary>Click to expand full <code>app.py</code> source code</summary>

```python
import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker

DATABASE_URL = "sqlite:///./deskflow.db"
SECRET_KEY = "local-dev-secret-key"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(120), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(20), nullable=False)
    team = Column(String(60), default="General")

class Ticket(Base):
    __tablename__ = "tickets"
    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(20), unique=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, default="")
    ticket_type = Column(String(30), default="Incident")
    status = Column(String(30), default="New")
    impact = Column(String(20), default="Medium")
    urgency = Column(String(20), default="Medium")
    priority = Column(String(20), default="P3 - Medium")
    assignment_group = Column(String(60), default="Service Desk")
    reporter_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    assignee_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    sla_due = Column(DateTime(timezone=True), nullable=False)

    reporter = relationship("User", foreign_keys=[reporter_id])
    assignee = relationship("User", foreign_keys=[assignee_id])
    comments = relationship("Comment", back_populates="ticket", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="ticket", cascade="all, delete-orphan")

class Comment(Base):
    __tablename__ = "comments"
    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), nullable=False)
    author_name = Column(String(100), nullable=False)
    author_role = Column(String(20), nullable=False)
    text = Column(Text, nullable=False)
    is_internal = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    ticket = relationship("Ticket", back_populates="comments")

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), nullable=False)
    actor = Column(String(100), nullable=False)
    action = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    ticket = relationship("Ticket", back_populates="audit_logs")

class KBArticle(Base):
    __tablename__ = "kb_articles"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    category = Column(String(60), default="General")
    content = Column(Text, nullable=False)

Base.metadata.create_all(bind=engine)

def hash_password(password: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), b"deskflow_salt_v1", 100000).hex()

def create_token(user: User) -> str:
    payload = {"uid": user.id, "role": user.role, "exp": int(time.time()) + 86400}
    b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    sig = hmac.new(SECRET_KEY.encode(), b64.encode(), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"

def verify_token(token: str) -> dict:
    try:
        b64, sig = token.split(".")
        expected = hmac.new(SECRET_KEY.encode(), b64.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError()
        payload = json.loads(base64.urlsafe_b64decode(b64.encode()).decode())
        if payload["exp"] < int(time.time()):
            raise ValueError()
        return payload
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

def calculate_priority(impact: str, urgency: str) -> tuple[str, int]:
    score = {"High": 3, "Medium": 2, "Low": 1}
    total = score.get(impact, 2) + score.get(urgency, 2)
    if total == 6:
        return "P1 - Critical", 4
    if total == 5:
        return "P2 - High", 8
    if total in (3, 4):
        return "P3 - Medium", 24
    return "P4 - Low", 72

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_current_user(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    payload = verify_token(authorization.split(" ", 1)[1])
    user = db.query(User).filter(User.id == payload["uid"]).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user

def serialize_ticket(t: Ticket, include_details: bool = False, user_role: str = "Employee") -> dict:
    data = {
        "id": t.id,
        "key": t.key,
        "title": t.title,
        "description": t.description,
        "ticket_type": t.ticket_type,
        "status": t.status,
        "impact": t.impact,
        "urgency": t.urgency,
        "priority": t.priority,
        "assignment_group": t.assignment_group,
        "reporter_id": t.reporter_id,
        "reporter_name": t.reporter.name if t.reporter else "Unknown",
        "assignee_id": t.assignee_id,
        "assignee_name": t.assignee.name if t.assignee else "Unassigned",
        "created_at": t.created_at.isoformat(),
        "sla_due": t.sla_due.isoformat(),
    }
    if include_details:
        data["comments"] = [
            {
                "id": c.id,
                "author_name": c.author_name,
                "author_role": c.author_role,
                "text": c.text,
                "is_internal": c.is_internal,
                "created_at": c.created_at.isoformat(),
            }
            for c in sorted(t.comments, key=lambda x: x.id)
            if not (c.is_internal and user_role == "Employee")
        ]
        data["audit_logs"] = [
            {
                "id": l.id,
                "actor": l.actor,
                "action": l.action,
                "created_at": l.created_at.isoformat(),
            }
            for l in sorted(t.audit_logs, key=lambda x: x.id, reverse=True)
        ]
    return data

def seed_data():
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            users = [
                User(name="Omkar Joshi", email="admin@deskflow.io", password_hash=hash_password("admin123"), role="Admin", team="IT Leadership"),
                User(name="Aarav Sharma", email="agent1@deskflow.io", password_hash=hash_password("agent123"), role="Agent", team="Cloud & DevOps"),
                User(name="Priya Patel", email="agent2@deskflow.io", password_hash=hash_password("agent123"), role="Agent", team="Network & Security"),
                User(name="Rohan Verma", email="emp@deskflow.io", password_hash=hash_password("emp123"), role="Employee", team="Finance"),
            ]
            db.add_all(users)
            db.commit()

            admin, agent1, agent2, emp = users
            now = datetime.now(timezone.utc)
            samples = [
                ("INC-1001", "Production VPN gateway dropping packets", "Remote employees lose VPN every 15 minutes.", "Incident", "In Progress", "High", "High", "Network & Security", emp.id, agent2.id),
                ("INC-1002", "Docker build pipeline failing on Jenkins agent", "Out of memory error during image build.", "Bug", "New", "High", "Medium", "Cloud & DevOps", admin.id, agent1.id),
                ("REQ-1003", "Provision AWS EC2 staging server for QA", "Need t3.micro Ubuntu instance with port 80 open.", "Service Request", "In Review", "Medium", "Medium", "Cloud & DevOps", emp.id, agent1.id),
                ("CHG-1004", "Upgrade PostgreSQL container to 18-alpine", "Scheduled maintenance window for DB upgrade.", "Change", "Resolved", "Low", "Low", "Cloud & DevOps", admin.id, admin.id),
            ]
            for key, title, desc, ttype, status, imp, urg, grp, rep_id, ass_id in samples:
                prio, sla_h = calculate_priority(imp, urg)
                t = Ticket(
                    key=key, title=title, description=desc, ticket_type=ttype, status=status,
                    impact=imp, urgency=urg, priority=prio, assignment_group=grp,
                    reporter_id=rep_id, assignee_id=ass_id, sla_due=now + timedelta(hours=sla_h)
                )
                db.add(t)
                db.flush()
                db.add(AuditLog(ticket_id=t.id, actor="System", action=f"Ticket {key} created ({prio})"))
            db.commit()

        if db.query(KBArticle).count() == 0:
            db.add_all([
                KBArticle(title="How to Reset Corporate VPN & MFA Token", category="Network", content="1. Open Self-Service Portal.\n2. Click Security -> Reset MFA.\n3. Reconnect VPN."),
                KBArticle(title="Requesting AWS EC2 & Docker Access", category="Cloud & DevOps", content="Submit a Service Request to Cloud & DevOps with your IAM username and required ports."),
                KBArticle(title="ITSM Priority Matrix & SLA Policy", category="ITSM Policy", content="P1 Critical: 4h SLA\nP2 High: 8h SLA\nP3 Medium: 24h SLA\nP4 Low: 72h SLA."),
            ])
            db.commit()
    finally:
        db.close()

seed_data()

app = FastAPI(title="DeskFlow ITSM Local")

class LoginRequest(BaseModel):
    email: str
    password: str

class TicketCreate(BaseModel):
    title: str
    description: str = ""
    ticket_type: str = "Incident"
    impact: str = "Medium"
    urgency: str = "Medium"
    assignment_group: str = "Service Desk"
    assignee_id: Optional[int] = None

class TicketUpdate(BaseModel):
    status: Optional[str] = None
    assignee_id: Optional[int] = None
    assignment_group: Optional[str] = None
    impact: Optional[str] = None
    urgency: Optional[str] = None

class CommentCreate(BaseModel):
    text: str
    is_internal: bool = False

@app.get("/")
def serve_home():
    return FileResponse("index.html")

@app.get("/api/health")
def health():
    return {"status": "ok", "service": "deskflow-itsm"}

@app.post("/api/auth/login")
def login(data: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email.strip().lower()).first()
    if not user or user.password_hash != hash_password(data.password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {
        "token": create_token(user),
        "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "team": user.team},
    }

@app.get("/api/users")
def list_users(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [{"id": u.id, "name": u.name, "email": u.email, "role": u.role, "team": u.team} for u in db.query(User).order_by(User.id).all()]

@app.get("/api/tickets")
def list_tickets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [serialize_ticket(t) for t in db.query(Ticket).order_by(Ticket.id.desc()).all()]

@app.get("/api/tickets/{ticket_id}")
def get_ticket(ticket_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return serialize_ticket(t, include_details=True, user_role=user.role)

@app.post("/api/tickets")
def create_ticket(item: TicketCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prio, sla_h = calculate_priority(item.impact, item.urgency)
    prefix = {"Incident": "INC", "Service Request": "REQ", "Bug": "BUG", "Change": "CHG"}.get(item.ticket_type, "INC")
    next_num = 1001 + db.query(Ticket).count()
    t = Ticket(
        key=f"{prefix}-{next_num}",
        title=item.title.strip(),
        description=item.description.strip(),
        ticket_type=item.ticket_type,
        status="New",
        impact=item.impact,
        urgency=item.urgency,
        priority=prio,
        assignment_group=item.assignment_group,
        reporter_id=user.id,
        assignee_id=item.assignee_id,
        sla_due=datetime.now(timezone.utc) + timedelta(hours=sla_h),
    )
    db.add(t)
    db.flush()
    db.add(AuditLog(ticket_id=t.id, actor=user.name, action=f"Created ticket ({prio})"))
    db.commit()
    db.refresh(t)
    return serialize_ticket(t, include_details=True, user_role=user.role)

@app.patch("/api/tickets/{ticket_id}")
def update_ticket(ticket_id: int, data: TicketUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if user.role == "Employee" and t.reporter_id != user.id:
        raise HTTPException(status_code=403, detail="Only Agents/Admins can modify other users' tickets")
    if data.status and data.status != t.status:
        old = t.status
        t.status = data.status
        db.add(AuditLog(ticket_id=t.id, actor=user.name, action=f"Changed status: {old} -> {data.status}"))
    if data.assignee_id is not None and data.assignee_id != t.assignee_id:
        t.assignee_id = data.assignee_id if data.assignee_id != 0 else None
        target = db.query(User).filter(User.id == t.assignee_id).first() if t.assignee_id else None
        db.add(AuditLog(ticket_id=t.id, actor=user.name, action=f"Assigned to {target.name if target else 'Unassigned'}"))
    db.commit()
    db.refresh(t)
    return serialize_ticket(t, include_details=True, user_role=user.role)

@app.post("/api/tickets/{ticket_id}/comments")
def add_comment(ticket_id: int, data: CommentCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Ticket not found")
    is_internal = data.is_internal if user.role in ("Admin", "Agent") else False
    db.add(Comment(ticket_id=t.id, author_name=user.name, author_role=user.role, text=data.text.strip(), is_internal=is_internal))
    db.add(AuditLog(ticket_id=t.id, actor=user.name, action="Added Internal Work Note" if is_internal else "Added Public Reply"))
    db.commit()
    db.refresh(t)
    return serialize_ticket(t, include_details=True, user_role=user.role)

@app.get("/api/kb")
def list_kb(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [{"id": a.id, "title": a.title, "category": a.category, "content": a.content} for a in db.query(KBArticle).order_by(KBArticle.id.desc()).all()]
```
</details>

### 6.8 Frontend Application (`index.html`)
<details>
<summary>Click to expand full <code>index.html</code> source code (with Dark Mode)</summary>

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>DeskFlow ITSM</title>
  <style>
    :root {
      --blue-700: #1d4ed8; --blue-600: #2563eb; --blue-50: #eff6ff;
      --slate-900: #0f172a; --slate-700: #334155; --slate-500: #64748b;
      --slate-200: #e2e8f0; --bg: #f8fafc; --white: #ffffff; --red: #dc2626;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
    body { background: var(--bg); color: var(--slate-900); min-height: 100vh; }
    .hidden { display: none !important; }
    #loginView { min-height: 100vh; display: flex; flex-direction: column; justify-content: center; align-items: center; background: linear-gradient(135deg, #eff6ff 0%, #dbeafe 100%); padding: 20px; }
    .login-card { background: var(--white); width: 100%; max-width: 420px; padding: 32px; border-radius: 14px; box-shadow: 0 12px 30px rgba(37, 99, 235, 0.12); border: 1px solid var(--slate-200); }
    .brand { font-size: 22px; font-weight: 800; color: var(--blue-700); margin-bottom: 6px; }
    .subtitle { color: var(--slate-500); font-size: 13px; margin-bottom: 22px; }
    .field { margin-bottom: 14px; }
    .field label { display: block; font-size: 12px; font-weight: 600; color: var(--slate-700); margin-bottom: 5px; }
    input, select, textarea { width: 100%; padding: 10px 12px; border: 1px solid var(--slate-200); border-radius: 8px; font-size: 14px; outline: none; background: var(--white); }
    input:focus, select:focus, textarea:focus { border-color: var(--blue-600); box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12); }
    .btn { padding: 10px 16px; border: none; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer; }
    .btn-primary { background: var(--blue-600); color: #fff; }
    .btn-primary:hover { background: var(--blue-700); }
    .btn-outline { background: var(--white); color: var(--slate-700); border: 1px solid var(--slate-200); }
    .demo-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 14px; }
    .demo-btn { padding: 8px; font-size: 12px; background: var(--blue-50); color: var(--blue-700); border: 1px solid #bfdbfe; border-radius: 8px; cursor: pointer; font-weight: 600; }
    .error-msg { color: var(--red); font-size: 13px; margin-bottom: 12px; }
    #appView { display: flex; min-height: 100vh; }
    .sidebar { width: 230px; background: var(--white); border-right: 1px solid var(--slate-200); padding: 20px 14px; display: flex; flex-direction: column; }
    .nav-btn { text-align: left; background: transparent; border: none; padding: 11px 14px; border-radius: 8px; font-size: 14px; font-weight: 600; color: var(--slate-700); cursor: pointer; margin-bottom: 6px; }
    .nav-btn.active, .nav-btn:hover { background: var(--blue-50); color: var(--blue-700); }
    .main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
    .topbar { background: var(--white); border-bottom: 1px solid var(--slate-200); padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; }
    .content { padding: 24px; flex: 1; }
    .footer { text-align: center; padding: 14px; font-size: 13px; color: var(--slate-500); border-top: 1px solid var(--slate-200); background: var(--white); }
    .footer strong { color: var(--blue-700); }
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 16px; margin-bottom: 24px; }
    .card { background: var(--white); border: 1px solid var(--slate-200); border-radius: 12px; padding: 18px; }
    .kpi-label { font-size: 12px; color: var(--slate-500); font-weight: 600; text-transform: uppercase; }
    .kpi-val { font-size: 28px; font-weight: 800; color: var(--blue-700); margin-top: 6px; }
    .filters { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 16px; }
    .filters input, .filters select { width: auto; min-width: 160px; }
    table { width: 100%; border-collapse: collapse; background: var(--white); border-radius: 12px; overflow: hidden; border: 1px solid var(--slate-200); }
    th, td { padding: 12px 14px; text-align: left; border-bottom: 1px solid var(--slate-200); font-size: 13px; }
    th { background: var(--blue-50); color: var(--blue-700); font-weight: 700; }
    tr:hover td { background: #f8fafc; cursor: pointer; }
    .badge { display: inline-block; padding: 3px 9px; border-radius: 99px; font-size: 11px; font-weight: 700; }
    .p1 { background: #fee2e2; color: #b91c1c; }
    .p2 { background: #ffedd5; color: #c2410c; }
    .p3 { background: #dbeafe; color: #1d4ed8; }
    .p4 { background: #dcfce7; color: #15803d; }
    .kanban { display: grid; grid-template-columns: repeat(5, minmax(210px, 1fr)); gap: 14px; overflow-x: auto; }
    .col { background: #f1f5f9; border-radius: 12px; padding: 12px; min-height: 460px; }
    .col-head { font-size: 13px; font-weight: 700; color: var(--slate-700); margin-bottom: 12px; display: flex; justify-content: space-between; }
    .k-card { background: var(--white); border: 1px solid var(--slate-200); border-radius: 10px; padding: 12px; margin-bottom: 10px; cursor: grab; }
    .overlay { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45); display: flex; justify-content: center; align-items: center; z-index: 50; }
    .modal { background: var(--white); width: 95%; max-width: 520px; border-radius: 14px; padding: 24px; max-height: 90vh; overflow-y: auto; }
    .drawer-wrap { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45); display: flex; justify-content: flex-end; z-index: 60; }
    .drawer { background: var(--white); width: 95%; max-width: 540px; height: 100%; overflow-y: auto; padding: 24px; display: flex; flex-direction: column; gap: 16px; }
    .note { padding: 10px 12px; border-radius: 8px; border: 1px solid var(--slate-200); margin-bottom: 8px; font-size: 13px; }
    .note.internal { background: #fffbeb; border-color: #fde68a; }
    .audit-item { font-size: 12px; color: var(--slate-500); padding: 6px 0; border-bottom: 1px dashed var(--slate-200); }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  </style>
</head>
<body>
<div id="loginView">
  <div class="login-card">
    <div class="brand">DeskFlow ITSM</div>
    <div class="subtitle">Jira + ServiceNow Enterprise IT Ticketing</div>
    <div id="loginErr" class="error-msg hidden"></div>
    <div class="field"><label>Email</label><input id="loginEmail" type="email" value="admin@deskflow.io" /></div>
    <div class="field"><label>Password</label><input id="loginPass" type="password" value="admin123" /></div>
    <button class="btn btn-primary" style="width:100%" onclick="doLogin()">Sign In</button>
    <div class="demo-grid">
      <button class="demo-btn" onclick="quickLogin('admin@deskflow.io','admin123')">Admin (Omkar)</button>
      <button class="demo-btn" onclick="quickLogin('agent1@deskflow.io','agent123')">Agent (Aarav)</button>
      <button class="demo-btn" onclick="quickLogin('agent2@deskflow.io','agent123')">Agent (Priya)</button>
      <button class="demo-btn" onclick="quickLogin('emp@deskflow.io','emp123')">Employee (Rohan)</button>
    </div>
  </div>
  <div style="margin-top:20px; font-size:13px; color:#475569;">Design by <strong style="color:#1d4ed8;">Omkar Joshi</strong></div>
</div>

<div id="appView" class="hidden">
  <aside class="sidebar">
    <div class="brand" style="padding:0 10px 18px;">DeskFlow ITSM</div>
    <button class="nav-btn active" onclick="switchTab('dashboard', this)">Dashboard</button>
    <button class="nav-btn" onclick="switchTab('queue', this)">Ticket Queue</button>
    <button class="nav-btn" onclick="switchTab('kanban', this)">Kanban Board</button>
    <button class="nav-btn" onclick="switchTab('kb', this)">Knowledge Base</button>
    <div style="margin-top:auto; padding-top:16px; border-top:1px solid var(--slate-200);">
      <div id="userInfo" style="font-size:13px; font-weight:700;"></div>
      <div id="userRole" style="font-size:12px; color:var(--slate-500); margin-bottom:10px;"></div>
      <button class="btn btn-outline" style="width:100%;" onclick="logout()">Logout</button>
    </div>
  </aside>

  <div class="main">
    <header class="topbar">
      <h2 id="pageTitle" style="font-size:18px;">Dashboard</h2>
      <button class="btn btn-primary" onclick="openCreateModal()">+ New Ticket</button>
    </header>
    <main class="content">
      <section id="tab-dashboard">
        <div class="kpi-grid" id="kpiGrid"></div>
        <div class="card"><h3 style="margin-bottom:12px; font-size:15px;">Recent Tickets</h3><div id="recentList"></div></div>
      </section>
      <section id="tab-queue" class="hidden">
        <div class="filters">
          <input id="fSearch" placeholder="Search ticket key or title..." oninput="renderQueue()" />
          <select id="fStatus" onchange="renderQueue()">
            <option value="">All Statuses</option><option>New</option><option>In Progress</option><option>In Review</option><option>Resolved</option><option>Closed</option>
          </select>
          <select id="fAssignee" onchange="renderQueue()"><option value="">All Assignees</option></select>
        </div>
        <table>
          <thead><tr><th>Key</th><th>Title</th><th>Type</th><th>Priority</th><th>Status</th><th>Assignee</th><th>Group</th></tr></thead>
          <tbody id="queueBody"></tbody>
        </table>
      </section>
      <section id="tab-kanban" class="hidden"><div class="kanban" id="kanbanBoard"></div></section>
      <section id="tab-kb" class="hidden"><div id="kbList" style="display:grid; gap:14px;"></div></section>
    </main>
    <footer class="footer">Design by <strong>Omkar Joshi</strong></footer>
  </div>
</div>

<div id="createModal" class="overlay hidden">
  <div class="modal">
    <h3 style="margin-bottom:14px;">Create IT Ticket</h3>
    <div class="field"><label>Title</label><input id="cTitle" placeholder="Short summary of the issue..." /></div>
    <div class="field"><label>Description</label><textarea id="cDesc" rows="3"></textarea></div>
    <div class="row">
      <div class="field"><label>Type</label><select id="cType"><option>Incident</option><option>Service Request</option><option>Bug</option><option>Change</option></select></div>
      <div class="field"><label>Assignment Group</label><select id="cGroup"><option>Service Desk</option><option>Cloud & DevOps</option><option>Network & Security</option></select></div>
    </div>
    <div class="row">
      <div class="field"><label>Impact</label><select id="cImpact" onchange="previewPrio()"><option>High</option><option selected>Medium</option><option>Low</option></select></div>
      <div class="field"><label>Urgency</label><select id="cUrgency" onchange="previewPrio()"><option>High</option><option selected>Medium</option><option>Low</option></select></div>
    </div>
    <div class="field"><label>Assign to Specific User</label><select id="cAssignee"></select></div>
    <div style="font-size:13px; margin-bottom:16px;">Priority: <strong id="prioPreview" style="color:var(--blue-700);">P3 - Medium (24h SLA)</strong></div>
    <div style="display:flex; justify-content:flex-end; gap:10px;">
      <button class="btn btn-outline" onclick="closeCreateModal()">Cancel</button>
      <button class="btn btn-primary" onclick="submitTicket()">Create Ticket</button>
    </div>
  </div>
</div>

<div id="detailDrawer" class="drawer-wrap hidden"><div class="drawer" id="drawerContent"></div></div>

<script>
  let token = localStorage.getItem('df_token') || '';
  let currentUser = JSON.parse(localStorage.getItem('df_user') || 'null');
  let users = [], tickets = [], activeTicketId = null;
  const STATUSES = ['New', 'In Progress', 'In Review', 'Resolved', 'Closed'];

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      ...opts,
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}) }
    });
    if (res.status === 401) { logout(); throw new Error('Unauthorized'); }
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Request failed');
    return data;
  }

  function quickLogin(email, pass) {
    document.getElementById('loginEmail').value = email;
    document.getElementById('loginPass').value = pass;
    doLogin();
  }

  async function doLogin() {
    const err = document.getElementById('loginErr');
    err.classList.add('hidden');
    try {
      const data = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: document.getElementById('loginEmail').value, password: document.getElementById('loginPass').value })
      });
      token = data.token; currentUser = data.user;
      localStorage.setItem('df_token', token); localStorage.setItem('df_user', JSON.stringify(currentUser));
      initApp();
    } catch (e) { err.textContent = e.message; err.classList.remove('hidden'); }
  }

  function logout() {
    token = ''; currentUser = null;
    localStorage.removeItem('df_token'); localStorage.removeItem('df_user');
    document.getElementById('appView').classList.add('hidden');
    document.getElementById('loginView').classList.remove('hidden');
  }

  async function initApp() {
    document.getElementById('loginView').classList.add('hidden');
    document.getElementById('appView').classList.remove('hidden');
    document.getElementById('userInfo').textContent = currentUser.name;
    document.getElementById('userRole').textContent = `${currentUser.role} • ${currentUser.team}`;
    users = await api('/api/users');
    document.getElementById('cAssignee').innerHTML = '<option value="">Unassigned</option>' + users.map(u => `<option value="${u.id}">${u.name} (${u.role})</option>`).join('');
    document.getElementById('fAssignee').innerHTML = '<option value="">All Assignees</option>' + users.map(u => `<option value="${u.id}">${u.name}</option>`).join('');
    await refreshData();
  }

  async function refreshData() {
    tickets = await api('/api/tickets');
    renderDashboard(); renderQueue(); renderKanban();
    const kb = await api('/api/kb');
    document.getElementById('kbList').innerHTML = kb.map(a => `<div class="card"><span class="badge p3">${a.category}</span><h3 style="margin:8px 0;">${a.title}</h3><p style="font-size:13px; white-space:pre-line;">${a.content}</p></div>`).join('');
  }

  function prioClass(p) { return p.startsWith('P1') ? 'p1' : p.startsWith('P2') ? 'p2' : p.startsWith('P3') ? 'p3' : 'p4'; }

  function renderDashboard() {
    const open = tickets.filter(t => !['Resolved', 'Closed'].includes(t.status)).length;
    const p1 = tickets.filter(t => t.priority.startsWith('P1') && t.status !== 'Closed').length;
    const mine = tickets.filter(t => t.assignee_id === currentUser.id).length;
    document.getElementById('kpiGrid').innerHTML = `
      <div class="card"><div class="kpi-label">Total Tickets</div><div class="kpi-val">${tickets.length}</div></div>
      <div class="card"><div class="kpi-label">Open Queue</div><div class="kpi-val">${open}</div></div>
      <div class="card"><div class="kpi-label">P1 Critical</div><div class="kpi-val" style="color:var(--red)">${p1}</div></div>
      <div class="card"><div class="kpi-label">Assigned to Me</div><div class="kpi-val">${mine}</div></div>`;
    document.getElementById('recentList').innerHTML = tickets.slice(0, 6).map(t => `
      <div onclick="openDrawer(${t.id})" style="display:flex; justify-content:space-between; padding:10px 0; border-bottom:1px solid var(--slate-200); cursor:pointer;">
        <div><strong>${t.key}</strong> — ${t.title}</div>
        <div><span class="badge ${prioClass(t.priority)}">${t.priority}</span> <span style="font-size:12px; color:var(--slate-500); margin-left:8px;">${t.assignee_name}</span></div>
      </div>`).join('');
  }

  function renderQueue() {
    const q = document.getElementById('fSearch').value.toLowerCase();
    const st = document.getElementById('fStatus').value;
    const asg = document.getElementById('fAssignee').value;
    document.getElementById('queueBody').innerHTML = tickets.filter(t =>
      (!q || t.title.toLowerCase().includes(q) || t.key.toLowerCase().includes(q)) &&
      (!st || t.status === st) && (!asg || String(t.assignee_id) === asg)
    ).map(t => `<tr onclick="openDrawer(${t.id})"><td><strong>${t.key}</strong></td><td>${t.title}</td><td>${t.ticket_type}</td><td><span class="badge ${prioClass(t.priority)}">${t.priority}</span></td><td>${t.status}</td><td>${t.assignee_name}</td><td>${t.assignment_group}</td></tr>`).join('');
  }

  function renderKanban() {
    document.getElementById('kanbanBoard').innerHTML = STATUSES.map(st => {
      const colTickets = tickets.filter(t => t.status === st);
      return `<div class="col" ondragover="event.preventDefault()" ondrop="onDropStatus(event, '${st}')">
        <div class="col-head"><span>${st}</span><span>${colTickets.length}</span></div>${colTickets.map(t => `<div class="k-card" draggable="true" ondragstart="event.dataTransfer.setData('text/plain', ${t.id})" onclick="openDrawer(${t.id})">
          <div style="display:flex; justify-content:space-between; margin-bottom:6px;"><strong style="font-size:12px; color:var(--blue-700);">${t.key}</strong><span class="badge ${prioClass(t.priority)}">${t.priority.split(' ')[0]}</span></div>
          <div style="font-size:13px; font-weight:600; margin-bottom:8px;">${t.title}</div>
          <div style="font-size:11px; color:var(--slate-500);">Assignee: ${t.assignee_name}</div>
        </div>`).join('')}
      </div>`;
    }).join('');
  }

  async function onDropStatus(e, newStatus) {
    e.preventDefault();
    try { await api(`/api/tickets/${Number(e.dataTransfer.getData('text/plain'))}`, { method: 'PATCH', body: JSON.stringify({ status: newStatus }) }); await refreshData(); } catch (err) { alert(err.message); }
  }

  function switchTab(tab, btn) {
    ['dashboard', 'queue', 'kanban', 'kb'].forEach(t => document.getElementById('tab-' + t).classList.add('hidden'));
    document.getElementById('tab-' + tab).classList.remove('hidden');
    document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('pageTitle').textContent = btn.textContent;
  }

  function previewPrio() {
    const s = { High: 3, Medium: 2, Low: 1 };
    const map = { 6: 'P1 - Critical (4h SLA)', 5: 'P2 - High (8h SLA)', 4: 'P3 - Medium (24h SLA)', 3: 'P3 - Medium (24h SLA)', 2: 'P4 - Low (72h SLA)' };
    document.getElementById('prioPreview').textContent = map[s[document.getElementById('cImpact').value] + s[document.getElementById('cUrgency').value]];
  }

  function openCreateModal() { document.getElementById('createModal').classList.remove('hidden'); }
  function closeCreateModal() { document.getElementById('createModal').classList.add('hidden'); }

  async function submitTicket() {
    const title = document.getElementById('cTitle').value.trim();
    if (!title) return alert('Title is required');
    const assigneeVal = document.getElementById('cAssignee').value;
    await api('/api/tickets', { method: 'POST', body: JSON.stringify({ title, description: document.getElementById('cDesc').value, ticket_type: document.getElementById('cType').value, impact: document.getElementById('cImpact').value, urgency: document.getElementById('cUrgency').value, assignment_group: document.getElementById('cGroup').value, assignee_id: assigneeVal ? Number(assigneeVal) : null }) });
    document.getElementById('cTitle').value = ''; document.getElementById('cDesc').value = '';
    closeCreateModal(); await refreshData();
  }

  async function openDrawer(id) {
    activeTicketId = id; const t = await api(`/api/tickets/${id}`);
    const isStaff = currentUser.role !== 'Employee';
    document.getElementById('drawerContent').innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center;"><h3>${t.key} — ${t.ticket_type}</h3><button class="btn btn-outline" onclick="closeDrawer()">Close</button></div>
      <div><div style="font-size:17px; font-weight:700; margin-bottom:6px;">${t.title}</div><p style="font-size:13px;">${t.description || 'No description.'}</p><div style="font-size:12px; color:var(--slate-500); margin-top:8px;">SLA Due: ${new Date(t.sla_due).toLocaleString()}</div></div>
      <div class="row">
        <div class="field"><label>Status</label><select id="dStatus" ${!isStaff ? 'disabled' : ''} onchange="updateDetail()">${STATUSES.map(s => `<option ${t.status === s ? 'selected' : ''}>${s}</option>`).join('')}</select></div>
        <div class="field"><label>Assigned User</label><select id="dAssignee" ${!isStaff ? 'disabled' : ''} onchange="updateDetail()"><option value="0">Unassigned</option>${users.map(u => `<option value="${u.id}" ${t.assignee_id === u.id ? 'selected' : ''}>${u.name}</option>`).join('')}</select></div>
      </div>
      <div>
        <h4 style="margin-bottom:8px;">Comments & Work Notes</h4>
        ${t.comments.length ? t.comments.map(c => `<div class="note ${c.is_internal ? 'internal' : ''}"><strong>${c.author_name}</strong> (${c.is_internal ? 'Internal' : 'Public'})<div style="margin-top:4px;">${c.text}</div></div>`).join('') : '<p style="font-size:13px; color:var(--slate-500);">No comments yet.</p>'}
        <textarea id="dComment" rows="2" placeholder="Write a reply or work note..." style="margin-top:8px;"></textarea>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:8px;">
          ${isStaff ? '<label style="font-size:12px; display:flex; align-items:center; gap:6px;"><input type="checkbox" id="dInternal" style="width:auto;" /> Internal Work Note</label>' : '<span></span>'}
          <button class="btn btn-primary" onclick="postComment()">Post</button>
        </div>
      </div>
      <div><h4 style="margin-bottom:6px;">Audit Trail</h4>${t.audit_logs.map(l => `<div class="audit-item"><strong>${l.actor}</strong>: ${l.action}</div>`).join('')}</div>`;
    document.getElementById('detailDrawer').classList.remove('hidden');
  }

  function closeDrawer() { document.getElementById('detailDrawer').classList.add('hidden'); }

  async function updateDetail() {
    await api(`/api/tickets/${activeTicketId}`, { method: 'PATCH', body: JSON.stringify({ status: document.getElementById('dStatus').value, assignee_id: Number(document.getElementById('dAssignee').value) }) });
    await refreshData(); await openDrawer(activeTicketId);
  }

  async function postComment() {
    const text = document.getElementById('dComment').value.trim();
    if (!text) return;
    await api(`/api/tickets/${activeTicketId}/comments`, { method: 'POST', body: JSON.stringify({ text, is_internal: document.getElementById('dInternal') ? document.getElementById('dInternal').checked : false }) });
    await openDrawer(activeTicketId);
  }

  if (token && currentUser) initApp();
</script>

<!-- Dark Mode Toggle -->
<style>
  #dark-mode-toggle {
    position: fixed;
    top: 16px;
    right: 16px;
    z-index: 9999;
    padding: 8px 14px;
    border-radius: 20px;
    border: 1px solid #cbd5e1;
    background: #ffffff;
    color: #0f172a;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.12);
  }
  body.dark-mode {
    background-color: #0f172a !important;
    color: #f8fafc !important;
  }
  body.dark-mode #dark-mode-toggle {
    background: #1e293b;
    color: #f8fafc;
    border-color: #334155;
  }
  body.dark-mode .card,
  body.dark-mode .login-card,
  body.dark-mode .container,
  body.dark-mode .modal,
  body.dark-mode header,
  body.dark-mode nav,
  body.dark-mode table {
    background-color: #1e293b !important;
    color: #f8fafc !important;
    border-color: #334155 !important;
  }
  body.dark-mode input,
  body.dark-mode select,
  body.dark-mode textarea {
    background-color: #0f172a !important;
    color: #f8fafc !important;
    border-color: #475569 !important;
  }
</style>

<button id="dark-mode-toggle" type="button">🌙 Dark Mode</button>

<script>
  (function () {
    const btn = document.getElementById("dark-mode-toggle");
    const applyTheme = (isDark) => {
      document.body.classList.toggle("dark-mode", isDark);
      btn.textContent = isDark ? "☀️ Light Mode" : "🌙 Dark Mode";
    };
    const saved = localStorage.getItem("deskflow-theme") === "dark";
    applyTheme(saved);
    btn.addEventListener("click", () => {
      const isDark = !document.body.classList.contains("dark-mode");
      localStorage.setItem("deskflow-theme", isDark ? "dark" : "light");
      applyTheme(isDark);
    });
  })();
</script>
</body>
</html>
```
</details>

---

## 7. Database Schema (`deskflow.db`)
SQLAlchemy automatically initializes five relational tables in `deskflow.db` on startup:
- **`users`:** Stores user profiles, unique emails, PBKDF2-HMAC-SHA256 password hashes, roles (`Admin`, `Agent`, `Employee`), and teams.
- **`tickets`:** Stores ticket keys (`INC-1001`, `REQ-1003`, `CHG-1004`), title, description, type, status, impact, urgency, calculated priority (`P1`–`P4`), SLA due timestamp, reporter, and assignee.
- **`comments`:** Stores public replies and internal work notes linked to tickets.
- **`audit_logs`:** Tracks every ticket creation, status transition, assignment change, and comment action.
- **`kb_articles`:** Stores self-service IT Knowledge Base guides.

---

## 8. Step-by-Step Implementation & Commands

### Phase 1: AWS EC2 Provisioning
1. Launched an AWS EC2 **`t3.small`** instance running **Ubuntu 24.04 LTS**.
2. Opened Inbound Security Group ports: **`22`** (SSH), **`8000`** (DeskFlow ITSM), and **`8080`** (Jenkins & GitHub Webhook).

### Phase 2: Docker Installation on EC2
```bash
sudo apt update && sudo apt install -y docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker ubuntu
```

### Phase 3: Containerized Jenkins Deployment
```bash
mkdir -p ~/projects/jenkins-docker && cd ~/projects/jenkins-docker
cat <<EOF > Dockerfile
FROM jenkins/jenkins:lts
USER root
RUN apt-get update && apt-get install -y docker.io && rm -rf /var/lib/apt/lists/*
USER jenkins
EOF

docker build -t jenkins-with-docker .

docker run -d \
  --name jenkins \
  --restart always \
  -p 8080:8080 -p 50000:50000 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  --group-add $(getent group docker | cut -d: -f3) \
  jenkins-with-docker

docker exec jenkins docker ps
docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```

### Phase 4: Pushing CI/CD Files to GitHub (and Resolving `GH007`)
```powershell
git config --global user.email "<YOUR_GITHUB_NOREPLY_EMAIL>"
git add Dockerfile .dockerignore Jenkinsfile
git commit --amend --reset-author --no-edit
git push origin main
```

### Phase 5: Jenkins Pipeline Job & GitHub Webhook
1. Created a Jenkins **Pipeline** job (`deskflow-cicd`) using **Pipeline script from SCM (Git)** pointing to the `main` branch and `Jenkinsfile`.
2. Enabled **GitHub hook trigger for GITScm polling** in Jenkins.
3. Added a GitHub Webhook pointing to `http://<EC2_PUBLIC_IP>:8080/github-webhook/` (`application/json`, `push` events).

### Phase 6: End-to-End Integration Test (Dark Mode)
```powershell
git add index.html
git commit -m "Add Dark Mode toggle to DeskFlow ITSM"
git push origin main
```
GitHub triggered Jenkins `Build #2` automatically, rebuilding and redeploying `deskflow-app` live on port `8000`.

---

## 9. Verification & Screenshots
*(Add your cropped screenshots with the browser address bar hidden into the `screenshots/` folder)*

| Figure | Description | File Path |
| :--- | :--- | :--- |
| **Figure 1** | Jenkins Dashboard running on AWS EC2 | `screenshots/jenkins-dashboard.png` |
| **Figure 2** | GitHub Repository (`Dockerfile`, `.dockerignore`, `Jenkinsfile`) | `screenshots/github-repo.png` |
| **Figure 3** | Jenkins Build #1 Console Output (`Finished: SUCCESS`) | `screenshots/jenkins-console-success.png` |
| **Figure 4** | GitHub Webhook Delivery (Green Checkmark) | `screenshots/github-webhook-green.png` |
| **Figure 5** | Automated Build History (`Build #1` and `Build #2`) | `screenshots/jenkins-builds.png` |
| **Figure 6** | Live DeskFlow ITSM Dashboard (Dark Mode) | `screenshots/deskflow-dashboard.png` |

---

## 10. Challenges Faced & Engineering Decisions

| Challenge | Root Cause | Solution Implemented |
| :--- | :--- | :--- |
| **Memory Limits on `t3.micro`** | 1 GiB RAM is insufficient for Jenkins + Docker builds simultaneously. | Provisioned an AWS EC2 **`t3.small`** (2 GiB RAM) instance. |
| **Jenkins Executing Host Docker Commands** | Standard Jenkins container lacks Docker CLI and host daemon access. | Built a custom Jenkins image with `docker.io` and mounted `/var/run/docker.sock` with the host `docker` GID. |
| **GitHub `GH007` Push Rejection** | GitHub email privacy blocked commits containing a private email address. | Configured Git to use `@users.noreply.github.com` and amended the commit author. |
| **Freestyle Job vs. Pipeline-as-Code** | UI-based Freestyle jobs are not version-controlled and often rely on unsafe `chmod 777` / `sudo` workarounds. | Implemented a declarative **`Jenkinsfile`** stored in GitHub with automated container replacement and image pruning. |

---

## 11. Run Locally

### Option 1: Python Virtual Environment
```bash
pip install -r requirements.txt
uvicorn app:app --reload
```

### Option 2: Docker
```bash
docker build -t deskflow-itsm:latest .
docker run -d --name deskflow-app -p 8000:8000 --restart always deskflow-itsm:latest
```
Open `http://localhost:8000` in your browser.

---

## 12. Cost Management & Future Enhancements
- **AWS Cost Management:** Stop the `t3.small` EC2 instance in the AWS Console when not actively demoing to avoid idle compute billing.
- **Persistent Database Volume:** Mount `-v deskflow_data:/app/data` so SQLite ticket records persist across container redeployments.
- **Nginx Reverse Proxy:** Route port `80`/`443` to port `8000` for clean URLs and HTTPS.
- **Distributed Jenkins Agent:** Add a second EC2 instance as a dedicated SSH build agent.