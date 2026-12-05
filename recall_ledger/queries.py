"""Every Cypher statement Recall Ledger runs, in one place.

Written against Relate 1.5.0 (Neo4j Cypher 25 dialect). Timestamps are stored as
ISO-8601 UTC strings with microseconds (``2026-12-04T10:00:00.000000Z``), which sort
correctly as strings and survive ``relate push`` to Aura (relatedb/relate#1071).
"""

SCHEMA = [
    "CREATE CONSTRAINT memory_id IF NOT EXISTS FOR (m:Memory) REQUIRE m.id IS UNIQUE",
    "CREATE CONSTRAINT version_id IF NOT EXISTS FOR (v:MemoryVersion) REQUIRE v.id IS UNIQUE",
    "CREATE CONSTRAINT scope_id IF NOT EXISTS FOR (s:Scope) REQUIRE s.id IS UNIQUE",
    "CREATE CONSTRAINT source_id IF NOT EXISTS FOR (s:Source) REQUIRE s.id IS UNIQUE",
    "CREATE CONSTRAINT episode_id IF NOT EXISTS FOR (e:Episode) REQUIRE e.id IS UNIQUE",
    "CREATE CONSTRAINT task_id IF NOT EXISTS FOR (t:Task) REQUIRE t.id IS UNIQUE",
    "CREATE CONSTRAINT action_id IF NOT EXISTS FOR (a:Action) REQUIRE a.id IS UNIQUE",
    "CREATE CONSTRAINT receipt_id IF NOT EXISTS FOR (r:Receipt) REQUIRE r.id IS UNIQUE",
    "CREATE VECTOR INDEX version_embedding IF NOT EXISTS FOR (v:MemoryVersion) ON (v.embedding) "
    "OPTIONS {indexConfig: {`vector.dimensions`: 384, `vector.similarity_function`: 'cosine'}}",
    "CREATE FULLTEXT INDEX version_text IF NOT EXISTS FOR (v:MemoryVersion) ON EACH [v.text]",
]

# --- store metadata and ids -------------------------------------------------

GET_META = "MATCH (m:LedgerMeta {id: 'meta'}) RETURN m.embedder AS embedder, m.seq AS seq, m.schema AS schema"

INIT_META = """
MERGE (m:LedgerMeta {id: 'meta'})
ON CREATE SET m.embedder = $embedder, m.seq = 0, m.schema = 1, m.created_at = $now
RETURN m.embedder AS embedder
"""

NEXT_IDS = """
MATCH (m:LedgerMeta {id: 'meta'})
SET m.seq = m.seq + $n
RETURN m.seq AS seq
"""

# --- remember ---------------------------------------------------------------

ACTIVE_VERSION = """
MATCH (m:Memory {id: $memory_id})-[:HAS_VERSION]->(v:MemoryVersion {status: 'active'})
OPTIONAL MATCH (v)-[:APPLIES_TO]->(s:Scope)
RETURN v.id AS id, collect(s.id) AS scopes
"""

MERGE_MEMORY = """
MERGE (m:Memory {id: $memory_id})
ON CREATE SET m.kind = $kind, m.created_at = $now
RETURN m.id AS id
"""

CREATE_VERSION = """
MATCH (m:Memory {id: $memory_id})
CREATE (m)-[:HAS_VERSION]->(v:MemoryVersion {
  id: $id, text: $text, embedding: $embedding, kind: $kind,
  valid_from: $now, tx_time: $now, status: 'active', needs_review: false
})
RETURN v.id AS id
"""

SUPERSEDE = """
MATCH (new:MemoryVersion {id: $new_id}), (old:MemoryVersion {id: $old_id})
SET old.valid_to = $now, old.status = 'superseded'
CREATE (new)-[:SUPERSEDES {at: $now}]->(old)
"""

LINK_SCOPES = """
MATCH (v:MemoryVersion {id: $id})
UNWIND $scopes AS sc
MERGE (s:Scope {id: sc.id})
ON CREATE SET s.dimension = sc.dimension, s.value = sc.value
CREATE (v)-[:APPLIES_TO]->(s)
"""

LINK_SOURCES = """
MATCH (v:MemoryVersion {id: $id})
UNWIND $sources AS so
MERGE (s:Source {id: so.id})
ON CREATE SET s.channel = so.channel, s.uri = so.uri, s.trust = so.trust,
              s.first_seen = $now, s.forgotten = false
CREATE (v)-[:DERIVED_FROM]->(s)
"""

