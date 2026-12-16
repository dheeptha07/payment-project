EMAIL TRANSFER UPDATE

Copy the backend and frontend folders from this update into your existing payment-project folder, and agree to replace the two files when prompted. Only backend/src/main/java/com/example/payments/Api.java and frontend/src.jsx need replacement.

Rebuild from the terminal inside payment-project:
    docker compose up --build

Keep the terminal open. When the services start, refresh http://localhost:3000 (Ctrl+F5 if needed). Enter the recipient's registered email address in the transfer form. Email lookup ignores capitalization and leading/trailing spaces.

Do not run docker compose down -v: it deletes the database volume. A rebuild does not intentionally delete the existing database volume. Existing balances and accounts should remain. The API still accepts recipientAccountId so existing scripts continue to work.

For a new payment with different details, click New key first. To retry a request safely with the same details, keep the same idempotency key. This is a demo; using emails can disclose whether an account exists, and no verification step is implemented.
