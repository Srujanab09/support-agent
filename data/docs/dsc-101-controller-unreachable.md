# DSC-101: Can't reach the management controller

Applies to: fleet manager 3.1 and later

## What it means

Discovery found the server's address but couldn't open a connection to its management controller over HTTPS on port 443.

## Common causes

- The server moved to a new switch or VLAN, and the fleet manager can't route to it.
- A firewall blocks port 443 between the fleet manager and the management network.
- The controller's network port is unplugged or turned off.
- The controller got a new IP address.

## How to fix

1. From the fleet manager's network, check that the controller's IP address answers on port 443.
2. Confirm the controller's IP address on the server, and update the discovery range if it changed.
3. Ask your network team to allow port 443 from the fleet manager to the management network.
4. Rerun discovery for the affected servers only.

## When to escalate

If the controller answers on port 443 but DSC-101 continues, collect the discovery job ID and device IDs, and contact fleet manager support.

## Related

DSC-102: sign-in failed. Discovery finds only part of a range.
