// Event filters for the reusable workflows called by release.yml.
// Run locally with: node --test build/test/ci/select-workflows.test.cjs
const workflows = [
  'build', 'distro', 'meson', 'minimal', 'optional', 'uv', 'doc_html',
  'doc_pdf', 'livedoc', 'homebrew', 'docker', 'release', 'types',
];
const regular = ['build', 'meson', 'minimal', 'homebrew', 'types'];
const docs = ['doc_html', 'doc_pdf'];
const standard = [...regular, ...docs, 'distro', 'uv'];
// The weekly cron line of release.yml; its other cron line recovers Docker Hub builds.
const matrixSchedule = '0 17 * * 6';

module.exports = async ({context, core}) => {
  const selected = new Set();
  const add = (...names) => names.forEach(name => selected.add(name));
  const {eventName, payload} = context;
  if (eventName === 'workflow_dispatch') {
    const {target = 'standard', packages = ''} = payload.inputs;
    if (target === 'standard') {
      add(...standard);
    } else if (!workflows.includes(target)) {
      throw new Error(`Unknown CI target: ${target}`);
    } else if (target === 'optional' && !packages.trim()) {
      throw new Error('The optional target requires a nonempty packages input');
    } else {
      add(target);
    }
  } else if (eventName === 'schedule') {
    add(...(payload.schedule === matrixSchedule ? standard : ['docker']));
  }
  if (selected.has('doc_pdf')) {
    add('doc_html');
  }
  // Publish to PyPI from manual runs only.
  const publish = eventName === 'workflow_dispatch';
  core.info(`Selected workflows: ${[...selected].sort().join(', ') || 'none'}`);
  core.info(`Publish to PyPI: ${publish}`);
  for (const name of workflows) core.setOutput(name, selected.has(name));
  core.setOutput('publish_to_pypi', publish);
};
