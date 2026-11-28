-- Weasel Skin Switcher Translator (/skinswi)
-- Reads the installed theme index from Rime's user data directory.

local INDEX_PATH = rime_api:get_user_data_dir() .. "/weasel_skin_themes.tsv"

local M = {}

function M.func(input, seg, _env)
    if input == "/" then
        local c = Candidate("slash_literal", seg.start, seg._end, "/", "")
        c.quality = 100
        yield(c)
        return
    end

    if input ~= "/skinswi" and input ~= "/skin" then
        return
    end

    local error_text = _env.engine.context:get_property("weasel_skin_error")
    local status = io.open(rime_api:get_user_data_dir() .. "/weasel_skin_status.tsv", "r")
    if status then
        local line = status:read("*l") or ""
        status:close()
        local stamp, state, message = line:match("^(%d+)\t([^\t]+)\t(.*)$")
        if state == "error" and os.time() - tonumber(stamp) < 120 then
            error_text = message
        end
    end
    if error_text and error_text ~= "" then
        local error_candidate = Candidate("skin_err", seg.start, seg._end, error_text, "切换失败，可重试")
        error_candidate.quality = 2000
        yield(error_candidate)
    end

    local f = io.open(INDEX_PATH, "r")
    if not f then
        local c = Candidate("skin_err", seg.start, seg._end, "未找到皮肤索引", "")
        yield(c)
        return
    end

    local rank = 0
    for line in f:lines() do
        line = line:gsub("\r$", "")
        local tid, name, active = line:match("^([^\t]+)\t([^\t]+)\t([01])$")
        if tid and #tid <= 64 and tid:match("^[A-Za-z0-9_-]+$") and name then
            rank = rank + 1
            local comment = (active == "1") and "[当前]" or "切换"
            local cand = Candidate("skin_switch:" .. tid, seg.start, seg._end, name, comment)
            cand.quality = 1000 - rank
            yield(cand)
        end
    end
    f:close()
end

return M
