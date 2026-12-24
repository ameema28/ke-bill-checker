# Image for running the app locally and for the CI smoke test.
# Production runs on Vercel, which does not use this file (ADR-017).
# No secrets belong here: keys come from the environment.

# Same Python version as Vercel, development and CI; "slim" leaves out build tools we don't need.
FROM python:3.12-slim

# Print logs at once, write no .pyc files, keep no pip download cache, skip pip's update check.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

# A normal (non-root) user with id 1000; CI checks this id.
RUN useradd -m -u 1000 user

# From here on nothing runs as root, so a bug in the app cannot change the system.
USER user

# Tell tools where the home folder is, and where "pip install --user" puts commands (uvicorn).
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH

# All following paths are relative to this folder, which our user owns.
WORKDIR $HOME/app

# Copy the dependency list alone first: its layer changes only when the list does.
COPY --chown=user requirements.txt .

# Install into the user's home. Docker reuses this layer while requirements.txt is unchanged.
RUN pip install --user -r requirements.txt

# The application code, copied after the install so a code edit does not reinstall packages.
COPY --chown=user app ./app

# Tariff files that the rate checks will read (F4).
COPY --chown=user tariffs ./tariffs

# Documents the port the app listens on (kept from the first hosting plan; any free port works).
EXPOSE 7860

# 0.0.0.0 accepts connections from outside the container.
# --no-access-log: uvicorn's access log prints visitor IPs; our own request log has what we need.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--no-access-log"]
