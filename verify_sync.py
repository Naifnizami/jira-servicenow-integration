import os
import requests
import logging
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv
from getpass import getpass
from pythonjsonlogger import jsonlogger

# === Load .env ===
load_dotenv()

JIRA_BASE_URL = os.getenv("JIRA_BASE_URL")
SERVICENOW_URL = os.getenv("SERVICENOW_URL")
JIRA_CUSTOMFIELD_ID = os.getenv("JIRA_CUSTOMFIELD_ID")

# === Logging setup (JSON) ===
logger = logging.getLogger()
logger.setLevel(logging.INFO)
logHandler = logging.StreamHandler()
formatter = jsonlogger.JsonFormatter('%(asctime)s %(levelname)s %(message)s %(name)s', json_default=str)
logHandler.setFormatter(formatter)
logger.addHandler(logHandler)

def get_jira_issues(jira_email, jira_token):
    """Fetch all Jira issues that have a ServiceNow Incident Number."""
    url = f"{JIRA_BASE_URL}/rest/api/3/search"
    
    # --- THIS IS THE FINAL, CORRECT JQL ---
    # Now that we know the authentication is fixed, we can use the simple,
    # standard, and most readable JQL syntax.
    # This queries the custom field by its ID, which is the most reliable method.
    jql = f'"{JIRA_CUSTOMFIELD_ID}" IS NOT EMPTY ORDER BY created DESC'
    
    logger.info("Executing JQL search", extra={"jql": jql})

    params = {"jql": jql, "fields": f"summary,{JIRA_CUSTOMFIELD_ID}"}
    response = requests.get(url, params=params, auth=HTTPBasicAuth(jira_email, jira_token))
    
    if response.status_code != 200:
        logger.error(
            "JQL search failed. Please verify the JIRA_CUSTOMFIELD_ID in your .env file and your API token permissions.",
            extra={"event": "jira_fetch_failed", "status": response.status_code, "response_text": response.text}
        )
        return []
    
    data = response.json()
    issues = data.get("issues", [])
    logger.info("Successfully fetched all linked Jira issues!", extra={"event": "jira_fetch_success", "count": len(issues)})
    return issues

def verify_issue(issue, sn_user, sn_pass):
    """Check if the linked ServiceNow Incident still exists."""
    issue_key = issue["key"]
    fields = issue["fields"]
    incident_number = fields.get(JIRA_CUSTOMFIELD_ID)

    logger.info("Verifying Jira issue", extra={"event": "verify_start", "issue": issue_key, "incident": incident_number})

    if not incident_number:
        logger.warning("No ServiceNow Incident Number found (field might be empty on this issue)", extra={"event": "verify", "issue": issue_key})
        return

    url = f"{SERVICENOW_URL}/api/now/table/incident"
    params = {"sysparm_query": f"number={incident_number}", "sysparm_limit": 1}
    response = requests.get(url, params=params, auth=(sn_user, sn_pass))

    if response.status_code == 200:
        result = response.json().get("result", [])
        if result:
            logger.info("Verification success", extra={"event": "verify", "issue": issue_key, "incident": incident_number, "status": "in_sync"})
        else:
            logger.error("ORPHANED LINK: Incident not found in ServiceNow", extra={"event": "verify", "issue": issue_key, "incident": incident_number, "status": "missing"})
    else:
        logger.error("Failed ServiceNow API call", extra={"event": "verify", "issue": issue_key, "incident": incident_number, "status": response.status_code})


def main():
    """Main function to orchestrate the audit process."""
    jira_email = input("Enter your Jira email: ")
    jira_token = getpass("Enter your Jira API token: ")
    sn_user = input("Enter your ServiceNow username: ")
    sn_pass = getpass("Enter your ServiceNow password: ")

    issues = get_jira_issues(jira_email, jira_token)

    if issues:
        print(f"\nFound {len(issues)} linked issues. Now verifying against ServiceNow...")
        for issue in issues:
            verify_issue(issue, sn_user, sn_pass)
        print("\nVerification complete.")
    else:
        print("\nNo issues found with a linked ServiceNow incident number.")


if __name__ == "__main__":
    main()
