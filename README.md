# prompt-studio

A SillyTavern-style prompt editor for [Hermes Agent](https://hermes-agent.nousresearch.com/docs).

Four editable slots and three sampling knobs, hands-on-editable, per profile —
Pre-History, System Prompt, Post-History, max output tokens, temperature, top-p.

## What it does

At the moment a request goes out on the wire (LLM middleware), this plugin:

- injects your **Pre-History** text just before the first turn
- **appends** your **System Prompt** text to the assembled system prompt
- injects your **Post-History** text after the last user turn
- sets **max output tokens**, **temperature** and **top-p** when you have them set

Everything is stored **per profile**. What you tune for one profile never bleeds into another.

## The safety rails (they are load-bearing)

**The System slot appends, it does not replace.** Hermes assembles the system prompt
from your SOUL/identity, memory, tool instructions and safety language. Replacing that
outright would strip tool-calling and memory injection and probably break the session.
So the slot *adds* to it. Pre-History and Post-History are free-form and can say anything.

**Sampling is per-model gated, and the UI is honest about it.** Some models reject
non-default sampling params (Claude 4.7+ outright refuses non-default `temperature`/`top_p`;
several providers strip them upstream). The panel probes the current model and tells you
whether the knobs will actually be honored. If not, your values are stored but dropped on
the wire — that is a vendor constraint, not a bug.

**Edits land on the next turn.** Mid-conversation edits keep prompt caching intact instead
of invalidating it every keystroke.

## Install (Desktop)

1. **Capabilities → Plugins → Install from a git repository**, point it at this repo.
   The Desktop app clones it and publishes the `desktop/` half into your local
   `desktop-plugins` root.
2. Enable the plugin in `config.yaml`:
   ```yaml
   plugins:
     enabled:
       - prompt-studio
   ```
3. Restart the gateway.

The desktop half is **UI only**. It calls the plugin's backend routes
(`/api/plugins/prompt-studio/...`), which live in the gateway — so settings, profiles and
the model gate are all served from the host that runs the agent, and the local copy stays thin.

### Heads-up: remote setups

The Desktop app resolves its plugin root from **its own machine's** `HERMES_HOME`, never
from a remote backend's `hermes_home` (that would be a path on the remote box — issue
[#66899](https://github.com/NousResearch/hermes-agent/issues/66899)). If you run the Desktop
app against a remote gateway, install this from git so the desktop half lands in your local
root; the backend routes it talks to still live on the remote gateway.

## CLI

```
/promptstudio show
/promptstudio set pre_history|system_append|post_history <text>
/promptstudio clear <slot>
/promptstudio temp <n>   /promptstudio topp <n>   /promptstudio max <n>
/promptstudio on|off
```

## Layout

```
plugin.yaml        manifest (declares the llm_request middleware)
__init__.py        /promptstudio command + middleware registration
core.py            slot shaping + sampling gate (per-model)
settings.py        per-profile read/write of settings.json
selftest.py        16-test suite — run it before you trust a change
desktop/plugin.js  Desktop panel: slots, sliders, profile picker, model gate
dashboard/         FastAPI routes (profiles, settings, probe, last-request)
```

## Tests

```bash
python3 selftest.py
```

All green means the slot shaping, the injection seams and the sampling gate behave.
Run it after any edit.

## License

MIT. Copyright (c) 2026 Philip Pistol. See [LICENSE](LICENSE).
