"""Skill vocabulary + extraction.

A curated dictionary (canonical name -> aliases) matched with word-boundary
regexes. Deterministic, explainable and fast — this is what powers
"missing skills" and part of the match score. Embeddings handle the fuzzy part.
"""
from __future__ import annotations

import re
from functools import lru_cache

SKILLS: dict[str, list[str]] = {
    # languages
    "Python": ["python", "python3"],
    "Java": ["java", "core java"],
    "C++": ["c\\+\\+", "cpp"],
    "C": ["c programming", "c language", "\\bc\\b(?=\\s*[,/]|\\s+and\\s)"],
    "JavaScript": ["javascript", "js", "es6"],
    "TypeScript": ["typescript", "ts"],
    "Go": ["golang", "go lang", "(?<![\\w-])go(?=\\s*(?:[,/)]|$|\\s+(?:and|or)\\s|\\s+developer|\\s+engineer|\\s+microservices))"],
    "Kotlin": ["kotlin"],
    "Swift": ["swift"],
    "Rust": ["rust"],
    "Ruby": ["ruby"],
    "PHP": ["php"],
    "C#": ["c#", "csharp", "\\.net", "dotnet"],
    "Scala": ["scala"],
    "R": ["r programming", "\\br\\b(?=\\s*[,/])"],
    "SQL": ["sql", "mysql", "postgresql", "postgres", "sqlite", "pl/sql"],
    "Bash": ["bash", "shell scripting", "shell script"],
    # web
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3", "tailwind", "sass", "scss"],
    "React": ["react", "reactjs", "react\\.js"],
    "Next.js": ["next\\.js", "nextjs"],
    "Angular": ["angular"],
    "Vue": ["vue", "vuejs", "vue\\.js"],
    "Node.js": ["node", "nodejs", "node\\.js"],
    "Express": ["express", "expressjs", "express\\.js"],
    "Django": ["django"],
    "Flask": ["flask"],
    "FastAPI": ["fastapi"],
    "Spring Boot": ["spring boot", "springboot", "spring"],
    "REST APIs": ["rest", "restful", "rest api", "rest apis", "api development"],
    "GraphQL": ["graphql"],
    # mobile
    "Android": ["android"],
    "iOS": ["ios"],
    "Flutter": ["flutter", "dart"],
    "React Native": ["react native"],
    # data / ml
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning", "neural networks"],
    "NLP": ["nlp", "natural language processing"],
    "Computer Vision": ["computer vision", "opencv"],
    "LLMs": ["llm", "llms", "large language models", "genai", "generative ai", "rag", "langchain"],
    "TensorFlow": ["tensorflow", "keras"],
    "PyTorch": ["pytorch", "torch"],
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Data Analysis": ["data analysis", "data analytics", "eda"],
    "Excel": ["excel", "spreadsheets"],
    "Power BI": ["power bi", "powerbi"],
    "Tableau": ["tableau"],
    "Statistics": ["statistics", "statistical"],
    "Spark": ["spark", "pyspark", "apache spark"],
    "Airflow": ["airflow"],
    # infra
    "Git": ["git", "github", "gitlab"],
    "Docker": ["docker", "containers"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazon web services", "ec2", "s3", "lambda"],
    "GCP": ["gcp", "google cloud"],
    "Azure": ["azure"],
    "Linux": ["linux", "unix"],
    "CI/CD": ["ci/cd", "ci cd", "jenkins", "github actions"],
    "Terraform": ["terraform"],
    "MongoDB": ["mongodb", "mongo"],
    "Redis": ["redis"],
    "Kafka": ["kafka"],
    "Elasticsearch": ["elasticsearch", "elastic search"],
    # cs fundamentals
    "Data Structures & Algorithms": ["data structures", "algorithms", "dsa", "problem solving", "competitive programming", "leetcode"],
    "OOP": ["oop", "oops", "object oriented", "object-oriented"],
    "DBMS": ["dbms", "database management", "databases"],
    "Operating Systems": ["operating systems", "operating system"],
    "Computer Networks": ["computer networks", "networking", "tcp/ip"],
    "System Design": ["system design", "distributed systems", "low level design", "lld", "hld"],
    # testing / other
    "Testing": ["unit testing", "pytest", "junit", "selenium", "test automation", "qa"],
    "Figma": ["figma"],
    "Cybersecurity": ["cybersecurity", "security", "penetration testing", "owasp"],
    "Agile": ["agile", "scrum", "jira"],
    "Communication": ["communication skills", "communication"],
}

# Skills that are too generic to report as "missing" (they appear in almost every JD)
SOFT = {"Communication", "Agile"}


@lru_cache(maxsize=1)
def _patterns() -> list[tuple[str, re.Pattern]]:
    out = []
    for canon, aliases in SKILLS.items():
        parts = []
        for a in aliases:
            # aliases containing regex syntax are used as-is; plain words get boundaries
            if any(ch in a for ch in "\\()?"):
                parts.append(a)
            else:
                parts.append(r"(?<![\w+#.])" + re.escape(a) + r"(?![\w+#])")
        out.append((canon, re.compile("|".join(parts), re.IGNORECASE)))
    return out


def extract(text: str) -> list[str]:
    """Return canonical skills found in text, in vocabulary order."""
    if not text:
        return []
    found = []
    for canon, pat in _patterns():
        if pat.search(text):
            found.append(canon)
    # "Java" is matched inside "JavaScript" aliases only via boundaries; fine.
    return found


def normalize(names: list[str]) -> list[str]:
    """Map free-text skill names typed by the user onto canonical names when possible."""
    out: list[str] = []
    for n in names:
        n = n.strip()
        if not n:
            continue
        hits = extract(n)
        canon = hits[0] if len(hits) == 1 else n
        if canon.lower() not in {x.lower() for x in out}:
            out.append(canon)
    return out
