// Issue #103: in the robot's 能力与技能 dialog 远程调用, 程序和场景数据, 一致性测试 (without a report), 云平台模型
// and the device's safety settings are folds, closed until a person opens one; the page remembers the
// open ones for the session. A browser script that works inside one of them calls this once, before the
// page loads: the folds are then drawn open, as for a person who opened them earlier.
const FOLDS = ['remote', 'bundles', 'conformance', 'models', 'device'];

async function openRobotDetailFolds(page) {
  await page.addInitScript(folds => {
    try { sessionStorage.setItem('brain-robot-detail-folds', JSON.stringify(folds)); } catch { /* a page without storage */ }
  }, FOLDS);
}

module.exports = {openRobotDetailFolds, FOLDS};
