# Browser acceptance tests

## Intake, Skills, and portable handoff
- Start without arguments beyond `--ui`. Select Markdown / text and Portable Markdown, then choose `examples/demo-transcript.md` and `examples/demo-skill.md` in the matching fields.
- Read the inputs, add the chat to a new local project, and download the conversation bundle. In Skills, expand the instructions preview and download the separate Skills bundle.
- Expect: the handoff index has only the requested project and transcript; Skills metadata is in a separate archive. Reopen the portable handoff under Memory or handoff ZIP and confirm its relationships. A bad replacement batch should leave the old catalogue available.

## Browse and preview
- Start: fictional demo. Open a conversation title and confirm its transcript appears.
- Steps: filter with search, select a range, clear, switch library filters and project views.
- Expect: expected result counts; checking boxes does not add to a bundle.

## Assign and unassign
- Steps: add a project's recorded chats; use standalone destination for another chat; include a context-only project; remove a bundled chat; create and use a local-only destination.
- Expect: review groups, project counts, recorded links, and standalone paths reflect the choices.

## Match by URL or title
- Steps: paste a known chat URL, ambiguous title, and unmatched line; resolve the duplicate and select matches.
- Expect: exactly the resolved choices are selected, with no change to the bundle until Add to bundle.

## Review and download
- Steps: review a zero-chat bundle, then review and download a bundle with transcripts.
- Expect: the project-only warning remains, the browser download opens as a valid handoff ZIP, and default exports have no continuation plan.

## Select continuation threads
- Steps: review a Perplexity bundle with chats in a project and a standalone chat. Opt in one project chat, toggle all for a project, uncheck one, opt in a standalone chat, and download.
- Expect: only opted-in chats appear in the continuation plan. A plan containing a standalone chat is v2; a project-only plan is v1. The ordinary handoff keeps every selected transcript. Portable Markdown does not include continuation requests.
