from flask import (
    Flask, render_template, request, jsonify,
    send_file, redirect, url_for, session
)
import mysql.connector
from mysql.connector import Error
from user_agents import parse
from datetime import datetime
import requests
import time
from threading import Lock
import pandas as pd
import os
import io
import ipaddress
import secrets
import hmac
from functools import wraps

app = Flask(__name__)

# GEOLOCATION CACHE
geo_cache = {}
geo_cache_lock = Lock()

GEO_CACHE_DURATION = 86400  # 24 hours

# GLOBAL IPWHOIS RATE-LIMIT COOLDOWN
geo_retry_after = 0
DEFAULT_COOLDOWN = 86400  # 24 hours if Retry-After is missing


# SESSION SECURITY
app.secret_key = os.environ["FLASK_SECRET_KEY"]

app.config.update(
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax"
)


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


# ADMINISTRATOR LOGIN REQUIRED
def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return wrapper


# CSRF TOKEN
def get_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    return session["csrf_token"]


# HOME PAGE
@app.route("/")
def home():
    return render_template("index.html")


# ADMIN LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    if session.get("admin_logged_in"):
        return redirect(url_for("dashboard"))

    error = None
    csrf_token = get_csrf_token()

    if request.method == "POST":

        submitted_token = request.form.get("csrf_token", "")

        if not hmac.compare_digest(
            submitted_token, csrf_token
        ):
            return "Invalid request. Please refresh the page.", 400

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        correct_username = os.environ.get("ADMIN_USERNAME", "")
        correct_password = os.environ.get("ADMIN_PASSWORD", "")

        username_ok = hmac.compare_digest(
            username, correct_username
        )

        password_ok = hmac.compare_digest(
            password, correct_password
        )

        if (
            correct_username
            and correct_password
            and username_ok
            and password_ok
        ):
            session.clear()
            session["admin_logged_in"] = True
            session["csrf_token"] = secrets.token_urlsafe(32)

            return redirect(url_for("dashboard"))

        error = "Incorrect username or password."

    return render_template(
        "login.html",
        error=error,
        csrf_token=csrf_token
    )


# ADMIN LOGOUT
@app.route("/logout", methods=["POST"])
@login_required
def logout():

    submitted_token = request.form.get("csrf_token", "")
    saved_token = session.get("csrf_token", "")

    if not saved_token or not hmac.compare_digest(
        submitted_token, saved_token
    ):
        return "Invalid request.", 400

    session.clear()

    return redirect(url_for("login"))


