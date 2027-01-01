# Claude Migration Picker

**Move Claude projects and conversations without rebuilding the workspace from a pile of Markdown files.** Select what should move, preserve recorded project-to-chat links where the export includes them, and review the destination before you export. For Perplexity, give Computer one structured bundle and one request to recreate the selected Projects, apply their instructions, and put transcripts under the right Projects. Choose which chats should get a fresh continuation thread. Move custom Skills in a separate package that keeps their instructions and resource files together.

The picker itself works locally and leaves your source files and accounts unchanged. It prepares the migration; you control what to send to Perplexity and when. Independent prerelease, not affiliated with or endorsed by Anthropic or Perplexity. Version: `0.5.0-rc.3`.

![Claude Migration Picker showing fictional conversations grouped by project and a transcript preview.](docs/images/migration-picker-demo.png)

## Start the picker

Unzip the release. You need Python 3.10 or later; there are no Python packages to install. Open a terminal in the extracted folder:

```sh
python3 claude_migrate.py --ui
```

On Windows, run `py -3 claude_migrate.py --ui` or open `start-windows.cmd`. On macOS, you can also use `start-mac.command`; if your OS blocks or does not recognize the launcher, use the terminal command instead. To try fictional data, add `--demo`. If your browser doesn't open, copy the full URL from the terminal, including the part after `#`. Do not share that URL. Close the local service with Ctrl+C when finished.

If your AI assistant can run commands on your computer, you can ask it to open the fictional demo first:

> In the extracted Claude Migration Picker folder, run `python3 claude_migrate.py --ui --demo` (on Windows, `py -3 claude_migrate.py --ui --demo`). Open the picker in my local browser. Don't search for, open, or upload any real exports. I'll choose any real files myself.

## Pick a source and destination

| Input you have | How to load it | What you get |
| --- | --- | --- |
| Claude account export | **Claude export** → **Claude account export**; choose downloaded ZIP or JSON files | Projects, available project knowledge text, and conversation transcripts |
| Claude memory ZIP | **Memory or project handoff** | Context notes and any explicitly saved transcripts; memory alone is not chat history |
| A conversation copied from another app | **Markdown / text** → **Saved conversations**; choose a Markdown or text file per chat | Selectable transcripts, which can be assigned to local projects |
| An earlier picker output | **Memory or project handoff** | Reopens project and transcript structure, not previous continuation requests or bundled Skills |
| Custom Skills | **Skill packages**; choose a ZIP, `.skill`, or Skill Markdown | A separate review screen and ZIP; nothing is installed |

