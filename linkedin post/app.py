from flask import Flask, render_template, request, redirect, url_for
import sqlite3
import requests
from datetime import datetime

app = Flask(__name__)

DB_NAME = "db.sqlite"

OLLAMA_URL = "http://localhost:11434/api/generate"


# ---------------------------
# DATABASE
# ---------------------------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS posts(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        topic TEXT,
        tone TEXT,
        model_used TEXT,
        post_text TEXT,
        hashtags TEXT,
        engagement_score INTEGER,
        created_at TEXT
    )
    """)

    conn.commit()
    conn.close()


# ---------------------------
# OLLAMA CALL
# ---------------------------
def generate_text(model, prompt):

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False
    }

    try:
        response = requests.post(
            OLLAMA_URL,
            json=payload,
            timeout=180
        )

        data = response.json()

        return data.get("response", "")

    except Exception as e:
        return f"Error: {str(e)}"


# ---------------------------
# ENGAGEMENT SCORE
# ---------------------------
def calculate_engagement(post, hashtags):

    score = 0
    suggestions = []

    words = len(post.split())

    # Length Score (40)
    if 150 <= words <= 300:
        score += 40
    elif 100 <= words <= 350:
        score += 30
        suggestions.append("Optimize length toward 150-300 words")
    else:
        score += 15
        suggestions.append("Post length needs improvement")

    # Question Score (20)
    if "?" in post:
        score += 20
    else:
        suggestions.append("Add a question")
        score += 5

    # CTA Score (20)
    cta_keywords = [
        "comment",
        "share",
        "thoughts",
        "opinion",
        "let me know",
        "what do you think"
    ]

    if any(x in post.lower() for x in cta_keywords):
        score += 20
    else:
        score += 10
        suggestions.append("Add a call-to-action")

    # Hashtag Score (10)
    hashtag_count = hashtags.count("#")

    if 5 <= hashtag_count <= 8:
        score += 10
    elif 3 <= hashtag_count <= 10:
        score += 7
    else:
        score += 3
        suggestions.append("Use 5-8 hashtags")

    # Readability Score (10)
    line_breaks = post.count("\n")

    if line_breaks >= 3:
        score += 10
    else:
        score += 5
        suggestions.append("Add more line breaks")

    score = min(score, 100)

    if score >= 85:
        label = "Excellent"
    elif score >= 70:
        label = "Good"
    elif score >= 50:
        label = "Average"
    else:
        label = "Needs Improvement"

    feedback = f"{score}/100 — {label}"

    if suggestions:
        feedback += " | " + suggestions[0]

    return score, feedback


# ---------------------------
# HOME
# ---------------------------
@app.route("/", methods=["GET", "POST"])
def index():

    if request.method == "POST":

        topic = request.form["topic"]
        tone = request.form["tone"]
        model = request.form["model"]

        post_prompt = f"""
Write a LinkedIn post.

Topic:
{topic}

Tone:
{tone}

Rules:
- LinkedIn style
- 3 to 5 short paragraphs
- No markdown
- Strong hook in first line
- Professional and engaging
- End with a question or CTA
"""

        post_text = generate_text(model, post_prompt)

        hashtag_prompt = f"""
Generate 5 to 8 relevant LinkedIn hashtags for this post.

Return only comma separated hashtags.

Post:
{post_text}
"""

        hashtags = generate_text(model, hashtag_prompt)

        score, feedback = calculate_engagement(
            post_text,
            hashtags
        )

        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()

        cur.execute("""
        INSERT INTO posts(
            topic,
            tone,
            model_used,
            post_text,
            hashtags,
            engagement_score,
            created_at
        )
        VALUES(?,?,?,?,?,?,?)
        """,
        (
            topic,
            tone,
            model,
            post_text,
            hashtags,
            score,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))

        conn.commit()
        conn.close()

        return render_template(
            "index.html",
            generated_post=post_text,
            hashtags=hashtags,
            score=score,
            feedback=feedback,
            selected_model=model
        )

    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    cur.execute("""
    SELECT *
    FROM posts
    ORDER BY id DESC
    """)

    history = cur.fetchall()

    conn.close()

    return render_template(
        "index.html",
        history=history
    )


# ---------------------------
# DELETE
# ---------------------------
@app.route("/delete/<int:post_id>")
def delete(post_id):

    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    cur.execute(
        "DELETE FROM posts WHERE id=?",
        (post_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("index"))


# ---------------------------
# HISTORY LOAD
# ---------------------------
@app.context_processor
def history_loader():

    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    cur.execute("""
    SELECT *
    FROM posts
    ORDER BY id DESC
    """)

    history = cur.fetchall()

    conn.close()

    return dict(history=history)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)