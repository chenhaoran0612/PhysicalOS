// Issue #102 — 关闭按钮. A dialog that opens puts the keyboard on its first control, and in every dialog of
// the console that is the cross in its head: it then showed the keyboard ring, as if someone had chosen it.
// When that is where the browser put it, the dialog itself takes the keyboard instead. Escape still closes,
// Tab still goes to the cross first, and a dialog that puts the keyboard on a field of its own keeps it.
(() => {
  const showModal = HTMLDialogElement.prototype.showModal;

  function restOnDialog(box) {
    const at = document.activeElement;
    if (!at || !at.classList.contains('close-dialog') || !box.contains(at)) return;
    if (!box.hasAttribute('tabindex')) box.tabIndex = -1;
    box.focus({preventScroll: true});
  }

  // With the keyboard on the dialog, a screen reader says what the dialog is: its title.
  function nameByTitle(box) {
    const title = box.querySelector('.dialog-head h2');
    if (!title || box.hasAttribute('aria-label')) return;
    if (!title.id) title.id = (box.id || 'dialog') + '-title';
    box.setAttribute('aria-labelledby', title.id);
  }

  HTMLDialogElement.prototype.showModal = function () {
    const result = showModal.apply(this, arguments);
    nameByTitle(this);
    restOnDialog(this);
    return result;
  };
})();
