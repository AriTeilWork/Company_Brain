-- Job hashes expire independently. The ready index is ordered by processing
-- deadline, and the leased index by the first time a worker can be replaced.
local ready, leased, job_prefix = KEYS[1], KEYS[2], KEYS[3]
local operation, id = ARGV[1], ARGV[2]
local time = redis.call("TIME")
local now = time[1] * 1000 + math.floor(time[2] / 1000)

local function extend_index_expiry(index, expires_at)
    if redis.call("PEXPIREAT", index, expires_at, "NX") == 0 then
        redis.call("PEXPIREAT", index, expires_at, "GT")
    end
end

local function clear_lease(key, job_id)
    redis.call("ZREM", leased, job_id)
    redis.call("HDEL", key, "worker", "lease_token_hash", "lease_expires_at")
end

local function finish(key, job_id, status, result)
    clear_lease(key, job_id)
    redis.call("ZREM", ready, job_id)
    redis.call("HSET", key, "status", status, "result", result)
    redis.call("HDEL", key, "question", "evidence", "sources")
    redis.call("PEXPIRE", key, redis.call("HGET", key, "retention_ms"), "LT")
end

local function requeue(key, job_id, deadline)
    clear_lease(key, job_id)
    redis.call("HSET", key, "status", "queued")
    redis.call("ZADD", ready, deadline, job_id)
    extend_index_expiry(ready, deadline)
end

local function refresh(key, job_id)
    local fields = redis.call("HMGET", key, "status", "deadline", "lease_expires_at", "attempt", "max_attempts")
    local status, deadline, lease_expiry = fields[1], tonumber(fields[2]), tonumber(fields[3])
    if not status then
        redis.call("ZREM", ready, job_id)
        redis.call("ZREM", leased, job_id)
    elseif (status == "queued" or status == "running") and now >= deadline then
        finish(key, job_id, "failed", '{"error_code":"job_timeout"}')
        return "failed"
    elseif status == "running" and now >= lease_expiry then
        if tonumber(fields[4]) >= tonumber(fields[5]) then
            finish(key, job_id, "failed", '{"error_code":"lease_expired"}')
            return "failed"
        end
        requeue(key, job_id, deadline)
        return "queued"
    end
    return status
end

local key = job_prefix .. id

if operation == "submit" then
    local owner, timeout_ms, retention_ms, max_attempts = ARGV[3], ARGV[4], ARGV[5], ARGV[6]
    local status, result, question, evidence, sources = ARGV[7], ARGV[8], ARGV[9], ARGV[10], ARGV[11]
    local deadline = now + tonumber(timeout_ms)
    local expires_at = (status == "queued" and deadline or now) + tonumber(retention_ms)
    redis.call("HSET", key, "owner", owner, "status", status, "attempt", 0,
        "deadline", deadline, "expires_at", expires_at, "max_attempts", max_attempts, "retention_ms", retention_ms)
    if status == "queued" then
        redis.call("HSET", key, "question", question, "evidence", evidence, "sources", sources)
        redis.call("ZREMRANGEBYSCORE", ready, "-inf", now)
        redis.call("ZADD", ready, deadline, id)
        extend_index_expiry(ready, deadline)
    else
        redis.call("HSET", key, "result", result)
    end
    redis.call("PEXPIREAT", key, expires_at)
    return true
end

if operation == "claim" then
    local worker, token_hash, duration_ms = ARGV[3], ARGV[4], tonumber(ARGV[5])
    for _, expired_id in ipairs(redis.call("ZRANGEBYSCORE", leased, "-inf", now, "LIMIT", 0, 64)) do
        refresh(job_prefix .. expired_id, expired_id)
    end
    redis.call("ZREMRANGEBYSCORE", ready, "-inf", now)
    for _, candidate in ipairs(redis.call("ZRANGE", ready, 0, 63)) do
        local candidate_key = job_prefix .. candidate
        if refresh(candidate_key, candidate) == "queued" then
            local fields = redis.call("HMGET", candidate_key, "deadline", "expires_at", "question", "evidence")
            local lease_expiry = math.min(now + duration_ms, tonumber(fields[1]))
            local attempt = redis.call("HINCRBY", candidate_key, "attempt", 1)
            redis.call("HSET", candidate_key, "status", "running", "worker", worker,
                "lease_token_hash", token_hash, "lease_expires_at", lease_expiry)
            redis.call("ZREM", ready, candidate)
            redis.call("ZADD", leased, lease_expiry, candidate)
            extend_index_expiry(leased, fields[2])
            return {candidate, lease_expiry, attempt, fields[3], fields[4]}
        end
    end
    return false
end

if operation == "poll" then
    if redis.call("HGET", key, "owner") ~= ARGV[3] then
        return false
    end
    local status = refresh(key, id)
    local fields = redis.call("HMGET", key, "attempt", "result")
    return {status, fields[1], fields[2] or "{}"}
end

if operation == "complete" then
    local worker, token_hash, result_json = ARGV[3], ARGV[4], ARGV[5]
    local fields = redis.call("HMGET", key, "status", "worker", "lease_token_hash", "lease_expires_at",
        "deadline", "attempt", "max_attempts")
    if not fields[1] then
        return "missing"
    end
    if fields[1] ~= "running" or fields[2] ~= worker or fields[3] ~= token_hash or now >= tonumber(fields[4]) then
        return "stale"
    end
    local result = cjson.decode(result_json)
    if result.status == "answered" then
        local allowed = cjson.decode(redis.call("HGET", key, "sources"))
        local cited = {}
        for _, passage_id in ipairs(result.cited_passage_ids) do
            if not allowed[passage_id] then
                return "unknown_citation"
            end
            table.insert(cited, allowed[passage_id])
        end
        finish(key, id, result.status, cjson.encode({answer = result.answer, sources = cited}))
    elseif result.status == "failed" and result.retryable and tonumber(fields[6]) < tonumber(fields[7]) then
        requeue(key, id, fields[5])
    elseif result.status == "failed" then
        finish(key, id, result.status, cjson.encode({error_code = result.error_code}))
    else
        finish(key, id, result.status, "{}")
    end
    return "accepted"
end

return redis.error_reply("Unknown Ask queue operation")
