#!/usr/bin/env node
// check-one-function-per-file: allow-multiple
// Flag list-item merge splices: a list item spliced directly onto preceding
// paragraph text without an intervening blank line (#324, #895).
//
// Configuration (env vars, set by the composite action):
//   MARKDOWNLINT_GLOBS             Space-separated git pathspecs of tracked
//                                  files to check (default "*.md").
//   LIST_ITEM_SPLICE_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
//   LIST_ITEM_SPLICE_BASE_REF      Git ref to diff against. If empty, the check
//                                  is skipped (avoiding whole-tree false-positives
//                                  on legacy files). Set to "all" to force a full scan.
//   LIST_ITEM_SPLICE_FAIL          "true" (default) => exit 1 on findings;
//                                  "false" => warn only.

import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { compileIgnores, splitList, trackedFiles } from './_pathspec.mjs';
import { escapeProperty } from "../check-common/annotations.mjs";

const C_ESCAPES = { a: '\x07', b: '\b', t: '\t', n: '\n', v: '\v', f: '\f', r: '\r' };

// Undo git's quoting of a name that holds `"`, a backslash or a control
// character; any other name is returned as is. `core.quotepath=false` stops
// git quoting letters outside ASCII, so each octal escape is one character.
function unquoteGitPath(target) {
  if (!/^".*"$/s.test(target)) return target;
  return target.slice(1, -1).replace(/\\([0-7]{3}|.)/g, (_, esc) =>
    esc.length === 3 ? String.fromCharCode(parseInt(esc, 8)) : (C_ESCAPES[esc] ?? esc)
  );
}

// On pull_request, HEAD is GitHub's merge ref, built on the base branch's tip,
// while the event's `pull_request.base.sha` can stay at an older commit. A diff
// from it blames the base's newer lines on the PR (gha#3037), so a caller that
// passes that value gets the merge ref's first parent instead.
function currentBase(baseRef) {
  try {
    const pr = JSON.parse(readFileSync(process.env.GITHUB_EVENT_PATH, 'utf8')).pull_request;
    if (baseRef !== pr.base.sha) return baseRef;
    const parents = execFileSync('git', ['rev-parse', 'HEAD^@'], { encoding: 'utf8' }).trim().split('\n');
    return parents.length === 2 && parents[1] === pr.head.sha ? parents[0] : baseRef;
  } catch {
    return baseRef; // not a pull request run, or not the merge ref
  }
}

