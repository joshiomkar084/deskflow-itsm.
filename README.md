# DeskFlow ITSM — Enterprise IT Support & Ticketing System

A lightweight, full-stack IT Service Management (ITSM) web application combining Jira-style Kanban workflows and ServiceNow-style incident management. Built for cloud environments (AWS EC2) with containerized deployment and an automated Jenkins CI/CD pipeline.

## Key Features
- **Authentication & Role-Based Access Control (RBAC):** Separate permissions for Admin, IT Agent, and Employee roles.
- **Impact × Urgency Priority Matrix:** Automatically calculates ticket priority (`P1`–`P4`) and SLA due dates.
- **Jira-Style Kanban Board:** Drag-and-drop status transitions across `New`, `In Progress`, `In Review`, `Resolved`, and `Closed`.
- **ServiceNow-Style Ticket Queue:** Search and filter tickets by status, assignee, and assignment group.
- **Work Notes & Audit Trail:** Supports Public Replies, Internal Work Notes (hidden from Employees), and automatic change history logs.
- **Self-Service Knowledge Base:** Built-in IT troubleshooting guides.
- **Dark Mode UI:** Persistent light/dark theme toggle stored in browser `localStorage`.

## Tech Stack
- **Backend:** Python 3.13, FastAPI, Uvicorn, SQLAlchemy, SQLite
- **Frontend:** HTML5, CSS3, Vanilla JavaScript
- **DevOps & Deployment:** Git, GitHub, GitHub Webhooks, Docker, Jenkins (Pipeline-as-Code), AWS EC2 (Ubuntu 24.04 LTS)

## CI/CD Pipeline Flow
`Git Push (main)` → `GitHub Webhook` → `Jenkins (Docker on EC2)` → `Checkout Code` → `Docker Build` → `Redeploy Container (Port 8000)` → `Prune Unused Images`

## DevOps Setup & Deployment Steps
1. **AWS EC2 Provisioning:** Launched an Ubuntu 24.04 LTS (`t3.small`) instance and opened inbound ports `22` (SSH), `8000` (App), and `8080` (Jenkins/Webhook).
2. **Docker Installation:** Installed Docker Engine, enabled it on boot, and added the `ubuntu` user to the `docker` group.
3. **App Containerization:** Added `Dockerfile` (`python:3.13-slim`) and `.dockerignore` to run `uvicorn` in detached mode (`-d`) with `--restart always`.
4. **Containerized Jenkins:** Built a custom Jenkins Docker image with the Docker CLI installed and mounted `/var/run/docker.sock` plus a persistent `jenkins_home` volume.
5. **Pipeline-as-Code (`Jenkinsfile`):** Created a declarative `Jenkinsfile` and configured a Jenkins Pipeline job using **Pipeline script from SCM (Git)** on the `main` branch.
6. **Automated Trigger:** Enabled **GitHub hook trigger for GITScm polling** in Jenkins and configured a GitHub Webhook (`http://<EC2_PUBLIC_IP>:8080/github-webhook/`) for automatic deployments on every push.

## Run Locally

### Option 1: Python Virtual Environment
```bash
pip install -r requirements.txt
uvicorn app:app --reload