# Security

## Report a problem

Please do not open a public issue for a security hole. Use **Report a vulnerability** under the Security tab of this
repository. Say what you did, what happened, and what someone could do with it.

This is a project by one person, so there is no promised response time and no reward. Only the newest version on `main` gets fixes.

## What is worth knowing

- What protects the data, and what is not solved yet, is in the [architecture](docs/ARCHITECTURE.md#security-and-privacy).
- Keys belong in `.env`, which git ignores. The server refuses to start in production with the example keys.
- To test it, use your own copy and made-up data.
