"""Write app/sample_data/*.json: payloads in each API's real response shape, but with
FICTIONAL companies (names end in "(sample)"), used for offline mode and tests."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "sample_data"
OUT.mkdir(exist_ok=True)

def w(name, data):
    (OUT / f"{name}.json").write_text(json.dumps(data, indent=1))

PY_DESC = ("<p>Join our platform team as an intern. You will build REST APIs in <b>Python</b> and <b>FastAPI</b>, "
           "write SQL against PostgreSQL, use Git and Docker. Knowledge of data structures and algorithms required. "
           "Open to 2026/2027 graduates. Stipend provided.</p>")
w("greenhouse", {"company": {"name": "Nimbus Labs (sample)", "ats": "greenhouse", "token": "nimbus-sample"}, "payload": {"jobs": [
  {"id": 101, "title": "Software Engineer Intern (Backend)", "absolute_url": "https://example.com/nimbus/101",
   "location": {"name": "Bengaluru, Karnataka, India"}, "updated_at": "2026-12-10T10:00:00Z", "content": PY_DESC.replace("<", "&lt;").replace(">", "&gt;")},
  {"id": 102, "title": "Senior Staff Engineer", "absolute_url": "https://example.com/nimbus/102",
   "location": {"name": "Bengaluru, India"}, "updated_at": "2026-12-01T10:00:00Z", "content": "8+ years of experience with Java"},
  {"id": 103, "title": "Graduate Engineer - Data", "absolute_url": "https://example.com/nimbus/103",
   "location": {"name": "Indianapolis, Indiana"}, "updated_at": "2026-12-01T10:00:00Z", "content": "Python, SQL"},
  {"id": 104, "title": "Data Analyst Intern", "absolute_url": "https://example.com/nimbus/104",
   "location": {"name": "Hyderabad"}, "updated_at": "2026-12-12T10:00:00Z",
   "content": "&lt;p&gt;Work with Excel, SQL, Power BI and Python (Pandas). Strong statistics basics.&lt;/p&gt;"},
]}})
w("lever", {"company": {"name": "Kiteway (sample)", "ats": "lever", "token": "kiteway-sample"}, "payload": [
  {"id": "lv-1", "text": "Frontend Developer - Fresher", "hostedUrl": "https://example.com/kiteway/lv-1", "createdAt": 1765400000000,
   "categories": {"location": "Pune, India", "commitment": "Full-time", "team": "Web", "allLocations": ["Pune, India"]},
   "workplaceType": "hybrid", "descriptionPlain": "Build UIs with React, JavaScript, HTML and CSS. 0-1 years experience. Git required.", "lists": []},
  {"id": "lv-2", "text": "Engineering Manager", "hostedUrl": "https://example.com/kiteway/lv-2", "createdAt": 1765400000000,
   "categories": {"location": "Pune, India", "commitment": "Full-time"}, "descriptionPlain": "10 years experience"},
]})
w("ashby", {"company": {"name": "Orbitly (sample)", "ats": "ashby", "token": "orbitly-sample"}, "payload": {"jobs": [
  {"id": "ash-1", "title": "Machine Learning Intern", "location": "Remote", "secondaryLocations": [{"location": "Gurugram"}],
   "isRemote": True, "employmentType": "Intern", "jobUrl": "https://example.com/orbitly/ash-1", "publishedAt": "2026-12-11T00:00:00Z",
   "descriptionPlain": "Train models with PyTorch and scikit-learn. Python, NumPy, Pandas. NLP or LLM experience is a plus.",
   "address": {"postalAddress": {"addressCountry": "India"}}, "isListed": True},
  {"id": "ash-2", "title": "Account Executive", "location": "London", "isRemote": False, "employmentType": "FullTime",
   "jobUrl": "https://example.com/orbitly/ash-2", "publishedAt": "2026-12-01T00:00:00Z", "descriptionPlain": "Sales, 5+ years", "isListed": True},
]}})
w("smartrecruiters", {"company": {"name": "Tarang Systems (sample)", "ats": "smartrecruiters", "token": "TarangSample"}, "payload": {"content": [
  {"id": "sr-1", "name": "Associate Software Engineer", "releasedDate": "2026-12-09T00:00:00Z",
   "location": {"city": "Chennai", "region": "TN", "country": "in", "remote": False},
   "experienceLevel": {"id": "entry_level", "label": "Entry Level"}, "typeOfEmployment": {"label": "Full-time"},
   "function": {"label": "Software Engineering"}, "department": {"label": "Java Spring Boot platform"}},
]}})
w("adzuna", {"results": [
  {"id": "az-1", "title": "Software Engineer <strong>Intern</strong> - Backend", "company": {"display_name": "Nimbus Labs (sample)"},
   "location": {"display_name": "Bangalore, Karnataka"}, "redirect_url": "https://example.com/adzuna/az-1", "created": "2026-12-11T00:00:00Z",
   "description": "Python FastAPI internship...", "contract_time": "full_time", "salary_min": 25000, "salary_max": 40000},
  {"id": "az-2", "title": "Trainee QA Engineer", "company": {"display_name": "Bluepeak Testing (sample)"},
   "location": {"display_name": "Noida, Uttar Pradesh"}, "redirect_url": "https://example.com/adzuna/az-2", "created": "2026-12-08T00:00:00Z",
   "description": "Manual and automation testing with Selenium and Java. Freshers welcome.", "contract_time": "full_time"},
]})
w("jooble", {"totalCount": 1, "jobs": [
  {"id": 9001, "title": "Python Developer Intern", "location": "Jaipur", "snippet": "Django, REST APIs, MySQL. Stipend 15k.",
   "salary": "₹15,000 per month", "source": "examplejobs.in", "type": "Internship", "link": "https://example.com/jooble/9001",
   "company": "Rangmanch Digital (sample)", "updated": "2026-12-12T00:00:00"},
]})
w("remotive", {"jobs": [
  {"id": 501, "url": "https://example.com/remotive/501", "title": "Junior Backend Engineer (Node.js)", "company_name": "Driftwood (sample)",
   "category": "Software Development", "job_type": "full_time", "publication_date": "2026-12-10T00:00:00",
   "candidate_required_location": "Worldwide", "salary": "", "description": "<p>Node.js, TypeScript, MongoDB, AWS. Entry level.</p>"},
  {"id": 502, "url": "https://example.com/remotive/502", "title": "Junior Data Engineer", "company_name": "Driftwood (sample)",
   "category": "Data", "job_type": "full_time", "publication_date": "2026-12-10T00:00:00",
   "candidate_required_location": "USA Only", "description": "<p>Airflow, SQL, Spark.</p>"},
]})
w("jobicy", {"jobs": [
  {"id": 701, "url": "https://example.com/jobicy/701", "jobTitle": "Entry Level DevOps Engineer", "companyName": "Cloudnest (sample)",
   "jobIndustry": ["DevOps"], "jobType": ["full-time"], "jobGeo": "APAC", "jobLevel": "Entry",
   "jobExcerpt": "Linux, Docker, Kubernetes, CI/CD, AWS", "jobDescription": "<p>Linux, Docker, Kubernetes, Terraform, CI/CD, AWS.</p>", "pubDate": "2026-12-09 10:00:00"},
]})
w("himalayas", {"jobs": [
  {"title": "Graduate Software Engineer", "excerpt": "Go and Kubernetes", "companyName": "Lumen Ridge (sample)", "employmentType": "Full Time",
   "seniority": ["Entry-level"], "locationRestrictions": ["India", "Singapore"], "minSalary": 600000, "maxSalary": 900000, "currency": "INR",
   "description": "<p>Golang microservices, Kubernetes, PostgreSQL, gRPC. New grads welcome.</p>", "pubDate": 1765300000,
   "expiryDate": 1767900000, "applicationLink": "https://example.com/apply/h1", "guid": "https://example.com/himalayas/h1"},
  {"title": "Senior Product Designer", "excerpt": "Figma", "companyName": "Lumen Ridge (sample)", "employmentType": "Full Time",
   "seniority": ["Senior"], "locationRestrictions": [], "description": "Figma", "pubDate": 1765300000,
   "applicationLink": "https://example.com/apply/h2", "guid": "https://example.com/himalayas/h2"},
]})
print("sample data written to", OUT)
