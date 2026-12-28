# DART · Document and Assignment Routing Tracker

DART helps an office follow a document from its first submission to its final action. A sender can attach a file, choose recipients and see who has received it. Recipients can record actions, forward the document and track related work.

[Open the live DART application](https://dart-hosted-free.onrender.com/)

> **Note for the IT 101 instructor**
>
> For security and privacy, this submission excludes the live deployment’s credentials, environment values, user accounts, database contents and uploaded documents. The deployment files are templates for setting up a separate instance.
>
> To run and evaluate this copy, follow [Run locally](#run-locally) and create your own administrator account with `createsuperuser`. You can then [try a document handoff](#try-a-document-handoff) using sample data. Your local changes will not affect the live application.

## Project objectives

DART helps administrative staff at Butuan City Colleges answer three questions about each document.

- **Where is it now?** Give senders and recipients one tracking number to look up the file, its current status and its action history.
- **Who acts next?** Show who received the document, which review steps remain and who owns each related task.
- **When is it due?** Show deadlines, priorities and progress together so staff can follow up before work falls behind.

## Technologies and tools

| Component | Tools and purpose |
| --- | --- |
| Web application | Python 3.12 and Django 5.2 handle sign-in, permissions, routing and task updates. |
| User interface | Django templates, HTML, CSS, Bootstrap, JavaScript and jQuery provide the document tables, cards and forms. |
| Database and storage | The local walkthrough uses SQLite and local files. The hosted configuration uses PostgreSQL and private object storage. |
| Document processing | PyMuPDF, Pillow and qrcode support PDF handling, signature images and QR codes. |
| Deployment and testing | Render runs Gunicorn and WhiteNoise serves static files. Django’s test runner runs the checks in [login/tests.py](login/tests.py). |

See [requirements.txt](requirements.txt) for the exact Python package versions.

## Instructor test accounts

For a live walkthrough, [sign in to DART](https://dart-hosted-free.onrender.com/login/) as `instructor` using the password shared privately by the IT 101 team. Ask the team for the two optional recipient logins if you want to see the workflow from both sides.

| Username | Demo role | What to try |
| --- | --- | --- |
| `instructor` | Sender | Create a document and follow its action history. |
| `demo.reviewer` | First recipient · Mia Santos | Receive the document, record a review and close the first step. |
| `demo.approver` | Second recipient · Leo Reyes | Receive the document after Mia finishes and record the final action. |

These are standard user roles. No administrator access is needed for the walkthrough. Use fictional documents only. The public source copy contains no preconfigured users.

## How routing works

| Workflow | Who can act |
| --- | --- |
| Parallel | Recipients receive the document together and can act independently. |
| Sequential | The next recipient takes over when the previous step closes. |
| Collaborative | Recipients review the same document and the creator handles final closure. |

DART also provides QR lookup, PDF previews and visible signature stamps, task assignments, progress notes and in-app notifications. A signature stamp places an image on a PDF. It does not provide certificate-based verification.

## Run locally

Install Python 3.12 and Git. Open PowerShell and clone the repository.

```powershell
git clone https://github.com/Ay-ros/DART-public.git
cd DART-public
```

If you downloaded a ZIP from GitHub, extract it and open PowerShell in the folder containing `manage.py` instead. The commands below use an empty SQLite database and local file storage. They need no cloud credentials.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:SECRET_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
$env:DEBUG = "True"
$env:DATABASE_URL = "sqlite:///db.sqlite3"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

Open [the sign-in page](http://127.0.0.1:8000/login/) with the account you created. The environment variables above last for the current PowerShell session. To keep a stable local key, store it in an untracked `.env` file. Keep debug mode on your own machine only.

For PostgreSQL, use a connection URL for an empty development database before running migrations. The hosted application uses PostgreSQL. SQLite is intended for a local walkthrough.

## Try a document handoff

For a local walkthrough, first use [Django admin](http://127.0.0.1:8000/admin/) to create the [three test accounts](#instructor-test-accounts) with separate local passwords. Leave staff and superuser status unchecked and assign no groups or permissions. Sign out of the administrator account before starting.

1. As `instructor`, create an outgoing document with a sample PDF. Choose **Sequential approval** and put Mia Santos first and Leo Reyes second. Save the tracking number.
2. Sign in as `demo.reviewer` in a separate browser session. Open **Incoming**, receive the document, add a review note and close your step.
3. Switch to `demo.approver`. Find the same tracking number in **Incoming**, receive the document and record your action.
4. Return to `instructor` and check the action history. Both recipients’ actions should appear in order.

To run the tests, use the same environment and run `.\.venv\Scripts\python.exe manage.py test login`.

## Code guide

| Location | Responsibility |
| --- | --- |
| [login/models.py](login/models.py) | Documents, routing steps, tasks, assignments and notifications |
| [login/permissions.py](login/permissions.py) | Document access and workflow checks |
| [login/views.py](login/views.py) | Request handling and document actions |
| [login/pdf_qr.py](login/pdf_qr.py) and [login/pdf_signature.py](login/pdf_signature.py) | QR placement, PDF previews and signature stamps |
| [templates](templates) and [static](static) | Django pages, styles, scripts and fonts |
| [dart/hosted_settings.py](dart/hosted_settings.py) | Hosted database, storage and HTTPS configuration |

## Optional deployment for a separate instance

The hosted setup uses a Render web service running Django through Gunicorn, Neon PostgreSQL for application data and a private Neon Object Storage bucket for uploads. WhiteNoise serves static files. This repository is a source snapshot with its own history. The live service is managed separately.

To deploy your own instance, use [render-free.yaml](render-free.yaml) as the Blueprint path. Provision an empty database and a private bucket. Enter the following values in Render's environment settings.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Direct PostgreSQL connection URL with TLS enabled |
| `AWS_S3_ENDPOINT_URL` | Neon storage endpoint from `AWS_ENDPOINT_URL_S3`, without a bucket path |
| `AWS_S3_REGION_NAME` | Storage region from `AWS_REGION` |
| `AWS_STORAGE_BUCKET_NAME` | Name of your private bucket |
| `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` | Storage credentials for this instance |

The Blueprint generates `SECRET_KEY` and `ADMIN_PASSWORD`. On an empty database, the startup command creates the initial admin account. Retrieve the password in Render and change it at first sign-in. The `/healthz` endpoint checks the web process. Verify database access and private upload retrieval separately.

Email delivery requires a configured mail provider. No scheduled jobs or backups are provisioned by the Blueprint. Some pages load browser libraries and fonts from public CDNs.

## Data handling

Use test data for demonstrations. Keep real documents, profile images, signatures, database backups, passwords and API keys out of version control. The public copy excludes runtime data and deployment credentials. CSV imports omit passwords. New imported accounts need a password set through Django admin before sign-in.

## IT 101 project team

The table follows the speaking order in the video presentation.

| Presenter | Team member | Contributions |
| --- | --- | --- |
| 1 · Ayo | Ayo Rosario M. Balajeboco | Led the project, managed the schedule and deployed DART. Drafted the report, added test cases and published the source code, setup guide and automated tests. |
| 2 · Achi | Achilles Mohan M. Mella | Documented the hosting service and setup steps for the IT 101 submission. |
| 3 · Charles | Prince Charles A. Aniñon | Served as systems analyst and developer. Designed the system architecture, documented the database structure and wrote the troubleshooting guide. |
| 4 · Jasper | Jasper O. Densing | Checked the test cases and reviewed and proofread sections of the report. |
| 5 · Fatima | Fatima Nicole M. Cantutay | Worked on the diagrams that illustrate the data model. |

Ayo and Charles also documented the system’s functions, interfaces and services.

## Original project contributor

**Adrian Seibarh N. Labadia** served as a developer and quality assessor on the original DART team before the IT 101 project. He contributed to the project overview and technology descriptions and added diagrams and flowcharts. He worked with Ayo and Charles to test DART, incorporate feedback and prepare the documentation and results report.

The five presenters listed above form the IT 101 group.
