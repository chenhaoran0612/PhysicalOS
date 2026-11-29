// Issue #96: a simulation picture is turned with the mouse (web/sim_orbit.js). For the browser scripts of the pages
// that show one: drags it, turns the wheel over it and double-clicks it, and checks what the page asked the backend
// for and that a picture drawn from there arrived.
//   kind 'scene': the preview of an environment (route sim/mujoco/orbit); 'robot': a live picture (route sims/camera).
async function turnPicture(page, img, kind, eventually) {
  const route = '/api/' + (kind === 'scene' ? 'sim/mujoco/orbit' : 'sims/camera'), sent = [], answers = [];
  const asked = request => { if (request.url().endsWith(route)) sent.push(JSON.parse(request.postData() || '{}')); };
  const answered = response => { if (response.url().endsWith(route)) answers.push(response.status()); };
  page.on('request', asked);
  page.on('response', answered);
  try {
    await img.scrollIntoViewIfNeeded();
    const box = await img.boundingBox(), x = box.x + 24, y = box.y + 24;      // a corner: the middle may be under a notice
    const marked = await img.evaluate((el, at) => document.elementFromPoint(at.x, at.y) === el && el.dataset.orbit, {x, y});
    if (!marked || !marked.startsWith(kind + ':')) throw new Error(`The picture is not marked as one that can be turned (${marked})`);
    await page.mouse.move(x, y);
    if (await img.getAttribute('title') !== '拖动旋转 · 滚轮缩放 · 双击复位') throw new Error('The picture does not say how it is turned');
    await page.mouse.down();
    await page.mouse.move(x + 120, y + 40, {steps: 8});
    await page.mouse.up();
    await eventually(() => sent.some(c => c.turn < 0 && c.tilt < 0), 'dragging the picture asked the backend for nothing');
    await eventually(() => answers.length >= 1, 'the backend did not answer the turn', 120000);     // an environment is built once more first
    if (answers.some(status => status !== 200)) throw new Error('Turning the picture was refused: ' + answers.join(', '));
    const total = sent.reduce((sum, c) => sum + (c.turn || 0), 0);
    if (Math.abs(total + 42) > 0.5) throw new Error(`120 px to the right should turn 42° in all, the page asked for ${total}`);
    if (kind === 'scene') {
      await eventually(() => img.evaluate(el => el.src.includes('/api/sim/mujoco/orbit?') && el.complete && el.naturalWidth > 0).catch(() => false),
        'the environment was not shown from where it was turned to');
    }
    const drags = sent.length;
    await page.mouse.wheel(0, 240);
    await eventually(() => sent.slice(drags).some(c => c.zoom > 1), 'the wheel did not move the camera away');
    await page.mouse.dblclick(x, y);
    await eventually(() => sent.some(c => c.reset === true), 'a double click did not put the camera back');
    await eventually(() => answers.length >= sent.length, 'the backend did not answer every movement', 60000);
    if (answers.some(status => status !== 200)) throw new Error('A movement of the picture was refused: ' + answers.join(', '));
    return sent;
  } finally {
    page.off('request', asked);
    page.off('response', answered);
  }
}

module.exports = {turnPicture};
