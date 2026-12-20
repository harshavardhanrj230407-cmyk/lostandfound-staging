FROM postgis/postgis:16-3.4

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-16-pgvector \
    && rm -rf /var/lib/apt/lists/*

COPY migrations/001_initial_schema.sql /docker-entrypoint-initdb.d/001_initial_schema.sql
COPY migrations/002_campus_features.sql /docker-entrypoint-initdb.d/002_campus_features.sql
COPY migrations/003_public_platform.sql /docker-entrypoint-initdb.d/003_public_platform.sql
COPY migrations/004_matching_notifications.sql /docker-entrypoint-initdb.d/004_matching_notifications.sql
