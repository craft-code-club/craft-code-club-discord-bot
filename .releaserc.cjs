// Co-authors stay in the commit messages, but are removed from the release notes and CHANGELOG.
// The parser treats every line after "BREAKING CHANGE:" as part of the note, trailers included.
const removeCoAuthors = (context) => ({
  ...context,
  noteGroups: context.noteGroups.map((group) => ({
    ...group,
    notes: group.notes.map((note) => ({
      ...note,
      text: note.text.replace(/^co-authored-by:.*$/gim, "").trim()
    }))
  }))
});

module.exports = {
  "branches": ["main"],

  "plugins": [
    ["@semantic-release/commit-analyzer", {
      "preset": "angular",
      "releaseRules": [
        { "breaking": true, "release": "major" },
        { "type": "refactor", "release": "patch" },
        { "type": "perf", "release": "patch" },
        { "type": "feat", "release": "minor" },
        { "type": "fix", "release": "patch" },
        { "type": "ai", "release": false }
      ],
      "parserOpts": {
        "noteKeywords": ["BREAKING CHANGE", "BREAKING CHANGES"]
      }
    }],
    ["@semantic-release/release-notes-generator", {
      "preset": "angular",
      "presetConfig": {
        "types": [
          { "type": "feat", "section": "Features", "hidden": false },
          { "type": "fix", "section": "Bug Fixes", "hidden": false },
          { "type": "refactor", "section": "Refactors", "hidden": false },
          { "type": "perf", "section": "Performance Improvements", "hidden": false },
          { "type": "docs", "section": "Documentation", "hidden": false },
          { "type": "build", "section": "Bumps", "hidden": false },
          { "type": "chore", "hidden": true },
          { "type": "style", "hidden": true },
          { "type": "test", "hidden": true },
          { "type": "ai", "hidden": true }
        ]
      },
      "parserOpts": {
        "noteKeywords": ["BREAKING CHANGE", "BREAKING CHANGES"]
      },
      "writerOpts": {
        "commitsSort": ["subject", "scope"],
        "finalizeContext": removeCoAuthors
      }
    }],
    "@semantic-release/changelog",
    "@semantic-release/github",
    ["@semantic-release/git", {
      "assets": [
        "CHANGELOG.md"
      ],
      "message": "chore(release): ${nextRelease.version} [skip ci]"
    }]
  ]
};
