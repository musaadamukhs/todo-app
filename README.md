# To-do lists (ATF warm-up exercise)

A simple to-do list web app with user accounts, built by **Team Neural Nexus**.

- **Live URL:** `<paste your live URL here>`
- **Test account:** `judge@example.com` / `TryTodo2026!` (3 lists, mix of done and open items)

## What was built

- **Accounts:** sign up with an email or username and a password, sign in, sign out. The session lasts 7 days and survives page refreshes. Signed-out visitors are sent to the login page and the API refuses them. Clear errors for empty fields, wrong credentials and duplicate accounts.
- **Lists:** create, rename, delete (with a confirmation box). Each user sees only their own lists.
- **Items:** add, edit, tick done / untick, delete. Done items are struck through and moved to the bottom. Every list shows how many items are open.
- **Data:** everything is stored on the server in a database, so the same lists show on any browser or device.
- **Stretch goals done:** filter by All / Open / Done, "Clear completed", dark mode (follows the device setting), keyboard use and screen-reader labels, automated tests.

## Stack and hosting

- Python 3, Flask, Flask-SQLAlchemy, plain HTML/CSS/JavaScript (no build step).
- SQLite locally, PostgreSQL in production (set `DATABASE_URL`).
- Hosted on `<Render / Railway / other>` over HTTPS.

## Security

- Passwords are stored only as salted hashes (werkzeug scrypt); never in plain text.
- Every list and item query is filtered by the signed-in user. Another user's list or item returns "not found", even when the URL or request is edited by hand (covered by tests).
- Session cookie is HttpOnly, SameSite=Lax and Secure in production. Every changing request must carry an `X-Requested-With` header, which blocks cross-site form attacks (CSRF).
- Content-Security-Policy, HSTS, and other headers are set. Page text is inserted with `textContent`, so typed HTML is never run.
- Repeated wrong passwords for one account from one address are slowed down.
- Secrets live in environment variables. The repository holds none (`.env` is git-ignored).

## Run it locally

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate        Mac/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
python seed.py          # optional: creates the test account and sample lists
python app.py           # open http://127.0.0.1:5000
python -m pytest        # run the tests
```

On Windows PowerShell, if `python` is not found, try `py`.

## Deploy (Render, step by step)

1. Push this folder to a GitHub repository.
2. On render.com: **New > PostgreSQL**. Create it and copy its **Internal Database URL**.
3. **New > Web Service**, pick your repository, and set:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app --workers 2`
   - Environment variables: `APP_ENV=production`, `SECRET_KEY=<a long random string>`, `DATABASE_URL=<the URL from step 2>`
4. When it is live, open the service **Shell** and run `python seed.py` to create the test account.
5. Open the URL, sign in with the test account, and paste the URL at the top of this README.

Generate a secret key with: `python -c "import secrets; print(secrets.token_hex(32))"`

## Known issues

- No password reset by email yet.
- Items are ordered by creation time; drag-and-drop reordering is not built.
- On a free hosting plan the first visit after a quiet period can take about 30 seconds while the server wakes up.
- The login attempt limit is kept in server memory, so it resets when the server restarts.
