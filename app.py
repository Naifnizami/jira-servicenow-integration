# --- A full-featured, bi-directional integration between Jira and ServiceNow ---
#
# Final Version - Includes tiered notifications (Email for critical, Slack for informational)
# This script listens for webhooks to create a seamless workflow for teams using both platforms.
#
import os
import time
import logging
import smtplib
import requests
from email.mime.text import MIMEText
from flask import Flask, request, jsonify
from dotenv import load_dotenv
from requests.auth import HTTPBasicAuth

# --- 1. Configuration Loading ---
# Load environment variables from the .env file to keep all secrets and configurations in one place.
load_dotenv()
JIRA_BASE_URL = os.getenv("JIRA_BASE_URL")
JIRA_USER = os.getenv("JIRA_EMAIL")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN")
JIRA_CUSTOMFIELD_ID = os.getenv("JIRA_CUSTOMFIELD_ID")
JIRA_USER_DISPLAY_NAME = os.getenv("JIRA_USER_DISPLAY_NAME", "Naif Nizami")
JIRA_AUTH = HTTPBasicAuth(JIRA_USER, JIRA_API_TOKEN)

SERVICENOW_URL = os.getenv("SERVICENOW_URL")
SERVICENOW_USER = os.getenv("SERVICENOW_USERNAME")
SERVICENOW_PASS = os.getenv("SERVICENOW_PASSWORD")
SERVICENOW_AUTH = (SERVICENOW_USER, SERVICENOW_PASS)
SERVICENOW_WEBHOOK_SECRET = os.getenv("SERVICENOW_WEBHOOK_SECRET")

SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL")
EMAIL_FROM = os.getenv("SMTP_USERNAME")
EMAIL_TO = os.getenv("EMAIL_RECIPIENT")
SMTP_SERVER = os.getenv("SMTP_SERVER")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USERNAME")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")

# --- 2. Flask Application Setup ---
app = Flask(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# --- 3. Generic Utility & API Helper Functions ---
def retry_request(method, url, **kwargs):
    kwargs.setdefault('timeout', 15)
    for attempt in range(3):
        try:
            r = requests.request(method, url, **kwargs)
            r.raise_for_status()
            return r
        except requests.exceptions.RequestException as e:
            logger.error({"event": "http_request_failed", "error": str(e)})
            time.sleep(2 ** attempt)
    return None

def parse_adf_description(adf):
    if not isinstance(adf, dict): return adf if isinstance(adf, str) else ""
    lines = [tp['text'] for b in adf.get('content',[]) if b.get('type')=='paragraph' for tp in b.get('content',[]) if tp.get('type')=='text']
    return "\n".join(lines)

def get_jira_issue_latest(key):
    r = retry_request("GET", f"{JIRA_BASE_URL}/rest/api/3/issue/{key}?fields={JIRA_CUSTOMFIELD_ID}", auth=JIRA_AUTH)
    return r.json() if r else None

def post_comment_to_jira(key, text, url=None):
    if url:
        adf = {"body": {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [{"type": "text", "text": " ".join(text.split()[:-1]) + " "}, {"type": "text", "text": text.split()[-1], "marks": [{"type": "link", "attrs": {"href": url}}]}]}]}}
    else:
        adf = {"body": {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}}
    retry_request("POST", f"{JIRA_BASE_URL}/rest/api/3/issue/{key}/comment", auth=JIRA_AUTH, json=adf)

def update_jira_custom_field(key, number):
    retry_request("PUT", f"{JIRA_BASE_URL}/rest/api/3/issue/{key}", auth=JIRA_AUTH, json={"fields": {JIRA_CUSTOMFIELD_ID: number}})

def find_snow_incident_by_jirakey(key):
    r = retry_request("GET", f"{SERVICENOW_URL}/api/now/table/incident", auth=SERVICENOW_AUTH, params={"sysparm_query": f"u_jira_issue_key={key}", "sysparm_limit": 1})
    if r and r.json().get("result"): return r.json()["result"][0]
    return None

