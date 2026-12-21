#!/usr/bin/env python3
"""Failure recovery check for an isolated Payment Lab Docker Compose demo.

This temporarily stops Kafka and the fraud service. Run only when no one else is
using the local demo. It creates two test accounts and retains their data.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid


BASE = os.environ.get(
    'URL',
    'http://localhost:8080'
).rstrip('/')

TIMEOUT = int(os.environ.get('RECOVERY_TIMEOUT', '120'))

# Paise in the UI; API field remains named amountCents.
AMOUNT = 100

stopped = set()


def compose(*args, check=True, timeout=40):
    result = subprocess.run(
        ['docker', 'compose', *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )

    if check and result.returncode:
        raise RuntimeError(
            f"docker compose {' '.join(args)} failed:\n"
            f"{result.stderr.strip()}"
        )

    return result


def request(method, path, data=None, token=None, key=None):
    headers = {
        'Content-Type': 'application/json',
    }

    if token:
        headers['Authorization'] = 'Bearer ' + token

    if key:
        headers['Idempotency-Key'] = key

    body = None if data is None else json.dumps(data).encode('utf-8')

    req = urllib.request.Request(
        BASE + '/api' + path,
        data=body,
        headers=headers,
        method=method,
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)

    except urllib.error.HTTPError as exc:
        message = exc.read().decode(errors='replace')

        raise RuntimeError(
            f'API {method} {path}: HTTP {exc.code}: {message}'
        ) from exc


def new_user():
    credentials = {
        'email': f'recovery-{uuid.uuid4()}@example.com',
        'password': 'recovery-test-123',
    }

    account_data = request(
        'POST',
        '/register',
        credentials,
    )

    session = request(
        'POST',
        '/login',
        credentials,
    )

    return session['token'], account_data['accountId']


def account(token):
    account_data = request(
        'GET',
        '/account',
        token=token,
    )

    return account_data['balance_cents']


def payment(token, recipient, key):
    return request(
        'POST',
        '/payments',
        {
            'recipientAccountId': recipient,
            'amountCents': AMOUNT,
        },
        token=token,
        key=key,
    )


def get_status(token, payment_id):
    rows = request(
        'GET',
        '/payments',
        token=token,
    )

    return next(
        (
            row['status']
            for row in rows
            if row['id'] == payment_id
        ),
        None,
    )


def wait_for(description, fn, timeout=TIMEOUT, interval=2):
    deadline = time.monotonic() + timeout
    last_error = None

    while time.monotonic() < deadline:
        try:
            if fn():
                return

        except (
            RuntimeError,
            OSError,
            subprocess.TimeoutExpired,
        ) as exc:
            last_error = str(exc)

        time.sleep(interval)

    message = f'Timed out waiting for {description}'

    if last_error:
        message += f': {last_error}'

    raise RuntimeError(message)


def stop(service):
    # Record the service before stopping it, so cleanup can attempt
    # a restart even if stopping the service times out.
    stopped.add(service)

    compose(
        'stop',
        service,
        timeout=60,
    )


def start(service):
    compose(
        'start',
        service,
        timeout=60,
    )

    stopped.discard(service)


def assert_completed(token, payment_id):
    status = get_status(token, payment_id)

    if status in ('DECLINED', 'FLAGGED'):
        raise RuntimeError(
            f'Payment {payment_id} ended as {status}, not COMPLETED'
        )

    return status == 'COMPLETED'


def dlt_contains(payment_id):
    # The console consumer may exit with TimeoutException after
    # reading all currently available messages.
    result = compose(
        'exec',
        '-T',
        'kafka',
        '/opt/kafka/bin/kafka-console-consumer.sh',
        '--bootstrap-server',
        'localhost:9092',
        '--topic',
        'payment-requests.DLT',
        '--from-beginning',
        '--timeout-ms',
        '5000',
        check=False,
        timeout=20,
    )

    if payment_id in result.stdout.splitlines():
        return True

    details = (result.stderr + '\n' + result.stdout).strip()

    if result.returncode and 'TimeoutException' not in details:
        raise RuntimeError(
            'Dead-letter consumer failed: ' + details[-2000:]
        )

    return False


def diagnose_before_restart(payment_id):
    """Capture evidence while the fraud service is still stopped."""

    payment_id = str(uuid.UUID(payment_id))

    print(
        f'\n=== Recovery diagnostics for payment {payment_id} '
        '(before fraud restart) ===',
        flush=True,
    )

    payment_query = (
        "SELECT p.id, p.status, coalesce(p.reason, ''), "
        "coalesce(o.published_at::text, '') "
        "FROM payments p "
        "LEFT JOIN outbox o ON o.payment_id = p.id "
        f"WHERE p.id = '{payment_id}';"
    )

    checks = [
        (
            'Container status',
            ['ps', '-a'],
        ),
        (
            'Payment and outbox',
            [
                'exec',
                '-T',
                'db',
                'psql',
                '-U',
                'payments',
                '-d',
                'payments',
                '-At',
                '-c',
                payment_query,
            ],
        ),
        (
            'Dead-letter messages',
            [
                'exec',
                '-T',
                'kafka',
                '/opt/kafka/bin/kafka-console-consumer.sh',
                '--bootstrap-server',
                'localhost:9092',
                '--topic',
                'payment-requests.DLT',
                '--from-beginning',
                '--timeout-ms',
                '5000',
            ],
        ),
        (
            'Payment worker offsets',
            [
                'exec',
                '-T',
                'kafka',
                '/opt/kafka/bin/kafka-consumer-groups.sh',
                '--bootstrap-server',
                'localhost:9092',
                '--describe',
                '--group',
                'payment-workers',
            ],
        ),
        (
            'Recent API logs',
            [
                'logs',
                '--no-color',
                '--tail=200',
                'api',
            ],
        ),
    ]

    for label, args in checks:
        print(f'\n--- {label} ---', flush=True)

        try:
            result = compose(
                *args,
                check=False,
                timeout=25,
            )

            print(
                result.stdout.strip() or '(no stdout)',
                flush=True,
            )

            if result.stderr.strip():
                print(result.stderr.strip(), flush=True)

        except Exception as error:
            print(
                f'Diagnostic failed: {error}',
                flush=True,
            )

    print('\n=== End recovery diagnostics ===\n', flush=True)


def replay(payment_id):
    # Validate the payment ID before using it in the SQL command.
    payment_id = str(uuid.UUID(payment_id))

    sql = (
        "UPDATE outbox SET published_at = NULL "
        f"WHERE payment_id = '{payment_id}' "
        "AND EXISTS ("
        "SELECT 1 FROM payments "
        "WHERE id = outbox.payment_id "
        "AND status = 'PENDING'"
        ") RETURNING payment_id;"
    )

    result = compose(
        'exec',
        '-T',
        'db',
        'psql',
        '-U',
        'payments',
        '-d',
        'payments',
        '-At',
        '-c',
        sql,
    )

    if payment_id not in result.stdout.splitlines():
        raise RuntimeError(
            f'{payment_id} was not replayed: '
            'it may no longer be pending'
        )


def ledger(payment_id):
    payment_id = str(uuid.UUID(payment_id))

    sql = (
        "SELECT count(*), coalesce(sum(amount_cents), 0) "
        "FROM ledger_entries "
        f"WHERE payment_id = '{payment_id}';"
    )

    result = compose(
        'exec',
        '-T',
        'db',
        'psql',
        '-U',
        'payments',
        '-d',
        'payments',
        '-At',
        '-c',
        sql,
    )

    output = result.stdout.strip()

    if output != '2|0':
        raise RuntimeError(
            f'Expected 2 balanced ledger entries '
            f'for {payment_id}, got {output!r}'
        )


def balances(
    sender,
    recipient,
    sender_before,
    recipient_before,
    transfers,
):
    sender_balance = account(sender)
    recipient_balance = account(recipient)

    expected_sender = sender_before - transfers * AMOUNT
    expected_recipient = recipient_before + transfers * AMOUNT

    if (
        sender_balance != expected_sender
        or recipient_balance != expected_recipient
    ):
        raise RuntimeError(
            'Unexpected balances: '
            f'sender={sender_balance}, '
            f'recipient={recipient_balance}'
        )


def main():
    result = compose(
        'ps',
        '--services',
        '--filter',
        'status=running',
    )

    running = set(result.stdout.splitlines())

    missing = {
        'db',
        'kafka',
        'api',
        'fraud',
    } - running

    if missing:
        raise RuntimeError(
            'Start the stack first. Services not running: '
            + ', '.join(sorted(missing))
        )

    sender, _ = new_user()
    recipient, recipient_id = new_user()

    sender_before = account(sender)
    recipient_before = account(recipient)

    if sender_before < 2 * AMOUNT:
        raise RuntimeError(
            'Test sender has insufficient demo funds'
        )

    print(
        'Test accounts created; stopping Kafka for the first check.',
        flush=True,
    )

    stop('kafka')

    key = str(uuid.uuid4())

    first_payment = payment(
        sender,
        recipient_id,
        key,
    )['id']

    if get_status(sender, first_payment) != 'PENDING':
        raise RuntimeError(
            'Expected payment to stay pending while Kafka is stopped'
        )

    balances(
        sender,
        recipient,
        sender_before,
        recipient_before,
        0,
    )

    start('kafka')

    wait_for(
        'Kafka payment to complete',
        lambda: assert_completed(sender, first_payment),
    )

    retried_payment = payment(
        sender,
        recipient_id,
        key,
    )['id']

    if retried_payment != first_payment:
        raise RuntimeError(
            'Retry did not return the same payment'
        )

    balances(
        sender,
        recipient,
        sender_before,
        recipient_before,
        1,
    )

    ledger(first_payment)

    print(
        'PASS: Kafka outage recovered; retry reused payment '
        'and ledger balances.',
        flush=True,
    )

    print(
        'Stopping fraud service to test dead-letter recovery.',
        flush=True,
    )

    stop('fraud')

    second_payment = payment(
        sender,
        recipient_id,
        str(uuid.uuid4()),
    )['id']

    print(
        f'Waiting for dead-letter payment: {second_payment}',
        flush=True,
    )

    try:
        wait_for(
            'payment to appear in the dead-letter topic',
            lambda: dlt_contains(second_payment),
            interval=1,
        )

    except RuntimeError:
        diagnose_before_restart(second_payment)
        raise

    if get_status(sender, second_payment) != 'PENDING':
        raise RuntimeError(
            'Expected dead-lettered payment to remain pending'
        )

    balances(
        sender,
        recipient,
        sender_before,
        recipient_before,
        1,
    )

    start('fraud')

    def fraud_ready():
        result = compose(
            'exec',
            '-T',
            'fraud',
            'python',
            '-c',
            (
                "import urllib.request; "
                "urllib.request.urlopen("
                "'http://127.0.0.1:8000/health', "
                "timeout=2).read()"
            ),
            check=False,
        )

        return result.returncode == 0

    wait_for(
        'fraud service readiness',
        fraud_ready,
    )

    replay(second_payment)

    wait_for(
        'replayed payment to complete',
        lambda: assert_completed(sender, second_payment),
    )

    balances(
        sender,
        recipient,
        sender_before,
        recipient_before,
        2,
    )

    ledger(second_payment)

    print(
        'PASS: dead-lettered payment replayed and settled once.',
        flush=True,
    )

    print(
        'Test accounts and historical dead-letter messages '
        'remain in the demo.',
        flush=True,
    )


if __name__ == '__main__':
    try:
        main()

    except (Exception, KeyboardInterrupt) as exc:
        print(
            f'FAIL: {exc}',
            file=sys.stderr,
            flush=True,
        )
        sys.exit(1)

    finally:
        for service in list(stopped):
            try:
                print(
                    f'Attempting to restart {service}...',
                    flush=True,
                )
                start(service)

            except Exception as exc:
                print(
                    f'Could not restart {service}: {exc}. '
                    f'Run: docker compose start {service}',
                    file=sys.stderr,
                    flush=True,
                )