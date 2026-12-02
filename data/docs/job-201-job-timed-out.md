# JOB-201: A job ran past its time limit

Applies to: fleet manager 3.0 and later

## What it means

A job didn't finish within its time limit, so the fleet manager stopped it. The default limit is 4 hours for inventory and discovery jobs, and 8 hours for firmware updates.

## Common causes

- The job targets more servers than it can handle in the time limit.
- Some servers respond very slowly, so the job waits on each one.
- The job started during a busy window, such as backups, and ran slowly.
- A recent upgrade changed the job's settings or time limit.

## How to fix

1. Open the job's details and note which servers finished and which didn't.
2. Split large jobs into groups of 100 servers or fewer.
3. Raise the time limit in the job settings if the job is simply large.
4. Schedule heavy jobs outside backup and maintenance windows.
5. Rerun the job for the servers that didn't finish.

## When to escalate

If a small job (under 20 servers) still times out, collect the job ID, the start and end times and the fleet manager version, and contact fleet manager support.

## Related

JOB-202: a running job won't cancel. Jobs stay in Queued.
