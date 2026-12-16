# Hooks

## Verified hook input

Claude Code version: 2.1.347.

A PreToolUse hook sees the call that continues a subagent. Run headless in a scratch directory with a hook registered under matcher `*`, the continuation fired one event with `tool_name` set to `SendMessage`. Matcher `SendMessage` itself was not tried separately, but `*` matched it, so the tool's name is `SendMessage`. Dispatching the subagent fired an `Agent` event.

The target subagent is in `tool_input.to`, and it is the subagent's agent id (here `afb87e7f23dbd8ea9`), not a name. `tool_input.recipient` repeats it. `session_id` and `transcript_path` are both present.

For that target, both files exist:

- `<dirname of transcript_path>/<session_id>/subagents/agent-<to>.jsonl`
- `<dirname of transcript_path>/<session_id>/subagents/agent-<to>.meta.json`

Example input (message text shortened):

```json
{
  "session_id": "84ab7a19-a59e-40f3-b774-3a6f6a7353d4",
  "transcript_path": "/Users/example/.claude/projects/-private-tmp-scratch/84ab7a19-a59e-40f3-b774-3a6f6a7353d4.jsonl",
  "cwd": "/private/tmp/scratch",
  "prompt_id": "58a445aa-c4d0-4b14-957e-567b4c909202",
  "permission_mode": "bypassPermissions",
  "effort": {"level": "medium"},
  "model": "claude-opus-5-5",
  "context_window": {"context_window_size": 1000000},
  "hook_event_name": "PreToolUse",
  "tool_name": "SendMessage",
  "tool_input": {
    "to": "afb87e7f23dbd8ea9",
    "summary": "Ask subagent to reply two",
    "message": "Reply with the word two. ...",
    "type": "message",
    "recipient": "afb87e7f23dbd8ea9",
    "recipient_kind": "agent",
    "content": "Reply with the word two. ..."
  },
  "tool_use_id": "toolu_01UN3gbFgr1N2HsKWbKbrTuD"
}
```

`agent-<id>.meta.json` carries `agentType`, which the resume guard reads.

## Resume guard

`agent_resume_guard.py` is a PreToolUse hook for `SendMessage`. It refuses to continue a subagent that finished its turn and whose transcript has then been idle past its prompt cache lifetime, five minutes (the writer and the reviser, one hour). The reason tells the caller to dispatch a new agent of the same type with the stage's inputs and the earlier agent's report or notes file, as a continuation of that work. It allows a subagent that was cut off mid-work, whose transcript ends on anything but a reply or a hand-back, because that agent wrote no handoff. It also allows the call whenever it cannot find or read the target's transcript.

It is Claude Code only and registered by hand in `settings.json` until hooks are synced:

```json
{"hooks": {"PreToolUse": [{"matcher": "SendMessage", "hooks": [{"type": "command", "command": "python3 <absolute path>/hooks/agent_resume_guard.py", "timeout": 10}]}]}}
```
