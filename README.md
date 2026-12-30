# App Platform API

## Project overview

App Platform API is a FastAPI backend that exposes health checks, application
and user management, and UI configuration endpoints.

Application registration, user assignments, and application UI configuration
are stored in PostgreSQL. The application config endpoints read and write the
`app_configs` table; the separate generic configuration and GitHub endpoints
continue to manage files in the configured GitHub repository. Application
configuration writes and GitHub management endpoints require an administrator
account. Reading an application's UI configuration enforces the existing
application-access rules.

## Technology stack

- Python 3.9+
- FastAPI for the HTTP API and OpenAPI documentation
- Pydantic and Pydantic Settings for response models and configuration
- SQLAlchemy and Psycopg 3 for Neon PostgreSQL connectivity
- Python's standard-library HTTP client for GitHub REST API requests
- Uvicorn as the ASGI development and production server

## Project structure

```text
app-platform-api/
├── app/
│   ├── database.py        # PostgreSQL engine and request-scoped sessions
│   ├── core/
│   │   └── config.py       # Application settings and environment variables
│   ├── routes/
│   │   ├── github.py        # GitHub read and write endpoints
│   │   └── health.py        # Application and database health endpoints
│   ├── services/
│   │   └── github.py       # GitHub REST API client
│   └── main.py             # FastAPI app, CORS, and route registration
├── .env.example            # Safe template for local configuration
├── .gitignore              # Local and generated files excluded from Git
├── README.md
└── requirements.txt        # Python dependencies
```

## Prerequisites

- Python 3.9 or newer
- Git

## Local setup

Open a terminal in the project directory (the directory containing
`requirements.txt`). Create and activate a virtual environment.

Create the environment:

```powershell
python -m venv .venv
```

Activate it in Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

On macOS or Linux, activate it with:

```bash
source .venv/bin/activate
```

If PowerShell prevents activation due to its execution policy, use a terminal
where script activation is permitted or run the environment's Python directly
as `.venv\Scripts\python.exe`.

Install the dependencies:

```powershell
python -m pip install -r requirements.txt
```

## Environment variable configuration

The application loads these values from environment variables. For local
development, it also reads a `.env` file in the project directory. Environment
variables set directly in the process take precedence over values in `.env`.

Create a local `.env` file from the example:

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS or Linux
cp .env.example .env
```

Edit `.env` to configure the application:

| Variable | Description | Default |
| --- | --- | --- |
| `APP_NAME` | FastAPI application title | `App Platform API` |
| `APP_VERSION` | API version shown in the OpenAPI document | `0.1.0` |
| `APP_DESCRIPTION` | FastAPI application description | `A lightweight backend API for the App Platform.` |
| `ENVIRONMENT` | Deployment environment (`development` or `production`) | `development` |
| `ALLOWED_ORIGINS` | JSON array of frontend origins permitted by CORS | `["http://localhost:4200"]` |
| `GITHUB_TOKEN` | Fine-grained GitHub Personal Access Token; keep this server-side | Empty |
| `GITHUB_OWNER` | GitHub user or organization that owns the repository | Empty |
| `GITHUB_REPOSITORY` | Configuration repository name | `app-ui-config` |
| `GEMINI_API_KEY` | Server-side Gemini API key for AI grid configuration | Empty |
| `GEMINI_MODEL` | Gemini model name used for grid configuration requests | `gemini-3.5-flash-lite` |
| `SUPER_ADMIN_NAME` | Name for the initial Super Admin account | `Super Administrator` |
| `SUPER_ADMIN_EMAIL` | Email for the initial Super Admin account; created only when no Super Admin exists | Empty |
| `SUPER_ADMIN_PASSWORD` | Password for the initial Super Admin account | Empty |
| `ADMIN_NAME` | Name for the optional initial Admin account | `Administrator` |
| `ADMIN_EMAIL` | Email for the optional initial Admin account | Empty |
| `ADMIN_PASSWORD` | Password for the optional initial Admin account | Empty |
| `DATABASE_URL` | Neon PostgreSQL connection string; retain `sslmode=require` | Empty |

Configure both `SUPER_ADMIN_EMAIL` and `SUPER_ADMIN_PASSWORD` to bootstrap the
platform's single Super Admin. The seed does not replace an existing Super
Admin. `ADMIN_EMAIL` and `ADMIN_PASSWORD` continue to create a separate Admin
account. Keep these account credentials private and use distinct email
addresses when configuring both accounts.

Admins can manage only USER accounts created by their account, and can only
assign applications already available to them. Super Admin access to
applications is role-based and does not rely on user-application assignment
records. An Admin account is the customer boundary: USER accounts managed by
that Admin inherit its application access.

For Angular's local development server, keep
`ALLOWED_ORIGINS=["http://localhost:4200"]`. To allow additional frontends,
include their full origins in the JSON array, for example
`ALLOWED_ORIGINS=["http://localhost:4200","https://app.example.com"]`.
Origins must include the scheme and must not include a path.

Keep `.env` local; it is excluded from Git. `.env.example` contains development
defaults and placeholders, and is safe to commit. Never commit your Neon
connection string or GitHub credentials. The GitHub token is used only by the
backend and is never returned by its API.

## Set up Neon PostgreSQL

1. Sign in to [Neon](https://neon.tech/) and create a project. Choose a region
   close to your Render service when possible.
2. In the Neon project dashboard, open **Connect**, select your database and
   branch, and copy its connection string. Use the pooled connection option
   when available for a web service, and retain `sslmode=require`.
3. Add the URL as `DATABASE_URL` in the local `.env` file. The application
   accepts Neon URLs beginning with either `postgresql://` or
   `postgresql+psycopg://` and uses the Psycopg 3 driver.

