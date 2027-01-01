# Release checklist

## Private release candidate

1. Run `python3 -m unittest -v` and `node --check ui/app.js`.
2. Verify browser loading, preview, export, and reopened manifests with synthetic examples. Exercise an invalid input, a standalone handoff, and a Skills batch with at least one resource file.
3. Run `python3 build_release.py /absolute/path/to/ai-migration-picker-0.5.0-rc.3.zip`. Record the printed checksum. Extract the archive in an empty directory, confirm `LICENSE` is present, and rerun checks. Do not package a whole workspace or Git repository.
4. On clean macOS and Windows systems, try the download, launcher, file chooser, and both ZIP outputs. The supplied GitHub Actions matrix is not evidence that these UI smoke tests passed.

## Public release gate

Confirm the [noncommercial license](LICENSE) and contributor rights, including documentation and examples. Verify the advertised OS/browser combinations; list only tested compatibility. Review the full Git history and the release archive for personal data, third-party materials, and private exports. Confirm a private vulnerability reporting channel and issue guidance. Only publish after the owner separately approves the name, license, visibility, and release contents. No public repository is needed to build or test the ZIP.

## Provider extensions

Keep provider exports as explicit inputs. Convert a confirmed format to project records and conversations without introducing getters for remote data, scraping, or session writes. Preserve supported roles, dates, source IDs, project relationships, and branch provenance. Add synthetic fixtures for the selected branch and missing data, plus a no-leak test for output selection. Add destination profiles only with a documented, user-mediated import or a truthful manual handoff; avoid implying a provider can recreate native history from Markdown. The picker can already use Markdown/text from other providers as a manual bridge. Dedicated ChatGPT, Gemini, and Perplexity account-export adapters are not included.
