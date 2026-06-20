import os
import sqlite3
from datetime import datetime

import requests
from flask import Flask, render_template, request
from PyPDF2 import PdfReader

app = Flask(__name__)

UPLOAD_FOLDER = "uploads"
DB = "db.sqlite"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ---------------- DATABASE ---------------- #

def init_db():
    conn = sqlite3.connect(DB)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS applications(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        resume_text TEXT,
        job_description TEXT,
        cover_letter TEXT,
        hr_email TEXT,
        linkedin_message TEXT,
        created_at TEXT
    )
    """)

    conn.commit()
    conn.close()


init_db()


# ---------------- PDF ---------------- #

def extract_pdf_text(path):
    reader = PdfReader(path)
    text = ""

    for page in reader.pages:
        t = page.extract_text()
        if t:
            text += t + "\n"

    return text


# ---------------- SIMPLE AGENT ---------------- #

STOPWORDS = {
    "the","and","for","with","this","that","you","your","our",
    "job","role","will","are","from","have","has","their",
    "they","about","into","using","years","year","work",
    "experience","required","skills"
}


def tokenize(text):
    words = []

    for w in text.lower().replace(",", " ").replace(".", " ").split():
        if len(w) > 3 and w not in STOPWORDS:
            words.append(w)

    return set(words)


def find_similar_application(job_description):
    keywords = tokenize(job_description)

    conn = sqlite3.connect(DB)
    rows = conn.execute(
        "SELECT job_description FROM applications"
    ).fetchall()
    conn.close()

    best = None
    score = 0

    for row in rows:
        jd = row[0]
        overlap = len(keywords & tokenize(jd))

        if overlap > score:
            score = overlap
            best = jd

    if score >= 5:
        return best

    return None


# ---------------- LLM ---------------- #

def ask_ollama(resume_text, job_description, previous_job=None):

    improvement_note = ""

    if previous_job:
        improvement_note = f"""
The user previously applied for a similar position.

Compare this application against the previous style.

Suggest specific improvements before writing.

Examples:
- quantify achievements with numbers
- emphasize leadership
- highlight business impact
- use stronger action verbs

Return the improvement suggestions first.
"""

    prompt = f"""
You are an expert resume and career coach.

Resume:
{resume_text}

Job Description:
{job_description}

{improvement_note}

Generate EXACTLY in this format.

===IMPROVEMENTS===
...

===COVER LETTER===
...

===HR EMAIL===
...

===LINKEDIN===
...
"""

    response = requests.post(
        "http://localhost:11434/api/generate",
        json={
            "model": "llama3.2:latest",
            "prompt": prompt,
            "stream": False
        }
    )

    return response.json()["response"]


def split_sections(text):

    improvements = ""
    cover = ""
    email = ""
    linkedin = ""

    current = None

    for line in text.splitlines():

        l = line.strip()

        if "===IMPROVEMENTS===" in l:
            current = "i"
            continue

        elif "===COVER LETTER===" in l:
            current = "c"
            continue

        elif "===HR EMAIL===" in l:
            current = "e"
            continue

        elif "===LINKEDIN===" in l:
            current = "l"
            continue

        if current == "i":
            improvements += line + "\n"

        elif current == "c":
            cover += line + "\n"

        elif current == "e":
            email += line + "\n"

        elif current == "l":
            linkedin += line + "\n"

    return improvements, cover, email, linkedin


# ---------------- ROUTES ---------------- #

@app.route("/", methods=["GET", "POST"])
def index():

    result = None

    if request.method == "POST":

        pdf = request.files["resume"]
        job_description = request.form["job_description"]

        filepath = os.path.join(UPLOAD_FOLDER, pdf.filename)
        pdf.save(filepath)

        resume_text = extract_pdf_text(filepath)

        previous = find_similar_application(job_description)

        llm_output = ask_ollama(
            resume_text,
            job_description,
            previous
        )

        improvements, cover, email, linkedin = split_sections(llm_output)

        conn = sqlite3.connect(DB)

        conn.execute("""
        INSERT INTO applications
        (
            resume_text,
            job_description,
            cover_letter,
            hr_email,
            linkedin_message,
            created_at
        )
        VALUES (?,?,?,?,?,?)
        """,
        (
            resume_text,
            job_description,
            cover,
            email,
            linkedin,
            datetime.now().isoformat()
        ))

        conn.commit()
        conn.close()

        result = {
            "improvements": improvements,
            "cover": cover,
            "email": email,
            "linkedin": linkedin
        }

    return render_template("index.html", result=result)


if __name__ == "__main__":
    app.run(debug=True)