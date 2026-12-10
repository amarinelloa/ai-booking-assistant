# Private client profiles

Each registered client can have a Markdown profile here, named after their
user number (for example `U000001.md`). It holds their hearing history, test
results, devices and follow-up plan.

- The general knowledge-base search **never** reads this folder.
- The agent reads a profile only through the `get_personal_profile` tool, and
  only for the client who is logged in to the private area.
- Profiles are usually created and edited from the admin panel (`/admin`),
  which starts every new profile from `_template.md`.

Only `README.md`, `_template.md` and the fictional demo profile `U000001.md`
are committed. Every other file in this folder is ignored by git, so real
client data never ends up in the repository.