Never put a real connection string in `.env.example` or commit it to Git.

### Configure Neon on Render

In the Render dashboard, open your Web Service, go to **Environment**, and add
an environment variable named `DATABASE_URL` with the connection string copied
from Neon. Save the change and redeploy or restart the service. Render
environment variables are read by the application using the same settings
configuration as local environment variables.

## Run the FastAPI application

From the project directory, with the virtual environment activated:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API will be available at `http://127.0.0.1:8000`.

## API endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Check whether the API is running |
| `GET` | `/health/db` | Check whether Neon PostgreSQL is reachable |
| `GET` | `/api/github/repository` | Get basic information about the configured repository |
| `GET` | `/api/github/branches` | List repository branches and latest commit IDs |
| `GET` | `/api/github/files?branch=main&path=config.json` | Read a file from a branch |
| `PUT` | `/api/github/files` | Create or update a JSON file on a branch |
| `POST` | `/api/github/branches` | Create a branch from an existing branch |
| `GET` | `/api/configurations/applications?branch=development` | List application folders |
| `GET` | `/api/configurations/applications/app-1/files?branch=development` | List JSON configuration files for an application |
| `GET` | `/api/configurations/applications/app-1/files/grid-config.json?branch=development` | Fetch an application configuration |
| `PUT` | `/api/configurations/applications/app-1/files/grid-config.json` | Create or update an application configuration |
| `POST` | `/ai/grid-configurator/chat` | Return a schema-validated temporary grid configuration update, including grid options and column definitions |

Example response:

```json
{
  "status": "healthy",
  "message": "App Platform API is running"
}
```

Swagger UI documentation: `http://127.0.0.1:8000/docs`

Test the database endpoint after setting `DATABASE_URL` and starting the app:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/db
```

Or use curl:

```bash
curl http://127.0.0.1:8000/health/db
```

A successful check returns `{"status":"healthy","database":"connected"}`. If
the variable is missing or PostgreSQL cannot be reached, the endpoint responds
with HTTP 503 and a safe error message.

OpenAPI schema: `http://127.0.0.1:8000/openapi.json`

ReDoc documentation: `http://127.0.0.1:8000/redoc`

In Swagger UI, expand a GitHub endpoint, select **Try it out**, enter any
required query parameters or request body, and select **Execute**. GitHub
management routes require an administrator access token. The GitHub personal
access token remains configured on the server and is never sent by the browser.

