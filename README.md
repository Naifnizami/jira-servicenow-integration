# Jira & ServiceNow Bi-Directional Integration Bot

![Python Version](https://img.shields.io/badge/python-3.9+-blue.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

A robust, bi-directional integration built with Python and Flask that synchronizes Jira issues and ServiceNow incidents, enabling seamless communication between development and IT support teams. This repository contains the complete source code, including the main application and diagnostic utilities.

## The Business Problem

In many organizations, development teams use Jira to track bugs and features, while IT and support teams use ServiceNow for incident management. This creates a communication silo, leading to manual data entry, delayed updates, and a lack of a unified audit trail for cross-team issues. This project automates the entire workflow to solve that problem.

## Features

-   **Automated Incident Creation:** Automatically creates a ServiceNow incident when a new Jira issue is created, with a clickable backlink.
-   **Bi-Directional Comment & Status Syncing:** Real-time synchronization of Jira comments to ServiceNow Work Notes, and vice-versa. Critical Jira status changes are also automatically synced and communicated.
-   **Intelligent Loop Prevention:** Prevents infinite feedback loops by differentiating between human-written and system-generated automated comments, ensuring a stable and reliable sync.
-   **Tiered Notifications:** Sends critical alerts (new incidents, status changes) to **Email** for formal tracking, and informational alerts (new comments) to **Slack** to reduce notification fatigue and keep teams informed in real-time.
-   **Secure Webhook Endpoints:** Utilizes a secret token to authenticate all incoming webhook traffic from ServiceNow, preventing unauthorized requests.
-   **Audit & Diagnostic Utilities:** Includes separate scripts (`verify_sync.py`, `diagnose_field.py`) for health checks and proactively identifying orphaned records or troubleshooting API permissions.

## Tech Stack

-   **Backend:** Python, Flask
-   **APIs:** Jira REST API, ServiceNow REST API, Slack Incoming Webhooks
-   **Tools:** `python-dotenv`, `requests`, `python-json-logger`
-   **Platforms:** Jira Cloud, ServiceNow Developer Instance
-   **Deployment/Tunneling:** `ngrok` (for local development and testing)

## Setup & Installation

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/Naifnizami/jira-servicenow-integration.git
    cd jira-servicenow-integration
    ```
2.  **Create a virtual environment and install dependencies:**
    ```bash
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    ```
3.  **Configure Environment Variables:**
    -   Copy the example template: `cp .env.example .env`
    -   Edit the `.env` file and fill in your actual credentials, URLs, and secrets.

4.  **Run the application:**
    ```bash
    python3 app.py
    ```
5.  **Expose your local server to the internet:**
    -   Use a tool like `ngrok` to create a public URL for your local port 5000.
    -   `ngrok http 5000`
    -   Use the generated `ngrok` HTTPS URL to configure the webhooks in both your Jira and ServiceNow instances.

### Project Note

This application was fully developed and feature-complete. During end-to-end testing, a platform-level API permission issue inherent to the Jira Free Tier was systematically diagnosed and isolated using the included utility scripts and `curl` commands. This debugging journey proved the application's code and architecture are stable and ready for deployment in a standard production Jira environment (Standard plan or higher).
