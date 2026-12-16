-- Database, roles and privileges for Flowcast. Run ONCE, as the server admin, BEFORE 001.
--
--   psql "host=<server>.postgres.database.azure.com user=flowcastadmin dbname=postgres sslmode=require" \
--        -f infra/sql/000_database_and_users.sql
--   psql "... dbname=flowcast ..." -f infra/sql/001_raw_tables.sql
--
-- Then set each password interactively (psql sends a hash, nothing lands in a file or history):
--   \password loader      \password dbt
--   \password sama  \password mazen  \password youssef  \password nour  \password hana
-- Service passwords (loader, dbt) go to Key Vault. Personal ones go privately to each person.
-- Until a password is set, that role cannot log in.
--
-- Safe to run again: existing database / roles are skipped, grants are re-applied.
--
-- Who can do what:
--   loader          INSERT into raw.*                     (Container Apps Job)
--   dbt             read raw + ref, create schemas        (builds silver / gold / dev_* schemas)
--   flowcast_read   read ref + everything dbt builds      (DA, Power BI, api)
--   flowcast_dev    flowcast_read + read raw + own schemas (DE, DS)

-- ---------- database (connected to "postgres") ----------

SELECT 'CREATE DATABASE flowcast'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'flowcast') \gexec

-- ---------- roles (cluster-wide) ----------

SELECT format('CREATE ROLE %I %s', name, opts)
FROM (VALUES
    ('flowcast_read', 'NOLOGIN'),
    ('flowcast_dev',  'NOLOGIN'),
    ('loader',        'LOGIN'),
    ('dbt',           'LOGIN'),
    ('sama',          'LOGIN'),
    ('mazen',         'LOGIN'),
    ('youssef',       'LOGIN'),
    ('nour',          'LOGIN'),
    ('hana',          'LOGIN')
) AS r(name, opts)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r.name) \gexec

GRANT flowcast_read TO flowcast_dev;
GRANT flowcast_dev  TO sama, mazen, youssef;
GRANT flowcast_read TO nour, hana;

-- ---------- inside the flowcast database ----------

\connect flowcast

REVOKE ALL ON DATABASE flowcast FROM PUBLIC;
GRANT CONNECT ON DATABASE flowcast TO loader, dbt, flowcast_read;
GRANT CREATE  ON DATABASE flowcast TO dbt, flowcast_dev;   -- dbt and devs create their schemas
GRANT TEMPORARY ON DATABASE flowcast TO dbt, flowcast_dev; -- dbt incremental runs stage rows in temp tables
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- 001 creates the tables; the schemas are created here so the grants can be set first.
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS ref;

-- raw: loader writes, dbt and devs read
GRANT USAGE ON SCHEMA raw TO loader, dbt, flowcast_dev;
GRANT INSERT ON ALL TABLES IN SCHEMA raw TO loader;
GRANT SELECT ON ALL TABLES IN SCHEMA raw TO dbt, flowcast_dev;

-- ref: everyone reads (scripts/load_reference.py runs as the admin)
GRANT USAGE  ON SCHEMA ref TO dbt, flowcast_read;
GRANT SELECT ON ALL TABLES IN SCHEMA ref TO dbt, flowcast_read;

-- Tables the admin creates later (001, new raw/ref tables) get the same grants.
ALTER DEFAULT PRIVILEGES IN SCHEMA raw GRANT INSERT ON TABLES TO loader;
ALTER DEFAULT PRIVILEGES IN SCHEMA raw GRANT SELECT ON TABLES TO dbt, flowcast_dev;
ALTER DEFAULT PRIVILEGES IN SCHEMA ref GRANT SELECT ON TABLES TO dbt, flowcast_read;

-- What dbt builds (silver, gold) is made readable by dbt itself: see `grants` and `on-run-end`
-- in dbt/dbt_project.yml. (ALTER DEFAULT PRIVILEGES FOR ROLE dbt would need a superuser,
-- and the Azure admin is not one.)
