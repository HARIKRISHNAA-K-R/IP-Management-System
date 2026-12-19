from flask import (
    Flask, render_template, request, jsonify,
    send_file, redirect, url_for, session
)
import mysql.connector
from mysql.connector import Error
from user_agents import parse
from datetime import datetime, timedelta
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
GEO_CACHE_DURATION = 86400

# IPGEOLOCATION RATE-LIMIT COOLDOWN
geo_retry_after = 0
DEFAULT_COOLDOWN = 86400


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

        if not hmac.compare_digest(submitted_token, csrf_token):
            return "Invalid request. Please refresh the page.", 400

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        correct_username = os.environ.get("ADMIN_USERNAME", "")
        correct_password = os.environ.get("ADMIN_PASSWORD", "")

        username_ok = hmac.compare_digest(username, correct_username)
        password_ok = hmac.compare_digest(password, correct_password)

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
        provided_secret, f"Bearer {expected_secret}"
    ):
        return jsonify({"error": "Unauthorized"}), 401

    # GET WEBSITE ID
    data = request.get_json(silent=True) or {}
    website_id = data.get("website_id")

    if website_id not in (1, 2):
        return jsonify({"error": "Invalid website"}), 400

    # BROWSER INFORMATION
    user_agent = parse(request.headers.get("User-Agent", ""))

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
    forwarded_ip = request.headers.get("X-Visitor-IP", "").strip()

    try:
        ip = str(ipaddress.ip_address(forwarded_ip))
    except ValueError:
        return jsonify({"error": "Invalid visitor IP"}), 400

    # GEOLOCATION
    country = "Unknown"
    city = "Unknown"
    current_time = time.time()

    with geo_cache_lock:

        cached_location = geo_cache.get(ip)

        if cached_location:

            cached_country, cached_city, cached_time = cached_location

            if current_time - cached_time < GEO_CACHE_DURATION:
                country = cached_country
                city = cached_city
            else:
                del geo_cache[ip]

        cooldown_active = current_time < geo_retry_after

    # IPGEOLOCATION LOOKUP
    if (
        country == "Unknown"
        and city == "Unknown"
        and not cooldown_active
    ):

        try:
            api_key = os.environ.get("IPGEOLOCATION_API_KEY", "")

            if not api_key:
                app.logger.error(
                    "IPGeolocation API key is missing"
                )
            else:
                response = requests.get(
                    "https://api.ipgeolocation.io/v3/ipgeo",
                    params={
                        "apiKey": api_key,
                        "ip": ip,
                        "fields": "location.country_name,location.city"
                    },
                    timeout=10
                )

                app.logger.warning(
                    "IPGeolocation status: %s",
                    response.status_code
                )

                if response.status_code == 429:

                    retry_after = response.headers.get("Retry-After")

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
                        "IPGeolocation rate limit reached. "
                        "Paused for %s seconds.",
                        cooldown_seconds
                    )

                else:

                    response.raise_for_status()
                    location_data = response.json()

                    location = location_data.get("location") or {}

                    country = location.get("country_name") or "Unknown"
                    city = location.get("city") or "Unknown"

                    if country != "Unknown" or city != "Unknown":

                        with geo_cache_lock:
                            geo_cache[ip] = (
                                country,
                                city,
                                time.time()
                            )

        except requests.Timeout:
            app.logger.warning(
                "IPGeolocation request timed out"
            )

        except requests.RequestException as e:

            status_code = (
                e.response.status_code
                if e.response is not None
                else "No HTTP response"
            )

            app.logger.warning(
                "IPGeolocation error: %s | HTTP status: %s",
                type(e).__name__,
                status_code
            )

        except ValueError:
            app.logger.warning(
                "IPGeolocation returned invalid JSON"
            )

    elif cooldown_active:

        app.logger.warning(
            "IPGeolocation cooldown active. "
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

        app.logger.exception("Database insert failed")

        return jsonify({
            "error": "Database error"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# DASHBOARD FILTERS
def get_dashboard_filters():

    period = request.args.get("period", "all")
    website_id = request.args.get("website_id", "all")

    allowed_periods = ("today", "7d", "30d", "all")
    allowed_websites = ("all", "1", "2")

    if period not in allowed_periods:
        raise ValueError("Invalid date range")

    if website_id not in allowed_websites:
        raise ValueError("Invalid website selection")

    now = datetime.now()

    date_conditions = []
    date_params = []

    if period == "today":

        start = now.replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end = start + timedelta(days=1)

        date_conditions = [
            "v.visit_time >= %s",
            "v.visit_time < %s"
        ]
        date_params = [start, end]

    elif period == "7d":

        start = now - timedelta(days=7)

        date_conditions = ["v.visit_time >= %s"]
        date_params = [start]

    elif period == "30d":

        start = now - timedelta(days=30)

        date_conditions = ["v.visit_time >= %s"]
        date_params = [start]

    conditions = list(date_conditions)
    params = list(date_params)

    if website_id != "all":
        conditions.append("v.website_id = %s")
        params.append(int(website_id))

    where_sql = (
        " WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    return {
        "period": period,
        "website_id": website_id,
        "where_sql": where_sql,
        "params": tuple(params),
        "date_conditions": date_conditions,
        "date_params": tuple(date_params)
    }


# DEFAULT CHART MODE
def get_default_granularity(period):

    return {
        "today": "hourly",
        "7d": "daily",
        "30d": "daily",
        "all": "monthly"
    }[period]


# VISITOR ACTIVITY CHART DATA
def get_activity_chart(cursor, where_sql, params, granularity):

    formats = {
        "hourly": ("%Y-%m-%d %H:00", "Hourly visits"),
        "daily": ("%Y-%m-%d", "Daily visits"),
        "monthly": ("%Y-%m", "Monthly visits")
    }

    if granularity not in formats:
        raise ValueError("Invalid chart mode")

    date_format, chart_label = formats[granularity]

    cursor.execute(
        f"""
        SELECT
            DATE_FORMAT(v.visit_time, '{date_format}') AS label,
            COUNT(*) AS total
        FROM visitors v
        {where_sql}
        GROUP BY label
        ORDER BY label ASC
        """,
        params
    )

    return cursor.fetchall(), chart_label


# ANALYTICS BREAKDOWN
def get_breakdown(cursor, field, where_sql, params):

    allowed_fields = ("country", "device", "browser")

    if field not in allowed_fields:
        raise ValueError("Invalid analytics field")

    extra_condition = (
        f"{field} IS NOT NULL "
        f"AND {field} <> '' "
        f"AND {field} <> 'Unknown'"
    )

    if where_sql:
        query_where = where_sql + " AND " + extra_condition
    else:
        query_where = " WHERE " + extra_condition

    cursor.execute(
        f"""
        SELECT
            {field} AS label,
            COUNT(*) AS total
        FROM visitors v
        {query_where}
        GROUP BY {field}
        ORDER BY total DESC
        LIMIT 6
        """,
        params
    )

    return cursor.fetchall()


# CENTRAL DASHBOARD
@app.route("/dashboard")
@login_required
def dashboard():

    db = None
    cursor = None

    try:
        filters = get_dashboard_filters()

        period = filters["period"]
        website_id = filters["website_id"]
        where_sql = filters["where_sql"]
        params = filters["params"]

        date_conditions = filters["date_conditions"]
        date_params = filters["date_params"]

        granularity = request.args.get(
            "granularity",
            get_default_granularity(period)
        )

        if granularity not in ("hourly", "daily", "monthly"):
            raise ValueError("Invalid chart mode")

        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        # WEBSITE STATISTICS
        join_conditions = ["w.website_id = v.website_id"]
        join_conditions.extend(date_conditions)

        website_where = ""
        stats_params = list(date_params)

        if website_id != "all":
            website_where = " WHERE w.website_id = %s"
            stats_params.append(int(website_id))

        cursor.execute(
            f"""
            SELECT
                w.website_id,
                w.website_name,
                COUNT(v.id) AS total_visitors,
                COUNT(DISTINCT v.ip_address) AS unique_ips
            FROM websites w
            LEFT JOIN visitors v
                ON {" AND ".join(join_conditions)}
            {website_where}
            GROUP BY
                w.website_id,
                w.website_name
            ORDER BY w.website_id
            """,
            tuple(stats_params)
        )

        stats = cursor.fetchall()

        # OVERALL STATISTICS
        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS total_visits,
                COUNT(DISTINCT v.ip_address) AS unique_visitors,
                COUNT(DISTINCT CASE
                    WHEN v.country IS NOT NULL
                    AND v.country <> ''
                    AND v.country <> 'Unknown'
                    THEN v.country
                END) AS total_countries,
                COUNT(DISTINCT CASE
                    WHEN v.device IS NOT NULL
                    AND v.device <> ''
                    AND v.device <> 'Unknown'
                    THEN v.device
                END) AS total_devices
            FROM visitors v
            {where_sql}
            """,
            params
        )

        totals = cursor.fetchone()

        # VISITOR RECORDS
        cursor.execute(
            f"""
            SELECT
                v.*,
                w.website_name
            FROM visitors v
            JOIN websites w
                ON v.website_id = w.website_id
            {where_sql}
            ORDER BY v.id DESC
            """,
            params
        )

        visitors = cursor.fetchall()

        # VISIT ACTIVITY CHART
        activity, chart_label = get_activity_chart(
            cursor,
            where_sql,
            params,
            granularity
        )

        # COUNTRY, DEVICE AND BROWSER BREAKDOWNS
        country_stats = get_breakdown(
            cursor, "country", where_sql, params
        )

        device_stats = get_breakdown(
            cursor, "device", where_sql, params
        )

        browser_stats = get_breakdown(
            cursor, "browser", where_sql, params
        )

        return render_template(
            "dashboard.html",
            stats=stats,
            visitors=visitors,
            totals=totals,
            activity=activity,
            chart_label=chart_label,
            country_stats=country_stats,
            device_stats=device_stats,
            browser_stats=browser_stats,
            period=period,
            website_id=website_id,
            granularity=granularity,
            csrf_token=get_csrf_token()
        )

    except ValueError as e:

        return str(e), 400

    except Error:

        app.logger.exception("Dashboard database error")

        return "Dashboard database error. Check Render logs.", 500

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# AUTOMATIC CHART DATA REFRESH
@app.route("/dashboard/activity")
@login_required
def dashboard_activity():

    db = None
    cursor = None

    try:
        filters = get_dashboard_filters()

        period = filters["period"]

        granularity = request.args.get(
            "granularity",
            get_default_granularity(period)
        )

        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        activity, chart_label = get_activity_chart(
            cursor,
            filters["where_sql"],
            filters["params"],
            granularity
        )

        return jsonify({
            "activity": activity,
            "chart_label": chart_label,
            "granularity": granularity
        })

    except ValueError as e:

        return jsonify({"error": str(e)}), 400

    except Error:

        app.logger.exception("Activity chart database error")

        return jsonify({
            "error": "Could not load chart data"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# CSV EXPORT
@app.route("/export")
@login_required
def export_csv():

    db = None

    try:
        filters = get_dashboard_filters()

        where_sql = filters["where_sql"]
        params = filters["params"]

        db = get_db_connection()

        query = f"""
            SELECT
                v.*,
                w.website_name
            FROM visitors v
            JOIN websites w
                ON v.website_id = w.website_id
            {where_sql}
            ORDER BY v.id DESC
        """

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

    except ValueError as e:

        return str(e), 400

    except Exception:

        app.logger.exception("CSV export failed")

        return "Export failed. Check Render logs.", 500

    finally:

        if db and db.is_connected():
            db.close()


# APPLICATION START
if __name__ == "__main__":
    app.run(debug=False)
