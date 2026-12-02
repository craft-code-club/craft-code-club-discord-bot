# Template: implementation notes and ADRs

Not session files: kept up to date (update them in the task that changes the code), never deleted with the session. Write from
the code: real routes, component and type names and defaults. Omit any section with nothing real to say. No introductions, restated headings, promotional
adjectives or generic bullets; every line must be actionable. Never write a
real secret.

## `docs/Implementation/NNNN.Name.md`

Numbered, next free number, same naming as the existing files. Short and practical: what was added and how to reproduce it.

````markdown
# Blog

- `@nuxt/content`

## Installation

```bash
npm install --save-dev @nuxt/content
```

## Configuration

| Name | Kind | Default | Example | Required |
| --- | --- | --- | --- | --- |
| `NUXT_PUBLIC_SITE_URL` | env var | none | `https://nelsonbn.com` | no |

## Flow

```mermaid
flowchart LR
    Markdown --> Content --> Page
```

## References

- [Nuxt Content](https://content.nuxt.com/docs/getting-started/installation)
````

## `docs/ADRs/NNNN.Name.md`

Only for a significant design decision. Same numbering and structure as the existing ADRs: title, date, Status, Context, Decision.