Example requests:

```text
GET http://127.0.0.1:8000/api/github/repository
GET http://127.0.0.1:8000/api/github/branches
GET http://127.0.0.1:8000/api/github/files?branch=main&path=config.json
```

Example repository response:

```json
{
  "id": 123456789,
  "name": "example-repository",
  "full_name": "example-owner/example-repository",
  "private": true,
  "visibility": "private",
  "description": "Example repository",
  "html_url": "https://github.com/example-owner/example-repository",
  "default_branch": "main"
}
```

Example branches response:

```json
[
  {
    "name": "main",
    "commit": "0123456789abcdef0123456789abcdef01234567"
  }
]
```

Example file response:

```json
{
  "name": "config.json",
  "path": "config.json",
  "sha": "0123456789abcdef0123456789abcdef01234567",
  "size": 20,
  "html_url": "https://github.com/example-owner/example-repository/blob/main/config.json",
  "content": "{\n  \"enabled\": true\n}"
}
```

### Write a JSON configuration file

`PUT /api/github/files` creates the file when it is absent or updates it when
it exists. The request content must be a JSON object:

```json
{
  "branch": "development",
  "path": "configs/development/grid-config.json",
  "content": {
    "columns": [
      {
        "field": "name",
        "headerName": "Name",
        "visible": true
      }
    ]
  },
  "message": "Update grid configuration"
}
```

Example response:

```json
{
  "operation": "updated",
  "path": "configs/development/grid-config.json",
  "branch": "development",
  "commit_sha": "0123456789abcdef0123456789abcdef01234567",
  "commit_url": "https://github.com/example-owner/app-ui-config/commit/0123456789abcdef0123456789abcdef01234567"
}
```

### Create a branch

`POST /api/github/branches` creates a branch from the latest commit on its
source branch:

```json
{
  "branch_name": "feature/grid-config",
  "source_branch": "development"
}
```

Example response:

```json
{
  "name": "feature/grid-config",
  "commit": "0123456789abcdef0123456789abcdef01234567",
  "url": "https://api.github.com/repos/example-owner/app-ui-config/git/refs/heads/feature/grid-config"
}
```

To try the full workflow in Swagger at `http://127.0.0.1:8000/docs`:

1. Call `GET /api/github/repository` and `GET /api/github/branches`.
2. Read a known JSON file with `GET /api/github/files`, setting `branch` and
   `path`.
3. Use `PUT /api/github/files` with a development branch and a JSON request
   body. Repeat with the same path to update the file and verify that
   `operation` is `updated`.
4. Use `POST /api/github/branches` with a new branch name and the development
   source branch.
5. Check the returned commit URL and branch in GitHub.

## GitHub setup

After creating a **private** GitHub repository named `app-platform-api` with
`main` as its default branch, run these commands from the project directory.
The `git add` command stages project files except those excluded by `.gitignore`;
`git status` lets you review what is staged; `git commit` records the initial
version locally.

```powershell
git add .
git status
git commit -m "Initial FastAPI application setup"
```

Connect the local repository to GitHub and push the `main` branch:

```powershell
git remote add origin https://github.com/<YOUR-USERNAME>/app-platform-api.git
git branch -M main
git push -u origin main
```

Replace `<YOUR-USERNAME>` with your GitHub username or organization name.
Creating the GitHub repository with no README, license, or .gitignore avoids
conflicting starter commits. The push uploads the local commit; it is not run
automatically by this project setup.

## Adding API route modules

`APIRouter` keeps endpoints for a feature together in their own file instead of
putting every endpoint in `main.py`. This makes each module easier to read and
lets the application register feature routers in one place.

Add a new route file under `app/routes/`, such as `app/routes/configuration.py`:

```python
from fastapi import APIRouter

router = APIRouter(tags=["configuration"])


@router.get("/configuration")
def get_configuration() -> dict[str, str]:
    return {"status": "available"}
```

Then import and register its router in `app/main.py`:

