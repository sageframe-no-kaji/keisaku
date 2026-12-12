(() => {
  const form = document.getElementById('project-mode');
  // A save may finish after the reader has switched back to View.
  document.addEventListener('htmx:afterSwap', () => {
    const viewing = document.body.dataset.mode !== 'edit';
    document.querySelectorAll('.classification fieldset[data-edit-only]').forEach(fields => {
      fields.hidden = viewing;
      fields.disabled = viewing;
    });
  });
  form.addEventListener('submit', event => {
    const mode = event.submitter?.value;
    if (!['view','edit'].includes(mode)) return;
    event.preventDefault();
    const editing = mode === 'edit';
    document.body.dataset.mode = mode;
    form.querySelectorAll('button').forEach(button =>
      button.setAttribute('aria-pressed', String(button.value === mode)));
    document.querySelectorAll('[data-edit-only]').forEach(element => {
      element.hidden = !editing;
      if (element instanceof HTMLFieldSetElement) element.disabled = !editing;
    });
    document.getElementById('reread-mode').disabled = !editing;
    const url = new URL(window.location.href);
    if (editing) url.searchParams.set('mode', 'edit');
    else url.searchParams.delete('mode');
    history.replaceState(history.state, '', url);
    form.dispatchEvent(new Event('projectmodechange'));
  });
})();
