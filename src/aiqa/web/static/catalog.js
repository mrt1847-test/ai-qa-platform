(function () {
  const catalog = document.querySelector('.tc-catalog');
  if (!catalog) return;
  const filter = document.getElementById('case-filter');
  filter.querySelectorAll('select').forEach(select => {
    select.addEventListener('change', () => filter.requestSubmit());
  });
  catalog.querySelectorAll('[data-open]').forEach(button => {
    button.addEventListener('click', () => document.getElementById(button.dataset.open).showModal());
  });
  catalog.querySelectorAll('dialog').forEach(dialog => {
    function resetForm() {
      const form = dialog.querySelector('form');
      if (['saving', 'unknown'].includes(form.dataset.saveState)) return;
      form.reset();
      form.dispatchEvent(new Event('input', {bubbles:true}));
      if (!form.dataset.saveState) form.querySelector('[role=status]').textContent = '';
    }
    dialog.addEventListener('cancel', resetForm);
    dialog.querySelector('[data-dismiss]').addEventListener('click', () => {
      resetForm();
      dialog.close();
    });
  });

  // Native popovers keep the row menu out of the table's scroll clipping area.
  catalog.querySelectorAll('[popovertarget]').forEach(button => {
    const menu = button.popoverTargetElement;
    menu.addEventListener('toggle', () => {
      if (!menu.matches(':popover-open')) return;
      const rect = button.getBoundingClientRect();
      menu.style.left = Math.max(6, rect.right - menu.offsetWidth) + 'px';
      menu.style.top = (rect.bottom + menu.offsetHeight + 10 <= window.innerHeight
        ? rect.bottom + 4 : Math.max(6, rect.top - menu.offsetHeight - 4)) + 'px';
    });
  });
  function closeMenus(event) {
    const menu = catalog.querySelector(':popover-open');
    if (menu && !menu.contains(event.target)) menu.hidePopover();
  }
  document.addEventListener('scroll', closeMenus, true);
  window.addEventListener('resize', closeMenus);

  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const pad = value => String(value).padStart(2, '0');
  catalog.querySelectorAll('time[datetime]').forEach(time => {
    const date = new Date(time.dateTime);
    if (isNaN(date.getTime())) return;
    const day = date.toDateString() === now.toDateString() ? '오늘'
      : date.toDateString() === yesterday.toDateString() ? '어제'
      : date.getFullYear() + '.' + pad(date.getMonth() + 1) + '.' + pad(date.getDate());
    time.textContent = day + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes());
    time.title = date.toLocaleString('ko-KR');
  });
})();
