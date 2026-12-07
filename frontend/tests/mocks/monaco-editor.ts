// Stub for the real monaco-editor package in tests (it has no Node entry
// point and needs a browser). The editor component itself is mocked with a
// textarea in tests/ide.test.tsx; this stub only satisfies module resolution.
export const editor = {};
const monacoStub = {};
export default monacoStub;
