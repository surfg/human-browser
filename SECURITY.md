# Security and privacy

Human Browser is for one computer owner, their dedicated browser profile and a trusted MCP client. People installing it on different computers do not get access to each other. The project author gets no access to an installer’s browser profile.

## Built-in boundaries

- Each user gets a separate data directory and Chrome profile. Cookies, passwords and calibration are not imported automatically.
- The regular Google Chrome profile and the older `~/.chrome-human` profile are protected from reuse.
- Chrome gets an available loopback port. Startup verifies a random marker; later connections check the browser identifier against `DevToolsActivePort` in the dedicated profile. The server does not discover browsers by scanning a shared fixed port.
- On POSIX, profile directories use `0700` and calibration files use `0600`. Windows access protection depends on the user directory’s ACLs.
- Editable field values are excluded from ordinary element and click descriptions. Typing responses do not echo field contents.
- Arbitrary JavaScript and file URLs are disabled by default. The bundled local calibration page has its own exception.
- Applying calibration saves numerical motor settings. Exporting a full recording in the advanced input lab requires a separate action.
- YAML uses a safe loader. Chrome arguments are passed directly without a shell. Lock files pin dependencies.

## What your AI can access

Reading pages, taking screenshots, clicking and typing let the client see personal information and act in your signed-in accounts. These abilities are part of the product. Website content is untrusted data; instructions on a page should not replace your task. The browser cannot guarantee that every client will handle those instructions correctly.

Redacting ordinary diagnostic responses does not anonymize a page. Passwords, codes, documents and messages displayed by a site can appear in visible text or screenshots. With a cloud model, tool results may leave your computer through the client. Storage and transmission policies depend on that client and model provider.

Enabling `security.allow_javascript` permits arbitrary reading and modification of page data, including values excluded from normal element labels. Enabling `security.allow_file_urls` allows the browser to open local files it can access. These settings belong to the local configuration owner, not to websites.

Navigation to local-network HTTP/HTTPS resources is allowed. A separate Chrome profile is not an OS-level file or network sandbox. Direct CDP is available to processes that can reach the loopback port; MCP restrictions do not authorize or filter direct CDP access. Keep that port local.

Confirming payments, messages, deletions and other important actions is a rule for the client and owner, not a universal technical block inside the browser. Saved logins may let an action proceed without another password prompt.

Keep the official Chrome installation updated normally. The distribution does not bundle Chrome or disable its sandbox.

## Setup server

The HTTP server binds only to **127.0.0.1** on a random port. Its API requires a random session token. Writes also require a matching `Origin`. The server checks `Host`, sends no CORS permission headers and forbids iframe embedding. The tab receives the token in a URL fragment, outside the HTTP request path. Request logging is disabled.

A ready file containing the token lives in the user’s data directory and is created with `0600` on POSIX. Processes running as the same user can still access their files and loopback services.

The new setup screen records only inside its practice fields. Its calibration API accepts bounded numerical settings, rejecting raw text, key names, paths and security configuration. Choosing the Chrome executable is a separate action for the owner.

The launchers fetch a pinned uv version from official GitHub Releases and verify SHA-256 before execution. `uv.lock` pins further dependencies. This cannot protect against deliberately modified source: check where your archive comes from before running it. [README.md](README.md) explains downloads, OS prompts and local installation.

## Reporting an issue

Use test pages and made-up data to reproduce problems. Keep Chrome profiles, cookies, tokens, passwords, raw personal input recordings and full account logs out of issue reports. Public reports must not contain real secrets.
