# Deployment

Deploy the Django API on PythonAnywhere and the Next.js frontend on Vercel. Deploy these as separate projects. Django remains the API host; Vercel serves the frontend.

## PythonAnywhere: Django API

1. Push the `chemnet_project` repository to a Git remote and clone it into your PythonAnywhere home directory.
2. Create a Python 3.11 virtual environment and install dependencies:

   ```bash
   mkvirtualenv --python=/usr/bin/python3.11 chemnet
   workon chemnet
   pip install -r ~/chemnet_project/requirements.txt
   ```

3. Run migrations and collect static files:

   ```bash
   cd ~/chemnet_project
   python manage.py migrate
   python manage.py collectstatic --noinput
   ```

4. Create a PythonAnywhere web app using the same Python 3.11 virtual environment. In its WSGI configuration file, set the project path and environment before calling Django:

   ```python
   import os
   import sys

   project_home = '/home/<pythonanywhere-username>/chemnet_project'
   if project_home not in sys.path:
       sys.path.insert(0, project_home)

   os.environ['DJANGO_SETTINGS_MODULE'] = 'chemnet_site.settings'
   os.environ['SECRET_KEY'] = '<generate-a-private-random-secret>'
   os.environ['ALLOWED_HOSTS'] = '<pythonanywhere-username>.pythonanywhere.com'
   os.environ['CORS_ALLOWED_ORIGINS'] = 'https://<vercel-production-domain>'
   os.environ['CSRF_TRUSTED_ORIGINS'] = 'https://<vercel-production-domain>'
   os.environ['CHEMNET_DATA_PIPELINE_SKIP_STARTUP_TABLES'] = '1'
   os.environ['SECURE_SSL_REDIRECT'] = 'True'

   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()

   # Load the data and prepare the chart answers before the workers start
   # (networkviewer/preload.py).
   import networkviewer.preload
   ```

   PythonAnywhere stops any process that uses more than 3 GB. With 11 journals (103,000 studies) the web app needs about 1.8 GB once `warm_data` has saved its tables, and `warm_data` itself peaks at about 2.3 GB. Check both again when the data grows.

   Generate the secret on PythonAnywhere with `python -c "import secrets; print(secrets.token_urlsafe(50))"`. Keep it in the PythonAnywhere WSGI configuration only; never commit it. The startup-table flag prevents slow network-backed dataframe regeneration on every web-app reload. The committed funding tables are loaded by the application.

5. In the PythonAnywhere web app's Static files section, add URL `/static/` mapped to `/home/<pythonanywhere-username>/chemnet_project/staticfiles/`.
6. Reload the web app and check its error log. The API root should respond at `https://<pythonanywhere-username>.pythonanywhere.com/api/`.

For a custom domain or Vercel preview domain, update `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, and `CSRF_TRUSTED_ORIGINS` to the exact host/origin values, then reload the web app.

After confirming the API is consistently served over HTTPS, you may enable HSTS by setting `SECURE_HSTS_SECONDS` (for example, `31536000`). Do not enable it until the final domain and HTTPS configuration are stable.

## Vercel: Next.js frontend

1. Import the `chemnet_project_frontend` repository into Vercel. Use the repository root; Vercel detects Next.js automatically.
2. Use `npm ci` for install and `npm run build` for build. Leave the output directory at Vercel's Next.js default.
3. Set `NEXT_PUBLIC_API_BASE_URL` for Production, Preview, and Development as appropriate. For production, use `https://<pythonanywhere-username>.pythonanywhere.com/api`.
4. Deploy. Add the final Vercel production origin to the Django `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` values, then reload Django.

For local frontend development, set `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000/api` in `.env.local`.

## Before Uploading

- Do not upload `.secret_key`, `.env` files, virtual environments, or local development databases.
- Keep `data/company_classifications.json` and the generated `data/funding_source_table_*.csv` files with the Django project so classifications and funding-table views are current.
- The Next.js build currently skips lint and TypeScript validation through `next.config.ts`; run `npm run lint` and `npx --no-install tsc --noEmit` separately before release and resolve reported errors.

## Updating the study data

The API reads one study table, `main.csv`, and builds every other lookup table (per chemical, university, researcher and funder) from it at startup (`networkviewer/utils/derived_tables.py`). A data update is therefore a new `main.csv` only.

1. Build it from the ES&T pipeline folder (the `esandt_papers_<YEAR>_with_inchikeys_affil_fixed.csv` files):

   ```bash
   python scripts/build_main_csv.py /path/to/ESandT_ChemicalPipeline main.csv
   ```

   The script's docstring lists what it changes on the way (kept papers, years, cleaned affiliations, corrected chemical abbreviations).

2. Upload `main.csv` to Box and make a shared link with direct download (a `https://ucsf.box.com/shared/static/....csv` URL). Uploading it as a new version of the existing file keeps the current URL.
3. If the URL changed, set it in the PythonAnywhere WSGI file:

   ```python
   os.environ['CHEMNET_MAIN_CSV_URL'] = 'https://ucsf.box.com/shared/static/<id>.csv'
   ```

4. In a Bash console, build the saved tables, so the web app never builds them itself (that takes longer than PythonAnywhere lets a start-up run, and more memory):

   ```bash
   cd ~/chemnet_project
   SECRET_KEY=warm-only DEBUG=True CHEMNET_MAIN_CSV_URL=<the URL or file in the WSGI file> venv/bin/python manage.py warm_data
   ```

5. Delete the old graphs (`rm ~/chemnet_project/staticfiles/network_*.html`) so they are redrawn from the new data, then Reload.

`CHEMNET_MAIN_CSV_URL` can also be a file on the server (e.g. `/home/<user>/chemnet_project/data/main.csv`, which git ignores): it is then read in place instead of downloaded on every start.

## Chart snapshot for the frontend

The Data Charts and Funding Table pages read saved copies of their API answers from the frontend's `public/snapshot/` folder, so they appear at once instead of waiting for this server. After every new main.csv or code change (on PythonAnywhere after `warm_data`, or on any machine with the same main.csv and code), write them and commit them in `chemnet_project_frontend`:

```bash
python manage.py export_snapshot ../chemnet_project_frontend/public/snapshot
```

Until the snapshot is refreshed, those pages show the previous data; pages the snapshot does not cover still ask the API.