function getAddedLines(baseRef, pathspecs) {
  try {
    const diff = execFileSync(
      'git',
      ['-c', 'core.quotepath=false', 'diff', '--unified=0', '--no-color', `${baseRef}...HEAD`, '--', ...pathspecs],
      { encoding: 'utf8' }
    );
    const added = new Map();
    let currentFile = null;
    let lineNo = 0;

    for (const line of diff.split('\n')) {
      if (line.startsWith('+++ ')) {
        // git ends the header of a name with a space in a tab (gha#2892).
        const target = unquoteGitPath(line.slice(4).replace(/\t$/, ''));
        currentFile = target === '/dev/null' ? null : target.replace(/^b\//, '');
        if (currentFile && !added.has(currentFile)) {
          added.set(currentFile, new Set());
        }
        continue;
      }
      if (line.startsWith('@@')) {
        const m = line.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
        lineNo = m ? parseInt(m[1], 10) : 0;
        continue;
      }
      if (line.startsWith('+') && !line.startsWith('+++')) {

        if (currentFile) {
          added.get(currentFile).add(lineNo);
        }
        lineNo++;
      }
    }
    return added;
  } catch {
    return null;
  }
}

function classifyBoundary(line) {
  if (line === null || line === undefined || line.trim() === '') return 'blank';
  if (/^\s*(`{3,}|~{3,})/.test(line)) return 'fence';
  if (/^\s*#+/.test(line)) return 'heading';
  if (/^\s*([-*_])[ \t]*(?:\1[ \t]*){2,}\s*$/.test(line)) return 'hr';
  if (/^\s*\|/.test(line)) return 'table';
  if (/^\s*>/.test(line)) return 'blockquote';
  if (/^\s*([*+-]|\d+\.)\s+/.test(line)) return 'list-item';
  return 'prose';
}

// The index of the first line after a YAML front matter block, or 0 for a file
// with none. A list under a key there is YAML, not a list glued to a paragraph.
// As in Pandoc, a `---` with a blank line after it is a horizontal rule.
function bodyStart(lines) {
  if (!/^---\s*$/.test(lines[0]) || !lines[1]?.trim()) return 0;
  const end = lines.findIndex((line, i) => i > 0 && /^(?:---|\.\.\.)\s*$/.test(line));
  return end + 1; // 0 when the block never closes
}

function findListItemSplices(path, addedLinesSet) {
  const lines = readFileSync(path, 'utf8').split('\n');
  const findings = [];
  let fenceStart = null;
  let fenceChar = null;
  let fenceLen = 0;
  let prevLine = null;
  let prevLineNo = 0;

  const start = bodyStart(lines);
  for (let i = start; i < lines.length; i++) {
    const lineNo = i + 1;
    const line = lines[i];
    const fenceMatch = line.match(/^\s*(`{3,}|~{3,})/);

    if (fenceMatch) {
      const fenceStr = fenceMatch[1];
      const fl = fenceStr.length;
      const fc = fenceStr[0];
      if (fenceStart === null) {
        fenceStart = i;
        fenceChar = fc;
        fenceLen = fl;
      } else if (fc === fenceChar && fl >= fenceLen) {
        fenceStart = null;
        fenceChar = null;
        fenceLen = 0;
      }
      prevLine = null;
      prevLineNo = 0;
      continue;
    }
    if (fenceStart !== null) continue;

    const isListItem = /^\s*([*+-]|\d+\.)\s+/.test(line);
    if (isListItem && prevLine !== null) {
      const prevBoundary = classifyBoundary(prevLine);

      if (prevBoundary === 'prose') {
        // Walk back from prevLine to find if it belongs to a preceding list item.
        // A list item continuation can be:
        // 1. An ordinary tight wrapped list item continuation (non-blank block starting with a list marker, #895).
        // 2. An indented paragraph in a loose list item (where blank lines separate indented paragraphs per CommonMark 5.2).
        let isListItemContinuation = false;
        let sawBlank = false;
        let blockStartLine = prevLine;

        const isIndented = (str) => /^(?:\s{2,}|\t)/.test(str);

        for (let j = i - 2; j >= start; j--) {
          const candidate = lines[j];
          const boundary = classifyBoundary(candidate);

          if (boundary === 'blank') {
            // A blank line can only be crossed if the block below it began with indentation
            // (i.e. an indented block within a loose list item per CommonMark 5.2).
            if (!isIndented(blockStartLine)) break;
            sawBlank = true;
            continue;
          }

          if (boundary === 'fence' || boundary === 'heading' || boundary === 'hr' || boundary === 'table' || boundary === 'blockquote') {
            break;
          }

          if (boundary === 'list-item') {
            isListItemContinuation = true;
            break;
          }

          // If we crossed a blank line, any preceding prose line must also be indented to belong to the list item
          if (sawBlank && !isIndented(candidate)) {
            break;
          }
          blockStartLine = candidate;
        }

        if (!isListItemContinuation) {
          if (!addedLinesSet || addedLinesSet.has(lineNo) || addedLinesSet.has(prevLineNo)) {
            findings.push({
              path,
              line: lineNo,
              prevLineText: prevLine.trim(),
              lineText: line.trim(),
            });
          }
        }
      }
    }
    prevLine = line;
    prevLineNo = lineNo;
  }
  return findings;
}

function report(findings, fail = true) {
  console.log(`Found ${findings.length} list-item merge splice(s):\n`);
  const level = fail ? 'error' : 'warning';
  for (const f of findings) {
    console.log(`::${level} file=${escapeProperty(f.path)},line=${f.line}::List-item merged directly onto preceding paragraph text without intervening blank line: ${f.lineText}`);
  }
}

function main() {
  const pathspecs = (process.env.MARKDOWNLINT_GLOBS || '*.md').split(/\s+/).filter(Boolean);
  const ignores = compileIgnores(splitList(process.env.LIST_ITEM_SPLICE_PATHS_IGNORE || ''));
  const baseRef = (process.env.LIST_ITEM_SPLICE_BASE_REF || '').trim();
  const fail = (process.env.LIST_ITEM_SPLICE_FAIL || 'true').trim().toLowerCase() !== 'false';

  if (!baseRef) {
    console.log('Skipping list-item merge splice check (no base-ref given; not falling back to a whole-tree scan, which would reflag pre-existing list items).');
    return;
  }

  let addedLinesMap = null;
  if (baseRef.toLowerCase() !== 'all') {
    addedLinesMap = getAddedLines(currentBase(baseRef), pathspecs);
    if (!addedLinesMap) {
      console.log(`::warning::Could not compute diff against base-ref '${baseRef}'; skipping list-item merge splice check.`);
      return;
    }
  }

  const files = trackedFiles(pathspecs, ignores);
  const findings = files.flatMap((path) => {
    const addedSet = addedLinesMap ? (addedLinesMap.get(path) || new Set()) : null;
    return findListItemSplices(path, addedSet);
  });

  if (findings.length === 0) {
    console.log('No list-item merge splices found.');
    return;
  }

  report(findings, fail);
  if (fail) process.exitCode = 1;
}

main();
