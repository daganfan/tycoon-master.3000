# Tycoon Master 3000: notes for Claude

## Code navigation: use Graphify first
This repo is indexed in Graphify (MCP server `Graphify`, repository `daganfan/tycoon-master.3000`, graph built from `main`).
For code structure, prefer its tools over grep or reading whole files:
- where something is defined: `graphify_find`
- how a behaviour works or where it is handled: `query_graph`
- who calls X: `graphify_callers`; a symbol and its neighbours: `graphify_node`
- what a change could break: `graphify_impact` (with `include_risk=true`)
- which tests cover a file or symbol: `graphify_tests_for`
- a file's imports and dependents: `graphify_file_neighbors`

Each result carries `commitSha`. If it differs from `git rev-parse HEAD`, read the current version of files changed since then (`git diff --name-only <commitSha> HEAD`). Use grep for literal strings, config values and unindexed files.

## Working rules
- Develop on `claude/elegant-galileo-0epg22`. Pushing to `main` publishes the game to GitHub Pages (https://daganfan.github.io/tycoon-master.3000/).
- Before pushing: `npm run typecheck`, `npx eslint src tests`, `npx vitest run --testTimeout=30000`, `npm run build`, and the relevant `npx playwright test ... --trace off`. Never run `npm run build` while Playwright is running (it replaces the files the preview server is serving).
- The usage quota is tight: keep output short (send logs to a file and `tail`), read only the line ranges you need, and run at most two agents at a time, on Sonnet.
