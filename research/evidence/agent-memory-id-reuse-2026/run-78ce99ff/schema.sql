CREATE TABLE memory (
  id INTEGER PRIMARY KEY {autoincrement},
  session_id TEXT NOT NULL,
  body TEXT NOT NULL,
  superseded_by INTEGER
);
CREATE VIRTUAL TABLE memory_fts USING fts5(
  body, content='memory', content_rowid='id', tokenize='unicode61'
);
CREATE TABLE audit (seq INTEGER PRIMARY KEY, memory_id INTEGER NOT NULL, expected_body TEXT NOT NULL);
CREATE TRIGGER memory_ai AFTER INSERT ON memory BEGIN
  INSERT INTO memory_fts(rowid, body) VALUES (new.id, new.body);
END;
CREATE TRIGGER memory_ad AFTER DELETE ON memory BEGIN
  INSERT INTO memory_fts(memory_fts, rowid, body) VALUES ('delete', old.id, old.body);
END;
CREATE TRIGGER memory_au AFTER UPDATE OF id, body ON memory BEGIN
  INSERT INTO memory_fts(memory_fts, rowid, body) VALUES ('delete', old.id, old.body);
  INSERT INTO memory_fts(rowid, body) VALUES (new.id, new.body);
END;
