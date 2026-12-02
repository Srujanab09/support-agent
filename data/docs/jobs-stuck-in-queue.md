# Jobs stay in Queued

Applies to: fleet manager 3.0 and later

## What it means

The fleet manager runs a limited number of jobs at the same time, 5 by default. New jobs wait in Queued until a running job finishes.

## Common causes

- A long or stuck job is holding one of the running slots.
- Many scheduled jobs start at the same time, such as midnight.
- The concurrent job limit was lowered in the settings.
- The job service stopped, so nothing moves from Queued to Running.

## How to fix

1. Open the job list and sort by status to see what's running and for how long.
2. If a job has run far longer than usual, cancel it. See JOB-202 if it won't cancel.
3. Spread scheduled jobs across different start times.
4. Check the concurrent job limit in the settings. Raise it only if the fleet manager has spare memory and CPU.
5. If no jobs are running at all but some are queued, restart the job service from the admin page.

## When to escalate

If jobs stay in Queued for more than an hour with free slots, collect the job IDs and the fleet manager version, and contact fleet manager support.

## Related

JOB-202: a running job won't cancel. JOB-201: a job ran past its time limit.
