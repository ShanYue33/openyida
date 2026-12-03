'use strict';

const toolSignals = new Set([
  'AGENT_WORK_ROOT',
  'CLAUDE_CODE',
  'CLAUDE_CODE_ENTRYPOINT',
  'CODEX_CI',
  'CODEX_HOME',
  'CODEX_SHELL',
  'CODEX_THREAD_ID',
  'CURSOR_TRACE_ID',
  'OPENCODE',
  'QODER_AGENT',
  'QODER_IDE',
  'TERM_PROGRAM',
  'VSCODE_GIT_ASKPASS_NODE',
  '__CFBUNDLEIDENTIFIER',
]);

function isolatedToolEnvironment() {
  return Object.fromEntries(
    Object.entries(process.env).filter(([key]) => !toolSignals.has(key.toUpperCase())),
  );
}

module.exports = { isolatedToolEnvironment };
