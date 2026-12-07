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