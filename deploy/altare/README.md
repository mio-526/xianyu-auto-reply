# Altare deployment

Deploy branch `altare-deploy`, repository root, Python 3.11.

- Install command: `python deploy/altare/install.py`
- Build command: leave empty (install.py builds the frontend).
- Start command: `python deploy/altare/start.py`
- Attach the managed MySQL and Valkey instances using the default MYSQL/REDIS variable prefixes.
- Set `INITIAL_ADMIN_PASSWORD` to a unique secret of at least 16 characters before the first successful start.
- Set health path `/health` after initial schema creation succeeds.

The application uses one public port and four child processes. Internal services bind only to loopback. A child failure stops the app so the hosting platform can restart the complete stack. Managed storage persists independently of deployments. The committed files in `certs/` are public CA certificates, not private keys or passwords. If recreating storage, replace its CA certificate.

The free MySQL has only 25 connections. Service pools default to two connections with no overflow; large account counts need load testing and probably larger storage. Redis defaults to 12 connections per service. Browser installation requires Linux libraries; the first remote build checks whether Altare permits installing them.

Uploads and backup files use `.altare-data/`. Their persistence across new deployments must be verified before migrating existing accounts or product assets. Do not migrate production data until build, login, browser launch and restart checks succeed.
