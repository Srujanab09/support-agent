# JOB-202: A running job won't cancel

Applies to: fleet manager 3.1 and later

## What it means

You asked the fleet manager to cancel a running job, but the job is still waiting for one or more servers to reply, so it stays in Running or Cancelling.

## Common causes

- A server stopped responding in the middle of a task, and the job waits for its reply.
- The job is in a step that can't be interrupted safely, such as writing firmware.
- The fleet manager's job service is overloaded.

## How to fix

1. Wait 15 minutes. Most jobs finish cancelling once the current step ends.
2. Open the job's details and find the servers still shown as In progress.
3. Check that those servers are powered on and their controllers respond on port 443.
4. If the job isn't updating firmware, restart the job service from the fleet manager's admin page. Running jobs are marked as failed.
5. Never restart the service while a firmware update is being written. Wait for it to finish.

## When to escalate

If the job is still running after a job service restart, collect the job ID and the list of stuck servers, and contact fleet manager support.

## Related

Jobs stay in Queued. JOB-201: a job ran past its time limit.
