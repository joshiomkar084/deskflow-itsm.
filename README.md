# DeskFlow ITSM — Enterprise IT Support & Ticketing System

A lightweight, full-stack IT Service Management (ITSM) web application combining Jira-style Kanban workflows and ServiceNow-style incident management. Built for low-memory cloud environments (AWS EC2 Free Tier) and automated CI/CD deployment.

## Key Features
- **Authentication & Role-Based Access Control (RBAC):** Separate permissions for Admin, IT Agent, and Employee roles.
- **Impact × Urgency Priority Matrix:** Automatically calculates ticket priority (`P1`–`P4`) and SLA due dates.
- **Jira-Style Kanban Board:** Drag-and-drop status transitions across `New`, `In Progress`, `In Review`, `Resolved`, and `Closed`.
- **ServiceNow-Style Ticket Queue:** Search and filter tickets by status, assignee, and assignment group.
- **Work Notes & Audit Trail:** Supports Public Replies, Internal Work Notes (hidden from Employees), and automatic change history logs.
- **Self-Service Knowledge Base:** Built-in IT troubleshooting guides.

## Tech Stack
- **Backend:** Python, FastAPI, SQLAlchemy, SQLite (local) / PostgreSQL (Docker)
- **Frontend:** HTML5, CSS3, Vanilla JavaScript
- **DevOps & Deployment:** Git, GitHub, Docker, Docker Compose, Nginx, Jenkins, AWS EC2 (Linux)

## Run Locally
```bash
pip install -r requirements.txt
uvicorn app:app --reload
