# The assistant

Optional. Off until you choose a provider in **Settings, Assistant**.

## Providers

- **Anthropic (Claude):** paste an API key. Default model `claude-haiku-5-5` (small and cheap; change it if you like).
- **OpenAI-compatible:** a local server such as Ollama (`http://localhost:11434/v1`, no key) or LM Studio, or any service that
  speaks the OpenAI chat API. With a local model nothing leaves your network.

You pay the provider for what you use. Dustboard limits you to 12 questions a minute and 500 characters per question.

## What is sent

Your question, plus a JSON summary built on the fly: robot state (phase, battery, error title), map and room names, your
preset names, the last 12 cleans, 30-day stats, rooms not cleaned recently, and your routines. **Never** your email, robot id,
iRobot password, access code, webhook token or API keys.

## What it can do

It answers from that summary, and it can propose up to three actions: clean named rooms, send start/pause/resume/stop/dock/find,
run a preset, or add a weekly routine. Every proposal is checked here against the rooms, maps and commands that really exist,
shown as a button with a label Dustboard writes itself, and runs only when you press it. A proposal expires after ten minutes
and works once. Room names and error texts are passed to the model as data and it is told not to treat them as instructions,
but the confirm click is the real safeguard.

## Limits

Answers are only as good as the summary and the model. Small local models often fail to return valid JSON; then you get a
plain answer with no buttons.