def add_work_note_to_snow(sys_id, note):
    retry_request("PATCH", f"{SERVICENOW_URL}/api/now/table/incident/{sys_id}", auth=SERVICENOW_AUTH, json={"work_notes": note})

def create_servicenow_incident(key, summary, description):
    jira_url = f"{JIRA_BASE_URL}/browse/{key}"
    payload = {"short_description": f"[{key}] {summary}", "description": description, "u_jira_issue_key": key, "u_jira_url": jira_url}
    r = retry_request("POST", f"{SERVICENOW_URL}/api/now/table/incident", auth=SERVICENOW_AUTH, json=payload)
    if r and r.status_code == 201:
        result = r.json().get("result", {})
        return result.get("number"), f"{SERVICENOW_URL}/nav_to.do?uri=incident.do?sys_id={result.get('sys_id')}"
    return None, None

# --- 4. Notification Functions ---

def send_slack_notification(message):
    """Sends a formatted message to Slack. Used for all informational alerts."""
    if SLACK_WEBHOOK_URL:
        retry_request("POST", SLACK_WEBHOOK_URL, json={"text": message})

def send_creation_email(key, number, url):
    """Sends a formal email notification specifically for new incident creation."""
    if not all([EMAIL_FROM, EMAIL_TO, SMTP_USER, SMTP_PASSWORD]): return
    subject = f"New Incident Created for Jira Issue {key}"
    body = f"Jira Issue: {JIRA_BASE_URL}/browse/{key}\nServiceNow Incident: {number}\nLink: {url}"
    msg = MIMEText(body)
    msg["From"], msg["To"], msg["Subject"] = EMAIL_FROM, EMAIL_TO, subject
    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(EMAIL_FROM, EMAIL_TO, msg.as_string())
    except Exception as e:
        logger.error({"event": "email_failed", "error": str(e)})

def send_status_change_email(key, status_from, status_to):
    """Sends a formal email specifically for critical Jira status change events."""
    if not all([EMAIL_FROM, EMAIL_TO, SMTP_USER, SMTP_PASSWORD]): return
    subject = f"Status Change for Jira Issue {key}: {status_from} -> {status_to}"
    body = f"The status for Jira Issue {key} has been updated.\n\n   - Previous Status: {status_from}\n   - New Status: {status_to}\n\nView the issue here: {JIRA_BASE_URL}/browse/{key}"
    msg = MIMEText(body)
    msg["From"], msg["To"], msg["Subject"] = EMAIL_FROM, EMAIL_TO, subject
    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(EMAIL_FROM, EMAIL_TO, msg.as_string())
        logger.info({"event": "status_change_email_sent", "issue": key})
    except Exception as e:
        logger.error({"event": "email_failed", "error": str(e)})

# --- 5. Flask Webhook Handlers ---

@app.route("/rest/webhooks/jira_create", methods=["POST"])
def handle_jira_creation_webhook():
    """Endpoint for the 'IS EMPTY' webhook. Handles new issue creation."""
    data = request.json
    issue = data.get("issue", {})
    issue_key = issue.get("key")
    if not issue_key: return jsonify({"status": "error"}), 400

    # This webhook is only for creation. It should not process updates.
    # The idempotency check is the final safeguard against duplicate processing.
    if get_jira_issue_latest(issue_key).get("fields", {}).get(JIRA_CUSTOMFIELD_ID) or find_snow_incident_by_jirakey(issue_key):
        return jsonify({"status": "skipped", "reason": "Already linked"}), 200

    # Proceed with creating the incident in ServiceNow.
    incident_number, incident_url = create_servicenow_incident(
        issue_key,
        issue.get("fields", {}).get("summary", "No Summary"),
        parse_adf_description(issue.get("fields", {}).get("description"))
    )

    if incident_number and incident_url:
        update_jira_custom_field(issue_key, incident_number)
        post_comment_to_jira(issue_key, f"Linked ServiceNow Incident: {incident_number}", url=incident_url)
        # Send notifications for the new incident.
        creation_message = f"*New Incident Created*\n*Jira:* <{JIRA_BASE_URL}/browse/{issue_key}|{issue_key}>\n*ServiceNow:* <{incident_url}|{incident_number}>"
        send_slack_notification(creation_message)
        send_creation_email(issue_key, incident_number, incident_url)
        return jsonify({"status": "created"}), 201
    
    return jsonify({"status": "error"}), 500

