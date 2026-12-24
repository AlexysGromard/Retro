# Construction du site : seules les pages obtenues sont gardées dans l'image finale
FROM node:26-slim AS site
WORKDIR /site
COPY site/package.json site/package-lock.json ./
RUN npm ci
COPY site ./
RUN npm run build

FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

# Utilisateur sans droits : Rétro ne tourne jamais en root
RUN useradd --create-home --uid 1000 retro
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH

# Dépendances figées par uv.lock (empreintes vérifiées), sans les outils de test
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY retro ./retro
COPY --from=site /site/dist ./site/dist
RUN mkdir -p donnees secrets cles && chown retro:retro donnees secrets cles && chmod 700 secrets cles

USER retro
ENV RETRO_BASE=/app/donnees/retro.sqlite RETRO_COFFRE=/app/secrets/renault.json RETRO_CLES=/app/cles PYTHONUNBUFFERED=1
CMD ["python", "-m", "retro.collecteur"]
