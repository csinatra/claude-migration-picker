# Security and privacy

The picker reads files you choose without modifying or deleting them, serves its interface on `127.0.0.1`, and generates unencrypted ZIPs. It does not change accounts, open export download links, inspect application caches, sign in, send data to a remote service, or run Skill files. Browser input passes through a random local session URL and is staged in a private temporary directory during parsing. Normal completion and rejected batches remove staged inputs. An abrupt system or process stop may leave temporary files; only run the tool on a device you control. Larger ZIP output can also use an operating-system temporary file while the download is prepared.

The local boundary ends if you upload the ZIP yourself or put it in a synced folder. The sample Perplexity request asks for new Projects and opted-in threads, not edits or deletion of existing items. That request is not an enforcement mechanism. Review the requested scope and verify what the destination creates before relying on it.

Treat all export content, Skill code, and instructions as untrusted. A structurally valid Skill is not security-reviewed. Do not copy secret-bearing data into a shared account or publish it in an issue. The tool does not redact files or guarantee protection from browser extensions, other local software, backups, or a compromised device. Close the local service when done; do not share the session URL.

For private feedback on this prerelease, contact the person who shared the package. Report the affected version, platform, and a synthetic reproduction. Do not attach real exports, logs with local paths, private URLs, or account details. Set up a private reporting channel before any public release.
