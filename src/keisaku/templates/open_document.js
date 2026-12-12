// Opening a document in its default application happens only in the running
// dashboard, and only when the person clicks its link.
document.getElementById('chain-pane').addEventListener('click', async event => {
  const anchor = event.target.closest('a[data-local-document]');
  if (!anchor) return;
  event.preventDefault();
  const feedback = document.getElementById('chain-open-feedback');
  try {
    const response = await fetch(anchor.href, {method:'POST', mode:'same-origin', redirect:'error'});
    if (!anchor.isConnected) return;
    if (!response.ok) {
      const failure = await response.json().catch(() => null);
      feedback.textContent = typeof failure?.detail === 'string' ? failure.detail : 'Could not open this document.';
      return;
    }
    feedback.textContent = 'Opened in its default application.';
  } catch {
    if (anchor.isConnected) feedback.textContent = 'Could not reach the dashboard.';
  }
});
