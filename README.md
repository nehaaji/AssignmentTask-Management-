# Planit — Student Task Manager

A local full-stack productivity dashboard for students, built with Python, Flask, SQLite, HTML, CSS, JavaScript and Git.

## Features

- Create, edit, prioritize and track assignments
- Notes and subtasks
- Account registration and login; task ownership enforced by the backend
- Search, sort and filter by course, priority and status
- Drag-and-drop Kanban board with keyboard-accessible move controls
- Calendar view and upcoming/overdue deadline alerts
- Completion progress, course/priority breakdowns and 7-day completion chart
- Focus timer with start, pause, resume and reset; local browser persistence
- Activity history, trash and restore
- CSV exports and light/dark mode

## Run locally

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python assignment.py
```

Visit http://127.0.0.1:5000 and create an account. Do not reuse an important password.

## Scope

This is a local learning/portfolio project. It uses hashed passwords, per-account data access, and CSRF tokens; it has not been hardened for public deployment (including HTTPS, registration abuse protection and production hosting). Do not expose the Flask debug server to the internet. Keep .secret_key, databases and credentials out of Git.