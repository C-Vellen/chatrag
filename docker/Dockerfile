# ---------- Base / Development ----------
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DJANGO_SETTINGS_MODULE=src.settings
ENV PYTHONPATH=/app/src

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1
ENV UV_PYTHON_DOWNLOADS=auto
ENV UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
COPY pyproject.toml uv.lock ./

RUN --mount=type=cache,target=/root/.cache/uv \
    uv venv --python /usr/local/bin/python3.12 .venv && \
    uv sync --frozen --no-install-project

# ---------- Development ----------
FROM base AS development

# Installer Node pour django-tailwind
RUN apt-get update && apt-get install -y curl && \
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && \
    apt-get install -y nodejs && \
    npm install -g npm

# S'assurer que le .venv créé par uv est prioritaire dans le PATH
ENV PATH="/app/.venv/bin:$PATH"

# chemin à remonter (dossier docker/)
COPY . .

CMD ["python", "src/manage.py", "runserver", "0.0.0.0:8000"]

# ---------- CSS Builder (prod) ----------
FROM node:20 AS css-builder

WORKDIR /app

# chemin à remonter (dossier docker/)
COPY ./src/theme/static_src ./src/theme/static_src

WORKDIR /app/src/theme/static_src

RUN npm install

RUN npx tailwindcss \
    -i ./src/styles.css \
    -o ../static/css/dist/style.css \
    --minify

# ---------- Production Builder (pour isoler l'installation des dépendances prod) ----------
FROM python:3.12-slim AS prod-builder

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

COPY pyproject.toml uv.lock ./

# Installer uniquement les dépendances de production (sans les groupes dev)
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---------- Production ----------
FROM python:3.12-slim AS production

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DJANGO_SETTINGS_MODULE=src.settings
ENV PYTHONPATH=/app/src
ENV PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Installer postgresql-client pour pg_isready dans l'entrypoint
RUN apt-get update && apt-get install -y postgresql-client && rm -rf /var/lib/apt/lists/*

COPY --from=prod-builder /app/.venv /app/.venv

# chemin à remonter (dossier docker/)
COPY . .

# Récupérer le CSS compilé par Tailwind
COPY --from=css-builder /app/src/theme/static/css/dist/style.css \
                        ./src/theme/static/css/dist/style.css

COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

CMD ["/entrypoint.sh", "gunicorn", "src.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]