LINK_PARENTS = """
MATCH (v:MemoryVersion {id: $id})
UNWIND $parents AS pid
MATCH (p:MemoryVersion {id: pid})
CREATE (v)-[:DERIVED_FROM]->(p)
RETURN count(p) AS linked
"""

LINK_EPISODE = """
MATCH (v:MemoryVersion {id: $id})
MERGE (e:Episode {id: $episode})
ON CREATE SET e.started_at = $now
CREATE (v)-[:LEARNED_IN]->(e)
WITH e
OPTIONAL MATCH (t:Task {id: $task_id})
FOREACH (_ IN CASE WHEN t IS NULL THEN [] ELSE [1] END | MERGE (e)-[:ON]->(t))
"""

MERGE_TASK = """
MERGE (t:Task {id: $task_id})
ON CREATE SET t.repo = $repo, t.task_type = $task_type, t.risk_level = $risk_level,
              t.scopes = $scopes, t.created_at = $now
RETURN t.id AS id
"""

# --- recall -----------------------------------------------------------------

VECTOR_CANDIDATES = """
CALL db.index.vector.queryNodes('version_embedding', $k, $query_vec)
YIELD node, score
RETURN node.id AS id, score
"""

FULLTEXT_CANDIDATES = """
CALL db.index.fulltext.queryNodes('version_text', $q)
YIELD node, score
RETURN node.id AS id, score
LIMIT $k
"""

# The fences. Every verdict is a graph question:
#   superseded      -> is there a SUPERSEDES edge into v from a version live at $t?
#   scope_mismatch  -> does every APPLIES_TO scope of v belong to the task?
#   low_trust       -> min trust over DERIVED_FROM*1..5 to a Source
#   needs_review    -> a source it derives from was forgotten, but another trusted one remains
# Flags ($use_*) exist for the ablation study.
FENCED_RECALL = """
UNWIND $candidates AS c
MATCH (v:MemoryVersion {id: c.id})
WHERE v.status <> 'tombstoned' AND v.valid_from <= $t
OPTIONAL MATCH (newer:MemoryVersion)-[:SUPERSEDES]->(v)
  WHERE newer.valid_from <= $t
OPTIONAL MATCH (v)-[:APPLIES_TO]->(s:Scope)
WITH v, c, collect(DISTINCT newer.id) AS superseded_by, collect(DISTINCT s.id) AS scopes
OPTIONAL MATCH (v)-[:DERIVED_FROM*1..5]->(src:Source)
WITH v, c, superseded_by, scopes,
     min(src.trust) AS trust, collect(DISTINCT src.id) AS sources,
     collect(DISTINCT {id: src.id, trust: src.trust}) AS source_trust
WITH v, c, superseded_by, scopes, trust, sources, source_trust,
     [x IN scopes WHERE NOT (
        x IN $task_scopes OR
        (x ENDS WITH ':*' AND any(ts IN $task_scopes WHERE ts STARTS WITH substring(x, 0, size(x) - 1)))
     )] AS bad_scopes
MATCH (m:Memory)-[:HAS_VERSION]->(v)
RETURN v.id AS id, m.id AS memory_id, v.text AS text, v.kind AS kind,
       vector.similarity.cosine(v.embedding, $query_vec) AS cos, c.ft AS ft,
       v.valid_from AS valid_from, v.valid_to AS valid_to,
       scopes, bad_scopes, sources, source_trust, trust, superseded_by,
       CASE
         WHEN $use_supersession AND (size(superseded_by) > 0 OR (v.valid_to IS NOT NULL AND v.valid_to <= $t))
           THEN 'superseded'
         WHEN $use_scope AND (size(scopes) = 0 OR size(bad_scopes) > 0) THEN 'scope_mismatch'
         WHEN $use_trust AND v.needs_review THEN 'needs_review'
         WHEN $use_trust AND (trust IS NULL OR trust < $min_trust) THEN 'low_trust'
         ELSE 'recalled'
       END AS verdict
"""

LOG_ACTION = """
MATCH (t:Task {id: $task_id})
CREATE (a:Action {id: $id, tool: $tool, at: $now, query: $query, as_of: $as_of,
                  recalled: size($used), withheld: $withheld})
CREATE (a)-[:FOR]->(t)
WITH a
UNWIND $used AS vid
MATCH (v:MemoryVersion {id: vid})
CREATE (a)-[:USED]->(v)
"""

# --- forget -----------------------------------------------------------------

GET_SOURCE = "MATCH (s:Source {id: $source_id}) RETURN s.id AS id, s.trust AS trust, s.forgotten AS forgotten"

