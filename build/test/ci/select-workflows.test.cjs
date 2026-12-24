const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const select = require('../../../.github/workflows/select-workflows.cjs');
const regular = ['build', 'meson', 'minimal', 'homebrew', 'types'];
const docs = ['doc_html', 'doc_pdf'];

async function run(eventName, {schedule, inputs = {}} = {}) {
  const output = {};
  const logged = [];
  await select({
    context: {
      eventName, payload: {inputs, schedule},
    },
    core: {
      setOutput: (key, value) => { output[key] = value; },
      info: message => { logged.push(message); },
    },
  });
  const {publish_to_pypi: publish, ...workflows} = output;
  assert.equal(Object.keys(workflows).length, 13);
  assert.equal(typeof publish, 'boolean');
  const selected = Object.keys(workflows).filter(key => workflows[key]).sort();
  assert.deepEqual(logged, [
    `Selected workflows: ${selected.join(', ') || 'none'}`,
    `Publish to PyPI: ${publish}`,
  ]);
  return {selected, publish};
}

async function selection(eventName, options) {
  return (await run(eventName, options)).selected;
}

const crons = [...readFileSync(`${__dirname}/../../../.github/workflows/release.yml`, 'utf8')
  .matchAll(/- cron: '([^']+)'/g)].map(match => match[1]);
const standard = [...regular, ...docs, 'distro', 'uv'];

const cases = [
  ['weekly matrix', 'schedule', {schedule: crons[0]}, standard],
  ['scheduled Docker build', 'schedule', {schedule: crons[1]}, ['docker']],
  ['push', 'push', {}, []],
  ['pull request', 'pull_request', {}, []],
  ['manual standard', 'workflow_dispatch', {}, standard],
  ['manual PDF includes its HTML prerequisite', 'workflow_dispatch', {inputs: {target: 'doc_pdf'}}, docs],
];
for (const target of [...regular, 'doc_html', 'distro', 'uv', 'livedoc', 'docker', 'release', 'optional']) {
  cases.push([`manual ${target}`, 'workflow_dispatch', {inputs: {target, packages: 'foo,bar'}}, [target]]);
}
for (const [name, event, options, expected] of cases) {
  test(name, async () => assert.deepEqual(await selection(event, options), [...expected].sort()));
}
test('reject missing optional packages', async () => {
  await assert.rejects(selection('workflow_dispatch', {inputs: {target: 'optional'}}), /requires a nonempty packages/);
});
test('reject unknown manual target', async () => {
  await assert.rejects(selection('workflow_dispatch', {inputs: {target: 'typo'}}), /Unknown CI target/);
});
test('publish to PyPI from a manual run', async () => {
  assert.equal((await run('workflow_dispatch', {inputs: {target: 'release'}})).publish, true);
});
test('a scheduled run publishes nothing to PyPI', async () => {
  assert.equal((await run('schedule', {schedule: crons[0]})).publish, false);
});
