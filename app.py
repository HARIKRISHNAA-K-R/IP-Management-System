
from flask import Flask, render_template, request, jsonify, send_file
import mysql.connector
from mysql.connector import Error
from user_agents import parse
from datetime import datetime
import requests
import pandas as pd
import os
import io

app = Flask(__name__)

# DATABASE CONNECTION
def get_db_connection():
    return mysql.connector.connect(
        host=os.environ["DB_HOST"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        port=int(os.environ.get("DB_PORT", 4000)),
        ssl_verify_cert=True
    )


# HOME PAGE
@app.route("/")
def home():
    return render_template("index.html")


# VISITOR EVENT API
@app.route("/api/visit", methods=["POST"])
def record_visit():

    data = request.get_json(silent=True) or {}
    website_id = data.get("website_id")

    if website_id not in (1, 2):
        return jsonify({"error": "Invalid website"}), 400

    # Basic browser information
    user_agent = parse(request.headers.get("User-Agent", ""))

    browser = user_agent.browser.family
    operating_system = user_agent.os.family
    device = user_agent.device.family

    # IP address from the direct connection
    ip = request.remote_addr or "Unknown"

    # Approximate location lookup
    country = "Unknown"
    city = "Unknown"

    try:
        response = requests.get(
            f"https://ip-api.com/json/{ip}",
            timeout=3
        )
        location = response.json()

        if location.get("status") == "success":
            country = location.get("country", "Unknown")
            city = location.get("city", "Unknown")

    except requests.RequestException:
        pass

    db = None

    try:
        db = get_db_connection()
        cursor = db.cursor()

        cursor.execute(
            """
            INSERT INTO visitors
            (website_id, ip_address, browser,
             operating_system, device, country, city, visit_time)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                website_id,
                ip,
                browser,
                operating_system,
                device,
                country,
                city,
                datetime.now()
            )
        )

        db.commit()

        return jsonify({"message": "Visit recorded"}), 201

    except Error:
        app.logger.exception("Database insert failed")
        return jsonify({"error": "Database error"}), 500

    finally:
        if db and db.is_connected():
            cursor.close()
            db.close()


# CENTRAL DASHBOARD
@app.route("/dashboard")
def dashboard():

    db = None

    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT w.website_id, w.website_name,
                   COUNT(v.id) AS total_visitors,
                   COUNT(DISTINCT v.ip_address) AS unique_ips
            FROM websites w
            LEFT JOIN visitors v
            ON w.website_id = v.website_id
            GROUP BY w.website_id, w.website_name
            ORDER BY w.website_id
            """
        )

        stats = cursor.fetchall()

        cursor.execute(
            """
            SELECT v.*, w.website_name
            FROM visitors v
            JOIN websites w
            ON v.website_id = w.website_id
            ORDER BY v.id DESC
            """
        )

        visitors = cursor.fetchall()

        return render_template(
            "dashboard.html",
            stats=stats,
            visitors=visitors
        )

    except Error:
        app.logger.exception("Dashboard database error")
        return "Dashboard database error. Check Render logs.", 500

    finally:
        if db and db.is_connected():
            cursor.close()
            db.close()


# CSV EXPORT
@app.route("/export")
def export_csv():

    website_id = request.args.get("website_id", type=int)

    if website_id not in (None, 1, 2):
        return "Invalid website ID", 400

    db = None

    try:
        db = get_db_connection()

        query = """
            SELECT v.*, w.website_name
            FROM visitors v
            JOIN websites w
            ON v.website_id = w.website_id
        """

        params = ()

        if website_id:
            query += " WHERE v.website_id = %s"
            params = (website_id,)

        query += " ORDER BY v.id DESC"

        df = pd.read_sql(query, db, params=params)

        output = io.BytesIO()
        df.to_csv(output, index=False)
        output.seek(0)

        return send_file(
            output,
            mimetype="text/csv",
            as_attachment=True,
            download_name="visitors.csv"
        )

    except Error:
        app.logger.exception("CSV export failed")
        return "Export failed", 500

    finally:
        if db and db.is_connected():
            db.close()


if __name__ == "__main__":
    app.run(debug=False)
