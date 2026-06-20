from flask import Flask, render_template, request
import sqlite3
import requests
from datetime import datetime

app = Flask(__name__)

DB_NAME = "db.sqlite"

# ---------------------------
# CONFIG
# ---------------------------
OPENWEATHER_API_KEY = "YOUR_OPENWEATHER_API_KEY"

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3.2:latest"


# ---------------------------
# DATABASE
# ---------------------------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS trips(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        destination TEXT,
        budget TEXT,
        days INTEGER,
        weather_summary TEXT,
        itinerary TEXT,
        packing_list TEXT,
        hotel_email TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    conn.commit()
    conn.close()


# ---------------------------
# WEATHER API
# ---------------------------
def get_weather(destination):
    try:
        geo_url = (
            f"http://api.openweathermap.org/geo/1.0/direct"
            f"?q={destination}&limit=1&appid={OPENWEATHER_API_KEY}"
        )

        geo_response = requests.get(geo_url, timeout=10).json()

        if not geo_response:
            return "Destination not found."

        lat = geo_response[0]["lat"]
        lon = geo_response[0]["lon"]

        weather_url = (
            f"https://api.openweathermap.org/data/2.5/weather"
            f"?lat={lat}&lon={lon}&appid={OPENWEATHER_API_KEY}&units=metric"
        )

        weather_data = requests.get(weather_url, timeout=10).json()

        weather = weather_data["weather"][0]["description"]
        temp = weather_data["main"]["temp"]

        return f"{weather}, Temperature: {temp}°C"

    except Exception as e:
        print("Weather Error:", e)

        month = datetime.now().month

        if month in [12, 1, 2]:
            return "Likely cool winter weather."
        elif month in [3, 4, 5]:
            return "Likely warm spring weather."
        elif month in [6, 7, 8]:
            return "Likely hot summer weather."
        else:
            return "Likely mild autumn weather."


# ---------------------------
# NOMINATIM POI
# ---------------------------
def get_pois(destination):
    try:
        geo_url = (
            f"https://nominatim.openstreetmap.org/search"
            f"?q={destination}&format=json&limit=1"
        )

        headers = {
            "User-Agent": "TravelPlannerApp"
        }

        geo = requests.get(
            geo_url,
            headers=headers,
            timeout=10
        ).json()

        if not geo:
            return []

        lat = geo[0]["lat"]
        lon = geo[0]["lon"]

        overpass_query = f"""
        [out:json];
        (
          node(around:5000,{lat},{lon})["tourism"];
        );
        out;
        """

        overpass_url = "https://overpass-api.de/api/interpreter"

        response = requests.post(
            overpass_url,
            data=overpass_query,
            timeout=20
        ).json()

        pois = []

        for item in response.get("elements", [])[:10]:
            if "tags" in item:
                name = item["tags"].get("name")
                if name:
                    pois.append(name)

        return pois

    except Exception as e:
        print("POI Error:", e)
        return []


# ---------------------------
# OLLAMA
# ---------------------------
def generate_plan(destination, budget, days, weather, pois):

    poi_text = ", ".join(pois) if pois else "General attractions"

    prompt = f"""
You are an expert travel planner.

Destination: {destination}
Budget: {budget}
Trip Duration: {days} days

Weather:
{weather}

Nearby Attractions:
{poi_text}

Create:

SECTION 1: DAY-BY-DAY ITINERARY

SECTION 2: WEATHER APPROPRIATE PACKING LIST

SECTION 3: POLITE HOTEL INQUIRY EMAIL

Format clearly using headings:

### ITINERARY

### PACKING LIST

### HOTEL EMAIL
"""

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False
    }

    response = requests.post(
        OLLAMA_URL,
        json=payload,
        timeout=120
    )

    result = response.json()

    text = result.get("response", "")

    itinerary = ""
    packing = ""
    email = ""

    current = None

    for line in text.splitlines():

        if "ITINERARY" in line.upper():
            current = "itinerary"
            continue

        elif "PACKING" in line.upper():
            current = "packing"
            continue

        elif "HOTEL" in line.upper():
            current = "email"
            continue

        if current == "itinerary":
            itinerary += line + "\n"

        elif current == "packing":
            packing += line + "\n"

        elif current == "email":
            email += line + "\n"

    return itinerary, packing, email


# ---------------------------
# SAVE
# ---------------------------
def save_trip(
        destination,
        budget,
        days,
        weather,
        itinerary,
        packing,
        email):

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("""
    INSERT INTO trips(
        destination,
        budget,
        days,
        weather_summary,
        itinerary,
        packing_list,
        hotel_email
    )
    VALUES(?,?,?,?,?,?,?)
    """, (
        destination,
        budget,
        days,
        weather,
        itinerary,
        packing,
        email
    ))

    conn.commit()
    conn.close()


def get_previous_trips():

    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row

    cursor = conn.cursor()

    cursor.execute("""
    SELECT *
    FROM trips
    ORDER BY created_at DESC
    """)

    trips = cursor.fetchall()

    conn.close()

    return trips


# ---------------------------
# ROUTES
# ---------------------------
@app.route("/")
def index():

    trips = get_previous_trips()

    return render_template(
        "index.html",
        trips=trips
    )


@app.route("/plan", methods=["POST"])
def plan():

    destination = request.form["destination"]
    budget = request.form["budget"]
    days = request.form["days"]

    weather = get_weather(destination)

    pois = get_pois(destination)

    itinerary, packing, email = generate_plan(
        destination,
        budget,
        days,
        weather,
        pois
    )

    save_trip(
        destination,
        budget,
        days,
        weather,
        itinerary,
        packing,
        email
    )

    trips = get_previous_trips()

    return render_template(
        "index.html",
        destination=destination,
        budget=budget,
        days=days,
        weather=weather,
        itinerary=itinerary,
        packing=packing,
        email=email,
        trips=trips
    )


if __name__ == "__main__":
    init_db()

    app.run(
        debug=True,
        host="0.0.0.0",
        port=5000
    )