(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const csrf = $('meta[name=csrf]')?.content;

  function toast(msg) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove('show'), 1800);
  }

  $('#burger')?.addEventListener('click', () => $('#sidebar').classList.toggle('open'));

  // быстрый выбор статуса / фильтров
  document.addEventListener('change', e => {
    if (e.target.matches('[data-autosubmit]')) e.target.form.submit();
    if (e.target.id === 'pwuser') e.target.form.action = e.target.value;
  });
  const pw = $('#pwuser'); if (pw) pw.form.action = pw.value;

  // подтверждения (удаление, восстановление)
  const dlg = $('#confirm');
  document.addEventListener('click', async e => {
    const c = e.target.closest('[data-confirm]');
    if (c && dlg) {
      const f = $('#confirm-form');
      f.action = c.dataset.action;
      f.querySelectorAll('input[data-extra]').forEach(n => n.remove());
      if (c.dataset.name) { const i = document.createElement('input'); i.type = 'hidden'; i.name = 'name'; i.value = c.dataset.name; i.dataset.extra = 1; f.prepend(i); }
      $('#confirm-text').textContent = c.dataset.confirm;
      dlg.showModal();
    }
    if (e.target.closest('[data-close]')) dlg.close();
    if (e.target === dlg) dlg.close();

    const cp = e.target.closest('[data-copy]');
    if (cp) {
      const text = cp.dataset.copy;
      try { await navigator.clipboard.writeText(text); }
      catch { const a = document.createElement('textarea'); a.value = text; document.body.append(a); a.select(); document.execCommand('copy'); a.remove(); }
      toast('Скопировано');
    }

    const d = e.target.closest('[data-days]');
    if (d) {
      const f = d.closest('form'), start = f.issued_date.value || new Date().toISOString().slice(0, 10);
      const dt = new Date(start + 'T00:00:00'); dt.setDate(dt.getDate() + (+d.dataset.days - 1));
      f.work_until.value = dt.toISOString().slice(0, 10); hint();
    }
  });
  document.querySelectorAll('form[data-confirm-submit]').forEach(f =>
    f.addEventListener('submit', e => { if (!confirm(f.dataset.confirmSubmit)) e.preventDefault(); }));

  // форма взыскания: автоподстановка сотрудника по ID и подсказка даты обновления
  const pf = $('#pform');
  function hint() {
    if (!pf || !pf.work_until.value) return;
    const dt = new Date(pf.work_until.value + 'T00:00:00'); dt.setDate(dt.getDate() + 1);
    $('#ud-hint').textContent = 'Дата обновления: ' + dt.toLocaleDateString('ru-RU') + ' (на следующий день после отработки)';
  }
  if (pf) {
    pf.work_until.addEventListener('change', hint); hint();
    if (!pf.game_id.readOnly) pf.game_id.addEventListener('blur', async () => {
      const id = pf.game_id.value.trim(); if (!id) return;
      try {
        const r = await fetch(pf.dataset.lookup + encodeURIComponent(id), { credentials: 'same-origin' });
        const j = await r.json();
        if (j.name) { for (const k of ['name', 'rank', 'department']) if (!pf[k].value) pf[k].value = j[k]; toast('Сотрудник найден — данные подставлены'); }
      } catch {}
    });
  }

  // автообновление панели без перезагрузки
  const dash = $('#dash');
  if (dash) setInterval(async () => {
    if (document.hidden || dlg.open) return;
    try {
      const r = await fetch(dash.dataset.url, { credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf } });
      if (r.status === 401) location.reload(); else if (r.ok) dash.innerHTML = await r.text();
    } catch {}
  }, 30000);

  document.querySelectorAll('.flash').forEach(f => setTimeout(() => f.classList.add('hide'), 7000));
})();