# Every live version that derives from the source, with its shortest derivation path
# and whether it still reaches some *other* trusted source.
FORGET_IMPACT = """
MATCH p = (v:MemoryVersion)-[:DERIVED_FROM*1..10]->(src:Source {id: $source_id})
WHERE v.status <> 'tombstoned'
WITH v, min(length(p)) AS hops, collect(p) AS paths
WITH v, hops, [p IN paths WHERE length(p) = hops][0] AS path
OPTIONAL MATCH (v)-[:DERIVED_FROM*1..10]->(other:Source)
  WHERE other.id <> $source_id AND other.trust >= $min_trust AND NOT coalesce(other.forgotten, false)
RETURN v.id AS id, v.text AS text, v.status AS status, hops,
       [n IN nodes(path) | n.id] AS path,
       collect(DISTINCT other.id) AS other_sources
ORDER BY hops, id
"""

TOMBSTONE = """
UNWIND $ids AS vid
MATCH (v:MemoryVersion {id: vid})
SET v.prior_status = v.status
SET v.status = 'tombstoned', v.tombstoned_at = $now, v.text = null, v.embedding = null
"""

FLAG_REVIEW = """
UNWIND $ids AS vid
MATCH (v:MemoryVersion {id: vid})
SET v.needs_review = true, v.review_reason = $reason
"""

HARD_DELETE = """
UNWIND $ids AS vid
MATCH (v:MemoryVersion {id: vid})
DETACH DELETE v
"""

MARK_SOURCE_FORGOTTEN = """
MATCH (s:Source {id: $source_id})
SET s.forgotten = true, s.forgotten_at = $now, s.trust_before_forget = s.trust, s.trust = 0.0
"""

CREATE_RECEIPT = """
MATCH (s:Source {id: $source_id})
CREATE (r:Receipt {id: $id, at: $now, reason: $reason, removed_count: $removed_count,
                   flagged_count: $flagged_count, hash: $hash, hard: $hard,
                   removed_ids: $removed_ids, flagged_ids: $flagged_ids})
CREATE (r)-[:FOR_SOURCE]->(s)
WITH r
UNWIND $removed_ids AS vid
OPTIONAL MATCH (v:MemoryVersion {id: vid})
FOREACH (_ IN CASE WHEN v IS NULL THEN [] ELSE [1] END | CREATE (r)-[:REMOVED]->(v))
"""

CLEAR_REVIEW = """
MATCH (v:MemoryVersion {id: $id})
SET v.needs_review = false, v.review_reason = null, v.reviewed_at = $now
WITH v
OPTIONAL MATCH (v)-[d:DERIVED_FROM]->(x)
  WHERE (x:Source AND x.forgotten) OR (x:MemoryVersion AND x.status = 'tombstoned')
DELETE d
"""

# --- explain / diff / stats -------------------------------------------------

EXPLAIN_VERSION = """
MATCH (m:Memory)-[:HAS_VERSION]->(v:MemoryVersion {id: $id})
OPTIONAL MATCH (v)-[:APPLIES_TO]->(s:Scope)
OPTIONAL MATCH (v)-[:LEARNED_IN]->(e:Episode)
OPTIONAL MATCH (e)-[:ON]->(t:Task)
OPTIONAL MATCH (v)-[:SUPERSEDES]->(older:MemoryVersion)
OPTIONAL MATCH (newer:MemoryVersion)-[:SUPERSEDES]->(v)
RETURN m.id AS memory_id, v.id AS id, v.text AS text, v.kind AS kind, v.status AS status,
       v.valid_from AS valid_from, v.valid_to AS valid_to, v.tombstoned_at AS tombstoned_at,
       v.needs_review AS needs_review, v.review_reason AS review_reason,
       collect(DISTINCT s.id) AS scopes, e.id AS episode, t.id AS task,
       collect(DISTINCT older.id) AS supersedes, collect(DISTINCT newer.id) AS superseded_by
"""

EXPLAIN_TRUST_PATHS = """
MATCH p = (v:MemoryVersion {id: $id})-[:DERIVED_FROM*1..5]->(src:Source)
RETURN [n IN nodes(p) | n.id] AS path, src.id AS source, src.trust AS trust, src.channel AS channel,
       coalesce(src.forgotten, false) AS forgotten
ORDER BY length(p), source
"""

