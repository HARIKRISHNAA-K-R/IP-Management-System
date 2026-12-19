IPManage – Centralized Visitor Analytics System

1. Project Overview

IPManage is a centralized website visitor analytics system developed to monitor, collect, process and analyse visitor information from multiple websites through a single administrative dashboard.

The project is designed to help website administrators understand their website traffic and visitor behaviour without requiring separate analytics dashboards for each website.

Currently, the system monitors two websites:

1. Personal Portfolio: https://harikrishnaa.netlify.app
2. Webvoro: https://webvoro.netlify.app

Visitor information from both websites is securely collected and forwarded to a centralized Flask backend, where it is processed and stored in a TiDB Cloud database.

The collected information is displayed through an interactive administration dashboard containing statistics, charts, geographical information and visitor records.

---

2. Objectives of the Project

The main objectives of IPManage are:

- To develop a centralized visitor monitoring system for multiple websites.
- To collect visitor information automatically.
- To identify visitor locations using IP-based geolocation.
- To analyse website traffic through interactive charts.
- To monitor browser, operating system and device information.
- To provide website-specific as well as combined analytics.
- To implement date-based filtering for analysing visitor activity.
- To provide downloadable visitor records in CSV format.
- To secure administrative access through authentication.

---

3. Technologies Used

Technology| Purpose
HTML5| Structure of web pages
CSS3| Styling and responsive layouts
JavaScript| Frontend functionality and visitor tracking
Python| Backend programming
Flask| Web framework and API development
MySQL Connector| Database connectivity
TiDB Cloud| Cloud database management
Netlify| Hosting static websites and serverless functions
Netlify Functions| Securely forwarding visitor information
Render| Hosting the Flask backend
Chart.js| Interactive analytics charts
IPGeolocation API| Identifying visitor country and city
Pandas| Data processing and CSV functionality
Gunicorn| Production WSGI server

---

4. System Architecture

IPManage follows a centralized client-server architecture.

Working Process

1. A visitor opens one of the monitored websites.
2. The website's Netlify Function receives the tracking request.
3. The Netlify Function forwards the visitor information to the Flask backend hosted on Render.
4. The backend validates the request and processes the visitor information.
5. Browser, operating system and device information are identified.
6. The visitor's IP address is used to obtain geographical information through the IPGeolocation API.
7. The processed information is stored in the TiDB Cloud database.
8. The administrator logs in to the IPManage dashboard.
9. The dashboard retrieves and displays the stored analytics.

Architecture Diagram

       WEBSITE 1                 WEBSITE 2
    Personal Portfolio           Webvoro
           |                       |
           v                       v
     Netlify Function        Netlify Function
       Website ID: 1           Website ID: 2
           |                       |
           +-----------+-----------+
                       |
                       v
               Flask Backend
                  Render
                       |
          +------------+------------+
          |            |            |
          v            v            v
       Visitor      Browser      Geolocation
      Processing   Detection        API
          |            |            |
          +------------+------------+
                       |
                       v
                 TiDB Cloud
                  Database
                       |
                       v
              Admin Dashboard
                       |
          +------------+------------+
          |            |            |
          v            v            v
        Stats        Charts      CSV Export

---

5. Main Features

A. Centralized Visitor Monitoring

The system monitors multiple websites through a single backend and database.

Each website is identified using a unique website ID:

- Website ID 1 – Personal Portfolio
- Website ID 2 – Webvoro

This allows the administrator to view combined analytics or analyse each website separately.

B. Visitor Information Collection

The system collects the following information:

- Visitor IP address
- Browser name
- Operating system
- Device type
- Country
- City
- Visit date and time
- Website identification

C. IP-Based Geolocation

IPManage integrates the IPGeolocation API to identify the approximate geographical location of visitors.

The system retrieves:

- Country name
- City name

This information helps the administrator understand the geographical distribution of website traffic.

D. Interactive Administration Dashboard

The dashboard provides a centralized interface for monitoring website traffic.

It displays:

- Total visits
- Unique visitors
- Number of countries
- Device categories
- Individual website statistics
- Visitor activity charts
- Country distribution
- Browser distribution
- Device distribution
- Recent visitor records

E. Date-Based Filtering

The administrator can filter analytics using four date ranges:

- Today
- Last 7 Days
- Last 30 Days
- All Time

The selected date filter affects the statistics, charts, visitor records and CSV exports.

F. Website-Based Filtering

The dashboard supports three website filtering options:

- All Websites
- Personal Portfolio
- Webvoro

This allows the administrator to compare individual website performance.

G. Dynamic Visitor Activity Chart

