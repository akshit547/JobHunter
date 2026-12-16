"""Generate tests/fixtures/sample_resume.pdf (fictional person) for tests and demos."""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

LINES = """ARJUN MEHTA
arjun.mehta@example.com | +91 98765 43210 | github.com/arjun-demo | linkedin.com/in/arjun-demo
Summary
Third-year IT undergraduate who enjoys backend development and building data tools.
Education
Dr B R Ambedkar National Institute of Technology, Jalandhar
B.Tech in Information Technology 2023 - 2027 CGPA: 8.4/10
Skills
Languages: Python, Java, C++, SQL, JavaScript
Frameworks: FastAPI, React, Node.js, Flask
Tools: Git, Docker, Linux, MySQL
Core: Data Structures, Algorithms, OOP, DBMS, Operating Systems
Projects
• CampusCart - marketplace web app for students built with React and Node.js, 300+ users
• Resume Ranker - Python and scikit-learn tool that ranks resumes against a job description
• Expense Bot - Telegram bot in Python with SQLite storage
Experience
• Web Development Intern, Local Startup (May 2025 - Jul 2025): built REST APIs in FastAPI
Certifications
• AWS Cloud Practitioner Essentials (course)
Achievements
• Solved 400+ problems on LeetCode; 3-star on CodeChef""".splitlines()

out = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "sample_resume.pdf"
c = canvas.Canvas(str(out), pagesize=A4)
y = 800
for ln in LINES:
    c.setFont("Helvetica-Bold" if ln in ("Summary", "Education", "Skills", "Projects", "Experience", "Certifications", "Achievements", "ARJUN MEHTA") else "Helvetica", 10)
    c.drawString(40, y, ln)
    y -= 16
c.save()
print(out)
