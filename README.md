# ANKVEX – Student Services Marketplace (Starter MVP)

A Flask starter project with customer, freelancer and admin roles, order management, manual freelancer assignment, work submission, quality approval and 10% commission ledger.

## Important limitations
- This is an MVP starter, not a finished production marketplace.
- Online customer payments, automatic split settlements, refunds, delivery-partner app, OTP, college-ID document verification and automated matching are NOT integrated.
- Order creation currently records an unpaid request. Do not tell customers that payment has been collected.
- Admin approval creates a pending freelancer payout record. The admin must transfer funds using an approved provider and only then mark it paid.
- The app uses SQLite for local/demo use. For a public production launch, configure persistent storage or migrate to PostgreSQL. Render's local filesystem may be ephemeral.
- Do not upload sensitive ID documents until secure verification storage and privacy controls are implemented.

## Run locally
1. Install Python 3.11+.
2. `python -m venv venv`
3. Activate it (Windows PowerShell: `venv\\Scripts\\Activate.ps1`)
4. `pip install -r requirements.txt`
5. Set environment variables:
   - `SECRET_KEY` to a long random secret
   - `ADMIN_EMAIL` to your admin email
   - `ADMIN_PASSWORD` to a strong password (at least 12 characters recommended)
6. `python app.py`
7. Open `http://127.0.0.1:5000`

## Deploy on Render
1. Create a private GitHub repository and upload the project files.
2. In Render choose **New + → Web Service**, connect the repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app --bind 0.0.0.0:$PORT`
5. Add environment variables `SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`.
6. Add a persistent disk and set `DATABASE_PATH` and `UPLOAD_DIR` to paths on that disk, or migrate to managed PostgreSQL/object storage before real customers use it.
7. Deploy and test customer, freelancer and admin flows.

## Commission
ANKVEX commission is 10% of service amount (`amount`) only. Delivery fee is excluded. Freelancer net = service amount - 10% commission. Payment gateway charges, taxes, refunds, operating expenses and delivery costs are separate and must be handled in the final pricing model.

## Initial admin
The admin account is created on first startup only when `ADMIN_EMAIL` and `ADMIN_PASSWORD` are set. Keep these credentials private.
