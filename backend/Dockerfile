FROM python:3.12-slim-bookworm
WORKDIR /app
COPY backend/requirements.lock /app/requirements.lock
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY backend /app/backend
# Only curated synthetic artifacts, never uploads or ad-hoc private evaluations.
COPY benchmarks/reports/grounding-before.json benchmarks/reports/grounding-after.json benchmarks/reports/local-smoke-verified.json benchmarks/reports/local-smoke-verified.csv /app/benchmarks/reports/
RUN pip install --no-deps --no-build-isolation -e /app/backend
RUN useradd --create-home neuroroute
USER neuroroute
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && uvicorn neuroroute.api:app --host 0.0.0.0 --port 8000"]
