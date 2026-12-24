# App Platform API

## Project overview

App Platform API is a small FastAPI backend that currently exposes a health
check endpoint. It provides a clean starting point for adding API routes as
the application grows.

## Technology stack

- Python 3.9+
- FastAPI for the HTTP API and OpenAPI documentation
- Pydantic and Pydantic Settings for response models and configuration
- Uvicorn as the ASGI development and production server

## Project structure

```text
app-platform-api/
├── app/
│   ├── core/
│   │   └── config.py       # Application settings and environment variables
│   ├── routes/
│   │   └── health.py       # Health-check endpoint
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

For Angular's local development server, keep
`ALLOWED_ORIGINS=["http://localhost:4200"]`. To allow additional frontends,
include their full origins in the JSON array, for example
`ALLOWED_ORIGINS=["http://localhost:4200","https://app.example.com"]`.
Origins must include the scheme and must not include a path.

Keep `.env` local; it is excluded from Git. `.env.example` contains development
defaults and is safe to commit.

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

Example response:

```json
{
  "status": "healthy",
  "message": "App Platform API is running"
}
```

Swagger UI documentation: `http://127.0.0.1:8000/docs`

OpenAPI schema: `http://127.0.0.1:8000/openapi.json`

ReDoc documentation: `http://127.0.0.1:8000/redoc`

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

No environment variables are required for the application to start: settings
have defaults, and a local `.env` file is not required in production. In the
service's **Environment** tab, set:

| Variable | Required? | Render value |
| --- | --- | --- |
| `ENVIRONMENT` | Recommended | `production` |
| `ALLOWED_ORIGINS` | For browser-based frontend requests | A JSON array of allowed frontend origins, such as `["https://<your-frontend-domain>"]` |
| `APP_NAME` | Optional | Defaults to `App Platform API` |
| `APP_VERSION` | Optional | Defaults to `0.1.0` |
| `APP_DESCRIPTION` | Optional | Defaults to `A lightweight backend API for the App Platform.` |

Use the full frontend origin, including its scheme and port if applicable, and
do not include a path. To allow both the deployed frontend and local Angular
development, include both origins, for example
`["https://<your-frontend-domain>","http://localhost:4200"]`. The default
`ALLOWED_ORIGINS` value is `["http://localhost:4200"]`. Update the Render value
when the frontend origin is known; do not use a placeholder in production.

Render supplies `PORT` to the running service. Do not set it manually. Do not
upload or commit a local `.env` file; configure deployment values in Render's
Environment tab instead.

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
