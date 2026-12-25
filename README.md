# AI Agent Security And CI/CD Pipeline

An AI help desk agent for a made-up hospital, and the pipeline that releases it. The AI can ask for a change, but it can't make one. Rules check every action, a person approves it, and one small program holds the only write access.

A fully fooled AI is the starting point. In the attack tests a script does whatever the attacker says, every time, so a pass means the controls worked and not that the AI behaved.

**Covers:** AI agent identity, OAuth token exchange, MCP, prompt injection, OPA, LangGraph, GitHub Actions, Terraform, Docker, Kubernetes, Argo CD, Prometheus, Grafana

## Run It

You need Docker, Python 3.12 or newer, and uv.

```
uv sync
uv run python scripts/tools.py
docker build -t agentdesk:dev .
uv run python -m sim up
```

- **Attack it:** `uv run python -m attacks.score`
- **Switch a control off and watch it fail:** `uv run python -m attacks.score --off safe_groups`
- **Check the AI is locked in:** `uv run python -m sim.locked_in`
- **Run a busy hospital:** `uv run python -m sim traffic`
- **Break something on purpose:** `uv run python -m sim drill F08`
- **Break something you don't know about:** `uv run python -m sim blind`

## What's Real And What Isn't

The controls, tokens, rules, containers, outages and alerts are real and run on one PC. The hospital, its staff and its tickets are made up. Load tests use a stand-in model with recorded behavior. The sign-in service is a practice one with the same shape as Microsoft Entra's.

Built with AI help. The design choices and every test result are mine to explain.
