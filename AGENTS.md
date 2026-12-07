# Agent instructions

## Secret files

- Never open or read the contents of `.env` files, including files named `.env` or matching `.env.*`, anywhere in this workspace.
- Do not print, search, copy, or otherwise expose values from those files.
- If configuration must be checked, use a documented `.env.example`, inspect the code that consumes the setting, or ask the user to confirm the setting without revealing its value.
- Do not treat `.gitignore` as permission to read secret files.