@app.route("/rest/webhooks/jira_update", methods=["POST"])
def handle_jira_update_webhook():
    """Endpoint for the 'IS NOT EMPTY' webhook. Handles comments AND status changes."""
    data = request.json
    issue = data.get("issue", {})
    issue_key = issue.get("key")
    if not issue_key: return jsonify({"status": "error"}), 400
    
    # Check for a status change first, as it's a critical event.
    for item in data.get("changelog", {}).get("items", []):
        if item.get("fieldId") == "status":
            status_from = item.get("fromString", "None")
            status_to = item.get("toString", "To Do")
            slack_message = f"Status Changed for <{JIRA_BASE_URL}/browse/{issue_key}|{issue_key}> from *'{status_from}'* to *'{status_to}'*"
            send_slack_notification(slack_message)
            send_status_change_email(issue_key, status_from, status_to)
            return jsonify({"status": "notified"}), 200 # Job is done.

    # If it wasn't a status change, check for a new comment.
    if data.get("webhookEvent") == "comment_created":
        comment = data.get("comment", {})
        author = comment.get("author", {})
        comment_body = comment.get("body", "")
        
        is_integration_user = (author.get("emailAddress") == JIRA_USER or author.get("displayName") == JIRA_USER_DISPLAY_NAME)
        is_automated_comment = (comment_body.startswith("Linked ServiceNow") or comment_body.startswith("Work Note from ServiceNow"))
        
        if is_integration_user and is_automated_comment:
            return jsonify({"status": "skipped", "reason": "Loop prevention"}), 200

        incident = find_snow_incident_by_jirakey(issue_key)
        if incident:
            note = f"Comment from Jira by {author.get('displayName', 'Unknown User')}:\n{comment_body}"
            add_work_note_to_snow(incident.get("sys_id"), note)
            incident_url = f"{SERVICENOW_URL}/nav_to.do?uri=incident.do?sys_id={incident.get('sys_id')}"
            slack_message = f"New Comment on <{JIRA_BASE_URL}/browse/{issue_key}|{issue_key}> synced to <{incident_url}|{incident.get('number')}>."
            send_slack_notification(slack_message)
            return jsonify({"status": "synced"}), 200
            
    return jsonify({"status": "no_action_taken"}), 200

@app.route("/rest/webhooks/servicenow_update", methods=["POST"])
def handle_servicenow_update():
    """Endpoint for the ServiceNow Business Rule to sync work notes."""
    if request.headers.get('x-secret-token') != SERVICENOW_WEBHOOK_SECRET:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    data = request.json
    issue_key, work_note = data.get("jira_issue_key"), data.get("work_note")
    if not all([issue_key, work_note]): return jsonify({"status": "error"}), 400

    post_comment_to_jira(issue_key, f"Work Note from ServiceNow:\n{work_note}")
    
    incident = find_snow_incident_by_jirakey(issue_key)
    if incident:
        incident_url = f"{SERVICENOW_URL}/nav_to.do?uri=incident.do?sys_id={incident.get('sys_id')}"
        slack_message = f"New Work Note on <{incident_url}|{incident.get('number')}> synced to <{JIRA_BASE_URL}/browse/{issue_key}|{issue_key}>."
        send_slack_notification(slack_message)

    return jsonify({"status": "synced"}), 200

# --- 6. Main Execution Block ---
if __name__ == "__main__":
    app.run(debug=True, port=5000)
