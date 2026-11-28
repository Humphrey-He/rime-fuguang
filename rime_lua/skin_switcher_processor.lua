-- Weasel Skin Switcher Processor (/skinswi)
-- Writes a complete, uniquely named request in the Rime user directory before clearing.

local PREFIX = "skin_switch:"
local sequence = 0

local function report_error(context, message)
    context:set_property("weasel_skin_error", message)
    context:clear()
    context:push_input("/skin")
end

local function trigger_switch(tid)
    if #tid > 64 or not tid:match("^[A-Za-z0-9_-]+$") then
        return false, "无效的皮肤 ID"
    end
    local root = rime_api:get_user_data_dir()
    local heartbeat = io.open(root .. "/weasel_skin_heartbeat.txt", "r")
    local last_seen = nil
    if heartbeat then last_seen = tonumber(heartbeat:read("*l")); heartbeat:close() end
    local age = last_seen and (os.time() - last_seen) or 9999
    if age < -5 or age > 20 then
        return false, "皮肤挂件未运行，请先启动挂件"
    end
    local index = io.open(root .. "/weasel_skin_themes.tsv", "r")
    local known = false
    if index then
        for line in index:lines() do
            if line:match("^([^\t]+)\t") == tid then known = true; break end
        end
        index:close()
    end
    if not known then return false, "皮肤未安装，请重新安装主题" end
    sequence = sequence + 1
    local token = string.format("%d_%09d_%09d", os.time(), math.random(0, 999999999), sequence)
    local path = root .. "/weasel_skin_switch_request_" .. token .. ".txt"
    local temp_path = path .. ".tmp"
    local f = io.open(temp_path, "wb")
    if not f then
        return false, "无法写入 Rime 目录，请检查目录权限"
    end
    local wrote = f:write(tid)
    local closed = f:close()
    if not wrote or not closed then
        os.remove(temp_path)
        return false, "皮肤请求写入失败，请检查磁盘空间"
    end
    local renamed = os.rename(temp_path, path)
    if not renamed then
        os.remove(temp_path)
        return false, "无法提交皮肤请求，请检查目录权限"
    end
    return true
end

local M = {}

function M.init(env)
    -- Also support mouse-clicking a candidate inside the Weasel menu
    env.select_conn = env.engine.context.select_notifier:connect(function(ctx)
        local cand = ctx:get_selected_candidate()
        if cand and cand.type and cand.type:sub(1, #PREFIX) == PREFIX then
            local tid = cand.type:sub(#PREFIX + 1)
            local ok, reason = trigger_switch(tid)
            if ok then
                ctx:set_property("weasel_skin_error", "")
                ctx:clear()
            else
                report_error(ctx, reason)
            end
        elseif cand and cand.type == "skin_err" then
            ctx:clear()
        end
    end)
end

function M.fini(env)
    if env.select_conn then
        env.select_conn:disconnect()
        env.select_conn = nil
    end
end

function M.func(key, env)
    if key:release() then
        return 2
    end

    local engine = env.engine
    local context = engine.context
    if not (context:is_composing() or context:has_menu()) then
        return 2
    end

    local input = context.input
    local repr = key:repr()

    -- Keep normal '/' typing seamless (e.g. '2026/11', '/ ')
    if input == "/" then
        if repr == "space" or repr == "Return" then
            engine:commit_text("/")
            context:clear()
            return 1
        end
        if repr:match("^[a-zA-Z]$") or repr == "BackSpace" or repr == "Escape" then
            return 2
        end
        -- Any digit or punctuation right after '/' -> commit '/' and pass key through
        engine:commit_text("/")
        context:clear()
        return 2
    end

    -- Intercept selection on /skinswi or /skin
    if input ~= "/skinswi" and input ~= "/skin" then
        return 2
    end

    if key:ctrl() or key:alt() or key:super() then
        return 2
    end

    local cand = nil
    if repr == "space" or repr == "Return" then
        cand = context:get_selected_candidate()
    elseif repr:match("^[1-9]$") then
        local num = tonumber(repr)
        local comp = context.composition
        if comp and not comp:empty() then
            local seg = comp:back()
            if seg and seg.menu then
                local page_size = engine.schema.page_size or 7
                local page_start = math.floor((seg.selected_index or 0) / page_size) * page_size
                cand = seg.menu:get_candidate_at(page_start + num - 1)
            end
        end
    end

    if cand and cand.type and cand.type:sub(1, #PREFIX) == PREFIX then
        local tid = cand.type:sub(#PREFIX + 1)
        local ok, reason = trigger_switch(tid)
        if not ok then
            report_error(context, reason)
            return 1
        end
        context:set_property("weasel_skin_error", "")
        context:clear()
        return 1
    end
    if cand and cand.type == "skin_err" then
        return 1
    end

    return 2
end

return M
