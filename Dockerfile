FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

# Utilisateur sans droits : le collecteur ne tourne jamais en root
RUN useradd --create-home --uid 1000 retro
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH

# Dépendances figées par uv.lock (empreintes vérifiées), sans les outils de test
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY retro ./retro
RUN mkdir -p donnees secrets && chown retro:retro donnees secrets && chmod 700 secrets

USER retro
ENV RETRO_BASE=/app/donnees/retro.sqlite RETRO_COFFRE=/app/secrets/renault.json PYTHONUNBUFFERED=1
VOLUME ["/app/donnees", "/app/secrets"]
CMD ["python", "-m", "retro.collecteur"]
