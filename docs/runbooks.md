# Runbooks

One short guide for each alert. Start with what people feel, then find the step that broke.

First look, every time: `docker compose -p contoso-ai-lab ps`, the Help Desk Agent dashboard, then the logs of the service with errors. Every log line for a ticket has the same `trace_id`.

## Tickets Failing
1. Is it every ticket or some? Some means the text or one release. Every ticket means a part is down.
2. Did anything get deployed? Check `.lab/live.env` and the image each service runs.
3. Follow one failed ticket by its `trace_id`. The last service that logged it is next to the problem.
4. Tell the help desk to take tickets by hand until it's fixed.

## Sign In Refused
1. Read the `rule` on the tool server's `sign_in_refused` lines. It says why the token was refused.
2. Check whether the agent was switched off on purpose before you touch anything.
3. Never skip the token check to get going again.

## Tickets Slow
1. Compare the time of each service on the dashboard. Slow and failing are different problems.
2. If it's the model, tell the help desk it's slow and call the provider. Restarting the agent won't help.

## Changes Not Happening
1. Find the `write_refused` lines on the write program. The `rule` says why.
2. Never delete the approval record to free space. It's what stops one yes from working twice.
3. A yes that was used on a failed write is spent. Ask for a new one.

## Rule Engine
1. No rule engine means every action is refused. That's correct, so don't work around it.
2. Start it again, then check that one normal ticket works.

## Probing
1. Find the tickets behind the blocked actions. Is it one sender?
2. Blocked means the controls worked. Check that nothing was changed for the same ticket.
3. If it keeps going, switch the agent off, then save the ticket as a new attack test.