The system uses Chart.js to display visitor activity.

It supports three chart granularities:

- Hourly: Displays visitor activity hour by hour.
- Daily: Displays visitor activity day by day.
- Monthly: Displays visitor activity month by month.

The chart automatically refreshes every 60 seconds to retrieve updated analytics.

H. CSV Export

The administrator can export filtered visitor records into CSV format.

The exported records can be opened using spreadsheet applications such as Microsoft Excel.

I. Secure Administrator Login

The system includes an authentication mechanism to restrict dashboard access.

Security features include:

- Username and password authentication
- Session-based login
- CSRF protection
- Secret-based API authentication
- Origin validation for website tracking requests

---

6. Database Design

The project uses TiDB Cloud with MySQL-compatible connectivity.

Database Name: "ip_management"

Table 1: websites

This table stores the websites monitored by the system.

Field| Description
website_id| Unique website identification number
website_name| Name of the monitored website

Table 2: visitors

This table stores the collected visitor information.

Field| Description
id| Unique visitor record ID
website_id| Website associated with the visit
ip_address| Visitor IP address
browser| Visitor's browser
operating_system| Visitor's operating system
device| Visitor's device category
country| Visitor's country
city| Visitor's city
visit_time| Date and time of visit

The "website_id" field connects visitor records to their respective websites.

---

7. Backend Functionality

The backend is developed using Python and Flask.

Its responsibilities include:

- Handling incoming visitor tracking requests.
- Validating authentication credentials.
- Processing visitor information.
- Identifying browser, operating system and device.
- Retrieving geographical information.
- Storing visitor records in TiDB Cloud.
- Managing administrator authentication.
- Generating dashboard statistics.
- Applying date and website filters.
- Providing activity chart data through JSON endpoints.
- Generating downloadable CSV files.

The Flask application is deployed on Render using Gunicorn.

---

8. Security Measures

Security is an important part of the IPManage system.

The following measures are implemented:

1. Secret Authentication: A private ingestion secret is used to authenticate requests sent to the Flask backend.
2. Origin Validation: Netlify Functions verify the requesting website's origin.
3. Environment Variables: Database credentials and secret keys are stored as environment variables.
4. Administrator Authentication: Dashboard access requires valid login credentials.
5. Session Management: Flask sessions maintain administrator login status.
6. CSRF Protection: Forms are protected against Cross-Site Request Forgery.
7. Secure Data Handling: Sensitive credentials are not exposed in the frontend source code.

---

9. Hosting and Deployment

The project uses cloud-based deployment services.

Component| Hosting Platform
Personal Portfolio| Netlify
Webvoro| Netlify
Backend API| Render
Database| TiDB Cloud
Geolocation Service| IPGeolocation API

This architecture allows both websites to use the same centralized analytics backend.

---

10. Advantages

- Centralized monitoring of multiple websites.
- Automatic visitor information collection.
- Geographical visitor analysis.
- Easy comparison between websites.
- Interactive data visualization.
- Date-based analytics.
- Downloadable visitor records.
- Cloud-based deployment.
- Reduced need for separate analytics systems.

---

11. Limitations

- Geolocation accuracy depends on the IPGeolocation service.
- Some IP addresses may not provide accurate geographical information.
- Visitors using VPNs or proxy servers may have different reported locations.
- Analytics depend on internet connectivity and availability of the hosting services.
- The system currently monitors only the websites configured in its tracking integration.

---

12. Future Enhancements

The project can be extended with the following features:

- Support for additional websites.
- Advanced visitor behaviour analysis.
- Real-time visitor monitoring.
- Traffic comparison between different time periods.
- More detailed geographical visualizations.
- Automated analytics reports.
- Additional administrator roles.
- Improved analytics and reporting features.

---

13. Conclusion

IPManage successfully demonstrates the development of a centralized website visitor analytics system using Python, Flask, MySQL-compatible database technology and modern web development tools.

The project combines visitor tracking, IP-based geolocation, database management, data filtering and interactive visualization into one administrative platform.

By integrating multiple websites with a common backend, IPManage provides a convenient way to collect and analyse website traffic from a centralized dashboard.

The project demonstrates the practical application of Python programming, database connectivity, API integration, web development and data visualization.

---

14. Project Information

Project Name: IPManage – Centralized Visitor Analytics System

Project Category: Class XII Computer Science Project

Backend Language: Python

Framework: Flask

Database: TiDB Cloud(MYSQL)

Deployment: Netlify and Render

Purpose: Centralized Website Visitor Monitoring and Analytics

Developed as: CBSE Class XII Computer Science Practical Project