```python
from app.routes.configuration import router as configuration_router

app.include_router(configuration_router, prefix="/api")
```

Follow the same pattern for future route modules such as `users.py` or
`projects.py`. Add a new folder only if a future feature needs one.

## Create a GitHub Fine-grained Personal Access Token

1. In GitHub, open **Settings** → **Developer settings** → **Personal access
   tokens** → **Fine-grained tokens**, then select **Generate new token**.
2. Choose the resource owner that owns the target repository and restrict
   **Repository access** to only that repository.
3. Under **Repository permissions**, grant **Contents: Read and write**.
   Metadata read access is included automatically by GitHub when repository
   access is restricted.
4. Generate the token and copy it when GitHub displays it. Store it in the
   local `.env` as `GITHUB_TOKEN`, or add it as a secret in Render's
   **Environment** tab. Never commit or send the token to Angular.
5. Set `GITHUB_OWNER` to the user/organization that owns `app-ui-config`, and
   set `GITHUB_REPOSITORY=app-ui-config`. Restart the local server after
   changing `.env`.

For Render, add these values under the service's **Environment** tab. Store
`GITHUB_TOKEN` as a secret environment variable and never add it to source
control, frontend configuration, request examples, or API responses.

## Deploy to Render

### Create the Render Web Service

1. Push this project to a GitHub repository and sign in to [Render](https://render.com/).
2. From the Render dashboard, select **New +** → **Web Service**.
3. Connect GitHub if prompted, authorize Render to access the repository, and
   select this project's repository.
4. Configure the service:

   | Setting | Value |
   | --- | --- |
   | **Name** | Any available service name |
   | **Runtime** | Python 3 |
   | **Build Command** | `pip install -r requirements.txt` |
   | **Start Command** | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
   | **Instance Type** | Free |

5. Add the environment variables described below, then select **Create Web
   Service**. Render builds and deploys the selected branch and provides an
   HTTPS URL for the service.

### Configure environment variables

In the service's **Environment** tab, set the GitHub values along with any
application settings:

| Variable | Required? | Render value |
| --- | --- | --- |
| `ENVIRONMENT` | Recommended | `production` |
| `ALLOWED_ORIGINS` | For browser-based frontend requests | A JSON array of allowed frontend origins, such as `["https://<your-frontend-domain>"]` |
| `APP_NAME` | Optional | Defaults to `App Platform API` |
| `APP_VERSION` | Optional | Defaults to `0.1.0` |
| `APP_DESCRIPTION` | Optional | Defaults to `A lightweight backend API for the App Platform.` |
| `GITHUB_TOKEN` | Required for GitHub endpoints | Fine-grained Personal Access Token (secret) |
| `GITHUB_OWNER` | Required for GitHub endpoints | GitHub user or organization name |
| `GITHUB_REPOSITORY` | Required for GitHub endpoints | Repository name |

Use the full frontend origin, including its scheme and port if applicable, and
do not include a path. To allow both the deployed frontend and local Angular
development, include both origins, for example
`["https://<your-frontend-domain>","http://localhost:4200"]`. The default
`ALLOWED_ORIGINS` value is `["http://localhost:4200"]`. Update the Render value
when the frontend origin is known; do not use a placeholder in production.

Render supplies `PORT` to the running service. Do not set it manually. Do not
upload or commit a local `.env` file; configure deployment values in Render's
Environment tab instead. Enter the token in Render's **Environment** tab as a
secret value; do not put it in source code or a frontend environment file.

### Check the deployment

- In the Render service dashboard, open **Logs** to follow the build and
  runtime logs. A successful start should show Uvicorn running and no startup
  traceback. If the deploy fails, inspect the latest build and runtime log
  entries before retrying.
- Copy the service's HTTPS URL from the Render dashboard and check
  `https://<your-render-service>.onrender.com/api/health`. It should return
  HTTP 200 with:

  ```json
  {
    "status": "healthy",
    "message": "App Platform API is running"
  }
  ```

- Open `https://<your-render-service>.onrender.com/docs` to confirm Swagger UI
  loads. This project does not define a root endpoint, so use `/api/health` as
  the service response check.

## Authentication and database configuration

Set these environment variables before starting the API:

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | Neon PostgreSQL connection string |
| `JWT_SECRET` | Private, randomly generated JWT signing secret |
| `JWT_ALGORITHM` | JWT algorithm (default: `HS256`) |
| `JWT_EXPIRATION_MINUTES` | Access-token lifetime in minutes |
| `ADMIN_EMAIL` | Initial administrator email used at startup |
| `ADMIN_PASSWORD` | Initial administrator password used at startup; choose a strong value |
| `ADMIN_NAME` | Initial administrator display name |

Run database migrations before starting the API:

```powershell
alembic upgrade head
```

On startup, the API creates a `default` application if needed and creates the
configured administrator once. It does not provide public registration.

Authentication endpoints:

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/auth/login` | Login with email and password; returns a bearer token |
| `GET` | `/auth/me` | Return the authenticated user |

Example login and authenticated request:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","password":"your-admin-password"}'

curl http://127.0.0.1:8000/auth/me \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
```

Create an application and assign it to a user:

```bash
curl -X POST http://127.0.0.1:8000/applications \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"app_id":"sales","name":"Sales","launch_url":"https://sales.example.com","is_active":true,"is_default":false}'

curl -X POST http://127.0.0.1:8000/users \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Sales User","email":"sales@example.com","password":"password123","role":"user","application_ids":[2]}'
```

Fetch accessible applications and read or update configuration:

```bash
curl http://127.0.0.1:8000/applications \
  -H "Authorization: Bearer YOUR_USER_TOKEN"

curl http://127.0.0.1:8000/applications/sales/config \
  -H "Authorization: Bearer YOUR_USER_TOKEN"

curl -X PUT http://127.0.0.1:8000/api/configurations/applications/sales/files/config.json \
  -H "Authorization: Bearer YOUR_USER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"content":{"application":{"name":"Sales"},"layout":{"type":"sidebar"},"defaultLandingPage":"home","navigation":[{"id":"home","label":"Home","route":"home","pageType":"content"}]},"message":"Update Sales UI configuration"}'
```

The default application is automatically accessible to every active authenticated user. Non-default applications require an explicit assignment. Application UI configuration is stored in PostgreSQL and can be read only by users with application access. When an application is registered, the API creates an empty database config record for it. Each user may have a default application chosen from their assignments; users without an override use the platform default.

Application endpoints:

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/applications` | List accessible applications |
| `POST` | `/applications` | Admin creates an application, optionally with a launch URL |
| `GET` | `/applications/{app_id}` | Get an application |
| `GET` | `/applications/{app_id}/config` | Read its configuration from PostgreSQL; requires application access |
| `PUT` | `/applications/{app_id}/config` | Create or update its configuration in PostgreSQL; admin only |
| `PUT` | `/applications/{app_id}` | Admin updates an application, launch URL, or default status |
| `DELETE` | `/applications/{app_id}` | Admin deletes a non-default application |
| `PUT` | `/api/configurations/applications/{app_id}/files/config.json` | Write UI configuration to the configured repository; admin only |

User endpoints:

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/users` | Admin lists users |
| `POST` | `/users` | Admin creates a user and assignments |
| `GET` | `/users/{user_id}` | Admin retrieves a user |
| `PUT` | `/users/{user_id}` | Admin updates a user and application assignments |
| `DELETE` | `/users/{user_id}` | Admin deletes a user |
| `GET` | `/users/{user_id}/applications` | Admin lists a user's assigned applications |

Send authenticated requests with `Authorization: Bearer <access-token>`.
The default application is accessible to every active authenticated user.
Non-admin users need an explicit assignment for other applications.
Application UI configuration is stored in PostgreSQL. The generic
`/api/configurations/...` and `/api/github/...` endpoints remain available for
managing configuration files in the configured GitHub repository; those files
are separate from the application config returned by
`/applications/{app_id}/config`.