Claude may provide more than one account-export ZIP. If your initial download is a manifest, use the [Claude account-export instructions](https://support.claude.com/en/articles/9450526-export-your-claude-data) to download the actual files yourself. The picker will not follow those links. A [Claude memory export](https://support.claude.com/en/articles/12123587-import-and-export-your-memory-from-claude) is a different input; load it only if you intend to move that context. Nothing is selected automatically for export.

- **Perplexity handoff:** Review the ZIP, then attach it to a Computer task and use the request in `START-HERE.md`. The manifest tells Computer which Projects to create and where each selected transcript belongs, so you don't have to add each Markdown file by hand. The request tells it to skip and report existing or ambiguous destinations instead of changing them. The ZIP is not a native input for Perplexity's [setup importer](https://www.perplexity.ai/help-center/en/articles/2026121404-import-setup-from-other-ai-apps).
- **Portable Markdown:** Keep a local archive or attach selected files manually in another app. The manifest indexes projects and conversations, and the same picker can reopen the ZIP. There is no native account import or automatic thread creation for ChatGPT, Gemini, Claude, or Perplexity through this destination.

## Review before export

1. Select the input files and click **Read selected files**. A replacement batch clears active selections and must be confirmed. Refreshing the page resets the browser selection.
2. Click a title to preview the content. Filter by title, summary, or ID. Select individual chats, Shift-click a range on one page, or click **Select filtered** to select all results for the current filter. Selection checkboxes alone do not add items to a bundle.
3. Choose a project or **Standalone** as the bundle destination and click **Add to bundle**. Use **New local project** if the account export is missing its original project associations. Use **Add recorded chats** only for links present in the source; the picker does not infer a chat's project from its text. **Match pasted list** matches exported chat URLs, IDs, and exact titles without navigating to those URLs.
4. Open **Review bundle** and check the counts, destinations, and any continuation requests before downloading. You can intentionally make a project-only bundle. Unzip and review the generated files before sending them anywhere.

### Optional: new Perplexity continuations

In the Perplexity handoff review, opt in only the chats you want to resume, whether in a Project or standalone. An unchecked chat is exported as a reference transcript only. A plan with just project chats uses `perplexity-claude-continuation-v1`; one with standalone chats uses v2. Standalone rows have a null `project_id` and no project-relative transcript path.

Creating private threads takes a separate, explicit request in Perplexity. Each new thread begins with a recap based on the transcript, not the original turn-by-turn history. For repeat batches, keep a record of source keys and created session URLs to avoid duplicates; don't rely on temporary picker IDs like `C3`.

### Skills are separate

Use the **Skills** tab to inspect metadata, preview instructions as text, and see included file paths. The picker flags duplicate names and non-text files. Select only one copy of each wanted Skill, then click **Download Skills ZIP**. You still review and import each selected package in the destination, but you don't have to re-create its folder of files. The picker doesn't run, install, rewrite, or scan Skill contents, and it doesn't check that they're compatible with the destination. For CLI-only Skill folders, use the command below.

![Fictional Skills in a separate review screen, with one package expanded to show its instruction preview and reference file.](docs/images/migration-picker-skills-demo.png)

## Terminal mode and preloading files

Leave off `--ui` for the interactive CLI. File paths and repeated options can also preload the browser picker. Use a folder dedicated to this one export, not your whole Downloads folder. Quote paths containing spaces or shell characters.

```sh
python3 claude_migrate.py "/path/to/claude-export-folder"
python3 claude_migrate.py --ui --memory claude-memory.zip
python3 claude_migrate.py --source markdown --target markdown "Team follow-up.md" --output handoff.zip
python3 claude_migrate.py --ui --project-folder "/path/to/projects/Team Planning"
python3 claude_migrate.py --skills-only --skill release-workflow.zip --skill /path/to/another-skill --output skills-review.zip
```

The CLI never overwrites an existing output file. At its `migrate>` prompt, use `help`, `view C3`, `to P1 C3 C8` (assign chats to project), `to none C9` (keep chat standalone), `continue C3` (mark for a new Perplexity thread), `context-only C3` (remove that request), `review`, and `save`. Use `--transcript` to append saved chats to any source. In the CLI, `--skill` without `--skills-only` remains available for legacy Perplexity bundles; new workflows should use the separate Skills ZIP.

A project handoff folder supplies the project name and Markdown/text references. A single root `INSTRUCTIONS.md` or `PROJECT_INSTRUCTIONS.md` (or text equivalent) becomes the instruction file. Transcript folders such as `chats/` and files named `chat-*`, `conversation-*`, or `transcript-*` are recognized as chats; use `--transcript` for other filenames. Folder intake skips hidden files, symlinks, common dependency directories, and `skills/`. Use only the exact folders you mean to process.

## Privacy and migration limits

- **Local, non-destructive preparation:** The picker reads selected inputs without modifying them, makes no changes to your accounts, and makes no remote uploads. The UI serves a session-token URL on `127.0.0.1`. Browser-selected inputs and generated ZIPs can use local temporary storage. Read [SECURITY.md](SECURITY.md) before processing sensitive exports.
- **Sharing is separate:** ZIPs are **unencrypted and not redacted**. If you upload a ZIP to a destination, that service receives its contents. Review before uploading, keep your original export, and verify the resulting workspace. Don't assume a successful export means the destination has imported it.
- **Missing material:** The picker does not recover attachments, artifact downloads, native history, internal reasoning, injected context blocks, or tool traces. Extracted attachment excerpts, where present, are excluded unless you explicitly include them. For branched chats the picker uses the recorded active branch where available, or the branch with the most recent final message, and labels omissions. For examples of source layouts and missing project associations, see the [published Claude export-format observations](https://raw.githubusercontent.com/mohamed-chs/convoviz/main/docs/dev/claude-export-format.md).
- **Size limits:** Limits apply both to uploaded batches and expanded archives. Plain text input is limited to 20 MiB per transcript, individual account-export JSON to 384 MiB, and browser batch input to about 512 MiB. If a batch is too large, use smaller exports or split selections into smaller bundles.

## Test or extend

```sh
python3 -m unittest -v
node --check ui/app.js
```

Tests use synthetic data. The neutral source and destination are available now; native OpenAI, Gemini, and Perplexity adapters would require dedicated fixture and compatibility work. See [RELEASING.md](RELEASING.md) for the release checklist and adapter guidance, and [CHANGELOG.md](CHANGELOG.md) for changes.

## License and attribution

The [Claude Migration Picker Noncommercial License](LICENSE) permits private, noncommercial use and noncommercial builds and redistribution. Preserve the license and credit [Claude Migration Picker](https://github.com/csinatra/claude-migration-picker) when sharing the original or a modified build. Contact the repository owner for prior written permission for commercial use. This is a source-available license, not an open-source license.
