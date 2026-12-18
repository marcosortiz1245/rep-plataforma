CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    public TEXT NOT NULL,
    classroom TEXT NOT NULL DEFAULT '',
    image BLOB
);

CREATE TABLE IF NOT EXISTS registrations (
    id TEXT PRIMARY KEY,
    product TEXT NOT NULL,
    title TEXT NOT NULL,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    modality TEXT NOT NULL,
    tariff TEXT NOT NULL CHECK(tariff IN ('general','member')),
    state TEXT NOT NULL DEFAULT 'received',
    amount INTEGER CHECK(amount >= 0),
    instructions TEXT NOT NULL DEFAULT '',
    member_verified INTEGER NOT NULL DEFAULT 0,
    token_hash TEXT NOT NULL UNIQUE,
    verified INTEGER NOT NULL DEFAULT 0,
    classroom TEXT NOT NULL DEFAULT '',
    certificate TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(product,email)
);

CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY,
    registration TEXT NOT NULL REFERENCES registrations(id),
    reference TEXT NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL UNIQUE,
    image BLOB NOT NULL,
    amount INTEGER NOT NULL CHECK(amount > 0),
    state TEXT NOT NULL DEFAULT 'pending',
    bank_reference TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS profiles (
    email TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    activation_hash TEXT UNIQUE,
    activation_expires INTEGER NOT NULL,
    recovery_hash TEXT UNIQUE,
    session_hash TEXT UNIQUE,
    session_expires INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS profile_credentials (
    email TEXT PRIMARY KEY REFERENCES profiles(email),
    password_hash TEXT NOT NULL,
    reset_hash TEXT UNIQUE,
    reset_expires INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS profile_mail (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL REFERENCES profiles(email),
    kind TEXT NOT NULL,
    body TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued',
    expires INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS monthly_periods (
    registration TEXT NOT NULL REFERENCES registrations(id),
    period TEXT NOT NULL,
    receipt INTEGER REFERENCES receipts(id),
    PRIMARY KEY(registration,period)
);

CREATE TABLE IF NOT EXISTS mail (
    id TEXT PRIMARY KEY,
    registration TEXT NOT NULL REFERENCES registrations(id),
    kind TEXT NOT NULL,
    body TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(registration,kind)
);

CREATE INDEX IF NOT EXISTS receipt_registration ON receipts(registration);
CREATE INDEX IF NOT EXISTS audit_subject ON audit(subject);