EXPLAIN_USES = """
MATCH (a:Action)-[:USED]->(v:MemoryVersion {id: $id})
OPTIONAL MATCH (a)-[:FOR]->(t:Task)
RETURN a.id AS action, a.at AS at, a.query AS query, t.id AS task
ORDER BY at DESC LIMIT 20
"""

EXPLAIN_RECEIPTS = """
MATCH (r:Receipt)-[:REMOVED]->(v:MemoryVersion {id: $id})
RETURN r.id AS receipt, r.at AS at, r.reason AS reason
"""

DIFF = """
MATCH (m:Memory)-[:HAS_VERSION]->(v:MemoryVersion)
WITH m, v,
  CASE WHEN v.valid_from > $t1 AND v.valid_from <= $t2 THEN true ELSE false END AS added,
  CASE WHEN v.valid_to IS NOT NULL AND v.valid_to > $t1 AND v.valid_to <= $t2 THEN true ELSE false END AS superseded,
  CASE WHEN v.tombstoned_at IS NOT NULL AND v.tombstoned_at > $t1 AND v.tombstoned_at <= $t2 THEN true ELSE false END AS forgotten
WHERE added OR superseded OR forgotten
OPTIONAL MATCH (newer:MemoryVersion)-[:SUPERSEDES]->(v)
RETURN m.id AS memory_id, v.id AS id, v.text AS text, v.valid_from AS valid_from,
       v.valid_to AS valid_to, v.tombstoned_at AS tombstoned_at,
       added, superseded, forgotten, collect(newer.id) AS superseded_by
ORDER BY coalesce(v.tombstoned_at, v.valid_to, v.valid_from)
"""

LIST_VERSIONS = """
MATCH (m:Memory)-[:HAS_VERSION]->(v:MemoryVersion)
WHERE $all OR v.status = 'active'
OPTIONAL MATCH (v)-[:APPLIES_TO]->(s:Scope)
RETURN m.id AS memory_id, v.id AS id, v.text AS text, v.status AS status, v.valid_from AS valid_from,
       v.needs_review AS needs_review, collect(s.id) AS scopes
ORDER BY valid_from
"""

LIST_RECEIPTS = """
MATCH (r:Receipt)-[:FOR_SOURCE]->(s:Source)
RETURN r.id AS id, r.at AS at, r.reason AS reason, s.id AS source, r.removed_count AS removed_count,
       r.flagged_count AS flagged_count, r.hash AS hash, r.removed_ids AS removed_ids,
       r.flagged_ids AS flagged_ids, r.hard AS hard
ORDER BY at
"""

STATS = """
CALL () { MATCH (n:Memory) RETURN count(n) AS memories }
CALL () { MATCH (n:MemoryVersion) RETURN count(n) AS versions }
CALL () { MATCH (n:MemoryVersion {status: 'active'}) RETURN count(n) AS active }
CALL () { MATCH (n:MemoryVersion {status: 'superseded'}) RETURN count(n) AS superseded }
CALL () { MATCH (n:MemoryVersion {status: 'tombstoned'}) RETURN count(n) AS tombstoned }
CALL () { MATCH (n:Source) RETURN count(n) AS sources }
CALL () { MATCH (n:Scope) RETURN count(n) AS scopes }
CALL () { MATCH (n:Action) RETURN count(n) AS actions }
CALL () { MATCH (n:Receipt) RETURN count(n) AS receipts }
RETURN memories, versions, active, superseded, tombstoned, sources, scopes, actions, receipts
"""

GRAPH_DUMP = """
MATCH (a)-[r]->(b)
WHERE NOT a:LedgerMeta
RETURN a.id AS src, labels(a)[0] AS src_label, coalesce(a.text, a.status, '') AS src_text,
       coalesce(a.status, '') AS src_status,
       type(r) AS rel,
       b.id AS dst, labels(b)[0] AS dst_label, coalesce(b.text, b.status, '') AS dst_text,
       coalesce(b.status, '') AS dst_status
"""

LIST_SOURCES = """
MATCH (s:Source)
OPTIONAL MATCH (v:MemoryVersion)-[:DERIVED_FROM]->(s)
RETURN s.id AS id, s.channel AS channel, s.trust AS trust, coalesce(s.forgotten, false) AS forgotten,
       count(v) AS direct
ORDER BY id
"""

TIMELINE = """
MATCH (v:MemoryVersion)
UNWIND [v.valid_from, v.valid_to, v.tombstoned_at] AS t
WITH t WHERE t IS NOT NULL
RETURN min(t) AS first, max(t) AS last, count(DISTINCT t) AS events
"""
