# Ecommerce Application

## Setup

1. Install the requirements with `pip install -r requirements.txt`.
2. Create a MySQL database named `ecommerce`.
3. Configure `.env` with:

   ```text
   SECRET_KEY=<a-long-random-secret>
   DB_HOST=localhost
   DB_PORT=3306
   DB_USER=root
   DB_PASSWORD=<your-mysql-password>
   DB_NAME=ecommerce
   SMTP_USER=<your-sender-email>
   SMTP_PASSWORD=<your-smtp-app-password>
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   ```

4. Start the app from this directory with `python app.py` or
   `flask --app app run`. Before the first database-backed request, the app
   creates its tables and adds email verification fields to an existing
   `USERS` table.

Registration requires working SMTP settings because accounts are activated
after email verification. Products are read from active rows in the `PRODUCTS`
table. Store image files under `static/images/products/` and set `STOREDPATH`
to a path relative to `static`, such as `images/products/APPLE.jpg`.

The catalog supports text search with `?q=` and exact category filtering with
`?category=`.