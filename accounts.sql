CREATE TABLE IF NOT EXISTS users (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 login varchar(32) UNIQUE NOT NULL,
 display_name varchar(80) NOT NULL,
 password_hash text NOT NULL,
 role text NOT NULL CHECK(role IN ('admin','user','observer')),
 blocked boolean NOT NULL DEFAULT false,
 created_at timestamptz NOT NULL DEFAULT now(),
 last_login timestamptz
);
CREATE TABLE IF NOT EXISTS sessions (
 digest text PRIMARY KEY,
 user_id integer REFERENCES users(id) NOT NULL,
 expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id integer REFERENCES users(id) NOT NULL,
 kind text NOT NULL,
 message text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 read_at timestamptz
);
CREATE TABLE IF NOT EXISTS activity (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 actor integer REFERENCES users(id) NOT NULL,
 subject integer REFERENCES users(id) NOT NULL,
 event text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
