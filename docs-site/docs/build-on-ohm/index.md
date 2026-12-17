# Build on OHM

Everything the web interface does, it does through a public HTTP API, so anything
you can do by clicking, your own software can do too. Nothing is held back for
the web app.

- **[Use the OHM API](../guides/use-the-api.md)** — what you'd use it for, how to
  find your way around, how to authenticate, and two things worth knowing before
  you build.
- **[Using the ohm CLI](../guides/use-the-cli.md)** — the command-line tool, for
  scripts and bulk work. Read its section on signing in first: most commands can't
  send a key, so against a node that needs one, writes go through the API.

Reading shared records needs no credential. Writing does:
**[Get a write key](../guides/get-a-write-key.md)**.

Related, from elsewhere in these docs:

- **Bulk import.** An organisation with a body of designs in some other format:
  [Bring your collection](../guides/bring-your-collection.md).
- **An API-only node.** Running OHM with no web interface, for embedding in
  something you already run: [Running a node just for the
  API](../guides/use-the-api.md#running-a-node-just-for-the-api).
- **Which instance to talk to.** Every running node serves its own interactive
  documentation; the guide above says where.
