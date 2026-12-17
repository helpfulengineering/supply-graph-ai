# Run a node

OHM was built to be self-hosted. The instance we run is a convenience for people
who don't want to run software; it isn't the product, and nothing has to pass
through it. Run your own when your records have to live on infrastructure you
control. See [Federation and sovereignty](../about/federation-and-sovereignty.md)
for what that means in practice.

You don't need a node to use OHM, or to add a design. If that's you, skip this
section; [For designers](../guides/for-designers.md) is the short path.

## Install and deploy

- **[Run your own node](../guides/run-your-own-node.md)** — start here. Install
  with the supported Compose setup, configure it, and get the commitments of
  running one stated plainly.
- **[Deploy a node on Azure](../guides/deploy-a-node-on-azure.md)** — a managed
  alternative on Azure Container Apps. One option, not the blessed path.
- **[Deploy a cooking-domain instance](../guides/deploy-a-cooking-domain-instance.md)**
  — the same deployment, pointed at recipe and kitchen data instead of hardware.

## Configure

- **[Configure storage](../guides/configure-storage.md)** — where a node keeps its
  data, and how to move it.
- **[Configure an LLM](../guides/configure-an-llm.md)** — optional; you don't
  need one to use OHM. Without one, generating a design from a URL leaves a
  single field, what the hardware does, for a person to write. The page says
  when configuring one is worth it, and how to control who can spend your
  budget.
- **[Security modes](../guides/security-modes.md)** — `peacetime`, `crisis` or
  `shielded`: signup, key lifetimes, break-glass, and how it differs from
  `ENVIRONMENT`. Read before the node is reachable by anyone else.
- **[Enable the site layer](../guides/enable-the-site-layer.md)** — optional, off
  by default. A node that never enables it is not degraded.

## Operate

- **[Connect to other nodes](../guides/federation.md)** — federation is off by
  default. Turn it on, follow a peer, and learn what a sync brings in and what
  leaves your node.
- **[Curated lists](../guides/curated-lists.md)** — share or subscribe to a named
  set of pinned designs, instead of following a whole node.
- **[Upgrade and back up](../guides/upgrades-and-backups.md)** — what a node's
  state is and where it lives, how to copy it, and why an installer node's secrets
  need saving before you reinstall. Read before your first upgrade.
- **[Troubleshooting](../guides/troubleshooting.md)** — the messages the installer
  and node print, what each means, and what to do. Start here when something won't
  run.

## Also relevant

- Who may join your node, and who coordinates it:
  [Manage people on a node](../guides/manage-people.md).
