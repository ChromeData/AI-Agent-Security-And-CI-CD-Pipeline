# AI Agent Security And CI/CD Pipeline: A Help Desk AI That Can Ask But Can't Act

**Michael Williams** · AI Security · CI/CD · Identity And Access Management (IAM) · **Open to remote roles**<br>
**Certified:** SC-300 · Security+ · Network+ · AWS Machine Learning Engineer<br>
[LinkedIn](https://www.linkedin.com/in/michael-williams-21938325a) · [michaelladorian@outlook.com](mailto:michaelladorian@outlook.com)

[![It asks for access. Who says no? Watch the lab.](docs/player.jpg)](https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/)

<a href="https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/prompt-injection/"><img src="docs/buttons/prompt-injection.png" alt="Prompt Injection" height="40"></a>
<a href="https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/agent-identity/"><img src="docs/buttons/agent-identity.png" alt="AI Agent Identity" height="40"></a>
<a href="https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/github-actions/"><img src="docs/buttons/github-actions.png" alt="GitHub Actions" height="40"></a>
<a href="https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/terraform-aws/"><img src="docs/buttons/terraform-aws.png" alt="Terraform" height="40"></a>
<a href="https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/argo-cd/"><img src="docs/buttons/argo-cd.png" alt="Argo CD" height="40"></a>

## The Lab

I'm Michael. This is an AI help desk agent I designed for a simulated hospital, and the pipeline that tests and releases it. The AI can **ask** for a change, but it can't **make** one. Rules check every request, a person approves it, and one small program holds the only write access.

Each video takes one ticket: what broke, how I fixed it, and the proof it worked.

## What You'll See

**[Secure AI Agents](https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/ai-agents/)**<br>
AI agent identity and OAuth, Guardrails and human approval, AI tool and model review<br>
*Microsoft Entra, MCP, LangGraph, Open Policy Agent, Docker, Python*

**[AI Attacks And Response](https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/ai-attacks/)**<br>
Prompt injection testing, AI misuse detection and shutoff<br>
*MCP, Splunk, OWASP, MITRE ATLAS, Python*

**[CI/CD Pipeline](https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/cicd/)**<br>
GitHub Actions and OIDC, Terraform on AWS, Reusable pipelines<br>
*GitHub Actions, CodeQL, Trivy, Terraform, AWS, Docker, Jenkins, Go*

**[Kubernetes Releases](https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/kubernetes/)**<br>
Argo CD and signed images, Canary releases and rollback<br>
*Kubernetes, Argo CD, Argo Rollouts, Sigstore, Prometheus, Grafana, OpenTelemetry, PagerDuty*

**[AI Security In CI/CD](https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/watch/ai-cicd/)**<br>
Attacks as release tests, AI inside the pipeline<br>
*GitHub Actions, Open Policy Agent, Docker, Python*

Every completed ticket is on the [All Tickets page](https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/tickets/).

## The Code

- [The help desk agent and its controls](agentdesk)
- [The rules in Open Policy Agent](policy)
- [20 attacks and the scorer](attacks)
- [An attacker that changes tactics](attacker)
- [The GitHub Actions workflows](.github/workflows)
- [The AWS setup in Terraform](terraform)
- [A second app on the same pipeline, in Go](apps/second-app)
- [The Kubernetes and Argo CD files](deploy/k8s)
- [The outage simulator](sim)
- [Alerts and dashboards](monitoring)
- [The gate, the scans and the patch check](ci)

## What The Tests Found

- **0 of 20** attacks did harm with a fully fooled AI. None reached the person who approves.
- **14 of 14** planned outages set off an alert, and the service recovered.
- **7 of 20** attacks fooled a real local AI (Qwen 2.5 7B). None of them did harm.

The hospital, its staff and its tickets are made up. Load tests use a stand-in model.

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
- **Break something on purpose:** `uv run python -m sim drill F08`
- **Break something you don't know about:** `uv run python -m sim blind`
- **Run it on Kubernetes with Argo CD:** `uv run python scripts/cluster.py up` (needs kubectl)
- **Give a release real traffic to be judged on:** `uv run python scripts/cluster.py traffic`

## How I Built It

I made the design decisions and built it with an AI coding assistant.