# VISITOR EVENT API
@app.route("/api/visit", methods=["POST"])
def record_visit():

    global geo_retry_after

    # VERIFY API SECRET
    expected_secret = os.environ.get("INGEST_SECRET", "")
    provided_secret = request.headers.get("Authorization", "")

    if not expected_secret:
        return jsonify({"error": "API not configured"}), 503

    if not hmac.compare_digest(
        provided_secret,
        f"Bearer {expected_secret}"
    ):
        return jsonify({"error": "Unauthorized"}), 401

    # GET WEBSITE ID
    data = request.get_json(silent=True) or {}
    website_id = data.get("website_id")

    if website_id not in (1, 2):
        return jsonify({"error": "Invalid website"}), 400

    # BROWSER INFORMATION
    user_agent = parse(
        request.headers.get("User-Agent", "")
    )

    browser = user_agent.browser.family
    operating_system = user_agent.os.family

    if user_agent.is_mobile:
        device = "Mobile"
    elif user_agent.is_tablet:
        device = "Tablet"
    elif user_agent.is_pc:
        device = "Desktop"
    else:
        device = "Other"

    # VALIDATE VISITOR IP
    forwarded_ip = request.headers.get(
        "X-Visitor-IP", ""
    ).strip()

    try:
        ip = str(ipaddress.ip_address(forwarded_ip))

    except ValueError:
        return jsonify({"error": "Invalid visitor IP"}), 400

    # GEOLOCATION
    country = "Unknown"
    city = "Unknown"

    current_time = time.time()

    # CHECK CACHE
    with geo_cache_lock:

        cached_location = geo_cache.get(ip)

        if cached_location:

            cached_country, cached_city, cached_time = cached_location

            if current_time - cached_time < GEO_CACHE_DURATION:
                country = cached_country
                city = cached_city

            else:
                del geo_cache[ip]

        # CHECK GLOBAL RATE LIMIT
        cooldown_active = current_time < geo_retry_after

    # LOOK UP LOCATION ONLY IF NOT CACHED OR RATE LIMITED
    if (
        country == "Unknown"
        and city == "Unknown"
        and not cooldown_active
    ):

        try:
            response = requests.get(
                f"https://ipwho.is/{ip}",
                timeout=5
            )

            # DIAGNOSTIC LOGGING
            app.logger.warning(
                "IPWhois status: %s | Headers: %s",
                response.status_code,
                dict(response.headers)
            )

            # HANDLE RATE LIMIT
            if response.status_code == 429:

                retry_after = response.headers.get(
                    "Retry-After"
                )

                try:
                    cooldown_seconds = (
                        max(1, int(retry_after))
                        if retry_after
                        else DEFAULT_COOLDOWN
                    )

                except (ValueError, TypeError):
                    cooldown_seconds = DEFAULT_COOLDOWN

                with geo_cache_lock:
                    geo_retry_after = (
                        time.time() + cooldown_seconds
                    )

                app.logger.warning(
                    "IPWhois rate limit reached. "
                    "Geolocation paused for %s seconds.",
                    cooldown_seconds
                )

            else:

                response.raise_for_status()

                location = response.json()

                if location.get("success"):

                    country = (
                        location.get("country") or "Unknown"
                    )

                    city = (
                        location.get("city") or "Unknown"
                    )

                    # CACHE SUCCESSFUL RESULT
                    with geo_cache_lock:
                        geo_cache[ip] = (
                            country,
                            city,
                            time.time()
                        )

                else:
                    app.logger.warning(
                        "Geolocation lookup failed: %s",
                        location.get("message", "Unknown error")
                    )

        except requests.Timeout:
            app.logger.warning(
                "Geolocation lookup timed out"
            )

        except requests.RequestException as e:

            status_code = (
                e.response.status_code
                if e.response is not None
                else "No HTTP response"
            )

            app.logger.warning(
                "Geolocation error: %s | HTTP status: %s",
                type(e).__name__,
                status_code
            )

        except ValueError:
            app.logger.warning(
                "Geolocation returned invalid JSON"
            )

    elif cooldown_active:

        app.logger.warning(
            "IPWhois cooldown active. "
            "Skipping geolocation request."
        )

    # DATABASE INSERT
    db = None
    cursor = None

    try:
        db = get_db_connection()
        cursor = db.cursor()

        cursor.execute(
            """
            INSERT INTO visitors
            (
                website_id,
                ip_address,
                browser,
                operating_system,
                device,
                country,
                city,
                visit_time
            )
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

        return jsonify({
            "message": "Visit recorded"
        }), 201

    except Error:

        app.logger.exception(
            "Database insert failed"
        )

        return jsonify({
            "error": "Database error"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# CENTRAL DASHBOARD
@app.route("/dashboard")
@login_required
def dashboard():

    db = None
    cursor = None

    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                w.website_id,
                w.website_name,
                COUNT(v.id) AS total_visitors,
                COUNT(DISTINCT v.ip_address) AS unique_ips
            FROM websites w
            LEFT JOIN visitors v
                ON w.website_id = v.website_id
            GROUP BY
                w.website_id,
                w.website_name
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
            visitors=visitors,
            csrf_token=get_csrf_token()
        )

    except Error:

        app.logger.exception(
            "Dashboard database error"
        )

        return "Dashboard database error. Check Render logs.", 500

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# CSV EXPORT
@app.route("/export")
@login_required
def export_csv():

    website_id = request.args.get(
        "website_id", type=int
    )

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

        df = pd.read_sql(
            query,
            db,
            params=params
        )

        output = io.BytesIO()

        df.to_csv(
            output,
            index=False
        )

        output.seek(0)

        return send_file(
            output,
            mimetype="text/csv",
            as_attachment=True,
            download_name="visitors.csv"
        )

    except Exception:

        app.logger.exception(
            "CSV export failed"
        )

        return "Export failed. Check Render logs.", 500

    finally:

        if db and db.is_connected():
            db.close()


# APPLICATION START
if __name__ == "__main__":
    app.run(debug=False)
