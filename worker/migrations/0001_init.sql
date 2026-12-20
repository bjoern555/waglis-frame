-- Every stored image (bytes live in KV under images.key / images.thumb_key).
CREATE TABLE images (
  id         TEXT PRIMARY KEY,
  key        TEXT NOT NULL,
  thumb_key  TEXT,
  created_at TEXT NOT NULL
);

-- The rotation queue. Lowest pos is shown next; after showing, it moves to the end.
CREATE TABLE queue (
  image_id TEXT PRIMARY KEY REFERENCES images(id),
  pos      REAL NOT NULL
);

-- Photos planned for a date (YYYY-MM-DD). yearly = 1: repeats on that MM-DD every year.
CREATE TABLE plans (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  image_id TEXT NOT NULL REFERENCES images(id),
  date     TEXT NOT NULL,
  yearly   INTEGER NOT NULL DEFAULT 0
);

-- Small key/value state: 'current' (JSON), 'last_rotation' (YYYY-MM-DD).
CREATE TABLE state (
  k TEXT PRIMARY KEY,
  v TEXT NOT NULL
);
