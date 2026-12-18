const key = 'l2u.twin.showMarkers';
export function markerPreference() {
  try {
    return window.localStorage.getItem(key) !== 'off';
  } catch {
    return true;
  }
}
export function saveMarkers(show) {
  try {
    window.localStorage.setItem(key, show ? 'on' : 'off');
  } catch {
    // Some embedded browsers restrict storage. The scene keeps the choice in memory.
    console.info('仅在当前页面保留标注设置');
  }
}

export function setupDisplay(stage, button, resize, leaveComparison) {
  let expanded = false,
    busy = false,
    scroll = [0, 0],
    animation;
  const native = () => document.fullscreenElement === stage;
  function schedule() {
    if (animation) return;
    animation = requestAnimationFrame(() => {
      animation = 0;
      resize();
    });
  }
  function update(full) {
    if (expanded === full) return;
    expanded = full;
    document.body.classList.toggle('expanded', full);
    button.setAttribute('aria-pressed', String(full));
    const label = full ? '退出全屏' : '全屏';
    button.title = full ? '退出全屏 (Esc)' : '全屏查看 3D 场景';
    button.setAttribute('aria-label', label);
    button.querySelector('span').textContent = label;
    if (!full) window.scrollTo(...scroll);
    button.focus({ preventScroll: true });
    schedule();
  }
  async function toggle() {
    if (busy) return;
    busy = true;
    try {
      if (expanded) {
        if (native()) await document.exitFullscreen();
        update(false);
      } else {
        scroll = [window.scrollX, window.scrollY];
        if (stage.requestFullscreen && document.fullscreenEnabled !== false) {
          try {
            await stage.requestFullscreen();
          } catch {
            // A host may deny native fullscreen. Use its entire viewport instead.
            console.info('正在使用窗口内全屏');
          }
        }
        update(true);
      }
    } catch (error) {
      update(native());
      console.warn('全屏切换未完成', error.name);
    } finally {
      busy = false;
    }
  }
  button.addEventListener('click', toggle);
  document.addEventListener('fullscreenchange', () => update(native()));
  window.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || event.repeat) return;
    if (expanded) {
      if (!busy) void toggle();
    } else if (!busy) leaveComparison();
  });
  new ResizeObserver(schedule).observe(stage);
  window.addEventListener('resize', schedule);
}
