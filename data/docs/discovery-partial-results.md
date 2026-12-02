# Discovery finds only part of a range

Applies to: fleet manager 3.0 and later

## What it means

A discovery job finished without errors, but it found fewer servers than you expected in the IP range you gave it.

## Common causes

- The range is wrong or too small, for example 192.0.2.0/27 instead of 192.0.2.0/24.
- Some servers' management controllers are on a different subnet or VLAN.
- A firewall allows port 443 to some servers but not others.
- Some controllers use different credentials, so they're skipped quietly.
- Servers that are turned off at the wall don't answer.

## How to fix

1. List the servers you expected but didn't find, with their controller IP addresses.
2. Check that each address falls inside the discovery range.
3. From the fleet manager's network, check that one missing controller answers on port 443.
4. Try signing in to one missing controller with the job's credentials.
5. Fix the range, network or credentials, then rerun discovery for the missing addresses only.

## When to escalate

If missing servers answer on port 443 and accept the credentials but still aren't found, collect the job ID and the missing addresses, and contact fleet manager support.

## Related

DSC-101: can't reach the management controller. DSC-102: sign-in failed.
